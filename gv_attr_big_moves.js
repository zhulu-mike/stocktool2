// 成长价值分化降仓版：大涨捕获能力归因
const fs = require('fs');
const run = require('./web/gv_rotation');
const d = require('./stocks/growth_value_ratio.json');
const { dates, growth_close: g, value_close: v } = d;
const FEE = .0005, START = '2020-01-01', END = '2026-12-30';
const cfg = { guard: true, cap: 1, step: 1, look: 15, blend: .5, spread: .05 };
const r = run(d, { ...cfg, recordDaily: true }, START, END, FEE);
const first = r.first, last = r.last, n = last - first + 1;
const D = dates.slice(first, last + 1), G = g.slice(first, last + 1), V = v.slice(first, last + 1);
const nav = r.curve, pos = r.daily; // daily[k] = {growth,value,cash}

const pct = (x, k = 2) => (x * 100).toFixed(k) + '%';

// 年度对照
const yearly = run.gvYearly(D, [r]).slice().reverse();
const rows = [];
for (const y of yearly) {
  const i0 = D.findIndex(x => x.startsWith(y.year)), i1 = D.findIndex(x => x === y.to);
  const gRet = G[i1] / g[first + i0 - 1] - 1, vRet = V[i1] / v[first + i0 - 1] - 1;
  const strong = Math.max(gRet, vRet);
  const util = pos.slice(i0, i1 + 1).reduce((s, p) => s + p.growth + p.value, 0) / (i1 - i0 + 1);
  const gShare = pos.slice(i0, i1 + 1).filter(p => p.growth > p.value).length / (i1 - i0 + 1);
  rows.push({ year: y.year, gRet, vRet, strong, strat: y.returns[0], util, gShare });
}

// 每日风格选中命中（用信号日 t-1 选强，比较成交日 t 两指数实际涨跌）
let hit = 0, tot = 0, hitStrongDay = 0, strongDayTot = 0;
let bigSumStrat = 0, bigSumStrong = 0, bigDays = 0, bigUtil = 0;
let normalSumStrat = 0, normalSumStrong = 0, normalDays = 0, normalUtil = 0;
let upSumStrat = 0, upSumStrong = 0, upDays = 0;
const utilBuckets = { '0~20%': 0, '20~50%': 0, '50~80%': 0, '80~100%': 0, '100%': 0 };
for (let k = 1; k < n; k++) {
  const sg = g[first + k - 1] / g[first + k - 1 - cfg.look] > v[first + k - 1] / v[first + k - 1 - cfg.look];
  const rg = G[k] / G[k - 1] - 1, rv = V[k] / V[k - 1] - 1;
  const rs = nav[k] / nav[k - 1] - 1;
  const strongRet = Math.max(rg, rv);
  const selectedRet = sg ? rg : rv;
  if (selectedRet > (sg ? rv : rg)) hit++;
  tot++;
  const util = pos[k].growth + pos[k].value;
  if (util < .2) utilBuckets['0~20%']++;
  else if (util < .5) utilBuckets['20~50%']++;
  else if (util < .8) utilBuckets['50~80%']++;
  else if (util < .999) utilBuckets['80~100%']++;
  else utilBuckets['100%']++;
  if (strongRet >= .02) {
    bigDays++; bigUtil += util; bigSumStrat += rs; bigSumStrong += strongRet;
    if (selectedRet > (sg ? rv : rg)) hitStrongDay++;
    strongDayTot++;
  } else {
    normalDays++; normalUtil += util; normalSumStrat += rs; normalSumStrong += strongRet;
  }
  if (strongRet > 0) { upDays++; upSumStrat += rs; upSumStrong += strongRet; }
}

// 大涨波段：强势指数从近期低点涨幅>=20%的连续段（简化：以回撤10%切入/切出识别主升段）
const segments = [];
let seg = null, peakG = -1, peakV = -1;

function idxOfYear(y) { return D.findIndex(x => x.startsWith(y)); }
const gRel = G.map(x => x / G[0]), vRel = V.map(x => x / V[0]);
// 用 60 日滚动窗口识别"强势指数 60 日涨幅 >= 15%"的大涨时段
let inRun = false, runStart = 0, runSide = '';
for (let k = 60; k < n; k++) {
  const rg60 = gRel[k] / gRel[k - 60] - 1, rv60 = vRel[k] / vRel[k - 60] - 1;
  const side = rg60 > rv60 ? 'G' : 'V';
  const hot = Math.max(rg60, rv60) >= .15;
  if (hot && !inRun) { inRun = true; runStart = k; runSide = side; }
  else if (inRun && (!hot || side !== runSide)) {
    segments.push({ from: D[runStart], to: D[k - 1], side: runSide, days: k - runStart,
      strong: (side === 'G' ? gRel[k - 1] / gRel[runStart - 1] : vRel[k - 1] / vRel[runStart - 1]) - 1,
      strat: nav[k - 1] / nav[runStart - 1] - 1,
      util: pos.slice(runStart, k).reduce((s, p) => s + p.growth + p.value, 0) / (k - runStart) });
    inRun = false;
    if (hot) { inRun = true; runStart = k; runSide = side; }
  }
}
if (inRun) segments.push({ from: D[runStart], to: D[n - 1], side: runSide, days: n - runStart,
  strong: (runSide === 'G' ? gRel[n - 1] / gRel[runStart - 1] : vRel[n - 1] / vRel[runStart - 1]) - 1,
  strat: nav[n - 1] / nav[runStart - 1] - 1,
  util: pos.slice(runStart).reduce((s, p) => s + p.growth + p.value, 0) / (n - runStart) });

