// 成长价值分化降仓版：为什么能抓到大涨——换模型解释
// A 两状态马尔可夫区制转换模型  B 趋势持续性条件概率  C 大涨波段逐段清点(zigzag)  D 四象限收益归因
const fs = require('fs');
const run = require('./web/gv_rotation');
const d = require('./stocks/growth_value_ratio.json');
const { dates, growth_close: g, value_close: v } = d;
const FEE = .0005, START = '2013-08-01', END = '2026-12-30';
const cfg = { guard: true, cap: 1, step: 1, look: 15, blend: .5, spread: .05 };
const r = run(d, { ...cfg, recordDaily: true }, START, END, FEE);
const first = r.first, last = r.last, n = last - first + 1;
const D = dates.slice(first, last + 1), nav = r.curve, pos = r.daily;
const lg = i => Math.log(g[i]), lv = i => Math.log(v[i]);
const N = dates.length;
const x = new Float64Array(N);
for (let t = 1; t < N; t++) x[t] = lg(t) - lg(t - 1) - lv(t) + lv(t - 1);
const pct = (a, k = 2) => (a * 100).toFixed(k) + '%';

// ---------- A. 两状态高斯 HMM（共享方差，Baum-Welch） ----------
function fitHMM(a, b, iter = 500) {
  const T = b - a + 1, xs = x.subarray(a, b + 1);
  let m = 0; for (const z of xs) m += z; m /= T;
  let s2 = 0; for (const z of xs) s2 += (z - m) ** 2; s2 /= T;
  let mu = [m + Math.sqrt(s2) * .25, m - Math.sqrt(s2) * .25], sig = s2 * .9;
  let P = [[.98, .02], [.02, .98]];
  const em = [new Float64Array(T), new Float64Array(T)], al = [new Float64Array(T), new Float64Array(T)],
    be = [new Float64Array(T), new Float64Array(T)], ga = [new Float64Array(T), new Float64Array(T)], c = new Float64Array(T);
  const sd = Math.sqrt(2 * Math.PI);
  for (let it = 0; it < iter; it++) {
    const den = sd * Math.sqrt(sig);
    for (let t = 0; t < T; t++) for (let k = 0; k < 2; k++) { const e = xs[t] - mu[k]; em[k][t] = Math.exp(-e * e / (2 * sig)) / den; }
    al[0][0] = .5 * em[0][0]; al[1][0] = .5 * em[1][0];
    c[0] = al[0][0] + al[1][0]; for (let k = 0; k < 2; k++) al[k][0] /= c[0];
    for (let t = 1; t < T; t++) {
      for (let k = 0; k < 2; k++) al[k][t] = em[k][t] * (al[0][t - 1] * P[0][k] + al[1][t - 1] * P[1][k]);
      c[t] = al[0][t] + al[1][t]; for (let k = 0; k < 2; k++) al[k][t] /= c[t];
    }
    be[0][T - 1] = be[1][T - 1] = 1;
    for (let t = T - 2; t >= 0; t--) for (let k = 0; k < 2; k++)
      be[k][t] = (P[k][0] * em[0][t + 1] * be[0][t + 1] + P[k][1] * em[1][t + 1] * be[1][t + 1]) / c[t + 1];
    const g0 = new Float64Array(T), g1 = new Float64Array(T);
    for (let t = 0; t < T; t++) { g0[t] = al[0][t] * be[0][t]; g1[t] = al[1][t] * be[1][t]; }
    const s0 = g0.reduce((p, q) => p + q, 0), s1 = g1.reduce((p, q) => p + q, 0);
    const n0 = [0, 0], n1 = [0, 0];
    for (let t = 0; t < T; t++) { n0[0] += g0[t] * xs[t]; n1[0] += g1[t] * xs[t]; }
    // 对称均值 ±δ（避免塌缩成尖峰状态），方差设下限
    const delta = (n0[0] - n1[0]) / (s0 + s1);
    mu = [delta, -delta];
    let ss = 0; for (let t = 0; t < T; t++) ss += g0[t] * (xs[t] - mu[0]) ** 2 + g1[t] * (xs[t] - mu[1]) ** 2;
    sig = Math.max(ss / T, s2 * .5);
    let x00 = 0, x01 = 0, x10 = 0, x11 = 0;
    for (let t = 0; t < T - 1; t++) for (let i = 0; i < 2; i++) for (let j = 0; j < 2; j++) {
      const w = al[i][t] * P[i][j] * em[j][t + 1] * be[j][t + 1];
      if (i === 0 && j === 0) x00 += w; else if (i === 0) x01 += w; else if (j === 0) x10 += w; else x11 += w;
    }
    const d0 = x00 + x01, d1 = x10 + x11;
    P = [[x00 / d0, x01 / d0], [x10 / d1, x11 / d1]];
  }
  const xi = new Float64Array(T); for (let t = 0; t < T; t++) xi[t] = al[0][t];
  let out = { mu, sig, P, xi, from: a, to: b };
  if (mu[0] < mu[1]) { out = { mu: [mu[1], mu[0]], sig, P: [[P[1][1], P[1][0]], [P[0][1], P[0][0]]], xi: xi.map(q => 1 - q), from: a, to: b }; }
  return out;
}
const idx = s => dates.findIndex(q => q >= s);
const iIS = idx('2022-01-01') - 1;
const hmmAll = fitHMM(1, N - 1), hmmIS = fitHMM(1, iIS), hmmOOS = fitHMM(iIS + 1, N - 1);
const desc = h => ({ muAnnG: h.mu[0] * 243, muAnnV: -h.mu[1] * 243, sigmaAnn: Math.sqrt(h.sig * 243) * 100,
  pGG: h.P[0][0], pVV: h.P[1][1], durG: 1 / (1 - h.P[0][0]), durV: 1 / (1 - h.P[1][1]),
  shareG: (1 - h.P[1][1]) / (2 - h.P[0][0] - h.P[1][1]) });

