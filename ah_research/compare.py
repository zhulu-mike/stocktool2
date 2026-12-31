import sys
sys.argv.append('--wide')
import ah,inputs_ah,fetch_ah
import pandas as pd,numpy as np
base=ah.ok.copy()
small=base.copy()
small.loc[:,~small.columns.isin(fetch_ah.pairs)]=False
assert small.any().sum()==20
rows=[]
for label,mask in [('original20_100yi',small),('expanded_100yi',base)]:
 ah.ok=mask
 inputs_ah.ok=mask
 for mode,L,n in [('equal',120,len(ah.pairs)),('cheap',120,5),('dual',90,3),('dual',120,5),('dual',90,10),('dual',90,20)]:
  score=ah.signal(mode,L)
  assert not (np.isfinite(score)&~np.tile(mask.loc[ah.both].values,(1,2))).any()
  stats,v=ah.sim(score,n,20,'2016','2026-12-18')
  assert len(v)>2600 and np.isfinite(v).all()
  rows.append([label,mode,L,'all' if mode=='equal' else n,*stats])
out=pd.DataFrame(rows,columns=['pool','mode','look','hold','CAGR','max_drawdown','exposure','annual_turnover'])
out.to_csv(ah.folder/'comparison.csv',index=False)
print(out.round(4).to_string(index=False))
