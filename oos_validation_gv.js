// 成长价值分化降仓版：样本内(2014-2021)选参 -> 样本外(2022-2026)验证，含参数漂移度量
const fs = require('fs');
const base = require('./web/gv_rotation');
const d = require('./stocks/growth_value_ratio.json');
const FEE = 0.0005;

const IS = ['2014-01-01', '2021-12-31'];
const OOS1 = ['2022-01-01', '2024-10-28'];
const OOS2 = ['2024-10-29', '2026-12-30'];
const OOS = ['2022-01-01', '2026-12-30'];

// 与 gv_rotation.js 完全一致的权重函数，额外开放 slow/fast 阈值
function weights(g, v, t, cfg, state = {}) {
  const { look = 15, blend = .5, cap = 1, fixed, guard = true, spread = .05,
    slowThr = .97, fastThr = 1.01 } = cfg;
  if (fixed != null) return [fixed, 1 - fixed];
  const growth = g[t] / g[t - look] > v[t] / v[t - look];
  const p = growth ? g : v;
  const slow = p[t] / p[t - 120] >= slowThr ? 1 - blend : 0;
  const fast = p[t] / p[t - 20] >= fastThr ? blend : 0;
  let risk = cap * (slow + fast);
  if (guard) {
    const calm = [4, 5, 6].filter(n =>
      Math.abs(Math.log((g[t] / g[t - n]) / (v[t] / v[t - n]))) <= spread);
    let fraction = calm.length / 3;
    if (guard === 'rising' && p[t] > p[t - 1]) fraction = 1;
    if (guard === 'ma5' && p[t] >= p.slice(t - 4, t + 1).reduce((a, b) => a + b, 0) / 5) fraction = 1;
    if (guard === 'pullback') {
      if (fraction === 1 || state.growth !== growth) state.peak = undefined;
      state.growth = growth;
      if (fraction < 1) {
        state.peak = Math.max(state.peak ?? p[t], p[t]);
        if (p[t] > state.peak * .97) fraction = 1;
      }
    }
    if (guard === 'half') fraction = Math.max(.5, fraction);
    risk *= fraction;
  }
  return growth ? [risk, 0] : [0, risk];
}

function sim(cfg, start, end) {
  const { dates, growth_close: g, value_close: v } = d;
  const first = dates.findIndex(x => x >= start), last = dates.findLastIndex(x => x <= end);
  const step = cfg.step ?? 1;
  let cash = 1, a = 0, b = 0, peak = 1, dd = 0;
  const curve = [], rets = [];
  const state = {};
  if (cfg.guard === 'pullback') for (let t = 120; t < first - 1; t++) weights(g, v, t, cfg, state);
  for (let i = first; i <= last; i++) {
    const execute = (i - first) % step === 0;
    let equity = cash + a * g[i] + b * v[i];
    if (execute) {
      const [x, y] = weights(g, v, i - 1, cfg, state);
      let net = equity;
      for (let k = 0; k < 7; k++) net = equity - FEE * (Math.abs(net * x - a * g[i]) + Math.abs(net * y - b * v[i]));
      a = net * x / g[i]; b = net * y / v[i]; cash = net * (1 - x - y);
      equity = net;
    }
    if (curve.length) rets.push(equity / curve[curve.length - 1] - 1);
    curve.push(equity);
    peak = Math.max(peak, equity);
    dd = Math.max(dd, 1 - equity / peak);
  }
  const years = (Date.parse(dates[last]) - Date.parse(dates[first])) / 31557600000;
  const ann = curve.at(-1) ** (1 / years) - 1;
  const mean = rets.reduce((s, x) => s + x, 0) / rets.length;
  const vol = Math.sqrt(rets.reduce((s, x) => s + (x - mean) ** 2, 0) / (rets.length - 1)) * Math.sqrt(250);
  return { ann, dd, calmar: ann / Math.max(dd, 1e-9), sharpe: ann / Math.max(vol, 1e-9),
    final: curve.at(-1), vol, pass: ann > .30 && dd < .20 };
}