// 分化降仓触发（fraction<1）时的仓位与后续 5 日表现
let guardDays = 0, calmDays = 0, guardUtil = 0, calmUtil = 0;
let guardFwd = 0, calmFwd = 0;
for (let k = 121; k < n - 5; k++) {
  const t = first + k - 1; // 信号日
  const calm = [4, 5, 6].filter(nn => Math.abs(Math.log((g[t] / g[t - nn]) / (v[t] / v[t - nn]))) <= cfg.spread);
  const util = pos[k].growth + pos[k].value;
  const sg = g[t] / g[t - cfg.look] > v[t] / v[t - cfg.look];
  const fwd = (sg ? gRel[k + 5] / gRel[k] : vRel[k + 5] / vRel[k]) - 1;
  if (calm.length < 3) { guardDays++; guardUtil += util; guardFwd += fwd; }
  else { calmDays++; calmUtil += util; calmFwd += fwd; }
}

const out = { range: [D[0], D[n - 1]], yearly: rows, daily: {
  hitRate: hit / tot, hitRateBigDays: hitStrongDay / strongDayTot, bigDays, totalDays: tot,
  bigUtil: bigUtil / bigDays, normalUtil: normalUtil / normalDays,
  bigCapture: bigSumStrat / bigSumStrong, upCapture: upSumStrat / upSumStrong,
  bigStratSum: bigSumStrat, bigStrongSum: bigSumStrong, utilBuckets },
  segments, guard: { guardDays, calmDays, guardUtil: guardUtil / guardDays, calmUtil: calmUtil / calmDays,
    guardFwd5: guardFwd / guardDays, calmFwd5: calmFwd / calmDays },
  summary: { ann: r.ann, dd: r.dd, avgUtil: r.avgUtilization } };
fs.writeFileSync('gv_attr_big_moves.json', JSON.stringify(out, null, 1));

console.log('=== 年度：成长100 / 价值100 / 强势指数 / 策略 / 平均仓位 / 持成长天数占比 ===');
for (const x of rows) console.log(`${x.year}: G ${pct(x.gRet)} | V ${pct(x.vRet)} | 强势 ${pct(x.strong)} | 策略 ${pct(x.strat)} | 仓位 ${pct(x.util,1)} | 成长占比 ${pct(x.gShare,0)}`);
console.log(`\n=== 日度归因 ===`);
console.log(`风格选强命中率 ${pct(out.daily.hitRate,1)} | 大涨日(强势指数>=2%)命中率 ${pct(out.daily.hitRateBigDays,1)}，共 ${bigDays}/${tot} 天`);
console.log(`大涨日平均仓位 ${pct(out.daily.bigUtil,1)} vs 普通日 ${pct(out.daily.normalUtil,1)}`);
console.log(`大涨日策略日收益合计 ${pct(out.daily.bigStratSum,1)} / 强势指数合计 ${pct(out.daily.bigStrongSum,1)} => 捕获率 ${pct(out.daily.bigCapture,1)}`);
console.log(`上涨日整体捕获率 ${pct(out.daily.upCapture,1)}`);
console.log('仓位分布(交易日占比):', Object.fromEntries(Object.entries(utilBuckets).map(([k, x]) => [k, pct(x / tot, 1)])));
console.log(`\n=== 分化降仓触发日 vs 平静日 ===`);
console.log(`触发 ${guardDays} 天(均仓 ${pct(out.guard.guardUtil,1)}) 后 5 日强势指数均涨 ${pct(out.guard.guardFwd5)} | 平静 ${calmDays} 天(均仓 ${pct(out.guard.calmUtil,1)}) 后 5 日均涨 ${pct(out.guard.calmFwd5)}`);
console.log(`\n=== 大涨波段（强势指数60日涨幅>=15%） ===`);
for (const s of segments) console.log(`${s.from}~${s.to} ${s.side} ${s.days}日: 强势指数 ${pct(s.strong)} | 策略 ${pct(s.strat)} | 捕获 ${pct(s.strat/s.strong,0)} | 均仓 ${pct(s.util,1)}`);
