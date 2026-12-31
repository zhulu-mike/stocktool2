"""Long A only; compare 8 predetermined AH signals using observed opening prices."""
import sys
sys.argv.append('--wide')
from inputs_ah import (a,h,both,active,premium,ref,symbols,pairs,matrix,folder)
import numpy as np
import pandas as pd

out=folder/'a_signals'
out.mkdir(exist_ok=True)
dates=ref[0]
def load(k):
    cols=[]
    for p in pairs:
        f=folder.parent/'signals'/(symbols(p)[k]+'.csv')
        if not f.exists():
            cols.append(pd.Series(dtype=float))
            continue
        x=pd.read_csv(f,index_col=0)
        cols.append(x.close if k else x.open/x.close)
    return pd.concat(cols,axis=1,keys=pairs)

def scores():
    pct=premium.rolling(120).rank(pct=True)
    ar,hr=[x.loc[both].pct_change(fill_method=None) for x in (a,h)]
    a20,h20=[x.loc[both].pct_change(20,fill_method=None) for x in (a,h)]
    m5=(1+premium).pct_change(5,fill_method=None)
    m20=(1+premium).pct_change(20,fill_method=None)
    h15=load(1).reindex(both)
    tail=matrix(1,'close').loc[both]/h15-1
    # At least 80% of eligible pairs need contemporaneous 15:00 data.
    coverage=(h15.notna()&active).sum(axis=1)/active.sum(axis=1)
    eligible=coverage>=.8
    coverage[coverage>0].to_csv(out/'tail_coverage.csv')
    signals={
        'A1':-premium,
        'A2':-pct,
        'A3':m5.where(m5>0),
        'A4':m20.where(m20>0),
        'A5':m5.where((pct<=.2)&(m5>0)),
        'A6':(hr-ar).where((hr>=.03)&(ar<=0)),
        'A7':(h20-a20).where((h20>0)&(h20>a20)),
        'A8':(hr-ar).where(hr>ar),
        'tail':tail.where(tail>0).loc[eligible],
        'equal':premium*0,
    }
    return {k:s.where(active.loc[s.index]) for k,s in signals.items()}

close=a.loc[dates].to_numpy()
ratio=load(0).reindex(dates).to_numpy()
assert np.isfinite(ratio).any(axis=0).all()
valid=(matrix(0,'volume').loc[dates].to_numpy()>0)&(close>0)
close=np.nan_to_num(close,nan=1.)
opening=close*ratio
lim=np.full_like(close,.097)
for j,p in enumerate(pairs):
    if p.startswith('688'):lim[:,j]=.197
    if p.startswith('3'):lim[dates>='2020-08-24',j]=.197

def simulate(score,step=5,n=5,start='2016-01-01',end='2026-12-18',fee=.001,at_open=True,cap=1.,sizing=None):
    # First A trading session strictly AFTER each common signal day.
    trade=dates.searchsorted(score.index,side='right')
    rows=np.flatnonzero((trade>=dates.searchsorted(start))&(trade<dates.searchsorted(end,side='right')))[::step]
    assert len(rows)>0 and len(set(trade[rows]))==len(rows)
    orders={}
    s=score.to_numpy()
    if sizing is not None:
        assert sizing.index.equals(score.index) and sizing.columns.equals(score.columns)
        weights=sizing.to_numpy()
        assert ((weights>=0)&(weights<=1)).all()
    for j in rows:
        pool=np.flatnonzero(np.isfinite(s[j]))
        ids=pool[np.argsort(-s[j,pool],kind='stable')[:n]]
        orders[trade[j]]=(ids,1. if sizing is None else weights[j,ids])
    first=trade[rows[0]]
    last=dates.searchsorted(end,side='right')-1
    units=np.zeros(len(pairs));cash=1.;curve=[];util=[];turn=0
    for i in range(first,last+1):
        if i in orders:
            ids,multiplier=orders[i]
            tradable=valid[i].copy()
            p=close[i]
            if at_open:
                usable=np.isfinite(opening[i])&(opening[i]>0)
                tradable &= usable
                p=np.where(usable,opening[i],close[i-1])
            current=units*p
            equity=cash+current.sum()
            delta=-current
            if len(ids):delta[ids]+=equity*cap*multiplier/(n or len(ids))
            move=p/close[i-1]-1
            delta[~tradable | ((move>=lim[i])&(delta>0)) | ((move<=-lim[i])&(delta<0))]=0
            sale=np.maximum(-delta,0)
            units-=sale/p
            cash+=sale.sum()*(1-fee)
            buy=np.maximum(delta,0)
            if buy.sum():buy*=min(1.,max(0.,cash)/(buy.sum()*(1+fee)))
            units+=buy/p
            cash-=buy.sum()*(1+fee)
            turn+=(sale+buy).sum()/equity
        nav=cash+units@close[i]
        curve.append(nav);util.append(1-cash/nav)
    v=np.array([1]+curve)
    assert np.isfinite(v).all() and min(util)>-1e-8 and max(util)<1.000001
    idx=dates[first:last+1]
    years=(pd.Timestamp(idx[-1])-pd.Timestamp(idx[0])).days/365.25
    return dict(start=idx[0],end=idx[-1],days=len(idx),ret=nav-1,cagr=nav**(1/years)-1 if years>=1 else np.nan,
                dd=(1-v/np.maximum.accumulate(v)).max(),util=np.mean(util),turn=turn/2/years),pd.Series(curve,index=idx)

if __name__=='__main__':
    signals=scores()
    report=[];navs={}
    for name,score in signals.items():
        step={'A6':1,'A8':1,'tail':1,'equal':20}.get(name,5)
        n=None if name=='equal' else 5
        for case,kw in [('base',{}),('cap75',dict(cap=.75)),('zero',dict(fee=0)),('close',dict(at_open=False)),('double',dict(fee=.002)),('late',dict(start='2022')),('early',dict(end='2021-12-31'))]:
            if name=='tail' and case in ('early','late'):continue
            z,v=simulate(score,step,n,**kw)
            report.append(dict(name=name,case=case,step=step,**z))
            if case=='base':navs[name]=v
        for k in ([1,5,10,20] if name not in ('tail','equal') else []):
            z,v=simulate(score,k,n)
            report.append(dict(name=name,case='sensitivity',step=k,**z))
    df=pd.DataFrame(report)
    df.to_csv(out/'metrics.csv',index=False)
    nav=pd.DataFrame(navs)
    nav.to_csv(out/'nav.csv')
    annual=nav.groupby(nav.index.str[:4]).last()
    (annual/annual.shift().fillna(1)-1).to_csv(out/'years.csv')
    print(df[df['case']=='base'].round(4).to_string(index=False))
    print(df.pivot(index='name',columns=['case','step'],values='cagr')['sensitivity'].round(3))
