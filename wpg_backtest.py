# coding=utf-8
"""微盘股多策略回测服务

参考 domain.py 的 main 方式：设置掘金量化 token，引入 gm.api。
行情数据使用本地 stocks/kline 下的日线 parquet（date/close/high/tot_mv，
由掘金 history / stk_get_daily_mktvalue 下载），首次扫描后缓存成 numpy 矩阵，
避免回测时逐日调用接口，保证计算速度。

微盘股池口径参考 StockPirceProcessor.calculate_wpg：
剔除 ST、9/2 开头代码、股价低于 1.3 元、上市不足 120 个交易日的新股，
再按当日总市值 tot_mv 从小到大取前 N 只。
所有买入操作中，目标股票当日收盘涨停则不成交（按板块涨跌幅上限判定）。
（calculate_wpg 通过 stk_get_daily_mktvalue_pt 取市值，本地 parquet 的 tot_mv
  正是同一接口下载的数据。）

策略（初始资金 1000 万，默认单边费率 万1佣金 + 万1滑点 = 0.02%）：
1. 买入持有：开始日市值最低 N 只等权买入，中间不调仓，持有到结束日。
1-1. 持仓平权：与策略1相同（不换股），每隔“调仓天数”把现有持仓重新平权一次。
2. 市值轮动：每 N 个交易日收盘后重新取市值最低 N 只，卖出不再入选的，平权买入新入选的
   （调仓天数由网页参数控制，默认每日）。
2-1. 基本面轮动：与策略2的轮动逻辑相同，但股票池在原有过滤后追加基本面条件：
   资产负债率 < 60%、1 < PE(TTM扣非) < 40、股息率(上一年) > 0。
3. 每日等权：每日收盘后把持仓调整到当日市值最低 N 只的等权组合，只做必要交易：
   掉出池子的全部卖出，池内仅卖出超出等权目标的部分，新进入/低配的补足，避免重复买卖。
4. 当日止盈：每日池，盘中最高价较前收涨幅达到阈值，收盘后按该涨幅价卖出；
   若收盘价低于止盈价 2% 以上，用卖出资金按收盘价重新买回该股；
   未买回的资金平均加仓当日持仓中收盘涨幅最低的 5 只。
5. 当日超涨：每日池，当日收盘涨幅超过当前持仓平均收盘涨幅 + 阈值，收盘后卖出；
   持仓已掉出市值前 N+200 名的也收盘卖出；
   卖出资金等权买入当日池中收盘涨幅最低的与卖出数量相同的股票（维持持仓 N 只）。
6. 止盈换池：与策略4相同；当日未回补的资金平权买入当日池中未持有、
   收盘涨幅最低的与卖出数量相同的股票（维持持仓 N 只）。
7. 超涨换小市值：与策略5相同；买入改为当日池中未持有、市值最小的与卖出数量相同的股票。
"""
from __future__ import annotations

import glob
import json
import multiprocessing as mp
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from datetime import datetime

import numpy as np
import pandas as pd

from gm.api import get_history_symbol, set_token

TOKEN = "09aef9a2c661a1d621024f2c95eaa76d27fdb3ea"

KLINE_DIR = os.path.join("stocks", "kline")
BASE_FILE = os.path.join("stocks", "all_base.json")
CACHE_DIR = os.path.join("stocks", "wpg_bt_cache")
CACHE_META = os.path.join(CACHE_DIR, "meta.json")
ST_CACHE_FILE = os.path.join("stocks", "st_history.json")
CACHE_VERSION = 2

ST_FETCH_START = "2015-01-01"  # ST 历史统一从 2015 年开始拉取
ST_WORKERS = 16

INIT_CASH = 10000000.0
FEE_RATE = 0.0002  # 单边佣金万1 + 滑点万1

_TP_REBUY_GAP = 0.02    # 止盈当日收盘价低于止盈价 2% 以上才回补
_TP_ADJUST_N = 5        # 策略4 当日未回补的资金平均加仓持仓中涨幅最低的股票数
MIN_POOL_PRICE = 1.3   # 选池时剔除股价低于 1.3 元的股票
MIN_LISTED_DAYS = 120  # 剔除上市不足 120 个交易日的新股

# 策略2-1 基本面选池条件（与策略2相同的市值轮动，仅股票池多一层基本面过滤）
FINANCE_IND_DIR = os.path.join("stocks", "finance", "zyzb")  # 财务主要指标（含总资产/总负债/公告日）
MAX_DEBT_RATIO = 0.60  # 资产负债率上限（总负债/总资产 < 60%）
PE_MIN, PE_MAX = 1.0, 40.0  # PE(TTM扣非) 区间
MIN_DY = 0.0           # 股息率(上一年) 必须大于 0

TIMING_REBUY_BUFFER = 0.03  # 策略2-2 买回缓冲：快照净值需回到清仓净值的 103%

MP_SPAN_DAYS = 365 * 6  # 回测跨度超过 6 年时启用多进程
MP_WORKERS = 4          # 多进程数
ST_SCAN_BUFFER = 400   # 拉取 ST 历史时的候选缓冲：先按市值取 N+缓冲，再逐日剔除 ST 后重排


def _kline_files():
    return sorted(glob.glob(os.path.join(KLINE_DIR, "*", "*.parquet")))


def _signature(files):
    return {
        "count": len(files),
        "max_mtime": max((os.path.getmtime(f) for f in files), default=0),
    }


def _ffill(arr):
    """按行向前填充 NaN（停牌/未上市期间沿用最近一次有效值）"""
    mask = np.isnan(arr)
    idx = np.where(~mask, np.arange(arr.shape[1], dtype=np.int32), 0)
    np.maximum.accumulate(idx, axis=1, out=idx)
    out = arr[np.arange(arr.shape[0])[:, None], idx]
    return out


def _load_st_exclude():
    """当前名称含 ST/退 的股票从池子中剔除（近似 calculate_wpg 的 skip_st）"""
    exclude = set()
    if not os.path.exists(BASE_FILE):
        return exclude
    try:
        with open(BASE_FILE, "r", encoding="utf-8") as f:
            base = json.load(f)
        for item in base:
            code = str(item.get("stock_code", ""))
            name = str(item.get("stock_name", "") or "").upper()
            if not code:
                continue
            if "ST" in name or "退" in name:
                exclude.add(code)
    except Exception as exc:
        print(f"读取 {BASE_FILE} 失败，忽略 ST 过滤: {exc}", flush=True)
    return exclude


