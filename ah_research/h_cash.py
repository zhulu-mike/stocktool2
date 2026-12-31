"""Run from project root with python ah_research/h_cash.py."""
import sys
sys.argv.append('--wide')
from ah import sim, signal, folder, pairs, both, days, price
import numpy as np
import pandas as pd

# Check both boundary cases: H-only orders and a mixed allocation.
scores=np.full((len(both),2*len(pairs)),np.nan)
scores[:,len(pairs)]=3
scores[:,len(pairs)+1]=2
def probe():
    return sim(scores,2,20,'2025-01-01','2025-02-01',fees=0,h_cash=True)[1]
assert (probe()==1).all()
scores[:,0]=4
nav=probe()
p=price[days.get_indexer(nav.index),0]
assert np.allclose(nav,.5+.5*p/p[0])

results=[]
curves={}
for mode,L,n in [('converge',120,5),('dual',60,5),('dual',90,3),('dual',90,10),('dual',90,20),('dual',120,5)]:
    s=signal(mode,L)
    label=f'{mode}_{L}_{n}'
    for period,start,end in [('full','2016','2026-12-18'),('early','2016','2021-12-31'),('late','2022','2026-12-18')]:
        for cash in [False,True]:
            z,path=sim(s,n,20,start,end,h_cash=cash)
            strategy=label+('_cash' if cash else '_AH')
            results.append([strategy,period,*z])
            if period=='full':curves[strategy]=path
summary=pd.DataFrame(results,columns=['strategy','period','CAGR','max_drawdown','exposure','annual_turnover'])
summary.to_csv(folder/'h_cash_summary.csv',index=False)
nav=pd.DataFrame(curves)
nav.to_csv(folder/'h_cash_nav.csv')
annual=nav.groupby(nav.index.str[:4]).last()
(annual/annual.shift().fillna(1)-1).to_csv(folder/'h_cash_annual.csv')
print(summary[summary.period!='early'].round(5).to_string(index=False))