const def = { guard: true, cap: 1, step: 1, look: 15, blend: .5, spread: .05, slowThr: .97, fastThr: 1.01 };
// 校验自定义模拟与原版逐点一致
for (const guard of [true, 'rising', 'ma5', 'pullback', 'half', false]) {
  const r1 = base(d, { guard, cap: 1, step: 1 }, IS[0], IS[1], FEE);
  const r2 = sim({ ...def, guard }, IS[0], IS[1]);
  if (Math.abs(r1.curve.at(-1) - r2.final) > 1e-9 || Math.abs(r1.ann - r2.ann) > 1e-9)
    throw Error('sim mismatch guard=' + guard);
}
console.log('sim 与原版逐点一致 OK');

const norm = c => ({ ...def, ...c });
const key = c => JSON.stringify([c.guard, c.look, c.spread, c.blend, c.step, c.slowThr, c.fastThr, c.cap]);
const fmtName = c => `${String(c.guard)}|look${c.look}|spread${(c.spread*100).toFixed(1)}%|blend${c.blend}|step${c.step}` +
  (c.slowThr !== .97 || c.fastThr !== 1.01 ? `|thr${c.slowThr}/${c.fastThr}` : '') +
  (c.cap !== 1 ? `|cap${c.cap}` : '');
const pct = (x, n = 2) => (x * 100).toFixed(n) + '%';
const val = (r, agg) => agg === 'calmar' ? r.calmar : r.ann;

function evaluate(label, configs, opts = {}) {
  const rows = configs.map(raw => {
    const c = norm(raw);
    return { cfg: c, name: fmtName(c), isDefault: key(c) === key(def),
      is: sim(c, ...IS), o1: sim(c, ...OOS1), o2: sim(c, ...OOS2), oos: sim(c, ...OOS) };
  });
  const rank = (arr, v, field, agg) => {
    const s = arr.map(r => val(r[field], agg)).sort((a, b) => a - b);
    let lo = 0, hi = s.length;
    while (lo < hi) { const m = (lo + hi) >> 1; if (s[m] < v) lo = m + 1; else hi = m; }
    return lo / s.length;
  };
  const spearman = (x, y) => {
    const rk = a => { const idx = a.map((v, i) => [v, i]).sort((p, q) => p[0] - q[0]); const r = new Array(a.length);
      idx.forEach((p, j) => r[p[1]] = j + 1); return r; };
    const rx = rk(x), ry = rk(y), n = x.length, mx = (n + 1) / 2, my = (n + 1) / 2;
    let num = 0, dx = 0, dy = 0;
    for (let i = 0; i < n; i++) { num += (rx[i] - mx) * (ry[i] - my); dx += (rx[i] - mx) ** 2; dy += (ry[i] - my) ** 2; }
    return num / Math.sqrt(dx * dy);
  };
  const out = { label, n: rows.length, metrics: {} };
  for (const agg of opts.agg || ['ann', 'calmar']) {
    const isBest = [...rows].sort((a, b) => val(b.is, agg) - val(a.is, agg));
    const oosBest = [...rows].sort((a, b) => val(b.oos, agg) - val(a.oos, agg));
    const top = Math.max(1, Math.round(rows.length * .1));
    const isTop = isBest.slice(0, top);
    const oosTopPct = isTop.map(r => rank(rows, val(r.oos, agg), 'oos', agg));
    const defRow = rows.find(r => r.isDefault);
    out.metrics[agg] = {
      spearman_is_oos: spearman(rows.map(r => val(r.is, agg)), rows.map(r => val(r.oos, agg))),
      spearman_o1_o2: spearman(rows.map(r => r.o1.calmar), rows.map(r => r.o2.calmar)),
      is_top10_oos_rank_avg: oosTopPct.reduce((a, b) => a + b, 0) / oosTopPct.length,
      is_top10_oos_pass_rate: isTop.filter(r => r.oos.pass).length / top,
      oos_best_pass_rate: oosBest.slice(0, top).filter(r => r.oos.pass).length / top,
      all_pass_rate_is: rows.filter(r => r.is.pass).length / rows.length,
      all_pass_rate_oos: rows.filter(r => r.oos.pass).length / rows.length,
      is_best: { name: isBest[0].name, is: isBest[0].is, oos: isBest[0].oos,
        oos_rank: rank(rows, val(isBest[0].oos, agg), 'oos', agg) },
      oos_best: { name: oosBest[0].name, is: oosBest[0].is, oos: oosBest[0].oos,
        is_rank: rank(rows, val(oosBest[0].is, agg), 'is', agg) },
      default_row: defRow ? { is: defRow.is, o1: defRow.o1, o2: defRow.o2, oos: defRow.oos,
        is_rank: rank(rows, val(defRow.is, agg), 'is', agg),
        oos_rank: rank(rows, val(defRow.oos, agg), 'oos', agg) } : null,
    };
  }
  out.rows = rows.map(r => ({ cfg: r.cfg, name: r.name, isDefault: r.isDefault, is: r.is, o1: r.o1, o2: r.o2, oos: r.oos }));
  return out;
}

