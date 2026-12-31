from inputs_ah import *
def signal(mode,L=60):
 # Current A vs H premium relative to its own trailing median.
 z=premium-premium.rolling(120).median()
 momA=a.loc[both].pct_change(L,fill_method=None)
 momH=h.loc[both].pct_change(L,fill_method=None)
 blank=momA*np.nan
 if mode=='cheap': x,y=blank,premium
 if mode=='relative':x,y=blank,z
 if mode=='momentum':x,y=momA,momH
 if mode=='converge':x,y=-z,z
 if mode=='discount': x,y=blank,(rank(premium)+rank(momH)).where((premium>0)&(momH>0))
 if mode=='revert':x,y=blank,(rank(z)+rank(momH)).where((z>0)&(momH>0))
 if mode=='dual':
  x=(rank(-z)+rank(momA)).where((z<0)&(momA>0))
  y=(rank(z)+rank(momH)).where((z>0)&(momH>0))
 if mode=='trend':
  x=(rank(-z)+rank(momA)).where((z<0)&(momA>0)&(momH>0))
  y=(rank(z)+rank(momH)).where((z>0)&(momH>0)&(momA>0))
 if mode=='equal':x,y=blank,momH*0
 return np.column_stack([x.where(ok.loc[both]),y.where(ok.loc[both])])
def sim(score,n=5,step=10,start='2016',end='2021-12-31',fees=1,cap=1,h_cash=False):
 # Target on preceding common close. Mark holdings on both exchanges' union calendar.
 first=both.searchsorted(start)
 ix=days.get_indexer(both[first:both.searchsorted(end,'right'):step])
 target={}
 for j,i in enumerate(ix):
  s=score[first+j*step-1];ids=np.argsort(-s,kind='stable')[:n]
  target[i]=ids[np.isfinite(s[ids])]
 u=np.zeros(price.shape[1]);cash=1;curve=[];turn=0;exposure=0
 cost=np.repeat([.001,.0025],len(pairs))*fees
 for i in range(ix[0],days.searchsorted(end,'right')):
  p=price[i]
  if i in target:
   val=u*p;nav=val.sum()+cash
   # Rank both markets first. Cash replaces each H allocation without rescaling A.
   picks=target[i]
   slots=len(picks) if wide and n==len(pairs) else n
   if h_cash:
    picks=picks[picks<len(pairs)]
   diff=-val.copy();diff[picks]+=nav*cap/max(1,slots)
   # Conservative proxy for A-share limit moves: skip trading in the locked direction.
   move=p[:len(pairs)]/price[i-1,:len(pairs)]-1
   ad=diff[:len(pairs)]
   limit=.097
   if wide:
    limit=np.array([.197 if p.startswith('688') or (p.startswith('3') and days[i]>='2020-08-24') else .097 for p in pairs])
   ad[((move>=limit)&(ad>0))|((move<=-limit)&(ad<0))]=0
   diff[~tradable[i]]=0
   sales=np.maximum(-diff,0)
   cash+=sales@(1-cost);u-=sales/p
   buys=np.maximum(diff,0)
   if buys.sum()>0:buys*=min(1,max(0,cash)/(buys@(1+cost)))
   u+=buys/p;cash-=buys@(1+cost);turn+=(sales.sum()+buys.sum())/nav
  nav=cash+u@p
  if h_cash:
   assert not u[len(pairs):].any()
  curve.append(nav);exposure+=1-cash/nav
 d=days[ix[0]:ix[0]+len(curve)]
 yrs=(pd.Timestamp(d[-1])-pd.Timestamp(d[0])).days/365.25
 v=np.array([1]+curve)
 assert np.isfinite(v).all()
 return np.array([nav**(1/yrs)-1,(1-v/np.maximum.accumulate(v)).max(),exposure/len(curve),turn/yrs/2]),pd.Series(curve,index=d)
def scan():
 for m in ['equal','cheap','relative','converge','momentum','discount','revert','dual','trend']:
  for L in ([20,60,120] if m in ['momentum','discount','revert','dual','trend'] else [60]):
   s=signal(m,L)
   print(m,L,*[np.round(sim(s,len(pairs) if m=='equal' else 5,k)[0][:2]*100,1) for k in [5,10,20]])
if __name__=='__main__':scan()

