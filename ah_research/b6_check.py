from b_only import rank,mv,premium,active,simulate,out,np,pd
from a_only import dates
def stats(v):
    nav=v.to_numpy()
    span=(pd.Timestamp(v.index[-1])-pd.Timestamp(v.index[0])).days/365.25
    return nav[-1]**(1/span)-1,(1-nav/np.maximum.accumulate(np.r_[1,nav])[1:]).max()
rows=[]
for w in [0,.4,.5,.6,1]:
    s=((1-w)*rank(-mv)+w*rank(-premium)).where(active)
    for cap in ([1,.9] if w==.5 else [1]):
        for j in range(5):
            z,v=simulate(s,start=dates[dates.searchsorted('2016')+j],cap=cap)
            late=v.loc['2022':]/v.loc[:'2021-12-31'].iloc[-1]
            ret,dd=stats(late)
            rows.append([w,cap,j,z['cagr'],z['dd'],ret,dd])
df=pd.DataFrame(rows,columns=['premium_weight','cap','offset','cagr','dd','continuous_2022_cagr','continuous_2022_dd'])
df.to_csv(out/'b6_robustness.csv',index=False)
print(df.round(4).to_string(index=False))
print(pd.read_csv(out/'years.csv',index_col=0).B6.round(4))