console.log('=== A. 两状态区制转换模型（观测：成长100-价值100 日对数收益差） ===');
console.log(`策略区间 ${D[0]} ~ ${D[n - 1]}，共 ${n} 个交易日；策略年化 ${pct(r.ann)}，最大回撤 ${pct(r.dd)}`);
for (const [name, h] of [['全样本', hmmAll], ['样本内 ≤2021', hmmIS], ['样本外 ≥2022', hmmOOS]]) {
  const q = desc(h);
  console.log(`${name.padEnd(10)} 成长区制年化相对强弱 ${q.muAnnG.toFixed(2)}% | 价值区制 ${q.muAnnV.toFixed(2)}% | 噪声年化 σ ${q.sigmaAnn.toFixed(2)}% | 留存概率 成长 ${q.pGG.toFixed(4)} / 价值 ${q.pVV.toFixed(4)} | 平均持续 ${q.durG.toFixed(1)} / ${q.durV.toFixed(1)} 日 | 成长区制时间占比 ${pct(q.shareG, 1)}`);
}
// 用样本内参数因果滤波，看样本外区制判断是否仍与策略站边一致
const xi = hmmAll.xi;
function sideOf(k) { const p = pos[k]; return p.growth > p.value ? 'G' : p.value > p.growth ? 'V' : 'F'; }
let agree = 0, inv = 0, regStats = { G: { d: 0, ls: 0, lg: 0, lw: 0, wSide: 0 }, V: { d: 0, ls: 0, lv: 0, lw: 0, wSide: 0 } };
for (let k = 1; k < n; k++) {
  const t = first + k, R = xi[t - 1] > .5 ? 'G' : 'V', s = sideOf(k);
  if (s !== 'F') { inv++; if (s === R) agree++; }
  const e = regStats[R]; e.d++; e.ls += Math.log(nav[k] / nav[k - 1]);
  const wg = pos[k].growth, wv = pos[k].value;
  if (R === 'G') { e.lg += lg(t) - lg(t - 1); e.lw += wg; e.wSide += s === 'G'; } else { e.lv += lv(t) - lv(t - 1); e.lw += wv; e.wSide += s === 'V'; }
}
console.log(`策略有仓位的日子里，站边与因果滤波区制一致的比例 ${pct(agree / inv, 1)}`);
for (const [k, e, nm] of [['G', regStats.G, '成长100'], ['V', regStats.V, '价值100']]) {
  const idxRet = (Math.exp(k === 'G' ? e.lg : e.lv) - 1) * 100, stratRet = (Math.exp(e.ls) - 1) * 100;
  console.log(`区制=${k}: ${e.d} 天，${nm}区间内收益 ${idxRet >= 0 ? '+' : ''}${idxRet.toFixed(0)}% | 策略 ${stratRet >= 0 ? '+' : ''}${stratRet.toFixed(0)}% | 策略在该侧平均仓位 ${pct(e.lw / e.d, 1)} | 站在该侧的天数占比 ${pct(e.wSide / e.d, 1)}`);
}
// 区制翻转后策略跟上需要多久
const flips = [];
for (let t = first + 1; t <= last; t++) {
  const a = xi[t - 1] > .5, b = xi[t] > .5;
  if (a !== b) flips.push(t);
}
let delaySum = 0, durSum = 0, missed = 0; const delays = [];
for (let i = 0; i < flips.length; i++) {
  const t = flips[i], nt = i + 1 < flips.length ? flips[i + 1] : last + 1, dur = Math.min(nt, last + 1) - t;
  const S = xi[t] > .5 ? 'G' : 'V';
  let del = dur;
  for (let j = 1; j <= dur && t + j <= last; j++) if (sideOf(t + j - first) === S) { del = j - 1; break; }
  delays.push({ date: dates[t], side: S, dur, delay: del });
  delaySum += Math.min(del, dur); durSum += dur; if (del >= dur) missed++;
}
console.log(`区制翻转 ${flips.length} 次，平均区制时长 ${(durSum / flips.length).toFixed(1)} 日，翻转后策略平均 ${(delaySum / flips.length).toFixed(1)} 日跟到新区制一侧（封顶为区制时长），整段没跟上的 ${missed} 次`);
const longR = delays.filter(q => q.dur >= 20);
console.log(`其中持续≥20日的区制 ${longR.length} 段，平均时长 ${(longR.reduce((p, q) => p + q.dur, 0) / longR.length).toFixed(1)} 日，平均跟进 ${(longR.reduce((p, q) => p + Math.min(q.delay, q.dur), 0) / longR.length).toFixed(1)} 日，整段没跟上 ${longR.filter(q => q.delay >= q.dur).length} 段`);
const midR = delays.filter(q => q.dur < 20);
console.log(`持续<20 日的短区制 ${midR.length} 段（平均 ${midR.length ? (midR.reduce((p, q) => p + q.dur, 0) / midR.length).toFixed(1) : 0} 日），整段没跟上 ${midR.filter(q => q.delay >= q.dur).length} 段`);

