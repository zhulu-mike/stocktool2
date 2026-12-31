import json,sys
from pathlib import Path
import pandas as pd,numpy as np
from fetch_ah import folder,symbols,pairs
wide='--wide' in sys.argv
if wide:
 names=pd.read_csv(folder/'universe.csv',dtype=str)
 pairs=[a+':'+h[1:] for a,h in names[['A','H']].values]
 assert len(set(pairs))==len(pairs)==211
def read(name):
 df=pd.read_csv(folder/(name+'.csv'),index_col=0)
 extra=folder/(name+'.tencent.csv')
 if wide and extra.exists():
  fix=pd.read_csv(extra,index_col=0)
  if name=='0300.HK':
   # Old ticker recycled. Use Yahoo adjustment factors from the first overlapping date.
   fix['adj']=fix.close*(df.adj/df.close).reindex(fix.index).bfill()
  df=fix
 return df
sets=[[read(symbols(p)[k]) for p in pairs] for k in (0,1)]
# Calendar from the original CCB pair, never from a recent IPO.
ref=[read(x).index for x in symbols('601939:0939')]
both=ref[0].intersection(ref[1])
days=ref[0].union(ref[1]).sort_values()
def matrix(k,col):
 return pd.concat([df[col] for df in sets[k]],axis=1,keys=pairs).reindex(days)
fx=read('fx').CNY.reindex(days,method='ffill')
a=matrix(0,'adj').ffill()
h=matrix(1,'adj').ffill().mul(fx,axis=0)
premium=matrix(0,'close').div(matrix(1,'close')).div(fx,axis=0).loc[both]-1
ok=(matrix(0,'volume')>0)&(matrix(1,'volume')>0)
tradable=np.column_stack([matrix(k,'volume')>0 for k in (0,1)])
price=np.column_stack([a,h])
if wide:
 # Exclude dates with market-wide missing trading volume from joint scheduling.
 # Retain their prices for mark-to-market, and publish all exclusions.
 count=ok.loc[both].sum(axis=1)
 thin=count < count.shift().rolling(20,min_periods=1).median()*.5
 count[thin].to_csv(folder/'unreliable_days.csv')
 both=both[~thin]
 premium=premium.loc[both]
 root=Path('stocks/wpg_bt_cache')
 meta=json.loads((root/'meta.json').read_text())
 mv=np.load(root/'mv.npy',mmap_mode='r')[[meta['codes'].index(c) for c in names.A]]
 mv=pd.DataFrame(mv.T,index=meta['dates'],columns=pairs).reindex(both)
 raw=matrix(0,'close').loc[both]
 # Estimate isolated missing cap only from prior published cap and same-day price return.
 est=mv.shift(1)*raw/raw.shift(1)
 estimated=mv.isna()&est.notna()
 mv=mv.fillna(est)
 ok=ok & (mv>1e10).reindex(days,fill_value=False)
 folder=folder/'wide'
 folder.mkdir(exist_ok=True)
 active=ok.loc[both]
 names['cap_CNY_100m']=mv.iloc[-1].to_numpy()/1e8
 names['estimated']=estimated.iloc[-1].to_numpy()
 names['eligible']=active.iloc[-1].to_numpy()
 names['first_eligible']=active.idxmax().where(active.any()).to_numpy()
 names['days_eligible']=active.sum().to_numpy()
 names.to_csv(folder/'pool.csv',index=False,encoding='utf-8-sig')
 names[names.eligible].sort_values('cap_CNY_100m',ascending=False).to_csv(folder/'eligible.csv',index=False,encoding='utf-8-sig')
 active.astype(int).to_csv(folder/'daily_members.csv')
 print('active',active.sum(axis=1).groupby(both.str[:4]).last().to_dict(), 'ever',active.any().sum(),'estimated',estimated.to_numpy().sum())
 assert not (active & premium.isna()).any().any()
 assert np.isfinite(price[tradable]).all() and (price[tradable]>0).all()
 # Unlisted shares always have zero units; neutral placeholders prevent NaN * 0.
 price=np.nan_to_num(price,nan=1.)
def rank(x):return x.where(ok.loc[both]).rank(axis=1,pct=True) if wide else x.rank(axis=1,pct=True)

