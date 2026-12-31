// 用前一交易日的信号确定成交日目标权重。未投资部分为零息现金。
function gvWeights(g,v,t,{look=15,blend=.5,cap=1,fixed,full=false,guard=false,spread=.05},state={},detail=null){
  if(fixed!=null) return [fixed,1-fixed];
  const growth=g[t]/g[t-look]>v[t]/v[t-look];
  const p=growth?g:v;
  const slow=p[t]/p[t-120]>=.97 ? 1-blend : 0;
  const fast=p[t]/p[t-20]>=1.01 ? blend : 0;
  if(detail) Object.assign(detail,{growth15:g[t]/g[t-look]-1,value15:v[t]/v[t-look]-1,
    look,selected:growth?'成长100':'价值100',r20:p[t]/p[t-20]-1,r120:p[t]/p[t-120]-1,
    fast:!!fast,slow:!!slow,cap,full,guard,spread,blend});
  let risk=full?1:cap*(slow+fast);
  if(guard){
    // 三个相邻窗口各占三分之一，任一方向的风格分化都降低仓位。
    const calm=[4,5,6].filter(n=>{
      const relative=(g[t]/g[t-n])/(v[t]/v[t-n]);
      return Math.abs(Math.log(relative))<=spread;
    });
    let fraction=calm.length/3;
    if(guard==='rising' && p[t]>p[t-1]) fraction=1;
    if(guard==='ma5' && p[t]>=p.slice(t-4,t+1).reduce((a,b)=>a+b,0)/5) fraction=1;
    if(guard==='pullback'){
      // 仅在同一强势指数连续分化期间跟踪峰值，切换标的或分化结束后重置。
      if(fraction===1 || state.growth!==growth) state.peak=undefined;
      state.growth=growth;
      if(fraction<1){
        state.peak=Math.max(state.peak??p[t],p[t]);
        if(p[t]>state.peak*.97) fraction=1;
      }
    }
    if(guard==='half') fraction=Math.max(.5,fraction);
    if(detail) Object.assign(detail,{fraction,divergence:[4,5,6].map(n=>({
      n,value:Math.log((g[t]/g[t-n])/(v[t]/v[t-n]))
    }))});
    risk*=fraction;
  }
  return growth?[risk,0]:[0,risk];
}

function simulateGV(d,cfg,start='2014-01-01',end='9999',fee=.0005){
  const {dates,growth_close:g,value_close:v}=d;
  const first=dates.findIndex(x=>x>=start), last=dates.findLastIndex(x=>x<=end);
  const step=cfg.step??1;
  if(!Number.isSafeInteger(step)||step<1) throw Error('决策间隔必须为正整数');
  if(first<121 || last<=first) throw Error('请保留至少121日预热和两个回测交易日');
  if(!Number.isFinite(fee)||fee<0||fee>.02) throw Error('单边费率范围为0～200个基点');
  let cash=1,a=0,b=0,peak=1,dd=0;
  let investedSum=0;
  const curve=[],draw=[],trades=[],daily=[];
  let holdings;
  const state={};
  if(cfg.guard==='pullback'){
    // 回测从分化中途开始时，也使用此前已知的收盘峰值。
    for(let t=120;t<first-1;t++) gvWeights(g,v,t,cfg,state);
  }
  for(let i=first;i<=last;i++){
    // 首次决策在首个成交日前一交易日；回调版逐日维护历史峰值。
    const execute=(i-first)%step===0;
    const target=(execute || cfg.guard==='pullback') ? gvWeights(g,v,i-1,cfg,state) : null;
    let equity=cash+a*g[i]+b*v[i];
    if(execute){
      const [x,y]=target;
      // 用扣费后资产计算目标金额，换标的时卖、买分别计费。
      let net=equity;
      for(let k=0;k<7;k++) net=equity-fee*(Math.abs(net*x-a*g[i])+Math.abs(net*y-b*v[i]));
      a=net*x/g[i]; b=net*y/v[i]; cash=net*(1-x-y);
      equity=net;
      trades.push([dates[i-1],dates[i],x,y]);
    }
    peak=Math.max(peak,equity);
    draw.push(1-equity/peak);
    dd=Math.max(dd,draw.at(-1));
    curve.push(equity);
    investedSum+=1-cash/equity;
    // 以当日收盘市值计算仓位，包括非调仓日的权重漂移。
    if(cfg.recordDaily || i===last){
      holdings={growth:a*g[i]/equity,value:b*v[i]/equity,cash:cash/equity};
      if(cfg.recordDaily) daily.push(holdings);
    }
  }
  const years=(Date.parse(dates[last])-Date.parse(dates[first]))/31557600000;
  const nav=curve.at(-1);
  // 末日只生成次日计划，不改动已成交的仓位、费用和净值。
  const passive=cfg.fixed===0 || cfg.fixed===1;
  const wait=passive?null:(step-curve.length%step)%step;
  const plan={wait,target:null};
  if(wait===0){
    const evidence={};
    const [growth,value]=gvWeights(g,v,last,cfg,{...state},evidence);
    plan.target={growth,value,cash:1-growth-value};
    plan.evidence={...evidence,fixed:cfg.fixed,step};
  }
  return {ann:nav**(1/years)-1,dd,avgUtilization:investedSum/curve.length,curve,draw,trades,first,last,holdings,daily,plan};
}

// 按连续净值切分自然年，保留跨年持仓收益和首日建仓费用。
function gvYearly(dates,rows){
  const years=[];
  let start=0;
  for(let i=0;i<dates.length;i++){
    const year=dates[i].slice(0,4);
    if(dates[i+1]?.startsWith(year)) continue;
    const returns=rows.map(({curve})=>curve[i]/(start?curve[start-1]:1)-1);
    years.push({year,from:dates[start],to:dates[i],returns});
    start=i+1;
  }
  return years.reverse();
}

function gvPass(r){return r.ann>.30 && r.dd<.20;}

// 各区间从现金重新建仓，不使用未来数据决定当期参数。
function gvChecks(d,cap,start,end,fee,guard=true,step=1){
  const cfg={guard,cap,step};
  const cases=[];
  function add(label,from,to,rate=fee,options=cfg){
    const r=simulateGV(d,options,from,to,rate);
    cases.push({label,ann:r.ann,dd:r.dd});
  }
  add('所选区间 · 费用翻倍',start,end,fee*2);
  for(const [from,to] of [['2014-01-01','2019-12-31'],['2020-01-01','2024-10-28'],['2024-10-29',d.dates.at(-1)]]){
    if(d.dates.at(-1)>=from && to>from) add(from+' 至 '+to,from,to);
  }
  const grid=[];
  for(const look of [14,15,16]){
    for(const spread of [.045,.05,.055]){
      const r=simulateGV(d,{...cfg,look,spread},start,end,fee);
      grid.push({label:look+' 日 / '+(spread*100).toFixed(1)+'%',ann:r.ann,dd:r.dd});
    }
  }
  const rolling=[];
  const lastYear=Number(d.dates.at(-1).slice(0,4));
  for(let y=2014;y+2<lastYear;y++){
    const from=y+'-01-01',to=(y+2)+'-12-31';
    const original=simulateGV(d,{cap,step},from,to,fee);
    const guarded=simulateGV(d,cfg,from,to,fee);
    rolling.push({label:y+'—'+(y+2),ann:guarded.ann,dd:guarded.dd,originalPass:gvPass(original)});
  }
  return {cases,grid,rolling};
}
if(typeof module!=='undefined')module.exports=Object.assign(simulateGV,{gvChecks,gvPass,gvWeights,gvYearly});
