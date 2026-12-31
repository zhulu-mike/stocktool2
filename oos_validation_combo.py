# coding=utf-8
"""组合层样本外验证：50/50 微盘策略2 + 成长价值分化降仓版 + 年末再平衡。
对比 OOS 2022-2026（含 2024-10-29 指数修订前后）默认参数、IS 选参、滚动选参、
以及再平衡 vs 不再平衡。
"""
import json
import math
import sys
import types
from datetime import datetime

import numpy as np

gm = types.ModuleType("gm")
gm_api = types.ModuleType("gm.api")
gm_api.set_token = lambda *a, **k: None
gm_api.get_history_symbol = lambda *a, **k: []
gm.api = gm_api
sys.modules.setdefault("gm", gm)
sys.modules.setdefault("gm.api", gm_api)

import wpg_backtest as w
from combo_backtest_2020 import gv_weights as gv_weights_def, stats, max_drawdown

WPG_FEE = w.FEE_RATE
GV_FEE = 0.0005
INIT = 10_000_000.0


def gv_weights(g, v, t, cfg):
    """与 web/gv_rotation.js / oos_validation_gv.js 一致"""
    if cfg is None:
        cfg = {}
    look = cfg.get("look", 15)
    blend = cfg.get("blend", .5)
    cap = cfg.get("cap", 1.0)
    spread = cfg.get("spread", .05)
    slow_thr = cfg.get("slowThr", .97)
    fast_thr = cfg.get("fastThr", 1.01)
    guard = cfg.get("guard", True)
    growth = g[t] / g[t - look] > v[t] / v[t - look]
    p = g if growth else v
    slow = (1 - blend) if p[t] / p[t - 120] >= slow_thr else 0.0
    fast = blend if p[t] / p[t - 20] >= fast_thr else 0.0
    risk = cap * (slow + fast)
    if guard:
        calm = [n for n in (4, 5, 6)
                if abs(math.log((g[t] / g[t - n]) / (v[t] / v[t - n]))) <= spread]
        frac = len(calm) / 3
        risk *= frac
    return (risk, 0.0) if growth else (0.0, risk)


def run_combo(data, gv, dates, s, e, pools, st_map, g_rel, v_rel, idx_gv,
              wpg_n=50, wpg_days=1, gv_cfg=None, rebalance=True):
    bt_dates = dates[s:e + 1]
    pos, cash = {}, INIT / 2
    gv_a, gv_b, gv_cash = 0.0, 0.0, INIT / 2
    g, v = gv["growth_close"], gv["value_close"]

    def eq_w(t):
        return w._equity(pos, cash, data.close_ff[:, t])

    def eq_g(k):
        return gv_cash + gv_a * g_rel[idx_gv[k]] + gv_b * v_rel[idx_gv[k]]

    pos, cash = w._buy_equal(INIT / 2, pools[s], data.close[:, s], WPG_FEE, data, s)
    x, y = gv_weights(g, v, idx_gv[0] - 1, gv_cfg)
    net = INIT / 2
    for _ in range(7):
        net = INIT / 2 - GV_FEE * (abs(net * x - gv_a * g_rel[idx_gv[0]])
                                   + abs(net * y - gv_b * v_rel[idx_gv[0]]))
    gv_a, gv_b, gv_cash = net * x / g_rel[idx_gv[0]], net * y / v_rel[idx_gv[0]], net * (1 - x - y)

    curve_tot, curve_w, curve_g, turn_tot = [], [], [], []
    year_last = {d[:4]: i for i, d in enumerate(bt_dates)}
    for k, t in enumerate(range(s, e + 1)):
        traded = 0.0
        if k > 0:
            cash, _, tw = w._st_swap(data, t, pos, cash, pools[t], st_map, WPG_FEE)
            traded += tw
            if k % wpg_days == 0:
                pset = {int(i) for i in pools[t]}
                price = data.close[:, t]
                for i in list(pos.keys()):
                    if i not in pset:
                        p = price[i]
                        if p == p and p > 0:
                            amt = pos.pop(i) * float(p) * (1 - WPG_FEE)
                            cash += amt
                            traded += amt
                entrants = [i for i in pset if i not in pos and price[i] > 0
                            and not np.isnan(price[i]) and not w._buy_blocked(data, t, i)]
                if entrants and cash > 0:
                    spent = cash
                    per = cash / len(entrants)
                    for i in entrants:
                        pos[i] = per * (1 - WPG_FEE) / float(price[i])
                        cash -= per
                    traded += spent
            x, y = gv_weights(g, v, idx_gv[k] - 1, gv_cfg)
            gp, vp = g_rel[idx_gv[k]], v_rel[idx_gv[k]]
            eq_g_now = gv_cash + gv_a * gp + gv_b * vp
            net = eq_g_now
            for _ in range(7):
                net = eq_g_now - GV_FEE * (abs(net * x - gv_a * gp) + abs(net * y - gv_b * vp))
            traded += abs(net * x - gv_a * gp) + abs(net * y - gv_b * vp)
            gv_a, gv_b, gv_cash = net * x / gp, net * y / vp, net * (1 - x - y)

        eqw, eqg = eq_w(t), eq_g(k)
        A = eqw + eqg
        turn_tot.append((traded / 2 / A) if A > 0 else 0.0)
        if rebalance and bt_dates[k][:4] in year_last and year_last[bt_dates[k][:4]] == k:
            fsum = WPG_FEE + GV_FEE
            cost = fsum * abs(eqg - eqw) / (2 + fsum)
            target = (A - cost) / 2
            sw, sg = target / eqw, target / eqg
            for i in list(pos.keys()):
                pos[i] *= sw
            cash *= sw
            gv_a *= sg
            gv_b *= sg
            gv_cash *= sg
            turn_tot[-1] += abs(target - eqw) / A
            eqw, eqg = eq_w(t), eq_g(k)
            A = eqw + eqg
        curve_w.append(eqw)
        curve_g.append(eqg)
        curve_tot.append(A)
    wr = np.diff(curve_w) / np.array(curve_w[:-1])
    gr = np.diff(curve_g) / np.array(curve_g[:-1])
    return {"stats": stats(bt_dates, curve_tot, turn_tot),
            "corr": float(np.corrcoef(wr, gr)[0, 1]),
            "dates": bt_dates, "curve": curve_tot}


