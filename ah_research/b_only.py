"""A-share only, signals from A/H pairs. Run from project root."""
from pathlib import Path
import numpy as np
import pandas as pd
from a_only import simulate, active, both, premium, a, folder, pairs
from inputs_ah import mv

out=folder/'b_signals'
out.mkdir(exist_ok=True)

def dividend():
    data={}
    for pair in pairs:
        code=pair.split(':')[0]
        path=Path('stocks/valuation')/code[:2]/(code+'.parquet')
        df=pd.read_parquet(path,columns=['date','dy_ttm'])
        data[pair]=df.set_index(df.date.astype(str)).dy_ttm
    # Lag the vendor's daily trailing dividend yield by one common session.
    return pd.DataFrame(data).reindex(both).shift(1)

def rank(x):
    return x.where(active).rank(axis=1,pct=True)

def prepare():
    price=a.loc[both]
    ratio=1+premium
    low=-premium.rolling(120).rank(pct=True)
    ret=lambda k:price.pct_change(k,fill_method=None)
    dy=dividend()
    print('yield coverage',dy.notna().where(active).stack().mean())
    signals={'A1':-premium,'A2':low}
    for i,k in enumerate([5,20,60],1):
        change=ratio.pct_change(k,fill_method=None)
        signals[f'B{i}']=(-change).where(change<0)
    signals['B4']=rank(low)+rank(-ret(5))
    signals['B5']=rank(low)+rank(ret(60))
    signals['B6']=rank(-premium)+rank(-mv)
    signals['B7']=(rank(-premium)+rank(dy)).where(dy>0)
    signals['B8']=signals['B9']=low
    signals['B10']=rank(low)+rank(-ret(1).rolling(20).std())
    # Equal-weight A market proxy using only prior-session members.
    market=(1+ret(1).where(active.shift(1,fill_value=False)).mean(axis=1).fillna(0)).cumprod()
    trend=(market>market.rolling(60).mean()).astype(float)
    # Apply each window's cut to that pair's share, leaving the balance in cash.
    calm=sum((np.log(ratio).diff(k).abs()<=.05).astype(float) for k in [4,5,6])/3
    sizing={'B8':pd.DataFrame(np.broadcast_to(trend.to_numpy()[:,None],active.shape),index=both,columns=pairs),
            'B9':calm}
    return {name:s.where(active) for name,s in signals.items()},sizing

def run():
    signals,sizing=prepare()
    rows=[];curves={}
    cases={'base':{},'early':dict(end='2021-12-31'),'late':dict(start='2022'),
           'double':dict(fee=.002),'zero':dict(fee=0),'cap75':dict(cap=.75),
           'daily':dict(step=1),'10d':dict(step=10),'20d':dict(step=20),
           '3stocks':dict(n=3),'10stocks':dict(n=10)}
    for name,score in signals.items():
        for label,kwargs in cases.items():
            z,curve=simulate(score,sizing=sizing.get(name),**kwargs)
            rows.append(dict(name=name,case=label,**z))
            if label=='base':curves[name]=curve
    df=pd.DataFrame(rows)
    nav=pd.DataFrame(curves)
    old=pd.read_csv(folder/'a_signals/nav.csv',index_col=0)
    for key in ['A1','A2']: np.testing.assert_allclose(old[key],nav[key],atol=1e-10)
    df.to_csv(out/'metrics.csv',index=False)
    nav.to_csv(out/'nav.csv')
    annual=nav.groupby(nav.index.str[:4]).last()
    (annual/annual.shift().fillna(1)-1).to_csv(out/'years.csv')
    print(df[df['case']=='base'][['name','cagr','dd','util','turn']].round(5).to_string(index=False))
    print(df.pivot(index='name',columns='case',values='cagr').round(3).to_string())
    print(df[(df.cagr>.3)&(df.dd<.25)])
    print(df[(df.dd<.25)&(df['case']!='zero')].nlargest(5,'cagr').round(4).to_string(index=False))
if __name__=='__main__':run()
