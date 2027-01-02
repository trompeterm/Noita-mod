"""cmp48.py: pooled 48-world tests per setup, each against a reference, resampling seeds and worlds"""
import glob,json,random,re
from collections import defaultdict
A=defaultdict(dict)
for f in glob.glob('s4/*.jsonl'):
    m=re.match(r's4/n\d+-(\w+)-s(\d)\.jsonl',f)
    if not m: continue
    d={}
    for l in open(f,errors='replace'):
        try: r=json.loads(l.replace('\0',''))
        except ValueError: continue
        if 'err' in r or r.get('wipe'): continue
        d[r['world']]=dict(p512=r['maxy']>512,HM=r['maxy']>1024,below=r['maxy']>1500,deep=r['maxy']>3000,kills=sum(k for _,k in r['kills']),died=r['reason']=='died',stalled=r['reason'] not in('died','crash'))
    if len(d)>=40: A[m[1]][m[2]]=d
mean=lambda x:sum(x)/max(1,len(x))
random.seed(0)
for n,ref in (('state',None),('foresight','state'),('holy','state'),('map','state'),('mapholy','state'),('mapholy','map'),('lowlr','map'),('loosekl','map')):
    if n not in A: continue
    a=A[n]; s=f"{n:9} seeds {','.join(sorted(a))}"
    for k in ('p512','HM','below','deep','kills','died','stalled'):
        s+=f" | {k} {mean([r[k] for d in a.values() for r in d.values()]):.2f}"
        if k=='below': s+=' ('+' '.join(f"{mean([r[k] for r in a[x].values()]):.0%}" for x in sorted(a))+')'
    print(s)
    if ref and ref in A:
        b=A[ref]; ws=sorted(set.intersection(*[set(d) for d in [*a.values(),*b.values()]])); o=f"   minus {ref} ({len(ws)} worlds)"
        for k in ('p512','HM','below','kills','died','stalled'):
            v=[]
            for _ in range(1500):
                w=random.choices(ws,k=len(ws)); x=random.choices(list(a.values()),k=len(a)); y=random.choices(list(b.values()),k=len(b))
                v.append(mean([d[i][k] for d in x for i in w])-mean([d[i][k] for d in y for i in w]))
            v.sort(); o+=f" | {k} {mean([d[i][k] for d in a.values() for i in ws])-mean([d[i][k] for d in b.values() for i in ws]):+.2f} [{v[37]:+.2f},{v[1462]:+.2f}]"
        print(o)
