from app_paths import DATA, APP
"""Read the local player's adventure state. Run in a separate capture process."""
import json, struct, time, threading
from landmarks import track
from scout_journal import Journal,encode,resume_snapshot,same_snapshot
from pathlib import Path
from oe_log import read,q,name,meta,heap_regions,pid
from campaigns import Monitor
from fairplay import player_index,network_owner

ROOT=DATA/'outputs'/'scouting'

def integer(p):
    return struct.unpack('<i',read(p,4))[0]

def check(ok):
    if not ok: raise ValueError('incomplete snapshot')

def string(p):
    n=integer(p+16)
    check(0<=n<=256)
    return read(p+20,2*n).decode('utf-16le')

def items(p,kind='Q',limit=1024):
    array,n=struct.unpack('<Qi',read(p+16,12))
    check(0<=n<=limit)
    fmt='<'+str(n)+kind
    return struct.unpack(fmt,read(array+32,struct.calcsize(fmt)))

def heap_priority(size):
    # Unity pools can include extra pages for allocator metadata.
    return abs(size - (16 << 20)) > 65536

def class_priority(region):
    # The class arena can itself be one fragment of a larger reservation.
    return min(abs(n-(256<<20)) for n in region[1:])

def matches(pattern,blocks,*,startup=False):
    # Yield between batches even when the heap consists of many small regions.
    budget=0
    for base,size in blocks:
        for i in range(0,size,1048576):
            if budget >= (64 << 20 if startup else 4 << 20):
                # Yield the startup worker without waiting a Windows timer tick.
                time.sleep(0 if startup else .006)
                budget=0
            count=min(1048576,size-i)
            budget+=count
            # Aligned signatures can straddle two chunks.
            buf=read(base+i,min(count+len(pattern)-8,size-i))
            pos=buf.find(pattern)
            while pos>=0:
                if pos%8==0: yield base+i+pos
                pos=buf.find(pattern,pos+1)

def valid(d):
    return (name(q(d))=='Data' and name(q(q(d+32)))=='DataSides'
            and name(q(q(d+40)))=='DataHeroes' and name(q(q(d+184)))=='StartInfo'
            and integer(q(d+184)+16)==(1 if network_owner() is not None else 0))

def game_seed(d):
    settings=q(q(d+184)+88)
    check(name(q(settings))=='GameStartInfo')
    return str(integer(settings+16))

def clock_value(d):
    timer=q(d+168)
    if name(q(timer))!='TimeTracerData':return None
    return struct.unpack('<f',read(timer+16,4))[0]

def running_world(d):
    # During a network rematch Unity reuses StartInfo, even for discarded worlds.
    # Their session clocks stop, whereas the new world continues ticking.
    before=clock_value(d)
    if before is None:return False
    for wait in (.06,.12,.22):
        time.sleep(wait)
        after=clock_value(d)
        if after is None:return False
        if after>before:return True
    return False

def find(day,seed=None,*,preparing=False,hint=None,match_start=None):
    cache=ROOT.parent/'adventure-session.json'
    net=network_owner() is not None
    def current(d,confirmed=False):
        from fairplay import allowed
        if not valid(d) or (day and integer(d+152)!=day) or (seed and game_seed(d)!=seed):return False
        if not net:return True
        return allowed(d) and (confirmed or running_world(d))
    def remember(d):
        entry=dict(pid=pid,address=d)
        if net:entry.update(match_start=match_start,owner=network_owner(),seed=seed,map_id=integer(d+232))
        try:cache.write_text(json.dumps(entry),encoding='utf8')
        except OSError:pass
        return d
    try:
        if hint and current(hint):
            from fairplay import allowed
            if allowed(hint):return remember(hint)
        saved=json.loads(cache.read_bytes())
        if saved['pid']==pid:
            addr=saved['address']
            # A battle may pause the world clock. Only reuse a verified binding
            # from this exact match, never a PID/seed pair from a previous map.
            confirmed=(net and match_start is not None and saved.get('match_start')==match_start
                       and saved.get('owner')==network_owner() and saved.get('seed')==seed
                       and saved.get('map_id')==integer(addr+232))
            if current(addr,confirmed):
                return remember(addr) if net and not confirmed else addr
    except (OSError,ValueError,TypeError,KeyError,struct.error):pass
    m=meta()
    if not m:return
    off,size=struct.unpack('<II',read(m+24,8))
    data=read(m+off,size)
    def ptr(key):return m+off+data.index(b'\0'+key+b'\0')+1
    pattern=struct.pack('<QQ',ptr(b'Data'),ptr(b'Hex.Session.Data'))
    ranges=list(heap_regions())
    classes=[(a,n) for a,n,size in sorted(ranges,key=class_priority)
             if not preparing or class_priority((a,n,size))<=65536]
    blocks=[(a,n) for a,n,size in sorted(ranges,key=lambda r:(heap_priority(r[2]),-r[0]))
            if not preparing or not heap_priority(size)]
    for ref in matches(pattern,classes,startup=True):
        cls=ref-16
        if name(cls)!='Data':continue
        for d in matches(struct.pack('<Q',cls),blocks,startup=True):
            try:
                if not current(d):continue
            except (OSError,ValueError,struct.error):
                continue
            if preparing:return d
            return remember(d)

