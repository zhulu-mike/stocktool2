import pandas as pd, numpy as np, requests,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
pairs="601939:0939 601398:1398 601288:1288 601988:3988 600036:3968 601318:2318 601628:2628 601601:2601 600030:6030 601088:1088 601857:0857 600028:0386 601899:2899 601600:2600 600585:0914 601390:0390 601186:1186 600600:0168 002594:1211 000063:0763".split()
folder=Path('ah_research')
folder.mkdir(exist_ok=True)
def fetch(t):
 f=folder/(t+'.csv')
 if f.exists():return
 for i in range(3):
  try:
   url='https://api.frankfurter.dev/v1/2015-01-01..2026-12-18?base=HKD&symbols=CNY' if t=='fx' else 'https://query1.finance.yahoo.com/v8/finance/chart/'+t+'?period1=1420070400&period2=1797638400&interval=1d'
   r=requests.get(url,headers={'User-Agent':'Mozilla/5.0'},timeout=12);r.raise_for_status()
   if t=='fx':df=pd.DataFrame(r.json()['rates']).T
   else:
    z=r.json()['chart']['result'][0];q=z['indicators']['quote'][0]
    df=pd.DataFrame(dict(close=q['close'],adj=z['indicators']['adjclose'][0]['adjclose'],volume=q['volume']),index=(pd.to_datetime(z['timestamp'],unit='s')+pd.Timedelta(hours=8)).strftime('%Y-%m-%d'))
    df=df[~df.index.duplicated(keep='last')].dropna()
   assert len(df)>0
   df.to_csv(f);return
  except Exception as e:
   if i==2:print(t,str(e)[:90])
   time.sleep(i+1)
def symbols(p):
 a,h=p.split(':');return a+('.SZ' if a.startswith(('0','3')) else '.SS'),h+'.HK'
if __name__=='__main__':
 with ThreadPoolExecutor(4) as pool:list(pool.map(fetch,['fx']+[x for p in pairs for x in symbols(p)]))
 print(len(list(folder.glob('*.csv'))))