def main():
    data = w.get_data()
    dates = data.dates
    gv = json.load(open("stocks/growth_value_ratio.json", encoding="utf-8"))
    gi = {d: i for i, d in enumerate(gv["dates"])}
    g = np.asarray(gv["growth_close"], dtype=np.float64)
    v = np.asarray(gv["value_close"], dtype=np.float64)

    # 全区间 ST 与宽池（缓存一次）
    s_all = int(np.searchsorted(dates, "2014-01-02"))
    e_all = int(np.searchsorted(dates, "2026-12-30", side="right")) - 1
    warm = max(0, s_all - 21)
    wide = w._pools_for(data, warm, e_all, 150 + w.ST_SCAN_BUFFER)
    cand = sorted({int(i) for arr in wide.values() for i in arr})
    st_map = w.build_st_map(data, cand, max(dates[warm], w.ST_FETCH_START), dates[e_all])
    st_rows = w._st_daily_rows(data, st_map, warm, e_all)

    segs = {"IS": ("2014-01-02", "2021-12-31"),
            "OOS": ("2022-01-01", "2026-12-30"),
            "OOS1": ("2022-01-01", "2024-10-28"),
            "OOS2": ("2024-10-29", "2026-12-30")}
    cfgs = {
        "默认(再平衡)":        {"wpg_n": 50, "wpg_days": 1, "gv_cfg": None, "rebalance": True},
        "默认(不再平衡)":      {"wpg_n": 50, "wpg_days": 1, "gv_cfg": None, "rebalance": False},
        "GV_IS最优Calmar":     {"wpg_n": 50, "wpg_days": 1, "gv_cfg": {"guard": True, "look": 15, "spread": .06}, "rebalance": True},
        "GV_IS最优年化":       {"wpg_n": 50, "wpg_days": 1, "gv_cfg": {"guard": "pullback", "look": 15, "spread": .05}, "rebalance": True},
        "GV_OOS最优Calmar":    {"wpg_n": 50, "wpg_days": 1, "gv_cfg": {"guard": True, "look": 10, "spread": .055}, "rebalance": True},
    }
    out = {"segs": segs, "results": {}}
    for seg, (s_str, e_str) in segs.items():
        s = int(np.searchsorted(dates, s_str))
        e = int(np.searchsorted(dates, e_str, side="right")) - 1
        st_seg = {t: st_rows[t] for t in range(s, e + 1) if t in st_rows}
        idx_gv = [gi[d] for d in dates[s:e + 1]]
        g_rel = g / g[idx_gv[0]]
        v_rel = v / v[idx_gv[0]]
        out["results"][seg] = {}
        for name, c in cfgs.items():
            p = w._pools_for(data, s, e, c["wpg_n"], st_rows=st_seg, rank_start=1)
            r = run_combo(data, gv, dates, s, e, p, st_map, g_rel, v_rel, idx_gv,
                          c["wpg_n"], c["wpg_days"], c["gv_cfg"], c["rebalance"])
            out["results"][seg][name] = {"stats": r["stats"], "corr": r["corr"]}
            st = r["stats"]
            print(f"{seg:4s} {name:18s}: 年化 {st['ann_pct']:6.2f}% | 回撤 {st['mdd_pct']:5.2f}% | "
                  f"Calmar {st['calmar']:.2f} | 夏普 {st['sharpe']:.2f} | 换手 {st['avg_turnover_pct']:.2f}% | corr {r['corr']:+.3f}")
    with open("oos_validation_combo.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
