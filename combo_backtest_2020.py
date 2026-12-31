# coding=utf-8
"""组合回测：50% 微盘股策略2（市值轮动）+ 50% 成长价值分化降仓版，每年末再平衡。

口径与现有网页回测一致：
- 微盘策略2：市值最小 50 只、每日调仓、剔除 ST / 9、2 开头 / 股价<1.3 元 / 上市不足120日、
  买入日收盘涨停不成交、持仓当日 ST 收盘换出；单边费率 0.02%（佣金万1 + 滑点万1）。
- 成长价值分化降仓版：国证成长100(980080) 与价值100(980081)，15日选强，
  20日涨幅≥1% 投一半、120日涨幅≥-3% 再投一半，4/5/6日对数收益差每超5%撤掉1/3；
  前一日信号次日收盘执行，单边费率 0.05%。
- 每年最后一个交易日收盘后按总资产 50/50 再平衡，两账户持仓按新资金/旧资金等比缩放
  （资金增加方等比例加仓、减少方等比例减仓），缩放交易按各账户单边费率计费。
"""
from __future__ import annotations

import json
import math
import sys
import types
from datetime import datetime

import numpy as np

# gm.api 仅用于首次拉取 ST 历史，本地 st_history.json 已覆盖全区间，注入占位避免依赖
gm = types.ModuleType("gm")
gm_api = types.ModuleType("gm.api")
gm_api.set_token = lambda *a, **k: None
gm_api.get_history_symbol = lambda *a, **k: []
gm.api = gm_api
sys.modules.setdefault("gm", gm)
sys.modules.setdefault("gm.api", gm_api)

import wpg_backtest as w

START = "2020-01-01"
END = "2026-12-30"
INIT_TOTAL = 10_000_000.0
WPG_FEE = w.FEE_RATE          # 0.0002
GV_FEE = 0.0005               # 万5，与 growth_value.html 默认一致
WPG_N = 50
WPG_RB_DAYS = 1


def gv_weights(g, v, t, look=15, blend=0.5, cap=1.0, spread=0.05):
    """与 web/gv_rotation.js 的 gvWeights(g,v,t,{guard:true}) 完全一致"""
    growth = g[t] / g[t - look] > v[t] / v[t - look]
    p = g if growth else v
    slow = (1 - blend) if p[t] / p[t - 120] >= 0.97 else 0.0
    fast = blend if p[t] / p[t - 20] >= 1.01 else 0.0
    risk = cap * (slow + fast)
    calm = [n for n in (4, 5, 6)
            if abs(math.log((g[t] / g[t - n]) / (v[t] / v[t - n]))) <= spread]
    risk *= len(calm) / 3.0
    return (risk, 0.0) if growth else (0.0, risk)


def max_drawdown(curve):
    arr = np.asarray(curve, dtype=np.float64)
    peak = np.maximum.accumulate(arr)
    return float(np.max((peak - arr) / peak)) if arr.size else 0.0


def yearly_returns(dates, curve, base0):
    """按自然年切分，返回 {year: (ret%, from_eq, to_eq)}，年末值取年末收盘（含再平衡费用后）"""
    last_idx = {}
    for i, d in enumerate(dates):
        last_idx[d[:4]] = i
    out = {}
    prev = base0
    for year in sorted(last_idx):
        i = last_idx[year]
        val = curve[i]
        out[year] = {
            "ret_pct": (val / prev - 1) * 100,
            "from": prev,
            "to": val,
            "last_date": dates[i],
        }
        prev = val
    return out


def stats(dates, curve, turnovers=None, init=INIT_TOTAL):
    arr = np.asarray(curve, dtype=np.float64)
    rets = arr[1:] / arr[:-1] - 1
    years = max((datetime.strptime(dates[-1], "%Y-%m-%d")
                 - datetime.strptime(dates[0], "%Y-%m-%d")).days, 1) / 365.0
    total = arr[-1] / init - 1
    ann = (arr[-1] / init) ** (1 / years) - 1
    mdd = max_drawdown(arr)
    vol = float(np.std(rets, ddof=1) * math.sqrt(250)) if rets.size else 0.0
    sharpe = ann / vol if vol > 0 else 0.0
    return {
        "initial": init,
        "final": float(arr[-1]),
        "total_pct": total * 100,
        "ann_pct": ann * 100,
        "mdd_pct": mdd * 100,
        "vol_pct": vol * 100,
        "sharpe": sharpe,
        "calmar": ann / mdd if mdd > 0 else 0.0,
        "avg_turnover_pct": float(np.mean(turnovers) * 100) if turnovers else None,
        "yearly": yearly_returns(dates, arr.tolist(), init),
    }