def zone(d,seen):
    areas=[set(items(q(a+32),'i',1000000)) for a in items(q(q(d+56)+16))]
    return sorted(max(areas,key=lambda a:len(a & seen),default=seen))

from equipment import equipment,hero_skills
_gear={}
def worn(d,hero,preset,xp,active):
    now=time.monotonic()
    cached=_gear.get(hero)
    key=(d,preset,xp,active)
    if not cached or cached[0]!=key or now-cached[1]>.15:
        if active or not cached or cached[0]!=key or now-cached[3]>.6:
            skills,stamp=hero_skills(hero),now
        else:
            skills,stamp=cached[2][1],cached[3]
        _gear[hero]=(key,now,(equipment(d,hero),skills,spell_list(hero)),stamp)
    return _gear[hero][2]

def spell_list(hero):
    try:
        container=q(hero+176)
        check(name(q(container))=='HeroMagics')
        spells=[]
        for entry in items(q(container+16),limit=512):
            check(name(q(entry))=='MagicData')
            sid,level,learned=struct.unpack('<Qi?',read(entry+16,13))
            spells.append([string(sid),level,learned])
        return spells
    except (OSError,ValueError,struct.error,IndexError):
        return None

def map_magic(hero):
    world=[]
    used={}
    for magic in items(q(q(hero+224)+16),limit=128):
        sid,count,day=struct.unpack('<Qii',read(magic+16,16))
        key=string(sid)
        world.append(key)
        if count>0 and day>0:
            used[key]=[count,day]
    return used,world

def side_laws(side):
    try:
        table=q(side+96)
        if name(q(table))!='DataFractionLaws':return None
        levels={}
        for law in items(q(table+24),limit=128):
            level,applied=struct.unpack('<iB',read(law+32,5))
            if level>0 and applied:
                if name(q(law))!='DataFractionLaw':return None
                sid=string(q(law+16))
                if not sid.startswith('fraction_law_'):return None
                levels[sid]=level
        return dict(levels=levels,spent=integer(table+32))
    except (ValueError,struct.error,OSError):return None

def battle_laws(world):
    from fairplay import require_play
    require_play(world)
    sides=q(world+32)
    return side_laws(q(q(sides+32)+32+8*player_index(sides)))

_hero_managers={}

def locate_hero_manager(d):
    # Find the calculated hero roster off the capture thread. Never enumerate
    # other players' heroes: resolve entries only by our verified roster IDs.
    blocks=[(base,size) for base,size,extent in heap_regions() if not heap_priority(extent)]
    for ref in matches(struct.pack('<Q',d),sorted(blocks,reverse=True),startup=True):
        manager=ref-32
        if name(q(manager))!='efg' or q(manager+32)!=d:continue
        roster=q(manager+104)
        if name(q(q(q(roster+16)+16)))!='Hero[]':continue
        _hero_managers[d]=manager
        return

def hero_stats(d,i,hero):
    manager=_hero_managers.get(d)
    if not manager:return None
    try:
        if q(manager+32)!=d:return None
        roster=q(q(manager+104)+16)
        if not 0<=i<integer(roster+24):return None
        logic=q(q(roster+16)+32+8*i)
        if q(logic+16)!=hero or q(logic+192)!=manager:return None
        stat=q(logic+168)
        if name(q(stat))!='HeroStat':return None
        values=struct.unpack('<6i',read(stat+16,24))
        return dict(zip(('attack','defence','power','knowledge','luck','morale'),values))
    except (OSError,ValueError,struct.error):return None

