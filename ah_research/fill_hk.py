import pandas as pd,requests
from pathlib import Path
for code in ['00300','00501','00638','00668','00699']:
 frames=[]
 for tag,adj in [('fqkline',''),('hkfqkline','hfq')]:
  u=f'https://web.ifzq.gtimg.cn/appstock/app/{tag}/get?param=hk{code},day,2024-08-01,2026-12-18,640,{adj}'
  z=requests.get(u,timeout=12).json()['data']['hk'+code]
  rows=z.get(adj+'day') or z['day']
  df=pd.DataFrame([r[:6] for r in rows],columns=['date','open','close','high','low','volume']).set_index('date').astype(float)
  frames.append(df)
 df=frames[0][['close','volume']].copy()
 df['adj']=frames[1].close
 df=df.loc['2024-09-01':'2026-12-18'].dropna()
 print(code,len(df),df.index[0],df.index[-1],df.adj.pct_change().abs().max())
 df.to_csv('ah_research/'+code[1:]+'.HK.tencent.csv')