// 1) 主网格：guard × look × spread
const guards = [true, 'rising', 'ma5', 'pullback', 'half', false];
const looks = [10, 12, 14, 15, 16, 18, 20, 25];
const spreads = [.03, .04, .045, .05, .055, .06, .08];
const mainCfgs = [];
for (const guard of guards) for (const look of looks) for (const spread of spreads)
  mainCfgs.push({ guard, look, spread });
const main = evaluate('主网格 guard×look×spread', mainCfgs);

// 2) 单维扰动网格（围绕默认参数）
const perturb = { blend: [.2, .3, .4, .5, .6, .7, .8], step: [1, 2, 3, 5, 10],
  slowThr: [.93, .95, .96, .97, .98, .99, 1.0], fastThr: [.98, .995, 1.00, 1.01, 1.02, 1.03, 1.05],
  cap: [.5, .6, .7, .8, .9, 1.0] };
const perturbResults = {};
for (const [k, vals] of Object.entries(perturb)) {
  perturbResults[k] = evaluate('单维 ' + k, vals.map(x => ({ [k]: x })));
}

// 3) Walk-forward：每年末用过去 window 年选参，下一年交易
function walkForward(windowYears, agg) {
  const out = [];
  for (let yr = 2017; yr <= 2026; yr++) {
    const isFrom = `${yr - windowYears}-01-01`, isTo = `${yr - 1}-12-31`;
    const oosFrom = `${yr}-01-01`, oosTo = `${yr}-12-30`;
    if (d.dates.findIndex(x => x >= isFrom) < 121) continue;
    let best = null;
    for (const c of mainCfgs) {
      const s = sim(c, isFrom, isTo);
      const score = val(s, agg);
      if (!best || score > best.score) best = { cfg: norm(c), score, s };
    }
    out.push({ year: String(yr), chosen: fmtName(best.cfg), chosen_is: best.s,
      chosen_oos: sim(best.cfg, oosFrom, oosTo), default_oos: sim(def, oosFrom, oosTo) });
  }
  return out;
}
const wf3 = walkForward(3, 'calmar');
const wf5 = walkForward(5, 'calmar');
const wf5ann = walkForward(5, 'ann');

const result = { ranges: { IS, OOS1, OOS2, OOS }, default: def,
  main: main.metrics, perturb: Object.fromEntries(Object.entries(perturbResults).map(([k, v]) => [k, { n: v.n, metrics: v.metrics, rows: v.rows }])),
  walkforward: { wf3_calmar: wf3, wf5_calmar: wf5, wf5_ann: wf5ann },
  main_rows: main.rows };
fs.writeFileSync('oos_validation_gv.json', JSON.stringify(result, null, 1));