// ---------- B. 趋势持续性：过去 L 日谁更强 -> 未来 L 日谁更强 ----------
console.log('\n=== B. 持续性：过去L日相对强的一方，在未来L日继续更强的概率 ===');
const persist = [];
for (const L of [1, 3, 5, 10, 15, 20, 40, 60, 120]) {
  let h = 0, tot = 0, hp = 0, tp = 0, hn = 0, tn = 0;
  for (let t = first + L; t + L <= last; t++) {
    const past = lg(t) - lg(t - L) - lv(t) + lv(t - L), fwd = lg(t + L) - lg(t) - lv(t + L) + lv(t);
    if (past > 0) { tp++; if (fwd > 0) { hp++; h++; } tot++; } else if (past < 0) { tn++; if (fwd < 0) { hn++; h++; } tot++; }
  }
  persist.push({ L, hit: h / tot, pos: hp / tp, neg: hn / tn, tot });
  console.log(`L=${String(L).padStart(3)} 日: 同向延续 ${pct(h / tot, 1)}（成长强→继续强 ${pct(hp / tp, 1)}，价值强→继续强 ${pct(hn / tn, 1)}）样本 ${tot}`);
}
const persistYear = {};
for (let k = 16; k + 15 < n; k++) {
  const t = first + k, y = dates[t].slice(0, 4), past = lg(t) - lg(t - 15) - lv(t) + lv(t - 15), fwd = lg(t + 15) - lg(t) - lv(t + 15) + lv(t);
  if (!past) continue; const e = persistYear[y] ??= { h: 0, tot: 0 }; e.tot++; if (past > 0 === fwd > 0) e.h++;
}
console.log('L=15 分年延续率:', Object.entries(persistYear).sort().map(([y, e]) => `${y}:${(e.h / e.tot * 100).toFixed(0)}%`).join(' '));

