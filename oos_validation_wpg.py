# coding=utf-8
"""微盘策略2 样本外验证：持股数 N 与调仓间隔，IS 2014-2021 -> OOS 2022-2026。"""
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

IS = ("2014-01-02", "2021-12-31")
OOS = ("2022-01-01", "2026-12-30")
OOS1 = ("2022-01-01", "2024-10-28")
OOS2 = ("2024-10-29", "2026-12-30")
N_GRID = [20, 30, 40, 50, 60, 80, 100, 150]
DAY_GRID = [1, 2, 3, 5, 10]
WIDE_N = max(N_GRID)


def stats(dates, curve, turn):
    a = np.asarray(curve, dtype=np.float64)
    rets = a[1:] / a[:-1] - 1
    years = (datetime.strptime(dates[-1], "%Y-%m-%d") - datetime.strptime(dates[0], "%Y-%m-%d")).days / 365.0
    ann = (a[-1] / a[0]) ** (1 / years) - 1
    mdd = w._max_drawdown(a)
    vol = float(np.std(rets, ddof=1) * math.sqrt(250))
    return {"ann": ann, "dd": mdd, "calmar": ann / max(mdd, 1e-9),
            "sharpe": ann / max(vol, 1e-9), "vol": vol,
            "turnover": float(np.mean(turn)), "final": float(a[-1] / a[0])}


def spearman(x, y):
    def rk(a):
        order = sorted(range(len(a)), key=lambda i: a[i])
        r = [0] * len(a)
        for j, i in enumerate(order):
            r[i] = j + 1
        return r
    rx, ry, n = rk(x), rk(y), len(x)
    mx = my = (n + 1) / 2
    num = sum((rx[i] - mx) * (ry[i] - my) for i in range(n))
    dx = sum((rx[i] - mx) ** 2 for i in range(n))
    dy = sum((ry[i] - my) ** 2 for i in range(n))
    return num / math.sqrt(dx * dy)


def pct(x, n=2):
    return f"{x*100:.{n}f}%"


