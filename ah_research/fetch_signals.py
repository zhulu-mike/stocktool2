from pathlib import Path
import pandas as pd,requests,time
from concurrent.futures import ThreadPoolExecutor
root=Path(__file__).parent
out=root/'signals'
out.mkdir(exist_ok=True)
def fetch(t):
 f=out/(t+'.csv')
 if f.exists():return
 hk=t.endswith('.HK')
 query='interval=30m&range=60d' if hk else 'interval=1d&period1=1420070400&period2=1797638400'
 for n in range(3):
  try:
   r=requests.get('https://query1.finance.yahoo.com/v8/finance/chart/'+t+'?'+query,headers={'User-Agent':'Mozilla/5.0'},timeout=10)
   r.raise_for_status()
   z=r.json()['chart']['result'][0]
   x=pd.DataFrame(z['indicators']['quote'][0],index=pd.to_datetime(z['timestamp'],unit='s')+pd.Timedelta(hours=8))
   if hk:
    x=x.at_time('14:30').query('volume>0')[['close']]
   else:x=x[['open','close']]
   x=x.dropna()
   assert len(x)>0
   x.index=x.index.strftime('%Y-%m-%d')
   x[~x.index.duplicated(keep='last')].to_csv(f)
   return
  except Exception as e:
   if n==2:print(t,str(e)[:70],flush=True)
   time.sleep(1+n)
if __name__=='__main__':
 r=pd.read_csv(root/'universe.csv',dtype=str)
 tickers=[t for a,h in r[['A','H']].values for t in [h[1:]+'.HK',a+('.SS' if a.startswith('6') else '.SZ')]]
 with ThreadPoolExecutor(5) as pool:list(pool.map(fetch,tickers))
 print(len(list(out.glob('*.csv'))))
