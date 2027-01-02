"""sum7.py PREFIX: rules on saved agents against the unchanged agents, same seeds and worlds on both sides"""
import json,glob,sys,re,random
P=sys.argv[1]; T={}
for f in sorted(glob.glob(P+"*.jsonl")):
    arm,s=re.match(r".*?-(\w+)-s(\d+)\.jsonl",f[len(P)-1:] if P.endswith("-") else f).groups()
    for l in open(f,errors="replace"):
        try: r=json.loads(l)
        except ValueError: continue
        if "err" in r: T.setdefault((arm,int(s)),{}).setdefault("err",[]).append(r["err"]); continue
        b=[z for z in r["bombs"] if z[2]<1024]; own=sum(float(p[1]) for p in (h.split("~") for h in r["hits"]) if len(p)==5 and "explosion" in p[2] and p[3]=="player"); al=sum(float(p[1]) for p in (h.split("~") for h in r["hits"]) if len(p)==5)
        T.setdefault((arm,int(s)),{})[r["world"]]=dict(hm1=r["maxy"]>1024,past=r["maxy"]>1500,hm2=r["maxy"]>2600,died=r["reason"]=="died",stall=r["reason"]=="stalled",other=r["reason"] not in("died","stalled"),kills=sum(k for _,k in r["kills"]),bombs=len(b),hit=sum(z[8]>.3 for z in b),own=own,dmg=al,maxy=r["maxy"],n=r["n"],fled=r.get("fled",0))
K=["hm1","past","hm2","died","stall","other","kills","bombs","hit","own","dmg","maxy","n","fled"]
arms=sorted({a for a,_ in T},key=lambda a:(a!="none",a))
for a in arms:
    R=[r for (x,s),t in T.items() if x==a for w,r in t.items() if w!="err"]; e=sum(len(t.get("err",[])) for (x,s),t in T.items() if x==a)
    print("%-9s lives %d err %d |"%(a,len(R),e)," ".join("%s %.3g"%(k,sum(r[k] for r in R)/len(R)) for k in K),"| hit/bomb %.3f"%(sum(r["hit"] for r in R)/max(1,sum(r["bombs"] for r in R))),"| hm1 by seed",[round(sum(r["hm1"] for w,r in T[a,s].items() if w!="err")/max(1,len(T[a,s])),2) for x,s in sorted(T) if x==a])
rnd=random.Random(1)
for a in arms:
    if a=="none": continue
    S=[s for x,s in sorted(T) if x==a and ("none",s) in T]; W=sorted({w for s in S for w in T[a,s] if w!="err"}&{w for s in S for w in T["none",s] if w!="err"})
    for k in ("hm1","past","died","stall","kills","maxy"):
        D={(s,w):T[a,s][w][k]-T["none",s][w][k] for s in S for w in W if w in T[a,s] and w in T["none",s]}
        o=[]
        for _ in range(1000):
            ss=rnd.choices(S,k=len(S)); ww=rnd.choices(W,k=len(W)); v=[D[s,w] for s in ss for w in ww if (s,w) in D]; o.append(sum(v)/len(v))
        o.sort(); print("%-9s %-5s %+.3f [%+.3f, %+.3f] pairs %d"%(a,k,sum(D.values())/len(D),o[25],o[974],len(D)))