def main():
    data = w.get_data()
    dates = data.dates
    s_all = int(np.searchsorted(dates, "2014-01-02"))
    e_all = int(np.searchsorted(dates, "2026-12-30", side="right")) - 1
    warm = max(0, s_all - 21)
    wide = w._pools_for(data, warm, e_all, WIDE_N + w.ST_SCAN_BUFFER)
    cand = sorted({int(i) for arr in wide.values() for i in arr})
    st_map = w.build_st_map(data, cand, max(dates[warm], w.ST_FETCH_START), dates[e_all])
    st_rows = w._st_daily_rows(data, st_map, warm, e_all)

    def run_seg(s_str, e_str, n, days):
        s = int(np.searchsorted(dates, s_str))
        e = int(np.searchsorted(dates, e_str, side="right")) - 1
        st_seg = {t: st_rows[t] for t in range(s, e + 1) if t in st_rows}
        pools = w._pools_for(data, s, e, n, st_rows=st_seg, rank_start=1)
        c, u, f, h, t, _ = w.strat_rotate(data, s, e, n, w.FEE_RATE, pools, days, st_map)
        return stats(dates[s:e+1], c, t)

    segs = {"is": IS, "oos": OOS, "o1": OOS1, "o2": OOS2}
    rows = []
    for n in N_GRID:
        for days in DAY_GRID:
            r = {"n": n, "days": days}
            for k, (a, b) in segs.items():
                r[k] = run_seg(a, b, n, days)
            rows.append(r)
            print(f"N={n:3d} days={days:2d} | IS {pct(r['is']['ann']):>7} / {pct(r['is']['dd'])} | "
                  f"OOS {pct(r['oos']['ann']):>7} / {pct(r['oos']['dd'])} | turn {pct(r['oos']['turnover'])}", flush=True)

    def rank(arr, val, seg, field="calmar"):
        s = sorted(x[seg][field] for x in arr)
        lo, hi = 0, len(s)
        while lo < hi:
            m = (lo + hi) >> 1
            if s[m] < val:
                lo = m + 1
            else:
                hi = m
        return lo / len(s)

    out = {"ranges": segs, "default": {"n": 50, "days": 1}, "rows": rows, "metrics": {}}
    for field in ["ann", "calmar"]:
        is_best = max(rows, key=lambda r: r["is"][field])
        oos_best = max(rows, key=lambda r: r["oos"][field])
        dflt = next(r for r in rows if r["n"] == 50 and r["days"] == 1)
        top = max(1, round(len(rows) * .1))
        is_top = sorted(rows, key=lambda r: -r["is"][field])[:top]
        out["metrics"][field] = {
            "spearman_is_oos": spearman([r["is"][field] for r in rows], [r["oos"][field] for r in rows]),
            "spearman_o1_o2": spearman([r["o1"][field] for r in rows], [r["o2"][field] for r in rows]),
            "is_top10_oos_rank_avg": sum(rank(rows, r["oos"][field], "oos", field) for r in is_top) / top,
            "is_best": {"n": is_best["n"], "days": is_best["days"], "is": is_best["is"], "oos": is_best["oos"],
                        "oos_rank": rank(rows, is_best["oos"][field], "oos", field)},
            "oos_best": {"n": oos_best["n"], "days": oos_best["days"], "is": oos_best["is"], "oos": oos_best["oos"],
                         "is_rank": rank(rows, oos_best["is"][field], "is", field)},
            "default": {"is": dflt["is"], "o1": dflt["o1"], "o2": dflt["o2"], "oos": dflt["oos"],
                        "is_rank": rank(rows, dflt["is"][field], "is", field),
                        "oos_rank": rank(rows, dflt["oos"][field], "oos", field)},
        }

    # 单维：N（days=1）与 days（N=50）
    by_n = [r for r in rows if r["days"] == 1]
    by_days = [r for r in rows if r["n"] == 50]
    rho_n = spearman([r["is"]["ann"] for r in by_n], [r["oos"]["ann"] for r in by_n])
    rho_days = spearman([r["is"]["ann"] for r in by_days], [r["oos"]["ann"] for r in by_days])
    out["single_dim_spearman_ann"] = {"by_n": rho_n, "by_days": rho_days}
    with open("oos_validation_wpg.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)

    print("\n=== 微盘策略2: 40组 IS 2014-2021 -> OOS 2022-2026 ===")
    for field in ["ann", "calmar"]:
        m = out["metrics"][field]
        d = m["default"]
        print(f"[{field}] Spearman IS-OOS {m['spearman_is_oos']:.3f} | OOS1-OOS2 {m['spearman_o1_o2']:.3f} | "
              f"IS前10%在OOS分位 {pct(m['is_top10_oos_rank_avg'],0)}")
        print(f"  默认 N50/d1: IS {pct(d['is']['ann'])}/{pct(d['is']['dd'])} Calmar {d['is']['calmar']:.2f} (分位{pct(d['is_rank'],0)}) "
              f"-> OOS {pct(d['oos']['ann'])}/{pct(d['oos']['dd'])} Calmar {d['oos']['calmar']:.2f} (分位{pct(d['oos_rank'],0)})")
        print(f"  IS最优 N{m['is_best']['n']}/d{m['is_best']['days']}: OOS {pct(m['is_best']['oos']['ann'])}/{pct(m['is_best']['oos']['dd'])} 分位{pct(m['is_best']['oos_rank'],0)}")
        print(f"  OOS最优 N{m['oos_best']['n']}/d{m['oos_best']['days']}: IS 分位{pct(m['oos_best']['is_rank'],0)}")
    print(f"N单维(days=1) Spearman年化 {rho_n:.3f}; days单维(N=50) Spearman年化 {rho_days:.3f}")
    print("默认参数分段: OOS1", pct(out['metrics']['ann']['default']['o1']['ann']), "/", pct(out['metrics']['ann']['default']['o1']['dd']),
          "| OOS2", pct(out['metrics']['ann']['default']['o2']['ann']), "/", pct(out['metrics']['ann']['default']['o2']['dd']))


if __name__ == "__main__":
    main()
