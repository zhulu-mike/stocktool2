from ah import *
out={};stats=[]
for name,mode,L,n in [('H_equal','equal',120,len(pairs)),('H_premium','cheap',120,5),('relative','converge',120,5),('dual90','dual',90,3),('dual120','dual',120,5),('dual60','dual',60,5)]:
 s=signal(mode,L)
 for label,start,end,fee in [('train','2016','2021-12-31',1),('test','2022','2026-12-18',1),('all','2016','2026-12-18',1),('cost2','2016','2026-12-18',2)]:
  z,v=sim(s,n,20,start,end,fee)
  stats.append([name,label,*z])
  if label=='all':out[name]=v
  print(name,label,(z*100).round(2)[:3])
nav=pd.DataFrame(out)
nav.to_csv(folder/'nav.csv')
summary=pd.DataFrame(stats,columns=['strategy','period','CAGR','max_drawdown','exposure','annual_turnover'])
summary.to_csv(folder/'summary.csv',index=False)
annual=nav.groupby(nav.index.str[:4]).last()
annual=annual/annual.shift().fillna(1)-1
annual.to_csv(folder/'annual.csv')
print((annual*100).round(1))

# 20 staggered sleeves. Capital not yet deployed earns zero.
def ladder(start,cap):
 idx=both.searchsorted(start)
 first=both[idx]
 target=days[days>=first]
 sleeves=[]
 for L,n in [(90,3),(120,5)]:
  s=signal('dual',L)
  for j in range(20):
   z,path=sim(s,n,20,both[idx+j],'2026-12-18',cap=cap)
   sleeves.append(path.reindex(target,fill_value=1))
 combined=pd.concat(sleeves,axis=1).mean(axis=1)
 for weight in (cap,):
  v=combined
  draw=1-v/v.cummax().clip(lower=1)
  ann=v.iloc[-1]**(365.25/(pd.Timestamp(v.index[-1])-pd.Timestamp(first)).days)-1
  print(start,weight,round(ann*100,2),round(draw.max()*100,2))
  if start=='2016':v.to_csv(folder/('ladder_'+str(weight)+'.csv'),header=['nav'])
for begin in ['2016','2022']:
 for cap in [1,.75]:ladder(begin,cap)
