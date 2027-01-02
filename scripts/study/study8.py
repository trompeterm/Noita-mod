"""study8.py: study7m through the agent's own act(), so that routed experts take part. GAMES sets how many games run at once (12). KNOCK=1,2 switches experts off, ROUTER=shuffled
replaces the router's choices (see PpoAgent._stand_in); each life logs which expert was in control from which move on
study7.py: study6 with the last hit of a life logged, all damage off (SPARE=all) and a forced retreat from own bombs (RULE=up or keep)
study5 without the practice lives, with one cause of damage switched off (SPARE = none, blast, fire or toxic) and every own bomb logged
study.py OUT RUN_DIR[+nomem],...: every agent's first save past 2M moves in the same unseen worlds, with hits, kills, shots and pauses logged"""
import json,os,shutil,sys,time,torch
from multiprocessing import get_context
from pathlib import Path
from noita_rl.agents import load_agent
from noita_rl.env_params import HeadlessEnvParams
from noita_rl.game.session import open_headless
SPARE=os.environ.get("SPARE","none"); RULE=os.environ.get("RULE",""); KNOCK={int(k) for k in os.environ.get("KNOCK","").split(",") if k}; ROUTER=os.environ.get("ROUTER",""); W,FIRST,N=int(os.environ.get("GAMES","12")),int(os.environ.get("FIRST","980000")),int(os.environ.get("WORLDS","48"))
HIT='''function damage_received(damage, desc, who, fatal, projectile)
    GlobalsSetValue("rl_hits", GlobalsGetValue("rl_hits", "") .. string.format("%.4f~%s~%d~%d;", damage, desc or "", who or 0, projectile or 0))
end
'''
POST='''
local post,n,names,perks=OnWorldPostUpdate,0,{},0
local function add(t) local f=io.open("hits.txt","a"); f:write(t); f:close() end
function OnPausedChanged(a,b) add("PAUSED~"..n.."~"..tostring(a).."~"..tostring(b).."\\n") end
function OnWorldPostUpdate()
	n=n+1
	if n%10==0 then for _,e in ipairs(EntityGetWithTag("player_unit") or {}) do local k=0
		for _,c in ipairs(EntityGetAllChildren(e) or {}) do if EntityHasTag(c,"perk_entity") then k=k+1 end end
		if k~=perks then perks=k; if k>0 then add("PERKS~"..k.."\\n") end end end end
	for _,e in ipairs(EntityGetWithTag("enemy") or {}) do if not names[e] then names[e]=EntityGetFilename(e) or "?" end end
	for _,e in ipairs(EntityGetWithTag("player_unit") or {}) do names[e]="player" end
	local h=GlobalsGetValue("rl_hits","")
	if h~="" then GlobalsSetValue("rl_hits",""); local out={}
		for d,t,w,p in h:gmatch("([^~;]*)~([^~]*)~(%d+)~(%d+);") do out[#out+1]=n.."~"..d.."~"..t.."~"..((names[tonumber(w)] or (w=="0" and "-" or "unknown")):match("[^/]*$")).."~"..(p~="0" and 1 or 0).."\\n" end
		add(table.concat(out))
	end
	post()
end
'''
ADD='''\n	EntityAddComponent2(player_entity,"LuaComponent",{script_damage_received="mods/noita_rl/files/hits.lua",execute_every_n_frame=-1})'''
GUARD={"none":"","blast":'''
local before=OnWorldPreUpdate
function OnWorldPreUpdate()
	if before then before() end
	local p=EntityGetWithTag("player_unit")[1]
	for _,e in ipairs(EntityGetWithTag("projectile") or {}) do local c=EntityGetFirstComponentIncludingDisabled(e,"ProjectileComponent")
		if c and p and ComponentGetValue2(c,"mWhoShot")==p then ComponentSetValue2(c,"explosion_dont_damage_shooter",true) end end
end
'''}
for k,v in (("fire","fire"),("toxic","radioactive")): GUARD[k]='''
local before=OnWorldPreUpdate
function OnWorldPreUpdate()
	if before then before() end
	local p=EntityGetWithTag("player_unit")[1]; local d=p and EntityGetFirstComponentIncludingDisabled(p,"DamageModelComponent")
	if d then ComponentObjectSetValue2(d,"damage_multipliers","%s",0) end
end
'''%v
GUARD["all"]='''
local before=OnWorldPreUpdate
function OnWorldPreUpdate()
	if before then before() end
	local p=EntityGetWithTag("player_unit")[1]; local d=p and EntityGetFirstComponentIncludingDisabled(p,"DamageModelComponent")
	if d then
		for _,k in ipairs({"melee","projectile","explosion","electricity","fire","drill","slice","ice","physics_hit","radioactive","poison","overeating","curse","holy"}) do ComponentObjectSetValue2(d,"damage_multipliers",k,0) end
		ComponentSetValue2(d,"materials_damage",false); ComponentSetValue2(d,"air_needed",false)
	end
end
'''
class Retreat:
    def __init__(self): self.gone()
    def gone(self): self.side=0; self.flip=1; self.xs=[]
    def __call__(self,a,T):
        near=[z for z in T.shots if z.own and z.blast>=40 and (z.dx**2+z.dy**2)**.5<=90]
        if not near: self.gone(); return 0
        if RULE=="map":
            z=min(near,key=lambda z:z.dx**2+z.dy**2); step=way_out(T.terrain,z.dx+.15*z.vx,z.dy+.15*z.vy)
            if step and step!=(0,0): a[0]=0 if not step[0] else 2 if step[0]>0 else 1; a[1]=1 if step[1]<0 else 0
            return 1
        z=min(near,key=lambda z:z.dx**2+z.dy**2); ahead=z.dx+.3*z.vx
        if not self.side or abs(z.dx)>10: self.side=-1 if ahead>0 else 1
        self.xs.append(T.x)
        if len(self.xs)>=8 and abs(self.xs[-1]-self.xs[-8])<5: self.flip=-self.flip; self.xs=[]
        a[0]=2 if self.side*self.flip>0 else 1
        if RULE=="up": a[1]=1
        return 1