def _load_st_cache():
    if not os.path.exists(ST_CACHE_FILE):
        return {}
    try:
        with open(ST_CACHE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_st_cache(cache):
    try:
        os.makedirs(os.path.dirname(ST_CACHE_FILE), exist_ok=True)
        with open(ST_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except Exception as exc:
        print(f"保存 ST 历史缓存失败: {exc}", flush=True)


def _fetch_st_dates(symbol, start, end):
    recs = get_history_symbol(symbol, start, end)
    return [str(r.get("trade_date", ""))[:10] for r in recs if r.get("is_st")]


def build_st_map(data, idxs, start_date, end_date):
    """按历史时点识别 ST：使用 get_history_symbol 返回的逐日 is_st 标记
    （主板 5% 与创业板/科创板 20% 的 ST 都能覆盖）。

    每只股票一次性拉取 2015-01-01 至今日的 ST 日期并缓存，返回 {symbol: set(日期)}。
    """
    cache = _load_st_cache()
    meta = cache.get("_meta") or {}
    meta_covers = bool(meta) and meta.get("start", "") <= start_date and meta.get("end", "") >= end_date
    today = datetime.now().strftime("%Y-%m-%d")
    if end_date > today:
        today = end_date
    todo = []
    for i in idxs:
        sym = data.symbols[i]
        ent = cache.get(sym)
        if meta_covers or (ent and ent.get("start") <= ST_FETCH_START and ent.get("end") >= today):
            continue
        todo.append(sym)

    if todo:
        set_token(TOKEN)
        done = 0
        with ThreadPoolExecutor(max_workers=ST_WORKERS) as ex:
            futs = {ex.submit(_fetch_st_dates, sym, ST_FETCH_START, today): sym for sym in todo}
            for fut in as_completed(futs):
                sym = futs[fut]
                done += 1
                try:
                    dates_st = fut.result()
                except Exception as exc:
                    print(f"拉取 ST 历史失败 {sym}: {exc}", flush=True)
                    continue
                cache[sym] = {"start": ST_FETCH_START, "end": today, "st": dates_st}
                if done % 50 == 0 or done == len(todo):
                    print(f"ST 历史拉取 {done}/{len(todo)}", flush=True)
        _save_st_cache(cache)

    return {
        data.symbols[i]: set(cache[data.symbols[i]]["st"])
        for i in idxs
        if data.symbols[i] in cache
    }


def _to_symbol(code):
    """6 位代码转掘金合约代码"""
    if code.startswith("920"):
        return "BJSE." + code
    if code[0] in ("6", "9"):
        return "SHSE." + code
    return "SZSE." + code


class WpgData:
    """全市场日线矩阵（股票数 × 交易日数）"""

    def __init__(self, dates, codes, close, high, mv, pe=None, dy=None, debt=None):
        self.dates = dates
        self.codes = codes
        self.symbols = [_to_symbol(c) for c in codes]
        self.close = close
        self.high = high
        self.mv = mv
        self.pe = pe      # PE(TTM扣非)，来自日线 parquet 的 pe_ttm_cut
        self.dy = dy      # 股息率(上一年)，来自日线 parquet 的 dy_lfy
        self.debt = debt  # 资产负债率，来自 stocks/finance/zyzb，按公告日生效
        self._fund_mask = None
        self.close_ff = _ffill(close)
        valid = ~np.isnan(close)
        # 每只股票首个有效收盘价所在交易日（用于判断上市天数）
        self.first_idx = np.where(valid.any(axis=1), valid.argmax(axis=1), 10 ** 9)
        self.date_index = {d: i for i, d in enumerate(dates)}

        st_exclude = _load_st_exclude()
        # 与 calculate_wpg 一致：只保留沪深正股，剔除 9/2 开头代码
        self.tradable = np.array(
            [
                len(c) == 6 and c[0] in ("6", "0", "3") and c not in st_exclude
                for c in codes
            ],
            dtype=bool,
        )
        self.tradable_idx = np.where(self.tradable)[0]

    def fund_mask(self):
        """策略2-1 基本面过滤矩阵：资产负债率<60% 且 1<PE<40 且 股息率>0
        （NaN 一律视为不满足条件）。掩码生成后释放原始矩阵，降低多进程内存占用。"""
        if self._fund_mask is None:
            if self.pe is None or self.dy is None or self.debt is None:
                raise RuntimeError("缓存缺少基本面矩阵，请删除 stocks/wpg_bt_cache 后重新回测")
            self._fund_mask = (
                (self.debt < MAX_DEBT_RATIO)
                & (self.pe > PE_MIN)
                & (self.pe < PE_MAX)
                & (self.dy > MIN_DY)
            )
            self.pe = self.dy = self.debt = None
        return self._fund_mask


_DATA = None


def _build_cache(files):
    print(f"首次构建行情缓存，共 {len(files)} 个文件...", flush=True)
    t0 = time.time()

    # 1. 交易日历 = 所有股票日期并集
    date_set = set()
    for f in files:
        df = pd.read_parquet(f, columns=["date"])
        date_set.update(df["date"].astype(str).tolist())
    dates = sorted(date_set)
    date_pos = pd.Index(dates)
    print(f"交易日 {len(dates)} 天，耗时 {time.time() - t0:.1f}s", flush=True)

    # 2. 逐文件填充矩阵
    codes = [os.path.basename(f)[:-8] for f in files]
    rows, cols = len(codes), len(dates)
    close = np.full((rows, cols), np.nan, dtype=np.float32)
    high = np.full((rows, cols), np.nan, dtype=np.float32)
    mv = np.full((rows, cols), np.nan, dtype=np.float32)
    pe = np.full((rows, cols), np.nan, dtype=np.float32)
    dy = np.full((rows, cols), np.nan, dtype=np.float32)

    for r, f in enumerate(files):
        try:
            df = pd.read_parquet(f, columns=["date", "close", "high", "tot_mv", "pe_ttm_cut", "dy_lfy"])
        except Exception:
            # 老文件可能没有估值列，只读行情
            try:
                df = pd.read_parquet(f, columns=["date", "close", "high", "tot_mv"])
            except Exception as exc:
                print(f"读取 {f} 失败: {exc}", flush=True)
                continue
            df["pe_ttm_cut"] = np.nan
            df["dy_lfy"] = np.nan
        if df.empty:
            continue
        pos = date_pos.get_indexer(df["date"].astype(str).tolist())
        ok = pos >= 0
        if not ok.any():
            continue
        pos = pos[ok]
        close[r, pos] = df["close"].to_numpy(dtype=np.float32)[ok]
        high[r, pos] = df["high"].to_numpy(dtype=np.float32)[ok]
        mv[r, pos] = df["tot_mv"].to_numpy(dtype=np.float32)[ok]
        pe[r, pos] = pd.to_numeric(df["pe_ttm_cut"], errors="coerce").to_numpy(dtype=np.float32)[ok]
        dy[r, pos] = pd.to_numeric(df["dy_lfy"], errors="coerce").to_numpy(dtype=np.float32)[ok]
        if (r + 1) % 1000 == 0:
            print(f"  已读取 {r + 1}/{len(files)} 个文件", flush=True)

    # 3. 落盘缓存
    os.makedirs(CACHE_DIR, exist_ok=True)
    np.save(os.path.join(CACHE_DIR, "close.npy"), close)
    np.save(os.path.join(CACHE_DIR, "high.npy"), high)
    np.save(os.path.join(CACHE_DIR, "mv.npy"), mv)
    np.save(os.path.join(CACHE_DIR, "pe.npy"), pe)
    np.save(os.path.join(CACHE_DIR, "dy.npy"), dy)
    meta = {
        "version": CACHE_VERSION,
        "signature": _signature(files),
        "dates": dates,
        "codes": codes,
    }
    with open(CACHE_META, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)
    print(f"行情缓存构建完成，耗时 {time.time() - t0:.1f}s", flush=True)
    return meta


def _load_cache_meta(files):
    if not os.path.exists(CACHE_META):
        return None
    try:
        with open(CACHE_META, "r", encoding="utf-8") as f:
            meta = json.load(f)
    except Exception:
        return None
    if meta.get("version") != CACHE_VERSION:
        return None
    if meta.get("signature") != _signature(files):
        return None
    return meta


def _load_debt_matrix(dates, codes):
    """资产负债率矩阵（股票 × 交易日）：读 stocks/finance/zyzb 的总资产/总负债，
    按公告日 pub_date 生效（披露后才使用新一期，此前沿用上一期），
    排除未来数据。结果缓存到 stocks/wpg_bt_cache/debt.npy，财务文件更新后自动重建。"""
    files = sorted(glob.glob(os.path.join(FINANCE_IND_DIR, "*", "*.parquet")))
    debt_npy = os.path.join(CACHE_DIR, "debt.npy")
    debt_meta = os.path.join(CACHE_DIR, "debt_meta.json")
    stamp = {
        "signature": _signature(files),
        "rows": len(codes),
        "cols": len(dates),
        "first": dates[0],
        "last": dates[-1],
    }
    if files and os.path.exists(debt_npy) and os.path.exists(debt_meta):
        try:
            with open(debt_meta, "r", encoding="utf-8") as f:
                if json.load(f) == stamp:
                    return np.load(debt_npy)
        except Exception:
            pass

    print(f"构建资产负债率缓存，共 {len(files)} 个财务文件...", flush=True)
    t0 = time.time()
    debt = np.full((len(codes), len(dates)), np.nan, dtype=np.float32)
    if files:
        row_of = {c: i for i, c in enumerate(codes)}
        date_idx = pd.Index(dates)
        for k, f in enumerate(files):
            r = row_of.get(os.path.basename(f)[:-8])
            if r is None:
                continue
            try:
                df = pd.read_parquet(f, columns=["rpt_date", "pub_date", "ttl_ast", "ttl_liab"])
            except Exception:
                continue
            if df.empty:
                continue
            df = df.dropna(subset=["rpt_date", "pub_date", "ttl_ast", "ttl_liab"])
            df = df[df["ttl_ast"] > 0]
            if df.empty:
                continue
            pub = df["pub_date"].astype(str).str[:10].to_numpy()
            rpt = df["rpt_date"].astype(str).str[:10].to_numpy()
            order = np.lexsort((rpt, pub))
            ratio = (df["ttl_liab"].to_numpy(dtype=np.float64)
                     / df["ttl_ast"].to_numpy(dtype=np.float64))[order]
            pub_sorted = pub[order]
            # 同一公告日披露多期报告时，取最新报告期（排序后每段保留最后一条）
            keep = np.ones(len(pub_sorted), dtype=bool)
            keep[:-1] = pub_sorted[:-1] != pub_sorted[1:]
            ratio = ratio[keep]
            pub_sorted = pub_sorted[keep]
            starts = date_idx.searchsorted(pub_sorted, side="left")
            for v, ti in zip(ratio, starts):
                if ti < len(dates) and np.isfinite(v):
                    debt[r, ti:] = v
            if (k + 1) % 1000 == 0:
                print(f"  已读取 {k + 1}/{len(files)} 个财务文件", flush=True)
    os.makedirs(CACHE_DIR, exist_ok=True)
    np.save(debt_npy, debt)
    with open(debt_meta, "w", encoding="utf-8") as f:
        json.dump(stamp, f, ensure_ascii=False)
    print(f"资产负债率缓存完成，耗时 {time.time() - t0:.1f}s", flush=True)
    return debt


def _load_cache(meta):
    close = np.load(os.path.join(CACHE_DIR, "close.npy"))
    high = np.load(os.path.join(CACHE_DIR, "high.npy"))
    mv = np.load(os.path.join(CACHE_DIR, "mv.npy"))
    pe = np.load(os.path.join(CACHE_DIR, "pe.npy"))
    dy = np.load(os.path.join(CACHE_DIR, "dy.npy"))
    debt = _load_debt_matrix(meta["dates"], meta["codes"])
    return WpgData(meta["dates"], meta["codes"], close, high, mv, pe, dy, debt)


def get_data():
    """加载行情数据（进程内缓存 + 磁盘缓存）"""
    global _DATA
    if _DATA is not None:
        return _DATA
    files = _kline_files()
    if not files:
        raise RuntimeError(f"未找到行情数据: {KLINE_DIR}")
    meta = _load_cache_meta(files)
    if meta is not None:
        _DATA = _load_cache(meta)
        print(f"已加载行情缓存: {len(_DATA.codes)} 只股票 × {len(_DATA.dates)} 个交易日", flush=True)
    else:
        # 构建后直接使用返回的 meta，避免期间行情文件更新导致签名校验失败
        meta = _build_cache(files)
        _DATA = _load_cache(meta)
    return _DATA


def _limit_ratio(code, date_str):
    """按板块与日期返回涨停幅度（用于判定买入日是否涨停）"""
    if code.startswith(("688", "689")):
        return 0.20
    if code.startswith(("300", "301")):
        return 0.20 if date_str >= "2020-08-24" else 0.10
    if code.startswith(("4", "8", "920")):
        return 0.30
    return 0.10


def _buy_blocked(data, t, i):
    """买入日收盘涨停则不成交"""
    if t <= 0:
        return False
    cv = data.close[i, t]
    pv = data.close_ff[i, t - 1]
    if not (cv == cv and pv == pv) or pv <= 0:
        return False
    ratio = _limit_ratio(data.codes[i], data.dates[t])
    return float(cv / pv - 1) >= ratio - 0.004


def _buy_equal(cash, idx_list, price_col, fee, data=None, t=None):
    """把 cash 等权买入 idx_list，返回 (持仓字典, 剩余现金)；
    传入 data/t 时跳过当日收盘涨停的股票（涨停买不进）"""
    valid = []
    for i in idx_list:
        i = int(i)
        if not (price_col[i] > 0) or np.isnan(price_col[i]):
            continue
        if data is not None and t is not None and _buy_blocked(data, t, i):
            continue
        valid.append(i)
    pos = {}
    if not valid:
        return pos, cash
    per = cash / len(valid)
    for i in valid:
        pos[i] = per * (1 - fee) / float(price_col[i])
        cash -= per
    return pos, cash


def _equity(pos, cash, price_col):
    eq = cash
    for i, sh in pos.items():
        p = price_col[i]
        if p == p:
            eq += sh * float(p)
    return eq


def _final_value(pos, cash, price_col, fee):
    """期末按收盘价清仓（计卖出费用）后的资金"""
    value = cash
    for i, sh in pos.items():
        p = price_col[i]
        if p == p:
            value += sh * float(p) * (1 - fee)
    return value


def _max_drawdown(curve):
    arr = np.asarray(curve, dtype=np.float64)
    if arr.size == 0:
        return 0.0
    peak = np.maximum.accumulate(arr)
    dd = (peak - arr) / peak
    return float(np.max(dd))


def _st_swap(data, t, pos, cash, pool, st_map, fee, per_sell=False):
    """持仓中当日为 ST 的，收盘卖出；
    卖出资金换入当日池子中未持有、收盘涨幅最低的股票：
    per_sell=False 只买 1 只；per_sell=True 买入数量与卖出数量相同，维持持仓数。
    返回 (cash, 新买入的股票索引集合, 当日买卖总额)"""
    if not st_map:
        return cash, set(), 0.0
    date = data.dates[t]
    price = data.close[:, t]
    proceeds = 0.0
    n_sold = 0
    for i in list(pos.keys()):
        sts = st_map.get(data.symbols[i])
        if sts and date in sts:
            p = price[i]
            if p == p and p > 0:
                proceeds += pos.pop(i) * float(p) * (1 - fee)
                n_sold += 1
    if proceeds <= 0:
        return cash, set(), 0.0
    cash += proceeds
    prev = data.close_ff[:, t - 1]
    cands = []
    for i in pool:
        i = int(i)
        if i in pos:
            continue
        cv, pv = price[i], prev[i]
        if not (cv == cv and pv == pv) or pv <= 0 or cv <= 0:
            continue
        sts = st_map.get(data.symbols[i])
        if sts and date in sts:
            continue
        if _buy_blocked(data, t, i):
            continue
        cands.append((float(cv / pv - 1), i))
    cands.sort(key=lambda x: x[0])
    cands = cands[: n_sold if per_sell else 1]
    bought = set()
    traded = proceeds
    if cands:
        per = proceeds / len(cands)
        for _, i in cands:
            pos[i] = pos.get(i, 0.0) + per * (1 - fee) / float(price[i])
            cash -= per
            bought.add(i)
        traded += per * len(cands)
    return cash, bought, traded


def strat_hold(data, s, e, pool, fee, st_map):
    """策略1：买入持有（持仓转 ST 则卖出并换入池内涨幅最低的一只）"""
    pos, cash = _buy_equal(INIT_CASH, pool, data.close[:, s], fee, data, s)
    curve, util = [], []
    hold_cnt, turnover = [], []
    for t in range(s, e + 1):
        traded = 0.0
        if t > s:
            cash, _, traded = _st_swap(data, t, pos, cash, pool, st_map, fee)
        eq = _equity(pos, cash, data.close_ff[:, t])
        curve.append(eq)
        util.append((eq - cash) / eq if eq > 0 else 0.0)
        hold_cnt.append(len(pos))
        turnover.append((traded / 2.0) / eq if eq > 0 else 0.0)
    final = _final_value(pos, cash, data.close_ff[:, e], fee)
    return curve, util, final, hold_cnt, turnover, {}


def strat_hold_rebalance(data, s, e, pool, fee, st_map, rebalance_days=1):
    """策略1-1：与策略1相同的初始买入与 ST 换仓（不换股）；
    每隔 rebalance_days 个交易日把现有持仓重新平权一次（只调整权重）"""
    pos, cash = _buy_equal(INIT_CASH, pool, data.close[:, s], fee, data, s)
    curve, util = [], []
    hold_cnt, turnover = [], []
    for t in range(s, e + 1):
        traded = 0.0
        if t > s:
            cash, _, traded = _st_swap(data, t, pos, cash, pool, st_map, fee)
            if (t - s) % rebalance_days == 0 and pos:
                price = data.close[:, t]
                price_ff = data.close_ff[:, t]
                eq = _equity(pos, cash, price_ff)
                tradable = [i for i in pos if price[i] == price[i] and price[i] > 0]
                if tradable and eq > 0:
                    target = eq / len(pos)
                    # 先卖出超配部分
                    for i in tradable:
                        cur = pos[i] * float(price[i])
                        if cur > target:
                            amount = cur - target
                            pos[i] -= amount / float(price[i])
                            cash += amount * (1 - fee)
                            traded += amount
                    # 再买入低配部分（现金不足时按比例缩减）
                    need = 0.0
                    for i in tradable:
                        if _buy_blocked(data, t, i):
                            continue
                        cur = pos[i] * float(price[i])
                        if cur < target:
                            need += target - cur
                    if need > 0 and cash > 0:
                        scale = min(1.0, cash / need)
                        for i in tradable:
                            if _buy_blocked(data, t, i):
                                continue
                            cur = pos[i] * float(price[i])
                            if cur < target:
                                spend = (target - cur) * scale
                                if spend > 0:
                                    pos[i] += spend * (1 - fee) / float(price[i])
                                    cash -= spend
                                    traded += spend
        eq = _equity(pos, cash, data.close_ff[:, t])
        curve.append(eq)
        util.append((eq - cash) / eq if eq > 0 else 0.0)
        hold_cnt.append(len(pos))
        turnover.append((traded / 2.0) / eq if eq > 0 else 0.0)
    final = _final_value(pos, cash, data.close_ff[:, e], fee)
    return curve, util, final, hold_cnt, turnover, {}


def _st_daily_rows(data, st_map, s, e):
    """把 {symbol: set(日期)} 转成 {交易日索引: 当日 ST 的股票行号数组}，便于按日过滤"""
    if not st_map:
        return {}
    rows = {sym: i for i, sym in enumerate(data.symbols)}
    out = {}
    for sym, ds in st_map.items():
        r = rows.get(sym)
        if r is None:
            continue
        for d in ds:
            t = data.date_index.get(d)
            if t is not None and s <= t <= e:
                out.setdefault(t, []).append(r)
    return {t: np.asarray(v, dtype=np.int32) for t, v in out.items()}


def _pools_for(data, s, e, n, st_map=None, st_rows=None, rank_start=1, fund_mask=None):
    """预先计算每个交易日的股票池：先做过滤（有效市值/收盘价、股价不低于 1.3、
    当日非 ST、上市满 120 个交易日、可选基本面条件），再按市值从小到大取第
    rank_start 至 rank_start+n-1 名。返回 {t: 行号数组}"""
    if st_map is not None and st_rows is None:
        st_rows = _st_daily_rows(data, st_map, s, e)
    pools = {}
    idx_all = data.tradable_idx
    row_pos = np.full(len(data.symbols), -1, dtype=np.int32)
    row_pos[idx_all] = np.arange(len(idx_all), dtype=np.int32)
    first = max(int(rank_start), 1) - 1
    for t in range(s, e + 1):
        idx = idx_all
        vals = data.mv[idx, t]
        closes = data.close[idx, t]
        ok = ~np.isnan(vals) & ~np.isnan(closes) & (closes >= MIN_POOL_PRICE)
        # 剔除上市不足 120 个交易日的新股（次新股连续涨停无法成交）
        ok &= (t - data.first_idx[idx]) >= MIN_LISTED_DAYS - 1
        if fund_mask is not None:
            ok &= fund_mask[idx, t]
        if st_rows:
            bad = st_rows.get(t)
            if bad is not None:
                pos = row_pos[bad]
                ok[pos[pos >= 0]] = False
        idx = idx[ok]
        vals = vals[ok]
        avail = len(idx) - first
        if avail <= 0:
            pools[t] = idx[:0]
            continue
        k = min(int(n), avail)
        total = first + k
        sel = np.argpartition(vals, total - 1)[:total]
        order = sel[np.argsort(vals[sel])]
        pools[t] = idx[order[first:first + k]]
    return pools


def _rank_cutoff(data, s, e, k, st_rows=None):
    """每日第 k 名市值门槛：市值大于该值即掉出前 k 名
    （口径与选池一致：有效市值、股价不低于 MIN_POOL_PRICE、当日非 ST）"""
    cuts = {}
    idx = data.tradable_idx
    row_pos = np.full(len(data.symbols), -1, dtype=np.int32)
    row_pos[idx] = np.arange(len(idx), dtype=np.int32)
    for t in range(s, e + 1):
        vals = data.mv[idx, t]
        closes = data.close[idx, t]
        ok = ~np.isnan(vals) & ~np.isnan(closes) & (closes >= MIN_POOL_PRICE)
        # 剔除上市不足 120 个交易日的新股（次新股连续涨停无法成交）
        ok &= (t - data.first_idx[idx]) >= MIN_LISTED_DAYS - 1
        if st_rows:
            bad = st_rows.get(t)
            if bad is not None:
                pos = row_pos[bad]
                ok[pos[pos >= 0]] = False
        v = vals[ok]
        cuts[t] = float(np.partition(v, k - 1)[k - 1]) if len(v) >= k else np.inf
    return cuts


def strat_rotate(data, s, e, n, fee, pools, rebalance_days=1, st_map=None):
    """策略2：每 rebalance_days 个交易日市值轮动，卖出被剔除的，平权买入新入选的"""
    pos, cash = _buy_equal(INIT_CASH, pools[s], data.close[:, s], fee, data, s)
    eq0 = _equity(pos, cash, data.close_ff[:, s])
    curve, util = [eq0], [(eq0 - cash) / eq0 if eq0 > 0 else 0.0]
    hold_cnt, turnover = [len(pos)], [0.0]
    for t in range(s + 1, e + 1):
        cash, _, traded = _st_swap(data, t, pos, cash, pools[t], st_map, fee)
        if (t - s) % rebalance_days == 0:
            pool_set = set(int(i) for i in pools[t])
            price = data.close[:, t]

            for i in list(pos.keys()):
                if i not in pool_set:
                    p = price[i]
                    if p == p and p > 0:
                        amount = pos.pop(i) * float(p) * (1 - fee)
                        cash += amount
                        traded += amount

            entrants = [i for i in pool_set if i not in pos and price[i] > 0 and not np.isnan(price[i])
                        and not _buy_blocked(data, t, i)]
            if entrants and cash > 0:
                spent = cash
                per = cash / len(entrants)
                for i in entrants:
                    pos[i] = per * (1 - fee) / float(price[i])
                    cash -= per
                traded += spent

        eq = _equity(pos, cash, data.close_ff[:, t])
        curve.append(eq)
        util.append((eq - cash) / eq if eq > 0 else 0.0)
        hold_cnt.append(len(pos))
        turnover.append((traded / 2.0) / eq if eq > 0 else 0.0)
    final = _final_value(pos, cash, data.close_ff[:, e], fee)
    return curve, util, final, hold_cnt, turnover, {}


def strat_rotate_timing(data, s, e, n, fee, pools, rebalance_days=1, st_map=None,
                        max_dd=0.20):
    """策略2-2：策略2 的市值轮动 + 以“影子净值”为基准的回撤择时。

    影子组合始终满仓、每日按策略2 的规则轮动，用它的历史最高净值计算回撤，
    因此基准会跟随市场上涨创新高，不会因空仓而冻结；
    实际组合在影子净值高于回撤线（历史最高 × (1 - 20%)）时满仓持有，
    跌破时当日收盘清仓并记录持仓快照，待影子净值回到清仓时的影子净值 × 103%
    再按当日股票池等权买回。
    """
    def rotate(p_pos, p_cash, t):
        """按策略2 的规则轮动一次（ST 换仓 + 掉出池卖出 + 新进入者平权买入）"""
        price = data.close[:, t]
        moved = 0.0
        p_cash, _, moved_st = _st_swap(data, t, p_pos, p_cash, pools[t], st_map, fee)
        moved += moved_st
        pool_set = set(int(i) for i in pools[t])
        for i in list(p_pos.keys()):
            if i not in pool_set:
                p = price[i]
                if p == p and p > 0:
                    amount = p_pos.pop(i) * float(p) * (1 - fee)
                    p_cash += amount
                    moved += amount
        entrants = [i for i in pool_set
                    if i not in p_pos and price[i] > 0 and not np.isnan(price[i])
                    and not _buy_blocked(data, t, i)]
        if entrants and p_cash > 0:
            per = p_cash / len(entrants)
            for i in entrants:
                p_pos[i] = per * (1 - fee) / float(price[i])
                p_cash -= per
            moved += per * len(entrants)
        return p_pos, p_cash, moved

    sh_pos, sh_cash = _buy_equal(INIT_CASH, pools[s], data.close[:, s], fee, data, s)
    ac_pos, ac_cash = _buy_equal(INIT_CASH, pools[s], data.close[:, s], fee, data, s)
    sh_peak = INIT_CASH
    sh_eq = INIT_CASH
    curve, util = [INIT_CASH], [(INIT_CASH - ac_cash) / INIT_CASH]
    hold_cnt, turnover = [len(ac_pos)], [0.0]
    invested = True
    clear_shadow = 0.0
    clears = 0
    events = []  # (类型, 日期, 实际权益)
    for t in range(s + 1, e + 1):
        price_ff = data.close_ff[:, t]
        traded = 0.0
        # ---- 影子组合：始终满仓轮动，只用于计算回撤基准 ----
        if (t - s) % rebalance_days == 0:
            sh_pos, sh_cash, _ = rotate(sh_pos, sh_cash, t)
        sh_eq = _equity(sh_pos, sh_cash, price_ff)
        sh_peak = max(sh_peak, sh_eq)
        # ---- 实际组合 ----
        if invested:
            if (t - s) % rebalance_days == 0:
                ac_pos, ac_cash, traded = rotate(ac_pos, ac_cash, t)
            if sh_peak > 0 and ac_pos and (sh_eq / sh_peak - 1.0) <= -max_dd:
                # 影子净值跌破回撤线：实际组合收盘清仓，记录持仓快照
                clear_shadow = sh_eq
                clears += 1
                for i, shares in ac_pos.items():
                    p = price_ff[i]
                    if p == p and p > 0:
                        amount = shares * float(p) * (1 - fee)
                        ac_cash += amount
                        traded += amount
                ac_pos = {}
                invested = False
                events.append(("清仓", data.dates[t], ac_cash))
        else:
            if sh_eq >= clear_shadow * (1 + TIMING_REBUY_BUFFER) and len(pools[t]) > 0:
                ac_pos, ac_cash = _buy_equal(ac_cash, pools[t], data.close[:, t], fee, data, t)
                invested = True
                events.append(("买入", data.dates[t], _equity(ac_pos, ac_cash, price_ff)))

        ac_eq = _equity(ac_pos, ac_cash, price_ff) if invested else ac_cash
        curve.append(ac_eq)
        util.append((ac_eq - ac_cash) / ac_eq if ac_eq > 0 else 0.0)
        hold_cnt.append(len(ac_pos))
        turnover.append((traded / 2.0) / ac_eq if ac_eq > 0 else 0.0)
    final = _final_value(ac_pos, ac_cash, data.close_ff[:, e], fee)
    return curve, util, final, hold_cnt, turnover, {"timing_clears": clears, "timing_log": events}

def strat_rebalance(data, s, e, n, fee, pools):
    """策略3：每日把持仓调整到当日最低 N 只的等权组合，但只做必要交易：
    掉出池子的全部卖出；仍在池内、只是权重超标的只卖出超出等权的部分；
    新进入的以及权重不足的，用卖出所得资金补足。避免卖出后原价买回同一只，
    显著降低换手和手续费（允许非整百股）"""
    pos, cash = _buy_equal(INIT_CASH, pools[s], data.close[:, s], fee, data, s)
    eq0 = _equity(pos, cash, data.close_ff[:, s])
    curve, util = [eq0], [(eq0 - cash) / eq0 if eq0 > 0 else 0.0]
    hold_cnt, turnover = [len(pos)], [0.0]
    for t in range(s + 1, e + 1):
        price = data.close[:, t]
        price_ff = data.close_ff[:, t]
        traded = 0.0
        eq = _equity(pos, cash, price_ff)
        pool = [int(i) for i in pools[t]]
        pool_set = set(pool)
        if pool and eq > 0:
            target = eq / len(pool)

            # 1) 掉出池子的持仓：全部卖出（停牌无价则按最近有效收盘价）
            for i in list(pos.keys()):
                if i in pool_set:
                    continue
                p = price[i] if (price[i] == price[i] and price[i] > 0) else price_ff[i]
                if p == p and p > 0:
                    amount = pos.pop(i) * float(p) * (1 - fee)
                    cash += amount
                    traded += amount

            # 2) 池内但权重超标的：只卖出超出等权目标的部分
            for i in pool:
                if i not in pos:
                    continue
                p = float(price[i])
                if not (p == p) or p <= 0:
                    continue
                cur = pos[i] * p
                if cur > target:
                    amount = cur - target
                    pos[i] -= amount / p
                    cash += amount * (1 - fee)
                    traded += amount

            # 3) 买入新进入和权重不足的部分（现金不足时按比例缩减）
            need = 0.0
            for i in pool:
                if _buy_blocked(data, t, i):
                    continue
                p = float(price[i])
                if not (p == p) or p <= 0:
                    continue
                cur = pos[i] * p if i in pos else 0.0
                if cur < target:
                    need += target - cur
            if need > 0 and cash > 0:
                scale = min(1.0, cash / need)
                for i in pool:
                    if _buy_blocked(data, t, i):
                        continue
                    p = float(price[i])
                    if not (p == p) or p <= 0:
                        continue
                    cur = pos[i] * p if i in pos else 0.0
                    gap = target - cur
                    if gap > 0:
                        spend = gap * scale
                        pos[i] = pos.get(i, 0.0) + spend * (1 - fee) / p
                        cash -= spend
                        traded += spend
        eq = _equity(pos, cash, price_ff)
        curve.append(eq)
        util.append((eq - cash) / eq if eq > 0 else 0.0)
        hold_cnt.append(len(pos))
        turnover.append((traded / 2.0) / eq if eq > 0 else 0.0)
    final = _final_value(pos, cash, data.close_ff[:, e], fee)
    return curve, util, final, hold_cnt, turnover, {}


def strat_take_profit(data, s, e, pools, fee, tp, st_map=None):
    """策略4：每日池；盘中达到止盈涨幅后按止盈价卖出；
    当日收盘低于止盈价 2% 以上则当日回补该股；
    未回补的资金用于平均加仓当日持仓中收盘涨幅最低的 5 只"""
    pos, cash = _buy_equal(INIT_CASH, pools[s], data.close[:, s], fee, data, s)
    eq0 = _equity(pos, cash, data.close_ff[:, s])
    curve, util = [eq0], [(eq0 - cash) / eq0 if eq0 > 0 else 0.0]
    hold_cnt, turnover = [len(pos)], [0.0]
    for t in range(s + 1, e + 1):
        cash, bought, traded = _st_swap(data, t, pos, cash, pools[t], st_map, fee)
        prev = data.close_ff[:, t - 1]
        high = data.high[:, t]
        price = data.close[:, t]
        free_cash = 0.0
        for i in list(pos.keys()):
            if i in bought:
                continue
            pv = prev[i]
            hv = high[i]
            if not (pv == pv and hv == hv) or pv <= 0 or hv <= 0:
                continue
            if hv / pv - 1 < tp:
                continue
            tp_price = float(pv) * (1 + tp)
            proceeds = pos.pop(i) * tp_price * (1 - fee)
            cash += proceeds
            traded += proceeds
            # 收盘价低于止盈价 2% 以上 -> 用卖出资金按收盘价当日回补
            cv = price[i]
            if cv == cv and cv > 0 and cv < tp_price * (1 - _TP_REBUY_GAP) and not _buy_blocked(data, t, i):
                pos[i] = proceeds * (1 - fee) / float(cv)
                cash -= proceeds
                traded += proceeds
            else:
                free_cash += proceeds
        # 当日未回补的资金：平均加仓持仓中收盘涨幅最低的 5 只
        if free_cash > 0:
            cand = []
            for i in pos:
                pv = prev[i]
                cv = price[i]
                if pv == pv and cv == cv and pv > 0 and cv > 0 and not _buy_blocked(data, t, i):
                    cand.append((float(cv / pv - 1), i))
            cand.sort(key=lambda x: x[0])
            cand = cand[:_TP_ADJUST_N]
            if cand:
                per = free_cash / len(cand)
                for _, i in cand:
                    pos[i] += per * (1 - fee) / float(price[i])
                    cash -= per
                traded += free_cash
        eq = _equity(pos, cash, data.close_ff[:, t])
        curve.append(eq)
        util.append((eq - cash) / eq if eq > 0 else 0.0)
        hold_cnt.append(len(pos))
        turnover.append((traded / 2.0) / eq if eq > 0 else 0.0)
    final = _final_value(pos, cash, data.close_ff[:, e], fee)
    return curve, util, final, hold_cnt, turnover, {}


def strat_take_profit_pool(data, s, e, pools, fee, tp, st_map=None):
    """策略6：与策略4相同；当日未回补的资金改为平权买入
    当日池中未持有、收盘涨幅最低的与卖出数量相同的股票，维持持仓 N 只"""
    pos, cash = _buy_equal(INIT_CASH, pools[s], data.close[:, s], fee, data, s)
    eq0 = _equity(pos, cash, data.close_ff[:, s])
    curve, util = [eq0], [(eq0 - cash) / eq0 if eq0 > 0 else 0.0]
    hold_cnt, turnover = [len(pos)], [0.0]
    tp_sells = 0
    tp_rebuys = 0
    for t in range(s + 1, e + 1):
        cash, bought, traded = _st_swap(data, t, pos, cash, pools[t], st_map, fee, per_sell=True)
        prev = data.close_ff[:, t - 1]
        high = data.high[:, t]
        price = data.close[:, t]
        free_cash = 0.0
        sold = []
        for i in list(pos.keys()):
            if i in bought:
                continue
            pv = prev[i]
            hv = high[i]
            if not (pv == pv and hv == hv) or pv <= 0 or hv <= 0:
                continue
            if hv / pv - 1 < tp:
                continue
            tp_price = float(pv) * (1 + tp)
            proceeds = pos.pop(i) * tp_price * (1 - fee)
            cash += proceeds
            traded += proceeds
            tp_sells += 1
            cv = price[i]
            if cv == cv and cv > 0 and cv < tp_price * (1 - _TP_REBUY_GAP) and not _buy_blocked(data, t, i):
                pos[i] = proceeds * (1 - fee) / float(cv)
                cash -= proceeds
                traded += proceeds
                tp_rebuys += 1
            else:
                free_cash += proceeds
                sold.append(i)
        # 当日未回补的资金：平权买入池内未持有、涨幅最低的同等数量股票
        if free_cash > 0 and sold:
            sold_set = set(sold)
            cand = []
            for i in pools[t]:
                i = int(i)
                if i in pos or i in sold_set:
                    continue
                pv = prev[i]
                cv = price[i]
                if not (pv == pv and cv == cv) or pv <= 0 or cv <= 0:
                    continue
                sts = st_map.get(data.symbols[i]) if st_map else None
                if sts and data.dates[t] in sts:
                    continue
                if _buy_blocked(data, t, i):
                    continue
                cand.append((float(cv / pv - 1), i))
            cand.sort(key=lambda x: x[0])
            cand = cand[: len(sold)]
            if cand:
                per = free_cash / len(cand)
                for _, i in cand:
                    pos[i] = pos.get(i, 0.0) + per * (1 - fee) / float(price[i])
                    cash -= per
                traded += free_cash
        eq = _equity(pos, cash, data.close_ff[:, t])
        curve.append(eq)
        util.append((eq - cash) / eq if eq > 0 else 0.0)
        hold_cnt.append(len(pos))
        turnover.append((traded / 2.0) / eq if eq > 0 else 0.0)
    final = _final_value(pos, cash, data.close_ff[:, e], fee)
    extra = {
        "tp_sells": tp_sells,
        "tp_rebuys": tp_rebuys,
        "tp_rebuy_pct": (tp_rebuys / tp_sells * 100.0) if tp_sells else 0.0,
    }
    return curve, util, final, hold_cnt, turnover, extra


def strat_take_profit_close_pool(data, s, e, pools, fee, tp, st_map=None):
    """策略6-1：与策略6 相同的每日池和卖出后换池逻辑；
    区别是止盈改用收盘价判断（收盘价较前收涨幅达到阈值即按收盘价卖出），
    且止盈后不再当日接回，卖出资金直接买入当日池中未持有、收盘涨幅最低的等量股票"""
    pos, cash = _buy_equal(INIT_CASH, pools[s], data.close[:, s], fee, data, s)
    eq0 = _equity(pos, cash, data.close_ff[:, s])
    curve, util = [eq0], [(eq0 - cash) / eq0 if eq0 > 0 else 0.0]
    hold_cnt, turnover = [len(pos)], [0.0]
    for t in range(s + 1, e + 1):
        cash, bought, traded = _st_swap(data, t, pos, cash, pools[t], st_map, fee, per_sell=True)
        prev = data.close_ff[:, t - 1]
        price = data.close[:, t]
        free_cash = 0.0
        sold = []
        for i in list(pos.keys()):
            if i in bought:
                continue
            pv = prev[i]
            cv = price[i]
            if not (pv == pv and cv == cv) or pv <= 0 or cv <= 0:
                continue
            if cv / pv - 1 < tp:
                continue
            proceeds = pos.pop(i) * cv * (1 - fee)
            cash += proceeds
            traded += proceeds
            free_cash += proceeds
            sold.append(i)
        # 卖出的资金直接换入池内未持有、涨幅最低的等量股票，不接回原股
        if free_cash > 0 and sold:
            sold_set = set(sold)
            cand = []
            for i in pools[t]:
                i = int(i)
                if i in pos or i in sold_set:
                    continue
                pv = prev[i]
                cv = price[i]
                if not (pv == pv and cv == cv) or pv <= 0 or cv <= 0:
                    continue
                sts = st_map.get(data.symbols[i]) if st_map else None
                if sts and data.dates[t] in sts:
                    continue
                if _buy_blocked(data, t, i):
                    continue
                cand.append((float(cv / pv - 1), i))
            cand.sort(key=lambda x: x[0])
            cand = cand[: len(sold)]
            if cand:
                per = free_cash / len(cand)
                for _, i in cand:
                    pos[i] = pos.get(i, 0.0) + per * (1 - fee) / float(price[i])
                    cash -= per
                traded += free_cash
        eq = _equity(pos, cash, data.close_ff[:, t])
        curve.append(eq)
        util.append((eq - cash) / eq if eq > 0 else 0.0)
        hold_cnt.append(len(pos))
        turnover.append((traded / 2.0) / eq if eq > 0 else 0.0)
    final = _final_value(pos, cash, data.close_ff[:, e], fee)
    return curve, util, final, hold_cnt, turnover, {}


SURGE_VARIANTS = {
    "s5_1": "策略5-1 五日反转",
    "s5_2": "策略5-2 二十日动量",
    "s5_3": "策略5-3 二十日强势日回调",
    "s5_4": "策略5-4 六十日强势周回调",
    "s5_5": "策略5-5 回归强势日回调",
}
MOMENTUM = {
    "s8": "策略8 纯动量", "s9": "策略9 去短期动量",
    "s10": "策略10 强势回调", "s11": "策略11 低波动动量",
    "s12": "策略12 回归动量", "s13": "策略13 上涨持续性",
    "s14": "策略14 动量加速度", "s15": "策略15 超额动量",
}


def _returns(data, ids, t, days, skip=0):
    if t < days:
        return np.full(len(ids), np.nan)
    start = data.close_ff[ids, t-days].astype(float)
    end = data.close_ff[ids, t-skip]
    return np.divide(end, start, out=np.full_like(start, np.nan),
                     where=(start > 0) & (end > 0)) - 1


def _regression(data, ids, t):
    if t < 39:
        return np.full(len(ids), np.nan)
    prices = data.close_ff[ids, t-39:t+1].astype(float)
    y = np.log(np.where(prices > 0, prices, np.nan))
    y -= y.mean(axis=1, keepdims=True)
    x = np.arange(40) - 19.5
    slope = (y * x).sum(axis=1) / (x @ x)
    ss = (y * y).sum(axis=1)
    r2 = slope**2 * (x @ x) / np.maximum(ss, 1e-20)
    return np.expm1(250 * slope) * r2


def _ordered(ids, scores):
    valid = np.isfinite(scores)
    return ids[valid][np.argsort(-scores[valid], kind="stable")]


def _surge_candidates(data, t, cand, key):
    # 与策略5共用可买集合。先剔除已持有、刚卖出及无法成交的股票。
    ids = np.array([i for _, i in cand], dtype=int)
    if key == "s5_1":
        return _ordered(ids, -_returns(data, ids, t, 5))
    score = (_regression(data, ids, t) if key == "s5_5" else
             _returns(data, ids, t, 60 if key == "s5_4" else 20))
    strong = _ordered(ids, score)
    if key == "s5_2":
        return strong
    top = strong[:(len(strong)+1)//2]
    return _ordered(top, -_returns(data, top, t, 5 if key == "s5_4" else 1))


def _rank(values):
    return pd.Series(values).rank(pct=True).to_numpy()


def _momentum_orders(data, pools, s, e, days):
    """共用前一交易日的信号，按成交日存放排名。基准使用前日成分，避免幸存偏差。"""
    bench = np.full(e+1, np.nan)
    for t in range(max(1, s-20), e):
        ret = _returns(data, pools[t-1], t, 1)
        if np.isfinite(ret).any():
            bench[t] = np.nanmean(ret)
    orders = {key: {} for key in MOMENTUM}
    for trade in range(s, e+1, days):
        t = trade - 1
        ids = pools.get(t, np.array([], dtype=int))
        r20 = _returns(data, ids, t, 20)
        mid = _returns(data, ids, t, 60, 5)
        recent = _returns(data, ids, t, 10)
        daily = np.full((len(ids), 20), np.nan)
        excess = daily
        if t >= 20:
            p = data.close_ff[ids, t-20:t+1].astype(float)
            p[p <= 0] = np.nan
            daily = p[:, 1:] / p[:, :-1] - 1
            excess = daily - bench[t-19:t+1]
        vol = daily.std(axis=1)
        tracking = excess.std(axis=1)
        up = np.where(np.isfinite(daily).all(axis=1), (daily > 0).mean(axis=1), np.nan)
        scores = {
            "s8": r20,
            "s9": mid,
            "s10": .7 * _rank(mid) + .3 * _rank(-_returns(data, ids, t, 5)),
            "s11": r20 / np.where(vol > 1e-12, vol, np.nan),
            "s12": _regression(data, ids, t),
            "s13": .5 * _rank(up) + .5 * _rank(r20),
            "s14": recent - _returns(data, ids, t, 20, 10),
            "s15": excess.sum(axis=1) / np.where(tracking > 1e-12, tracking, np.nan),
        }
        for key, score in scores.items():
            orders[key][trade] = _ordered(ids, score)
    return orders


def strat_momentum(data, s, e, orders, count, fee, st_map):
    pos, cash = {}, INIT_CASH
    curve, util, holdings, turnover = [], [], [], []
    for t in range(s, e+1):
        price = data.close[:, t]
        date = data.dates[t]
        traded = 0.
        if t in orders:
            ranking = orders[t].tolist()
        if t in orders or len(pos) < count or any(date in st_map.get(data.symbols[i], ()) for i in pos):
            # 停牌持仓不能卖出，继续占用名额。非调仓日只处理 ST 和空缺。
            target = {i for i in pos if not price[i] > 0 or
                      (t not in orders and date not in st_map.get(data.symbols[i], ()))}
            entrants = []
            for i in ranking:
                if len(target) >= count:
                    break
                if i in target or date in st_map.get(data.symbols[i], ()) or not price[i] >= MIN_POOL_PRICE:
                    continue
                if i not in pos:
                    if _buy_blocked(data, t, i):
                        continue
                    entrants.append(i)
                target.add(i)
            for i in list(pos):
                if i not in target:
                    amount = pos.pop(i) * float(price[i]) * (1-fee)
                    cash += amount
                    traded += amount
            if entrants and cash > 0:
                spent = cash * len(entrants) / (count - len(pos))
                new, left = _buy_equal(spent, entrants, price, fee)
                pos.update(new)
                cash -= spent - left
                if t != s:
                    traded += spent - left
        eq = _equity(pos, cash, data.close_ff[:, t])
        curve.append(eq)
        util.append((eq-cash)/eq if eq else 0.)
        holdings.append(len(pos))
        turnover.append(traded/2/eq if eq else 0.)
    return curve, util, _final_value(pos, cash, data.close_ff[:, e], fee), holdings, turnover, {}


def strat_surge(data, s, e, pools, fee, surge, st_map=None, rank_cut=None, buy_by_mv=False, variant=None):
    """策略5：每日池；收盘涨幅超过当前持仓平均涨幅 N% 以上时收盘卖出；
    持仓已掉出市值前 N+200 名的也收盘卖出；
    卖出资金等权买入当日池中收盘涨幅最低的与卖出数量相同的股票，维持持仓 N 只
    （buy_by_mv=True 时改为买入池中未持有的市值最小的等量股票，即策略7）"""
    pos, cash = _buy_equal(INIT_CASH, pools[s], data.close[:, s], fee, data, s)
    eq0 = _equity(pos, cash, data.close_ff[:, s])
    curve, util = [eq0], [(eq0 - cash) / eq0 if eq0 > 0 else 0.0]
    hold_cnt, turnover = [len(pos)], [0.0]
    surge_sells = 0
    for t in range(s + 1, e + 1):
        cash, bought, traded = _st_swap(data, t, pos, cash, pools[t], st_map, fee, per_sell=True)
        prev = data.close_ff[:, t - 1]
        price = data.close[:, t]
        price_ff = data.close_ff[:, t]

        # 当日持仓平均收盘涨幅
        gains = []
        for i in pos:
            pv = prev[i]
            cv = price[i]
            if pv == pv and cv == cv and pv > 0:
                gains.append(float(cv / pv - 1))
        if not gains:
            eq = _equity(pos, cash, price_ff)
            curve.append(eq)
            util.append((eq - cash) / eq if eq > 0 else 0.0)
            hold_cnt.append(len(pos))
            turnover.append((traded / 2.0) / eq if eq > 0 else 0.0)
            continue
        avg_gain = float(np.mean(gains))

        proceeds = 0.0
        sold = []
        for i in list(pos.keys()):
            if i in bought:
                continue
            pv = prev[i]
            cv = price[i]
            if not (pv == pv and cv == cv) or pv <= 0:
                continue
            if cv / pv - 1 >= avg_gain + surge:
                proceeds += pos.pop(i) * float(cv) * (1 - fee)
                sold.append(i)
                surge_sells += 1

        # 已掉出市值前 N+200 名的持仓：收盘卖出
        if rank_cut is not None:
            cut = rank_cut.get(t, np.inf)
            for i in list(pos.keys()):
                if i in bought:
                    continue
                mv = data.mv[i, t]
                if mv == mv and mv > cut:
                    cv = price[i]
                    if cv == cv and cv > 0:
                        proceeds += pos.pop(i) * float(cv) * (1 - fee)
                        sold.append(i)
        cash += proceeds
        traded += proceeds

        if proceeds > 0 and sold:
            sold_set = set(sold)
            cand = []
            for i in pools[t]:
                i = int(i)
                if i in pos or i in sold_set:
                    continue
                pv = prev[i]
                cv = price[i]
                if pv == pv and cv == cv and pv > 0 and not _buy_blocked(data, t, i):
                    cand.append((float(cv / pv - 1), i))
            if variant:
                picks = _surge_candidates(data, t, cand, variant).tolist()
            else:
                cand.sort(key=lambda x: data.mv[x[1], t] if buy_by_mv else x[0])
                picks = [i for _, i in cand]
            picks = picks[:len(sold)]
            if picks:
                per = proceeds / len(picks)
                for i in picks:
                    pos[i] = pos.get(i, 0.0) + per * (1 - fee) / float(price[i])
                    cash -= per
                traded += per * len(picks)

        eq = _equity(pos, cash, price_ff)
        curve.append(eq)
        util.append((eq - cash) / eq if eq > 0 else 0.0)
        hold_cnt.append(len(pos))
        turnover.append((traded / 2.0) / eq if eq > 0 else 0.0)
    final = _final_value(pos, cash, data.close_ff[:, e], fee)
    return curve, util, final, hold_cnt, turnover, {"surge_sells": surge_sells}


_WORKER_DATA = None


def _mp_init():
    """多进程 worker 初始化：各自从本地缓存加载行情矩阵（不通过管道传输大数组）"""
    global _WORKER_DATA
    _WORKER_DATA = get_data()


def _mp_run_strategy(job, data=None):
    """多进程 worker：按策略 key 执行单个策略，返回 (key, 结果元组)"""
    key, s, e, n, fee, tp, surge, rb, pools, rank_cut, st_map = job
    if data is None:
        data = _WORKER_DATA if _WORKER_DATA is not None else get_data()
    if key in MOMENTUM:
        res = strat_momentum(data, s, e, pools, n, fee, st_map)
    elif key in SURGE_VARIANTS:
        res = strat_surge(data, s, e, pools, fee, surge, st_map, rank_cut, variant=key)
    elif key == "s1":
        res = strat_hold(data, s, e, pools[s], fee, st_map)
    elif key == "s1b":
        res = strat_hold_rebalance(data, s, e, pools[s], fee, st_map, rb)
    elif key in ("s2", "s2b"):
        res = strat_rotate(data, s, e, n, fee, pools, rb, st_map)
    elif key == "s2c":
        res = strat_rotate_timing(data, s, e, n, fee, pools, rb, st_map)
    elif key == "s3":
        res = strat_rebalance(data, s, e, n, fee, pools)
    elif key == "s4":
        res = strat_take_profit(data, s, e, pools, fee, tp, st_map)
    elif key == "s6":
        res = strat_take_profit_pool(data, s, e, pools, fee, tp, st_map)
    elif key == "s6b":
        res = strat_take_profit_close_pool(data, s, e, pools, fee, tp, st_map)
    elif key == "s5":
        res = strat_surge(data, s, e, pools, fee, surge, st_map, rank_cut)
    elif key == "s7":
        res = strat_surge(data, s, e, pools, fee, surge, st_map, rank_cut, True)
    else:
        raise ValueError(f"未知策略: {key}")
    return key, res


def run_backtest(start_date, end_date, tp_pct=5.0, surge_pct=3.0, n=50, rebalance_days=1,
                 rank_start=1, rank_end=None, mom_pool=200, mom_count=50, mom_days=5):
    """执行多种策略回测，返回对比结果和收益率曲线

    参数：
        start_date/end_date: 'YYYY-MM-DD'
        tp_pct: 策略4 止盈涨幅阈值（百分数，如 5 表示 5%）
        surge_pct: 策略5 当日超涨阈值（百分数，如 3 表示 3%）
        n: 股票只数（未指定 rank_end 时的结束名次，相当于取前 n 名）
        rebalance_days: 策略2 调仓间隔交易日数（默认 1，即每日）
        rank_start/rank_end: 选池名次区间（含两端），如 1~50 等价于原来的 n=50
    """
    if rank_end is None:
        rank_end = n
    rank_start = int(rank_start)
    rank_end = int(rank_end)
    if rank_start < 1 or rank_end < rank_start:
        raise ValueError("选池名次区间不合法：结束名次必须不小于起始名次")
    mom_pool, mom_count, mom_days = map(int, (mom_pool, mom_count, mom_days))
    if not 1 <= mom_count <= mom_pool <= 6000 or not 1 <= mom_days <= 250:
        raise ValueError("动量参数要求 1 ≤ 持仓数 ≤ 候选数 ≤ 6000，调仓周期为 1~250 日")
    n = rank_end - rank_start + 1
    rebalance_days = int(rebalance_days)
    if rebalance_days <= 0:
        raise ValueError("策略2 调仓天数必须大于 0")
    t0 = time.time()
    data = get_data()

    dates = data.dates
    # 结束日期超过当日时，自动截断到当日
    today = datetime.now().strftime("%Y-%m-%d")
    end_date = str(end_date)
    if end_date > today:
        end_date = today
    s = int(np.searchsorted(dates, str(start_date), side="left"))
    e = int(np.searchsorted(dates, str(end_date), side="right")) - 1
    if s >= len(dates) or e < 0 or s > e:
        raise ValueError("回测区间内没有交易日数据")

    tp = float(tp_pct) / 100.0
    surge = float(surge_pct) / 100.0
    fee = FEE_RATE

    # 历史时点 ST：选池口径为“先过滤、再按市值排名取第 rank_start~rank_end 名”。
    # 先按市值取区间起点+缓冲的宽候选拉取 ST 历史，再逐日剔除 ST 后重新排名取区间。
    warm = max(0, s-21)
    width = max(n, mom_pool)
    wide_pools = _pools_for(data, warm, e, rank_start-1 + width + ST_SCAN_BUFFER)
    cand_idx = sorted({int(i) for arr in wide_pools.values() for i in arr})
    st_map = build_st_map(data, cand_idx, max(dates[warm], ST_FETCH_START), dates[e])
    st_rows = _st_daily_rows(data, st_map, warm, e)
    pools = _pools_for(data, s, e, n, st_rows=st_rows, rank_start=rank_start)
    # 策略2-1：在同样口径的池上追加基本面过滤（负债率<60%、1<PE<40、股息率>0）
    pools_fund = _pools_for(data, s, e, n, st_rows=st_rows, rank_start=rank_start,
                            fund_mask=data.fund_mask())
    ranked = _pools_for(data, warm, e, mom_pool, st_rows=st_rows, rank_start=rank_start)
    orders = _momentum_orders(data, ranked, s, e, mom_days)
    # 策略5 额外卖出条件：掉出市值前 rank_end+200 名
    rank_cut = _rank_cutoff(data, s, e, rank_end + 200, st_rows=st_rows)

    cal_days = max(
        (datetime.strptime(dates[e], "%Y-%m-%d") - datetime.strptime(dates[s], "%Y-%m-%d")).days, 1
    )

    specs = {
        "s1": "策略1 持有不动", "s1b": "策略1-1 持仓平权",
        "s2": "策略2 市值轮动", "s2b": "策略2-1 基本面轮动",
        "s2c": "策略2-2 轮动+回撤择时",
        "s3": "策略3 每日等权",
        "s4": "策略4 当日止盈", "s6": "策略6 止盈换池",
        "s6b": "策略6-1 收盘止盈换池", "s5": "策略5 当日超涨",
        "s7": "策略7 超涨换小市值", **SURGE_VARIANTS, **MOMENTUM,
    }
    pools_by_key = {**orders, "s2b": pools_fund}
    jobs = [
        (key, s, e, mom_count if key in MOMENTUM else n, fee, tp, surge,
         rebalance_days, pools_by_key.get(key, pools), rank_cut, st_map)
        for key in specs
    ]

    # 区间跨度超过 6 年时，改用 4 进程并行计算各策略。
    # Windows 下用 spawn，worker 各自从本地缓存加载行情矩阵，避免通过管道传输大数组。
    use_mp = cal_days > MP_SPAN_DAYS
    results = {}
    if use_mp:
        print(f"区间跨度 {cal_days / 365.0:.1f} 年，超过 6 年，启用 {MP_WORKERS} 进程并行计算策略", flush=True)
        # Windows spawn 默认会让子进程用 runpy 重新执行 __main__ 对应的入口脚本：
        # 入口脚本在运行中被删除/改名会导致 FileNotFoundError，从脚本直接启动时
        # 还可能递归触发回测。临时隐藏 __main__.__file__，让子进程仅按模块导入
        # wpg_backtest 来运行 worker（sys.path 仍由 spawn 的 preparation data 传递）。
        main_mod = sys.modules.get("__main__")
        main_file = getattr(main_mod, "__file__", None)
        if main_file is not None:
            delattr(main_mod, "__file__")
        try:
            with ProcessPoolExecutor(
                max_workers=MP_WORKERS,
                mp_context=mp.get_context("spawn"),
                initializer=_mp_init,
            ) as ex:
                for key, res in ex.map(_mp_run_strategy, jobs):
                    results[key] = res
        finally:
            if main_file is not None:
                main_mod.__file__ = main_file
    else:
        for job in jobs:
            key, results_for_key = _mp_run_strategy(job, data)
            results[key] = results_for_key

    strategies = []
    all_curves = []
    for key, name in specs.items():
        curve, util, final, hold_cnt, turnover, extra = results[key]
        # 极端行情数据（如收盘价为 0/NaN）可能让权益出现非有限值，
        # 直接写入 JSON 会产生 NaN，前端无法解析，这里兜底并提示
        if not np.isfinite(final) or not np.isfinite(curve).all():
            print(f"{name}: 权益出现非有限值（期末 {final}），已按 0 处理，请检查行情数据", flush=True)
            final = final if np.isfinite(final) else 0.0
            curve = [v if np.isfinite(v) else 0.0 for v in curve]
        util = [v if np.isfinite(v) else 0.0 for v in util]
        turnover = [v if np.isfinite(v) else 0.0 for v in turnover]
        ret_pct = (final / INIT_CASH - 1) * 100
        ann_pct = ((final / INIT_CASH) ** (365.0 / cal_days) - 1) * 100 if final > 0 else -100.0
        mdd = _max_drawdown(curve) * 100
        avg_util = float(np.mean(util)) * 100 if util else 0.0
        avg_hold = float(np.mean(hold_cnt)) if hold_cnt else 0.0
        avg_turn = float(np.mean(turnover)) * 100 if turnover else 0.0

        # 分年度收益：以每年最后一个交易日的权益对比上一年最后一个交易日
        # （首年以初始资金为基准，区间首年可能是不完整年度）
        year_last_eq = {}
        for d, v in zip(dates[s : e + 1], curve):
            year_last_eq[d[:4]] = v
        yearly = {}
        base_eq = INIT_CASH
        for year in sorted(year_last_eq):
            base = base_eq if base_eq else INIT_CASH
            val = (year_last_eq[year] / base - 1) * 100
            yearly[year] = round(val, 4) if np.isfinite(val) else 0.0
            base_eq = year_last_eq[year]

        tp_rebuy = extra.get("tp_rebuy_pct")
        tp_rebuy = round(tp_rebuy, 4) if tp_rebuy is not None and np.isfinite(tp_rebuy) else None

        strategies.append(
            {
                "key": key,
                "name": name,
                "initial": round(INIT_CASH, 2),
                "final": round(final, 2),
                "return_pct": round(ret_pct, 4),
                "annualized_pct": round(ann_pct, 4),
                "max_drawdown_pct": round(mdd, 4),
                "avg_utilization_pct": round(avg_util, 4),
                "avg_holdings": round(avg_hold, 2),
                "avg_turnover_pct": round(avg_turn, 4),
                "tp_rebuy_pct": tp_rebuy,
                "tp_sells": extra.get("tp_sells"),
                "tp_rebuys": extra.get("tp_rebuys"),
                "surge_sells": extra.get("surge_sells"),
                "yearly_returns": yearly,
            }
        )
        all_curves.append([round((v / INIT_CASH - 1) * 100, 4) for v in curve])
        print(
            f"{name}: 期末 {final:,.0f}，收益率 {ret_pct:.2f}%，年化 {ann_pct:.2f}%，"
            f"最大回撤 {mdd:.2f}%，平均资金利用率 {avg_util:.2f}%，"
            f"日均持仓 {avg_hold:.1f} 只，日均换手 {avg_turn:.2f}%",
            flush=True,
        )

    return {
        "ok": True,
        "start_date": dates[s],
        "end_date": dates[e],
        "trading_days": e - s + 1,
        "n": n,
        "rank_start": rank_start,
        "rank_end": rank_end,
        "rebalance_days": rebalance_days,
        "mom_pool": mom_pool, "mom_count": mom_count, "mom_days": mom_days,
        "tp_pct": tp_pct,
        "surge_pct": surge_pct,
        "fee_rate": fee,
        "initial_cash": INIT_CASH,
        "elapsed_ms": int((time.time() - t0) * 1000),
        "dates": dates[s : e + 1],
        "strategies": strategies,
        "curves": all_curves,
    }


if __name__ == "__main__":
    # 参考 domain.py 的 main：先设置掘金 token（本模块数据来自本地缓存的掘金行情）
    set_token(TOKEN)
    print("准备行情数据...")
    get_data()
    result = run_backtest("2020-01-01", datetime.now().strftime("%Y-%m-%d"), 5, 3, 50)
    print(
        f"回测区间 {result['start_date']} ~ {result['end_date']}，"
        f"交易日 {result['trading_days']} 天，耗时 {result['elapsed_ms']}ms"
    )
    for item in result["strategies"]:
        print(
            f"{item['name']}: 期末资金 {item['final']:,.2f}，"
            f"收益率 {item['return_pct']:.2f}%，最大回撤 {item['max_drawdown_pct']:.2f}%"
        )
