const assert=require('node:assert/strict');
const run=require('./web/gv_rotation');
const g=Array(122).fill(100),v=Array(122).fill(100);
g[120]=110;
for(let k=0;k<=3;k++){
  if(k)g[120-3-k]=110;
  assert.deepEqual(run.gvWeights(g,v,120,{guard:true}),[k/3,0]);
  assert.deepEqual(run.gvWeights(v,g,120,{guard:true}),[0,k/3]);
}
const d=require('./stocks/growth_value_ratio.json');
const strong=Array(130).fill(100),flat=Array(130).fill(100);
strong[120]=110;
const weight=(guard,t=120,state)=>run.gvWeights(strong,flat,t,{guard},state)[0];
assert.equal(weight(true),0);
assert.equal(weight('rising'),1);
assert.equal(weight('ma5'),1);
assert.equal(weight('half'),.5);
assert.equal(run.gvWeights(strong,flat,120,{guard:'half',cap:.5})[0],.25);
const state={};
assert.equal(weight('pullback',120,state),1);
strong[121]=106;
assert.equal(weight('pullback',121,state),0);
assert.equal(weight('rising',121),0);
strong[122]=109;
assert.equal(weight('pullback',122,state),1);
strong[123]=106;
assert.equal(weight('ma5',123),0);
for(const guard of ['rising','ma5','pullback','half']){
  const all=run(d,{guard,recordDaily:true});
  assert(Math.abs(all.avgUtilization-all.daily.reduce((sum,h)=>sum+h.growth+h.value,0)/all.daily.length)<1e-10);
  const sub=run(d,{guard,recordDaily:true},'2026-05-11','2026-05-22');
  sub.daily.forEach((pos,i)=>{
    const expected=all.daily[sub.first-all.first+i];
    for(const k of ['growth','value','cash']) assert(Math.abs(pos[k]-expected[k])<1e-12);
  });
  const checks=run.gvChecks(d,1,'2014-01-01','9999',.0005,guard);
  assert.equal(checks.grid[4].ann,all.ann);
  assert.equal(checks.grid[4].dd,all.dd);
}
const r=run(d,{guard:true});
// 截断至决策日的计划，应与追加一天数据后的实际模拟成交一致。
for(const cfg of [{guard:true},{guard:'rising'},{guard:'ma5'},{guard:'pullback'},
  {guard:'half'},{},{full:true},{guard:true,step:5},{fixed:.5,step:20}]){
  const next=run(d,{...cfg,recordDaily:true},'2026-04-01','2026-06-30');
  for(let n=2;n<next.daily.length;n++){
    const cut=run(d,cfg,'2026-04-01',d.dates[next.first+n-1]);
    assert.equal(cut.curve.at(-1),next.curve[n-1]);
    assert.equal(cut.plan.wait,((cfg.step||1)-n%(cfg.step||1))%(cfg.step||1));
    if(cut.plan.wait) assert.equal(cut.plan.target,null);
    else for(const k of ['growth','value','cash']){
      assert(Math.abs(cut.plan.target[k]-next.daily[n][k])<1e-10);
    }
  }
}
for(const fixed of [0,1]) assert.equal(run(d,{fixed}).plan.wait,null);
assert.deepEqual(run(d,{guard:true,step:1}).curve,r.curve);
for(const step of [0,-1,1.5]) assert.throws(()=>run(d,{step}),/决策间隔/);
for(const guard of [true,'rising','ma5','pullback','half',false]){
  const daily=run(d,{guard});
  const spaced=run(d,{guard,step:5,recordDaily:true});
  assert.deepEqual(spaced.trades,daily.trades.filter((_,i)=>i%5===0));
  for(let i=1;i<spaced.daily.length;i++){
    if(i%5===0) continue;
    const prev=spaced.daily[i-1], t=spaced.first+i;
    const factor=prev.cash+prev.growth*d.growth_close[t]/d.growth_close[t-1]
      +prev.value*d.value_close[t]/d.value_close[t-1];
    assert(Math.abs(spaced.curve[i]/spaced.curve[i-1]-factor)<1e-10);
  }
}
assert.equal(run.gvChecks(d,1,'2014-01-01','9999',.0005,true,5).grid[4].ann,
  run(d,{guard:true,step:5}).ann);
const annual=run.gvYearly(d.dates.slice(r.first,r.last+1),[r]);
assert(Math.abs(annual.reduce((nav,y)=>nav*(1+y.returns[0]),1)-r.curve.at(-1))<1e-9);
const partial=run.gvYearly(['2024-12-31','2025-01-02'],[{curve:[.99,1.089]},{curve:[1,.95]}]);
assert.equal(partial[0].year,'2025');
assert(Math.abs(partial[0].returns[0]-.1)<1e-10);
assert(Math.abs(partial[0].returns[1]+.05)<1e-10);
assert(Math.abs(partial[1].returns[0]+.01)<1e-10);
for(const cfg of [{guard:true},{},{full:true},{fixed:.5,step:20},{fixed:1},{fixed:0}]){
  const result=run(d,{...cfg,recordDaily:true});
  assert.equal(result.daily.length,result.curve.length);
  assert(Math.abs(result.avgUtilization-result.daily.reduce((sum,h)=>sum+h.growth+h.value,0)/result.daily.length)<1e-10);
  assert.deepEqual(result.daily.at(-1),run(d,cfg).holdings);
  for(const {growth,value,cash} of result.daily){
    assert(Math.abs(growth+value+cash-1)<1e-10);
  }
  assert.deepEqual(result.daily[1],run(d,cfg,d.dates[result.first],d.dates[result.first+1]).holdings);
}
const pair=run(d,{fixed:.5,step:20},d.dates[121],d.dates[122]);
const uptrend={dates:d.dates.slice(0,130),growth_close:Array.from({length:130},(_,i)=>100+i),value_close:flat};
for(const cap of [0,.5,1]) assert.equal(run(uptrend,{cap},uptrend.dates[121]).avgUtilization,cap);
const growthReturn=d.growth_close[122]/d.growth_close[121];
const valueReturn=d.value_close[122]/d.value_close[121];
assert(Math.abs(pair.holdings.growth-growthReturn/(growthReturn+valueReturn))<1e-10);
assert(r.trades.every(([signal,trade,x,y])=>signal<trade&&x>=0&&y>=0&&x+y<=1));
const altered=structuredClone(d);
altered.growth_close[r.first]*=2;
assert.deepEqual(run(altered,{guard:true}).trades[0],r.trades[0]);
assert.deepEqual(run(d,{guard:false}).curve,run(d,{}).curve);
assert(!run.gvPass({ann:.30,dd:.19}));
assert(!run.gvPass({ann:.31,dd:.20}));
assert(run(d,{guard:true},undefined,undefined,.001).ann<=r.ann);
const {grid,rolling}=run.gvChecks(d,1,'2014-01-01','9999',.0005);
assert.equal(grid.length,9);
assert.equal(grid[4].ann,r.ann);
assert.equal(grid[4].dd,r.dd);
console.log('PASS',r.ann,r.dd,rolling.filter(run.gvPass).length);