const mAnn = main.metrics.ann, mCal = main.metrics.calmar;
const f2 = x => x.toFixed(2);
console.log(`\n=== 主网格 ${main.n} 组：IS 2014-2021 -> OOS 2022-2026 ===`);
console.log(`默认参数 IS 年化 ${pct(mAnn.default_row.is.ann)} 回撤 ${pct(mAnn.default_row.is.dd)} Calmar ${f2(mAnn.default_row.is.calmar)} | OOS 年化 ${pct(mAnn.default_row.oos.ann)} 回撤 ${pct(mAnn.default_row.oos.dd)} Calmar ${f2(mAnn.default_row.oos.calmar)}`);
console.log(`默认分位 IS ${pct(mAnn.default_row.is_rank,0)} -> OOS ${pct(mAnn.default_row.oos_rank,0)} (按年化); IS ${pct(mCal.default_row.is_rank,0)} -> OOS ${pct(mCal.default_row.oos_rank,0)} (按Calmar)`);
console.log(`Spearman IS-OOS: 年化 ${f2(mAnn.spearman_is_oos)}, Calmar ${f2(mCal.spearman_is_oos)} | OOS1-OOS2 Calmar ${f2(mCal.spearman_o1_o2)}`);
console.log(`IS前10%参数在OOS平均年化分位 ${pct(mAnn.is_top10_oos_rank_avg,0)}, 达标率 ${pct(mAnn.is_top10_oos_pass_rate,0)} | 全网格达标率 IS ${pct(mAnn.all_pass_rate_is,0)} -> OOS ${pct(mAnn.all_pass_rate_oos,0)}`);
console.log(`IS最优(年化): ${mAnn.is_best.name} | OOS年化 ${pct(mAnn.is_best.oos.ann)} 分位 ${pct(mAnn.is_best.oos_rank,0)}`);
console.log(`IS最优(Calmar): ${mCal.is_best.name} | OOS年化 ${pct(mCal.is_best.oos.ann)} 回撤 ${pct(mCal.is_best.oos.dd)} 分位 ${pct(mCal.is_best.oos_rank,0)}`);
console.log(`OOS最优(Calmar): ${mCal.oos_best.name} | IS分位 ${pct(mCal.oos_best.is_rank,0)}`);
console.log(`默认参数分段: OOS1(2022~2024/10/28) 年化 ${pct(mAnn.default_row.o1.ann)} 回撤 ${pct(mAnn.default_row.o1.dd)} | OOS2(2024/10/29~2026) 年化 ${pct(mAnn.default_row.o2.ann)} 回撤 ${pct(mAnn.default_row.o2.dd)}`);
console.log(`IS前10%(Calmar)的OOS参数分布:`);
const defLook = def.look, defSpread = def.spread;
const isTopCal = [...main.rows].sort((a,b)=>b.is.calmar-a.is.calmar).slice(0,34);
const guardCnt = {}, lookCnt = {}, spreadCnt = {};
for (const r of isTopCal) { guardCnt[r.cfg.guard]=(guardCnt[r.cfg.guard]||0)+1; lookCnt[r.cfg.look]=(lookCnt[r.cfg.look]||0)+1; spreadCnt[r.cfg.spread]=(spreadCnt[r.cfg.spread]||0)+1; }
console.log('  guard', guardCnt, 'look', lookCnt, 'spread', spreadCnt);
console.log('\n=== 单维扰动 Spearman(IS Calmar, OOS Calmar) / 默认分位 IS->OOS ===');
for (const [k, v] of Object.entries(perturbResults)) {
  const mm = v.metrics.calmar;
  console.log(`${k.padEnd(8)} rho ${f2(mm.spearman_is_oos)} | 默认分位 ${pct(mm.default_row.is_rank,0)}->${pct(mm.default_row.oos_rank,0)} | IS前10%在OOS分位 ${pct(mm.is_top10_oos_rank_avg,0)} | OOS最优IS分位 ${pct(mm.oos_best.is_rank,0)}`);
}
console.log('\n=== Walk-forward (3年/5年窗口，下一年实盘) ===');
for (const [tag, arr] of [['3年Calmar', wf3], ['5年Calmar', wf5], ['5年年化', wf5ann]]) {
  const cum = arr.reduce((p, r) => p * (1 + r.chosen_oos.ann), 1);
  const cumd = arr.reduce((p, r) => p * (1 + r.default_oos.ann), 1);
  console.log(`${tag}: 几何平均年化 选参 ${pct(cum**(1/arr.length)-1)} vs 默认 ${pct(cumd**(1/arr.length)-1)}, 胜 ${arr.filter(r=>r.chosen_oos.ann>r.default_oos.ann).length}/${arr.length} 年`);
  for (const r of arr) console.log(`  ${r.year}: ${r.chosen} | 选参 ${pct(r.chosen_oos.ann,1)} / ${pct(r.chosen_oos.dd,1)} ; 默认 ${pct(r.default_oos.ann,1)} / ${pct(r.default_oos.dd,1)}`);
}
