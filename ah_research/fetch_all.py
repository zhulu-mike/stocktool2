from pathlib import Path
import sys,pandas as pd
sys.path.insert(0,'ah_research')
from fetch_ah import fetch,folder,ThreadPoolExecutor
syms=[t for a,h in pd.read_csv(folder/'universe.csv',dtype=str)[['A','H']].values for t in [a+('.SS' if a.startswith('6') else '.SZ'),h[1:]+'.HK']]
with ThreadPoolExecutor(5) as ex:list(ex.map(fetch,syms))
print('missing',[s for s in syms if not (folder/(s+'.csv')).exists()])