// ---------- C. 大涨波段逐段清点（ZigZag 20%） ----------
function zigzag(p, thr) {
  const legs = []; let dir = 0, last = 0, ext = 0;
  for (let i = 1; i < p.length; i++) {
    if (dir === 0) {
      if (p[i] > p[ext]) { if (p[ext] / p[last] - 1 <= -thr) { legs.push({ start: last, end: ext, dir: -1, ret: p[ext] / p[last] - 1 }); dir = 1; last = ext; } ext = i; }
      else if (p[i] < p[ext]) { if (p[ext] / p[last] - 1 >= thr) { legs.push({ start: last, end: ext, dir: 1, ret: p[ext] / p[last] - 1 }); dir = -1; last = ext; } ext = i; }
      continue;
    }
    if (dir === 1) { if (p[i] > p[ext]) ext = i; else if (p[i] / p[ext] - 1 <= -thr) { legs.push({ start: last, end: ext, dir: 1, ret: p[ext] / p[last] - 1 }); dir = -1; last = ext; ext = i; } }
    else { if (p[i] < p[ext]) ext = i; else if (p[i] / p[ext] - 1 >= thr) { legs.push({ start: last, end: ext, dir: -1, ret: p[ext] / p[last] - 1 }); dir = 1; last = ext; ext = i; } }
  }
  legs.push({ start: last, end: ext, dir, ret: p[ext] / p[last] - 1, ongoing: true });
  return legs;
}
const legsOut = [];
for (const [side, p, key] of [['G', g, 'growth'], ['V', v, 'value']]) {
  for (const leg of zigzag(p, .20)) {
    if (leg.dir !== 1 || leg.start < first || (leg.ongoing && leg.ret < .15)) continue;
    const ks = leg.start - first, ke = leg.end - first, w = key === 'growth' ? 'growth' : 'value', o = key === 'growth' ? 'value' : 'growth';
    let ws = 0, wo = 0, flat = 0, lag = ke - ks;
    for (let k = ks + 1; k <= ke; k++) { ws += pos[k][w]; wo += pos[k][o]; if (pos[k].growth + pos[k].value < .05) flat++; if (lag === ke - ks && pos[k][w] > 0) lag = k - ks; }
    const strat = nav[ke] / nav[ks] - 1;
    legsOut.push({ side, from: D[ks], to: D[ke], days: ke - ks, idx: leg.ret, strat, w: ws / (ke - ks), wo: wo / (ke - ks), flat: flat / (ke - ks), lag, ongoing: !!leg.ongoing });
  }
}
legsOut.sort((a, b) => a.from.localeCompare(b.from));
console.log('\n=== C. 大涨波段（指数低点到高点涨幅≥20%）逐段清点 ===');
console.log('起~止 | 指数 | 波段涨幅 | 策略同期 | 捕获率 | 波段内持有该指数均仓 | 持反侧均仓 | 空仓天数占比 | 起涨后几天建仓');
for (const l of legsOut) console.log(`${l.from}~${l.to} | ${l.side === 'G' ? '成长100' : '价值100'} | ${pct(l.idx, 1)}${l.ongoing ? '(未走完)' : ''} | ${pct(l.strat, 1)} | ${(l.strat / l.idx).toFixed(2)} | ${pct(l.w, 0)} | ${pct(l.wo, 0)} | ${pct(l.flat, 0)} | ${l.lag}日`);
const done = legsOut.filter(l => !l.ongoing || l.idx >= .2);
console.log(`涨幅≥20% 的波段共 ${done.length} 段：策略同期为正 ${done.filter(l => l.strat > 0).length} 段，捕获率≥0.5 的 ${done.filter(l => l.strat / l.idx >= .5).length} 段，<0.3 的 ${done.filter(l => l.strat / l.idx < .3).length} 段；平均捕获率 ${(done.reduce((p, l) => p + l.strat / l.idx, 0) / done.length).toFixed(2)}`);
console.log('2020 年以来:', done.filter(l => l.from >= '2020-01-01').map(l => `${l.from.slice(0, 7)}${l.side} 指数${pct(l.idx, 0)}/策略${pct(l.strat, 0)}`).join('；'));

// ---------- D. 四象限收益归因 ----------
console.log('\n=== D. 四象限：当天两种风格各自涨跌时，策略赚了多少 ===');
const quad = {};
for (let k = 1; k < n; k++) {
  const t = first + k, rg = Math.log(g[t] / g[t - 1]), rv = Math.log(v[t] / v[t - 1]), ls = Math.log(nav[k] / nav[k - 1]);
  const name = rg > 0 && rv > 0 ? '同涨' : rg <= 0 && rv <= 0 ? '同跌' : rg > 0 ? '成长涨/价值跌' : '价值涨/成长跌';
  const e = quad[name] ??= { d: 0, ls: 0, best: 0, half: 0, halfSimple: 1, lg: 0, lv: 0 };
  e.d++; e.ls += ls; e.best += Math.max(rg, rv); e.half += (rg + rv) / 2;
  const sg = g[t] / g[t - 1] - 1, sv = v[t] / v[t - 1] - 1;
  e.halfSimple *= 1 + (sg + sv) / 2; e.lg += rg; e.lv += rv;
}
let totL = 0; for (const e of Object.values(quad)) totL += e.ls;
for (const [name, e] of Object.entries(quad)) {
  const cap = e.best > 0 ? `相当于"当日较强指数"的 ${pct(e.ls / e.best, 1)}` : `亏损为每日再平衡50/50的 ${pct(e.ls / e.half, 1)}`;
  console.log(`${name.padEnd(8, '　')} ${e.d} 天(${pct(e.d / (n - 1), 1)}) | 策略对数收益 ${(e.ls * 100).toFixed(1)}，50/50 为 ${(e.half * 100).toFixed(1)}，较强指数为 ${(e.best * 100).toFixed(1)} | ${cap}`);
}

const out = { range: [D[0], D[n - 1]], days: n, strategy: { ann: r.ann, dd: r.dd },
  hmm: { all: desc(hmmAll), is: desc(hmmIS), oos: desc(hmmOOS) }, agree, inv,
  regimes: regStats, flips: delays, persist, persistYear, legs: legsOut, quad };
fs.writeFileSync('gv_regime_model.json', JSON.stringify(out, null, 1));