def snapshot(d):
    from fairplay import require_play
    require_play(d)
    check(valid(d))
    sides=q(d+32)
    idx=player_index(sides)
    check(0<=idx<integer(q(sides+32)+24))
    side=q(q(sides+32)+32+8*idx)
    check(name(q(side))=='Side')
    fog=q(side+64)
    array,w,h=struct.unpack('<Qii',read(fog+16,16))
    check(0<w*h<=1000000 and integer(array+24)==w*h)
    mask=read(array+32,w*h)
    check(len(mask)==w*h and mask.count(1)>0)
    roster=items(q(q(d+40)+24))
    heroes={}
    hero_type=None
    active=integer(side+280)
    for i in items(q(q(side+112)+16),'i'):
        check(0<=i<len(roster))
        hero=roster[i]
        if network_owner() is not None:check(integer(hero+20)==idx)
        # Read all fields of a hero together to avoid mixing two moves.
        cls,owner,node,sid,mp,xp,mana,party=struct.unpack('<Q12xii12xQ40xi4xii16xQ',read(hero,128))
        if hero_type is None:
            check(name(cls)=='Hero')
            hero_type=cls
        check(cls==hero_type and owner==idx)
        if node<0:continue
        check(node<w*h)
        army={}
        for unit in items(q(party+16)):
            unit_sid,count=struct.unpack('<Qi',read(unit+16,12))
            key=string(unit_sid)
            army[key]=army.get(key,0)+count
        preset=integer(q(hero+248)+16)
        check(0<=preset<3)
        gear,skills,spells=worn(d,hero,preset,xp,i==active)
        check(preset==integer(q(hero+248)+16))
        used,world=map_magic(hero)
        heroes[str(i)]=dict(sid=string(sid),stats=hero_stats(d,i,hero),node=node,mp=mp,xp=xp,mana=mana,army=army,equipment=gear,preset=preset,skills=skills,magic=used,world_spells=world,spells=spells)
    resources=struct.unpack('<7Q',read(q(side+48)+16,56))
    res={key:integer(p+24) for key,p in zip(
        ('gold','wood','ore','gemstones','crystals','mercury','dust'),resources)}
    return dict(day=integer(d+152),w=w,h=h,heroes=heroes,res=res,laws=side_laws(side),
                active=str(active),battle=bool(read(side+300,1)[0])),mask

def capture(resume=None):
    import game_process
    lease=game_process.claim_recorder(pid,'adventure')
    if lease is None:raise SystemExit(25)
    try:record_session(resume)
    finally:game_process.kernel.CloseHandle(lease)

def prepare_local(monitor,s):
    # No snapshot, journal or cache writes until the normal recording gate opens.
    seed,generation=s.seed,s.generation
    hint=None
    attempts=0
    retry=time.monotonic()+2
    while monitor.session is s and s.generation==generation and s.seed==seed and s.local and not s.network:
        if s.can_record():return True,hint
        if not s.can_prepare_local():break
        if not hint and attempts<3 and time.monotonic()>=retry:
            attempts+=1
            try:hint=find(None,seed,preparing=True)
            except (OSError,ValueError,struct.error):pass
            retry=time.monotonic()+1
        else:
            time.sleep(.01 if s.ready else .08)
        monitor.read()
    return False,None