def way_out(terrain,bx,by):
    """cheapest way through open 8 px cells to one at least 80 px from the bomb, or else the farthest cell in reach: (cells right, cells down) of a point 3 steps along it"""
    import heapq
    far=lambda c:(((c[1]-16)*8+4-bx)**2+((c[0]-16)*8+4-by)**2)**.5
    solid=lambda c:not(0<=c[0]<32 and 0<=c[1]<32) or terrain[c[0]*32+c[1]]==2
    start=min((c for c in ((i,j) for i in range(12,20) for j in range(13,19)) if not solid(c)),key=lambda c:abs(c[0]-15)+abs(c[1]-15.5),default=None)
    if start is None: return None
    cost={start:0}; back={start:None}; heap=[(0,start)]; done=set(); goal=None
    while heap:
        d,c=heapq.heappop(heap)
        if c in done: continue
        done.add(c)
        if far(c)>=80: goal=c; break
        for i,j in((0,1),(0,-1),(1,0),(-1,0)):
            n=(c[0]+i,c[1]+j)
            if solid(n): continue
            e=d+1+(i<0)*.5+max(0,24-far(n))/6
            if e<cost.get(n,1e9): cost[n]=e; back[n]=c; heapq.heappush(heap,(e,n))
    c=goal or max(done,key=far); path=[]
    while c: path.append(c); c=back[c]
    path.reverse(); c=path[min(3,len(path)-1)]
    return c[1]-start[1],c[0]-start[0]
def first_save(run):
    while True:
        s=sorted(p for p in (Path(run)/"checkpoints").glob("step_00[4-9]*") if (p/"weights.pt").exists())
        if s: time.sleep(3); return s[0]
        time.sleep(15)