def main():
    data = w.get_data()
    dates = data.dates
    s = int(np.searchsorted(dates, "2020-01-02", side="left"))
    e = int(np.searchsorted(dates, END, side="right")) - 1
    bt_dates = dates[s:e + 1]
    assert bt_dates[0] == "2020-01-02" and bt_dates[-1] == END

    # 1) 微盘策略2 选池与历史 ST（与 run_backtest 相同口径）
    warm = max(0, s - 21)
    wide = w._pools_for(data, warm, e, WPG_N + w.ST_SCAN_BUFFER)
    cand = sorted({int(i) for arr in wide.values() for i in arr})
    st_map = w.build_st_map(data, cand, max(dates[warm], w.ST_FETCH_START), dates[e])
    st_rows = w._st_daily_rows(data, st_map, warm, e)
    pools = w._pools_for(data, s, e, WPG_N, st_rows=st_rows, rank_start=1)

    # 2) 成长价值数据
    gv = json.load(open("stocks/growth_value_ratio.json", encoding="utf-8"))
    gi = {d: i for i, d in enumerate(gv["dates"])}
    assert all(d in gi for d in bt_dates)
    idx_gv = [gi[d] for d in bt_dates]
    g = np.asarray(gv["growth_close"], dtype=np.float64)
    v = np.asarray(gv["value_close"], dtype=np.float64)
    # 相对价格（以 2020-01-02 为 1），资金规模直接对应份额，与原始指数点位线性等价
    g_rel = g / g[idx_gv[0]]
    v_rel = v / v[idx_gv[0]]
    g0, v0 = g[idx_gv[0]], v[idx_gv[0]]
    gv_baseline = json.load(open("gv_2020_baseline.json", encoding="utf-8"))

    # 校验 Python 版 gvWeights 与 JS 版逐日一致
    max_wdiff = 0.0
    for k, row in enumerate(gv_baseline["trades"]):
        x, y = row[2], row[3]
        gx, gy = gv_weights(g, v, idx_gv[k] - 1)
        max_wdiff = max(max_wdiff, abs(gx - x), abs(gy - y))
    print(f"gvWeights 与 JS 最大差值: {max_wdiff:.3e}")
    assert max_wdiff < 1e-12

    # 3) 组合逐日模拟
    wpg_pos, wpg_cash = {}, INIT_TOTAL / 2
    gv_a, gv_b, gv_cash = 0.0, 0.0, INIT_TOTAL / 2

    def wpg_equity(t):
        return w._equity(wpg_pos, wpg_cash, data.close_ff[:, t])

    def gv_equity(k):
        return gv_cash + gv_a * g_rel[idx_gv[k]] + gv_b * v_rel[idx_gv[k]]

    # 首日建仓
    wpg_pos, wpg_cash = w._buy_equal(INIT_TOTAL / 2, pools[s], data.close[:, s], WPG_FEE, data, s)
    x, y = gv_weights(g, v, idx_gv[0] - 1)
    net = INIT_TOTAL / 2
    for _ in range(7):
        net = INIT_TOTAL / 2 - GV_FEE * (abs(net * x - gv_a * g_rel[idx_gv[0]])
                                        + abs(net * y - gv_b * v_rel[idx_gv[0]]))
    gv_a = net * x / g_rel[idx_gv[0]]
    gv_b = net * y / v_rel[idx_gv[0]]
    gv_cash = net * (1 - x - y)

    curve_tot, curve_wpg, curve_gv = [], [], []
    turn_tot, turn_wpg, turn_gv = [], [], []
    turn_tot_ex, util_wpg, util_gv, util_tot = [], [], [], []
    rebalances = []
    year_last = {d[:4]: i for i, d in enumerate(bt_dates)}

    for k, t in enumerate(range(s, e + 1)):
        eq_w_before = wpg_equity(t)
        eq_g_before = gv_equity(k)
        traded_w = 0.0
        traded_g = 0.0

        if k > 0:
            # --- 微盘策略2：ST 换出 + 每 rebalance_days 日市值轮动 ---
            wpg_cash, _, tw = w._st_swap(data, t, wpg_pos, wpg_cash, pools[t], st_map, WPG_FEE)
            traded_w += tw
            if (k) % WPG_RB_DAYS == 0:
                pool_set = set(int(i) for i in pools[t])
                price = data.close[:, t]
                for i in list(wpg_pos.keys()):
                    if i not in pool_set:
                        p = price[i]
                        if p == p and p > 0:
                            amount = wpg_pos.pop(i) * float(p) * (1 - WPG_FEE)
                            wpg_cash += amount
                            traded_w += amount
                entrants = [i for i in pool_set if i not in wpg_pos and price[i] > 0
                            and not np.isnan(price[i]) and not w._buy_blocked(data, t, i)]
                if entrants and wpg_cash > 0:
                    spent = wpg_cash
                    per = wpg_cash / len(entrants)
                    for i in entrants:
                        wpg_pos[i] = per * (1 - WPG_FEE) / float(price[i])
                        wpg_cash -= per
                    traded_w += spent

            # --- 成长价值分化降仓版：前一日信号，当日收盘成交 ---
            x, y = gv_weights(g, v, idx_gv[k] - 1)
            gp, vp = g_rel[idx_gv[k]], v_rel[idx_gv[k]]
            eq_g_now = gv_cash + gv_a * gp + gv_b * vp
            net = eq_g_now
            for _ in range(7):
                net = eq_g_now - GV_FEE * (abs(net * x - gv_a * gp) + abs(net * y - gv_b * vp))
            traded_g = abs(net * x - gv_a * gp) + abs(net * y - gv_b * vp)
            gv_a, gv_b, gv_cash = net * x / gp, net * y / vp, net * (1 - x - y)

        eq_w = wpg_equity(t)
        eq_g = gv_equity(k)
        eq_tot = eq_w + eq_g

        # 换手率（单边成交额 / 当日权益；首日建仓不计，与网页口径一致）
        tw_r = (traded_w / 2 / eq_w) if eq_w > 0 else 0.0
        tg_r = (traded_g / 2 / eq_g) if eq_g > 0 else 0.0
        tt_r = ((traded_w + traded_g) / 2 / eq_tot) if eq_tot > 0 else 0.0
        turn_wpg.append(tw_r)
        turn_gv.append(tg_r)
        turn_tot.append(tt_r)
        turn_tot_ex.append(tt_r)
        util_wpg.append(1 - wpg_cash / eq_w) if eq_w > 0 else util_wpg.append(0.0)
        util_gv.append(1 - gv_cash / eq_g) if eq_g > 0 else util_gv.append(0.0)
        util_tot.append((eq_w + eq_g - wpg_cash - gv_cash) / eq_tot) if eq_tot > 0 else util_tot.append(0.0)

        # 年末再平衡（当年最后一个交易日收盘后，资金增加方等比例加仓、减少方等比例减仓）
        rb_cost = 0.0
        rb_amount = 0.0
        if bt_dates[k][:4] in year_last and year_last[bt_dates[k][:4]] == k:
            A = eq_w + eq_g
            diff = abs(eq_g - eq_w)
            # cost = (WPG_FEE+GV_FEE) * |target-eq_i|，且 target=(A-cost)/2
            fsum = WPG_FEE + GV_FEE
            cost = fsum * diff / (2 + fsum)
            target = (A - cost) / 2
            delta = target - eq_w   # >0 表示微盘加仓，<0 表示减仓
            # 各账户按新/旧资金比例等比缩放持仓与现金；目标 T 已扣减双方交易费用
            scale_w = target / eq_w
            scale_g = target / eq_g
            for i in list(wpg_pos.keys()):
                wpg_pos[i] *= scale_w
            wpg_cash *= scale_w
            gv_a *= scale_g
            gv_b *= scale_g
            gv_cash *= scale_g
            rb_cost = eq_w + eq_g - (target * 2)
            rb_amount = abs(delta)
            # 再平衡换手率（单边成交额 / 总资产）
            rb_turn = (rb_amount / A) if A > 0 else 0.0
            turn_tot[-1] += rb_turn
            rebalances.append({
                "year": bt_dates[k][:4], "date": bt_dates[k],
                "wpg_before": eq_w, "gv_before": eq_g, "total_before": A,
                "transfer": delta, "cost": rb_cost,
                "wpg_after": wpg_equity(t), "gv_after": gv_equity(k),
                "total_after": wpg_equity(t) + gv_equity(k),
                "wpg_scale": scale_w, "gv_scale": scale_g,
            })
            eq_w, eq_g = wpg_equity(t), gv_equity(k)
            eq_tot = eq_w + eq_g

        curve_wpg.append(eq_w)
        curve_gv.append(eq_g)
        curve_tot.append(eq_tot)

    # 4) 独立回测对照（不年末再平衡，各自 500 万）
    wpg_ind = w.strat_rotate(data, s, e, WPG_N, WPG_FEE, pools, WPG_RB_DAYS, st_map)
    ind_wpg_curve = [v / 2 for v in wpg_ind[0]]  # w.strat_rotate 基于 1000万，折半为 500万
    ind_wpg_turn = wpg_ind[4]

    net = INIT_TOTAL / 2
    a0, b0, c0 = 0.0, 0.0, INIT_TOTAL / 2
    ind_gv_curve, ind_gv_turn = [], []
    for k in range(len(bt_dates)):
        gp, vp = g_rel[idx_gv[k]], v_rel[idx_gv[k]]
        eq = c0 + a0 * gp + b0 * vp
        tr = 0.0
        if k == 0:
            # 首日按前一日信号建仓（与 web/gv_rotation.js 一致），建仓费计入净值
            x, y = gv_weights(g, v, idx_gv[k] - 1)
            net = INIT_TOTAL / 2
            for _ in range(7):
                net = INIT_TOTAL / 2 - GV_FEE * (abs(net * x) + abs(net * y))
            a0, b0, c0 = net * x / gp, net * y / vp, net * (1 - x - y)
        else:
            x, y = gv_weights(g, v, idx_gv[k] - 1)
            net = eq
            for _ in range(7):
                net = eq - GV_FEE * (abs(net * x - a0 * gp) + abs(net * y - b0 * vp))
            tr = abs(net * x - a0 * gp) + abs(net * y - b0 * vp)
            a0, b0, c0 = net * x / gp, net * y / vp, net * (1 - x - y)
        ind_gv_curve.append(c0 + a0 * gp + b0 * vp)
        ind_gv_turn.append(tr / 2 / (eq if eq > 0 else 1))

    # 校验独立 GV 与 JS baseline
    gv_err = max(abs(a - b * INIT_TOTAL / 2) for a, b in zip(ind_gv_curve, gv_baseline["curve"]))
    print(f"独立 GV 净值与 JS 基准最大差值: {gv_err:.3e} 元")
    assert gv_err < 1e-4

    ind_tot_curve = [a + b for a, b in zip(ind_wpg_curve, ind_gv_curve)]

    # 5) 汇总统计
    wpg_rets = np.diff(curve_wpg) / np.array(curve_wpg[:-1])
    gv_rets = np.diff(curve_gv) / np.array(curve_gv[:-1])
    corr = float(np.corrcoef(wpg_rets, gv_rets)[0, 1])

    # 组合内各子策略当年真实收益（年初划拨资金 -> 年末再平衡前权益，剔除年末划转）
    yearly_components = {}
    for yr in sorted(set(r["year"] for r in rebalances)):
        rec = next(r for r in rebalances if r["year"] == yr)
        start_w = INIT_TOTAL / 2 if yr == "2020" else next(
            p["wpg_after"] for p in rebalances if p["year"] == str(int(yr) - 1))
        start_g = INIT_TOTAL / 2 if yr == "2020" else next(
            p["gv_after"] for p in rebalances if p["year"] == str(int(yr) - 1))
        yearly_components[yr] = {
            "wpg_pct": (rec["wpg_before"] / start_w - 1) * 100,
            "gv_pct": (rec["gv_before"] / start_g - 1) * 100,
            "wpg_start": start_w, "gv_start": start_g,
            "wpg_end": rec["wpg_before"], "gv_end": rec["gv_before"],
        }

    out = {
        "range": [bt_dates[0], bt_dates[-1]],
        "trading_days": len(bt_dates),
        "rebalanced": {
            "portfolio": stats(bt_dates, curve_tot, turn_tot),
            "turnover_ex_rebalance_pct": float(np.mean(turn_tot_ex) * 100),
        },
        "components_standalone": {
            "wpg": stats(bt_dates, ind_wpg_curve, ind_wpg_turn, INIT_TOTAL / 2),
            "gv": stats(bt_dates, ind_gv_curve, ind_gv_turn, INIT_TOTAL / 2),
        },
        "no_rebalance": {
            "portfolio": stats(bt_dates, ind_tot_curve,
                               [(a + b) / 2 for a, b in zip(ind_wpg_turn, ind_gv_turn)]),
        },
        "yearly_components": yearly_components,
        "corr": corr,
        "rebalances": rebalances,
        "avg_utilization": {
            "portfolio_pct": float(np.mean(util_tot) * 100),
            "wpg_pct": float(np.mean(util_wpg) * 100),
            "gv_pct": float(np.mean(util_gv) * 100),
        },
        "dates": bt_dates,
        "turnover_daily": {"portfolio": turn_tot, "wpg": turn_wpg, "gv": turn_gv},
        "curve_portfolio": curve_tot,
        "curve_no_rebalance": ind_tot_curve,
        "curve_wpg_standalone": ind_wpg_curve,
        "curve_gv_standalone": ind_gv_curve,
    }
    with open("combo_backtest_2020_result.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)

    def show(label, st):
        print(f"{label}: 期末 {st['final']:,.0f} | 总收益 {st['total_pct']:.2f}% | "
              f"年化 {st['ann_pct']:.2f}% | 最大回撤 {st['mdd_pct']:.2f}% | "
              f"波动 {st['vol_pct']:.2f}% | 夏普 {st['sharpe']:.2f} | "
              f"日均换手 {st['avg_turnover_pct']:.2f}%")

    print("== 年度末再平衡组合 ==")
    show("组合", out["rebalanced"]["portfolio"])
    print(f"   不含年末再平衡交易时的日均换手: {out['rebalanced']['turnover_ex_rebalance_pct']:.2f}%")
    print("== 两份策略各自独立（500万，不再平衡） ==")
    show("微盘策略2", out["components_standalone"]["wpg"])
    show("成长价值分化降仓", out["components_standalone"]["gv"])
    print("== 不再平衡 50/50 对照 ==")
    show("组合(无再平衡)", out["no_rebalance"]["portfolio"])
    print(f"两子策略日收益相关系数: {corr:.4f}")
    print("== 年末再平衡明细 ==")
    for r in rebalances:
        print(f"{r['year']} {r['date']}: 微盘 {r['wpg_before']/1e4:,.1f}万 / GV {r['gv_before']/1e4:,.1f}万"
              f" -> 划转 {r['transfer']/1e4:+,.1f}万, 费用 {r['cost']:,.0f}元, 再平衡后各 {r['wpg_after']/1e4:,.1f}万")
    print("== 年度收益明细 ==")
    for yr in sorted(out["rebalanced"]["portfolio"]["yearly"]):
        c = yearly_components[yr]
        print(f"{yr}: 组合 {out['rebalanced']['portfolio']['yearly'][yr]['ret_pct']:+7.2f}% | "
              f"微盘 {c['wpg_pct']:+7.2f}% | GV {c['gv_pct']:+7.2f}% | "
              f"无再平衡 {out['no_rebalance']['portfolio']['yearly'][yr]['ret_pct']:+7.2f}%")
    print("== 年度日均单边换手率 ==")
    for yr in sorted(set(d[:4] for d in bt_dates)):
        ids = [i for i, d in enumerate(bt_dates) if d[:4] == yr]
        print(f"{yr}: 组合 {np.mean([turn_tot[i] for i in ids])*100:5.2f}% | "
              f"微盘 {np.mean([turn_wpg[i] for i in ids])*100:5.2f}% | "
              f"GV {np.mean([turn_gv[i] for i in ids])*100:5.2f}%")
    print("平均资金利用率:", {k: round(v, 2) for k, v in out["avg_utilization"].items()})


if __name__ == "__main__":
    main()