def record_session(resume=None):
    ROOT.mkdir(parents=True,exist_ok=True)
    monitor=Monitor()
    monitor.read()
    s=monitor.session
    if not s:return
    hint=None
    if not s.can_record():
        if not s.can_prepare_local():return
        ready,hint=prepare_local(monitor,s)
        if not ready:return
    from fairplay import bind_session
    bind_session(s)
    owner=network_owner()
    seed=s.seed
    generation=s.generation
    if owner is not None:
        d=find(s.day,seed,match_start=s.ready_at)
    else:d=find(s.day,seed,hint=hint) if hint else find(s.day,seed)
    from fairplay import require_play
    if not d and owner is not None:raise SystemExit(24)
    require_play(d)
    path=ROOT/(time.strftime('%Y%m%d-%H%M%S')+f'-{time.time_ns()%1000000000:09}.jsonl')
    latest=[None,{}]
    stop=threading.Event()
    last=None
    seen=set()
    errors=0
    next_check=0
    fast_until=0
    mode='x'
    restored=None
    if owner is not None:
        from scout_journal import match_path,recover_turn,DisjointMap
        candidate=match_path(ROOT,s)
        if candidate:
            try:
                state,mask=snapshot(d)
                visible={i for i,v in enumerate(mask) if v}
                restored=recover_turn(candidate,s,state,visible,report_disjoint=True)
                if not restored:raise SystemExit(26)
            except DisjointMap:
                # A stale world previously received this match header. Never append to it.
                if not state['day'] or state['day']!=s.day or game_seed(d)!=seed or not running_world(d):
                    raise SystemExit(26)
            except (OSError,ValueError,KeyError,IndexError,TypeError,struct.error):
                raise SystemExit(26)
            if restored:
                path=candidate
                mode='a'
                saved,seen,guards=restored
                latest[1]=saved['banks']
                last=saved,mask if visible==seen else None
    if owner is None and resume and Path(resume).name==resume and resume.endswith('.jsonl'):
        candidate=ROOT/resume
        try:
            state,mask=snapshot(d)
            explored={i for i,v in enumerate(mask) if v}
            from scout_journal import recover_turn
            restored=recover_turn(candidate,s,state,explored,local_seed=seed) if seed is not None else None
            if restored:
                saved,seen,guards=restored
                latest[1]=saved['banks']
                last=saved,mask
                path=candidate
                mode='a'
                seen=explored
        except (OSError,ValueError,KeyError,IndexError,struct.error):pass
    require_play(d)
    threading.Thread(target=locate_hero_manager,args=(d,),daemon=True).start()
    with path.open(mode,encoding='utf8',newline='\n') as out:
        journal=Journal(out)
        tracking=False
        if restored:journal.restore_guards(guards)
        while True:
            if time.monotonic()>=next_check:
                monitor.read()
                if monitor.session!=s or not s.can_record() or (s.side if s.network else None)!=owner or seed!=s.seed or s.generation!=generation:return
                next_check=time.monotonic()+.35
            try:
                state,mask=snapshot(d)
                if seed and game_seed(d)!=seed:return
                # Day zero still contains map-generation placeholders.
                if state['day']==0:
                    time.sleep(.10)
                    continue
                if s.day and state['day']!=s.day:
                    errors+=1
                    if errors>=20:return
                    time.sleep(.15)
                    continue
                errors=0
            except (ValueError,struct.error,IndexError):
                errors+=1
                if errors>=20:return
                time.sleep(.15)
                continue
            state['banks']=latest[1]
            if last and d not in _hero_managers and same_snapshot(last[0],state):
                state['heroes']=last[0]['heroes']
            if last!=(state,mask):
                require_play(d)
                fast_until=time.monotonic()+1.5
                now=seen if last and mask==last[1] else {i for i,v in enumerate(mask) if v}
                if seen-now or (last and state['day']<last[0]['day']):return
                extra={}
                if not last and mode!='a':
                    extra=dict(zone=zone(d,now) if owner is None else sorted(now),
                               title=s.recording_title(),seed=seed,**s.player)
                    if owner is not None:extra.update(multiplayer=True,owner=owner,match_start=s.ready_at)
                stamp=time.time()
                row=dict(**state,**extra,new=sorted(now-seen),time=stamp)
                event=encode(row,last[0] if last else None)
                require_play(d)
                journal.write(event)
                latest[0]=(now,stamp)
                last=state,mask
                seen=now
            if not tracking:
                if latest[0] is None:latest[0]=(seen,time.time())
                threading.Thread(target=track,args=(d,path,state,latest,stop,journal),daemon=True).start()
                tracking=True
                if owner is None and not state['battle']:
                    def warm():
                        from direct import warm_battle_ui
                        warm_battle_ui()
                    threading.Thread(target=warm,daemon=True).start()
                if owner is not None:
                    import os
                    marker=ROOT.parent/'active-adventure.txt'
                    marker.write_text(f'{os.getpid()} {path.name}',encoding='utf8')
            time.sleep(.08 if state['battle'] else .008 if time.monotonic()<fast_until else .024)

if __name__=='__main__':
    import sys
    capture(sys.argv[1] if len(sys.argv)==2 else None)