def play(j,jobs,q,holy):
    torch.set_num_threads(1); e=None
    try:
        d=Path(f"/scratch/mod{j}"); shutil.copytree("/repo/game/mod",d); (d/"files/hits.lua").write_text(HIT); i=d/"init.lua"; s=i.read_text(); k="	noita_editor_spawn(player_entity)"; assert k in s; i.write_text(s.replace(k,k+ADD)+POST+GUARD[SPARE])
        e=open_headless(Path("/game"),Path(f"/scratch/w{j}"),HeadlessEnvParams(world="mines",fast=True,stall_limit=900,**(dict(holy_every=1,heal=True,shop=True) if holy else {})),index=j); e.game._instance.mod_source=d; f=Path(e.game._instance.game)/"hits.txt"
        for run,wipe,count in jobs:
            ag=load_agent(first_save(run),e.observation_space,e.action_space); ag.knocked=KNOCK; ag.shuffled=ROUTER=="shuffled"
            for w in (range(FIRST+j-W,FIRST+count,4) if holy else range(FIRST+j,FIRST+count,W)):
                f.unlink(missing_ok=True); o,i=e.reset(seed=w); ag.start_episode(); T=i["telemetry"]; flee=Retreat(); fled=0; H=""; my=-1e9; k=0; kills=[]; fired={}; bag=0; hp=[]; ys=[]; bombs=[]; live=None; route=[]; H2=dict(heals=[],buys=[],loads=0,at={},out={})
                while True:
                    if wipe: ag.start_episode()
                    a=ag.act(o,explore=True,frozen=True); c=ag.controls.get(0)
                    if c is not None and (not route or route[-1][1]!=c): route.append((k,c))
                    if RULE: fled+=flee(a,T)
                    if a[4]: x=str(T.held_slot); fired[x]=fired.get(x,0)+1
                    was=T.own_kills; B=T; o,r,t,tr,i=e.step(a); T=i["telemetry"]; my=max(my,T.y); k+=1; bag=max(bag,sum(z==1 for z in T.quick_kinds))
                    if T.hp>B.hp+.2: H2["heals"].append((k,B.biome_id,round(B.hp,2),round(T.hp,2)))
                    if T.gold<B.gold: H2["buys"].append((k,B.gold-T.gold))
                    H2["loads"]+=int(a[5]==5 and T.bag<B.bag)
                    if T.biome_id==4 and T.y>1150:
                        z=str(int(T.y>2000)); H2["at"].setdefault(z,(round(T.hp,2),round(T.max_hp,2),T.gold)); H2["out"][z]=(round(T.hp,2),round(T.max_hp,2),T.gold)
                    own=[z for z in T.shots if z.own and z.blast>=40]
                    if own:
                        z=min(own,key=lambda z:z.fuse)
                        if live is None: live=[k,round(T.x),round(T.y),0,0,len(T.enemies) if hasattr(T,"enemies") else -1]
                        live[3:5]=[z.fuse,round((z.dx**2+z.dy**2)**.5)]
                    elif live: bombs.append(live+[round(T.x),round(T.y),round(B.hp-T.hp,2)]); live=None
                    if T.own_kills>was: kills.append((k,T.own_kills-was))
                    if k%25==0 or t or tr:
                        hp.append(round(T.hp,2)); ys.append(round(T.y))
                        if f.exists(): H=f.read_text() or H
                    if t or tr: break
                q.put(dict(knock=sorted(KNOCK),router=ROUTER,route=route,rule=RULE,fled=fled,holy=holy,hm=H2,spare=SPARE,ys=ys,bombs=bombs,run=Path(run).name,wipe=wipe,world=w,maxy=my,n=k,reason=i["reason"],kills=kills,dmg=T.own_damage,fired=fired,bag=bag,gold=T.gold,hp=hp,hits=H.splitlines()))
    except Exception as x: q.put(dict(err=repr(x)))
    finally:
        if e: e.close()
        q.put(None)
if __name__=="__main__":
    jobs=[]
    for a in sys.argv[2].split(","):
        r=a.removesuffix("+nomem"); jobs.append((r,False,N)); 
        if r!=a: jobs.append((r,True,24))
    c=get_context("spawn"); q=c.Queue(); left=W
    [c.Process(target=play,args=(j,jobs,q,False)).start() for j in range(W)]
    with open(sys.argv[1],"w") as f:
        while left:
            r=q.get()
            if r is None: left-=1
            else: f.write(json.dumps(r,default=float)+"\n"); f.flush()
    print("DONE")
