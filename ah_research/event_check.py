from a_only import *

def event_test(score):
    # Event diagnostics only. Opening gap is unavailable to a next-open buyer.
    rows=[]
    for t,vals in zip(score.index,score.to_numpy()):
        i=dates.searchsorted(t,side='right')
        if i>=len(dates) or dates[i]<'2016-01-01':continue
        pool=np.flatnonzero(np.isfinite(vals))
        if not len(pool):continue
        ids=pool[np.argsort(-vals[pool],kind='stable')[:5]]
        def means(sel):
            ix=sel[valid[i,sel]&np.isfinite(opening[i,sel])&(opening[i,sel]>0)]
            if not len(ix):return [np.nan]*2
            return [(opening[i,ix]/close[i-1,ix]-1).mean(),(close[i,ix]/opening[i,ix]-1).mean()]
        rows.append([t,dates[i],len(ids),*means(ids),*means(np.flatnonzero(active.loc[t].to_numpy()))])
    return pd.DataFrame(rows,columns=['signal','execution','count','gap','intraday','pool_gap','pool_intraday'])

if __name__=='__main__':
    for name,score in scores().items():
        if name not in ('A6','A8','tail'):continue
        detail=event_test(score)
        detail.to_csv(out/(name+'_event.csv'),index=False)
        print(name,len(detail),detail.iloc[:,3:].mean().mul(100).round(4).to_dict())
    m=pd.read_csv(out/'metrics.csv')
    print(m[m['case']!='sensitivity'].pivot(index='name',columns='case',values='cagr').round(4))
    print(m.query("name=='tail'").round(4))
    print(m.query("case=='sensitivity'").nlargest(5,'cagr').round(4))
    print('dual target',len(m[(m.cagr>.30)&(m.dd<.25)]))
    print('missing open on A volume days',int((valid & ~np.isfinite(opening)).sum()))
