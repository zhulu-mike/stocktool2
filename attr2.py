# -*- coding: utf-8 -*-
import json, importlib.util, sys
spec = importlib.util.spec_from_file_location("a", "attr.py")
# 直接复用数据：重新import会执行print，改为exec到命名空间
src = open("attr.py", encoding="utf-8").read()
src = src.split("def vw(")[0]
ns = {}
exec(src, ns)
guang, self_pf = ns["guang"], ns["self_pf"]

g_mv = sum(v[2]*v[3] for v in guang.values())
g_ret = sum(v[2]*v[3]*v[1] for v in guang.values())/g_mv/100
s_mv = sum(v[2] for v in self_pf.values())
s_ret = sum(v[2]*v[1] for v in self_pf.values())/s_mv/100

# 我的分组
def is_bond(c): return c.startswith("11") or c.startswith("12")
def is_etf(c): return c in ("159915","512100")
def is_star(c): return c.startswith("688")
def is_gem(c): return c.startswith("300") or c.startswith("301")
def is_sh(c): return c.startswith("6") and not is_star(c)
def is_sz(c): return c.startswith("0")

def sleeve(pf, pred, mv_tot):
    codes = [c for c in pf if pred(c)]
    mv = 0.0; acc = 0.0
    for c in codes:
        v = pf[c]
        m = v[2]*v[3] if len(v)==4 else v[2]
        mv += m; acc += m*v[1]
    return dict(n=len(codes), mv=mv, w=mv/mv_tot*100, ret=acc/mv if mv else 0)

out = {"g_ret":g_ret*100, "g_mv":g_mv, "s_ret":s_ret*100, "s_mv":s_mv, "sleeves":{}, "groups":{}}
for name, pred in [("沪主板",is_sh),("深主板",is_sz),("创业板",is_gem),("科创板",is_star),("宽基ETF",is_etf),("可转债",is_bond)]:
    out["sleeves"][name] = sleeve(self_pf, pred, s_mv)

# 光哥分组
def gsleeve(pred):
    mv=0.0; acc=0.0; n=0
    for c,v in guang.items():
        if pred(c):
            m=v[2]*v[3]; mv+=m; acc+=m*v[1]; n+=1
    return dict(n=n, w=mv/g_mv*100, ret=acc/mv if mv else 0)
for name, pred in [("沪主板",is_sh),("深主板",is_sz),("创业板",is_gem),("科创板",is_star)]:
    out["groups"][name] = gsleeve(pred)

# 贡献 (pp), 按净值口径: 权重 x 收益
s_contrib = []
for c,v in self_pf.items():
    w = v[2]/s_mv*100
    s_contrib.append(dict(code=c, name=v[0], w=round(w,2), ret=v[1], c=round(w*v[1]/100,3)))
s_contrib.sort(key=lambda x: x["c"])
g_contrib = []
for c,v in guang.items():
    w = v[2]*v[3]/g_mv*100
    g_contrib.append(dict(code=c, name=v[0], w=round(w,2), ret=v[1], c=round(w*v[1]/100,3)))
g_contrib.sort(key=lambda x: x["c"])

out["s_top_drag"] = s_contrib[:12]
out["s_top_add"]  = s_contrib[::-1][:12]
out["g_top_add"]  = g_contrib[::-1][:10]
out["g_top_drag"] = g_contrib[:8]

# 股票部分合计
stk = [x for x in s_contrib if not (is_bond(x["code"]) or is_etf(x["code"]))]
stk_c = sum(x["c"] for x in stk); stk_w = sum(x["w"] for x in stk)
out["my_stock"] = dict(w=stk_w, ret=stk_c/stk_w*100, c=stk_c)
etf = [x for x in s_contrib if is_etf(x["code"])]; bnd=[x for x in s_contrib if is_bond(x["code"])]
out["my_etf"] = dict(w=sum(x["w"] for x in etf), c=sum(x["c"] for x in etf))
out["my_bond"]= dict(w=sum(x["w"] for x in bnd), c=sum(x["c"] for x in bnd))
out["up"] = dict(g=sum(1 for v in guang.values() if v[1]>0), gn=len(guang),
                 s=sum(1 for v in self_pf.values() if v[1]>0), sn=len(self_pf))
json.dump(out, open("attr_out.json","w",encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps({k:v for k,v in out.items() if k not in ("s_top_drag","s_top_add","g_top_add","g_top_drag")}, ensure_ascii=False, indent=1))
