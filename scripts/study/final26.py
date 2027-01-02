"""final26.py: n24 seeds 0 to 9, bomb practice, attention and both against the control; run on a compute node in ~/noita/night"""
import json,os,random,socket
from multiprocessing import Pool
m=lambda x:sum(x)/max(1,len(x)); G={"base":range(10),"bomb":range(10),"attention":range(10),"both":range(5,10)}
def load(g,s):
    R=[]; bad=0; f="s6/n24-%s-s%d.jsonl"%(g,s)
    if not os.path.exists(f): return R,0
    for l in open(f,errors="replace"):
        try: r=json.loads(l)
        except ValueError: bad+=1; continue
        if "err" in r: bad+=1; continue
        b=[z for z in r["bombs"] if z[2]<1024]
        R.append(dict(w=r["world"],hm1=r["maxy"]>1024,past=r["maxy"]>1500,hm2=r["maxy"]>2600,died=r["reason"]=="died",stall=r["reason"]=="stalled",crash=r["reason"] not in("died","stalled"),kills=sum(k for _,k in r["kills"]),bombs=len(b),selfhits=sum(z[8]>.3 for z in b),maxy=r["maxy"]))
    return R,bad
X={(g,s):load(g,s) for g in G for s in G[g]}; T={k:{r["w"]:r for r in v[0]} for k,v in X.items() if v[0]}; WS=sorted({w for t in T.values() for w in t})
K=["hm1","past","hm2","died","stall","crash","kills","bombs"]
def st(g,seeds,ws,k):
    R=[T[g,s][w] for s in seeds for w in ws if w in T[g,s]]
    return sum(r["selfhits"] for r in R)/max(1,sum(r["bombs"] for r in R)) if k=="ratio" else m([r[k] for r in R])
def have(g,seeds): return [s for s in seeds if (g,s) in T]
def boot(job):
    name,g,seeds,k=job; a,b=have(g,seeds),have("base",seeds)
    if not a or not b: return "%s: no data"%name
    rnd=random.Random(1); o=[]
    for _ in range(2000):
        ws=rnd.choices(WS,k=len(WS)); o.append(st(g,rnd.choices(a,k=len(a)),ws,k)-st("base",rnd.choices(b,k=len(b)),ws,k))
    o.sort(); return "%-22s %-6s %+.3f [%+.3f, %+.3f]"%(name,k,st(g,a,WS,k)-st("base",b,WS,k),o[50],o[1949])
if __name__=="__main__":
    print(socket.gethostname(),"worlds",len(WS))
    for g in G: print(g,"lives per seed",[len(X[g,s][0]) for s in G[g]],"bad",sum(X[g,s][1] for s in G[g]))
    for name,seeds in (("all seeds",range(10)),("seeds 5-9",range(5,10))):
        print("==",name)
        for g in G:
            h=have(g,seeds)
            if h and (g!="both" or name!="all seeds"): print("%-9s"%g," ".join("%s %.3f"%(k,st(g,h,WS,k)) for k in [*K,"ratio"]),"| hm1 by seed",[round(st(g,[s],WS,"hm1"),2) for s in h],"| deepest",round(max(r["maxy"] for s in h for r in T[g,s].values())))
    J=[("%s, all seeds"%g,g,range(10),k) for g in("bomb","attention") for k in ("hm1","past","hm2","died","stall","kills","bombs","ratio")]+[("%s, seeds 5-9"%g,g,range(5,10),k) for g in("bomb","attention","both") for k in ("hm1","past","hm2","died","stall","kills","bombs","ratio")]
    for x in Pool(16).imap(boot,J): print(x)
