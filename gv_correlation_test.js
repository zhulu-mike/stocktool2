const run=require('./web/gv_rotation'),d=require('./stocks/growth_value_ratio.json');
const fs=require('fs'),assert=require('node:assert/strict');
const {growth_close:g,value_close:v,dates}=d;
const first=dates.findIndex(t=>t>='2014-01-01'),last=dates.length-1;
const fmt=x=>(x*100).toFixed(2);
function stats(t,n){
  let x=0,y=0,xx=0,yy=0,xy=0,z=0,zz=0;
  for(let i=t-n+1;i<=t;i++){
    const a=g[i]/g[i-1]-1,b=v[i]/v[i-1]-1,c=Math.log1p(a)-Math.log1p(b);
    x+=a;y+=b;xx+=a*a;yy+=b*b;xy+=a*b;z+=c;zz+=c*c;
  }
  return {rho:(xy-x*y/n)/Math.sqrt((xx-x*x/n)*(yy-y*y/n)),sd:Math.sqrt((zz-z*z/n)/(n-1))};
}
const band=r=>r>.7?.03:r>=.4?.04:r>=0?.05:r>=-.3?.07:.09;
function backtest(mode,n=60,m=1.5,fee=.0005){
  let a=0,b=0,cash=1,turn=0;
  const rows=[];
  for(let i=first;i<=last;i++){
    const t=i-1,{rho,sd}=stats(t,n);
    let spread=.05;
    if(mode==='band') spread=band(rho);
    if(mode==='relax') spread=Math.max(.05,band(rho));
    if(mode==='vol') spread=m*sd*Math.sqrt(5);
    let [x,y]=run.gvWeights(g,v,t,{guard:mode!=='noGuard',spread});
    if(mode==='regime'){
      // High correlation: both trends required. Mid: dual. Low: full momentum. Negative: equal.
      [x,y]=run.gvWeights(g,v,t,{});
      if(rho>.7 && x+y<1)x=y=0;
      if(rho>=0 && rho<.4)[x,y]=run.gvWeights(g,v,t,{full:true});
      if(rho<0)x=y=.5;
    }
    const equity=cash+a*g[i]+b*v[i];
    let net=equity;
    for(let k=0;k<7;k++)net=equity-fee*(Math.abs(net*x-a*g[i])+Math.abs(net*y-b*v[i]));
    turn+=(Math.abs(net*x-a*g[i])+Math.abs(net*y-b*v[i]))/equity/2;
    a=net*x/g[i];b=net*y/v[i];cash=net*(1-x-y);
    rows.push({date:dates[i],net,x,y,rho,spread});
  }
  return rows;
}
function period(rows,start,end='9999'){
  const p=rows.findIndex(r=>r.date>=start),q=rows.findLastIndex(r=>r.date<=end);
  const base=rows[p-1]?.net??1;
  let peak=base,dd=0,util=0;
  for(let i=p;i<=q;i++){
    peak=Math.max(peak,rows[i].net);dd=Math.max(dd,1-rows[i].net/peak);util+=rows[i].x+rows[i].y;
  }
  const years=(Date.parse(rows[q].date)-Date.parse(rows[p-1]?.date??rows[p].date))/31557600000;
  const ratio=rows[q].net/base;
  return [ratio**(1/years)-1,dd,util/(q-p+1),ratio-1];
}
const modes=['fixed','band','relax','vol','regime','noGuard'];
const all=modes.map(key=>backtest(key));
assert.deepEqual(all[0].map(r=>r.net),run(d,{guard:true}).curve);
assert.deepEqual(all.at(-1).map(r=>r.net),run(d,{}).curve);
let report=['mode,period,cagr,max_drawdown,avg_exposure,return'];
for(const [j,rows] of all.entries()){
 const key=modes[j];
 const p=(s,e)=>period(rows,s,e).map(fmt);
 const may=rows.find(r=>r.date==='2026-05-11');
 console.log(key,p('2014'),p('2024-10-29'),p('2026'),[may.rho,may.spread,may.x],period(backtest(key,60,1.5,.001),'2014').slice(0,2).map(fmt));
 for(const [s,e] of [['2014','9999'],['2014','2019-12-31'],['2020','2024-10-28'],['2024-10-29','9999'],...Array.from({length:13},(_,i)=>[String(2014+i),(2014+i)+'-12-31'])]){
  let z=period(rows,s,e);if(s===e.slice(0,4))z[0]='';
  report.push([key,s+'..'+e,...z].join(','));
 }
}
for(const n of [40,60,90,120])for(const mode of ['band','relax','vol']){
 const z=period(backtest(mode,n),'2014');console.log(mode,n,z.slice(0,2).map(fmt));
}
for(const m of [1,1.25,1.75,2])console.log('vol',m,period(backtest('vol',60,m),'2014').slice(0,2).map(fmt));
fs.writeFileSync('gv_correlation_report.csv',report.join('\n'));
fs.writeFileSync('gv_correlation_daily.csv',['date,prior_corr,band_threshold,vol_threshold,'+modes.join(','),...all[0].map((r,i)=>[r.date,r.rho,all[1][i].spread,all[3][i].spread,...all.map(x=>x[i].net)].join(','))].join('\n'));
