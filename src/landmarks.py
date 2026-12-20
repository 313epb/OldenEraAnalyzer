"""Read adventure landmarks from the current local game, keeping only explored cells."""
import json, struct, time
from pathlib import Path
from oe_log import q, name, read, meta, heap_regions, pid
from terrain import masks,footprint
from guard_log import GuardLog

def array(ptr,fmt='i'):
    n=struct.unpack('<i',read(ptr+24,4))[0]
    if not 0<=n<=1000000:raise ValueError('array length')
    spec=f'<{n}{fmt}'
    return struct.unpack(spec,read(ptr+32,struct.calcsize(spec)))

def locate(d,w,h,cache):
    from adventure import integer,items,matches,heap_priority,class_priority
    roots=sorted(integer(p+24) for p in items(q(q(d+56)+16)))
    def valid(x):
        return (name(q(x))=='MapData' and (integer(x+64),integer(x+68))==(w,h)
                and sorted(integer(p+24) for p in array(q(x+176),'Q'))==roots)
    try:
        proc,ptr=json.loads(cache.read_bytes())
        if pid==proc and valid(ptr):return ptr
    except (OSError,ValueError,TypeError,struct.error):pass
    m=meta()
    off,size=struct.unpack('<II',read(m+24,8))
    data=read(m+off,size)
    def ptr(key):return m+off+data.index(b'\0'+key+b'\0')+1
    ranges=list(heap_regions())
    classes=[(a,s) for a,s,_ in sorted(ranges,key=class_priority)]
    blocks=[(a,s) for a,s,_ in sorted(ranges,key=lambda t:(heap_priority(t[2]),abs(t[0]-d)))]
    pattern=struct.pack('<QQ',ptr(b'MapData'),ptr(b'Hex.Map'))
    for ref in matches(pattern,classes):
        for x in matches(struct.pack('<Q',ref-16),blocks):
            if valid(x):
                cache.write_text(json.dumps([pid,x]))
                return x
    raise ValueError('no matching map')

class Atlas:
    def __init__(self,d,w,h,folder):
        from adventure import integer,items,string
        x=locate(d,w,h,folder.parent/'map-session.json')
        self.roads=read(q(x+96)+32,w*h)
        objects=q(d+16)
        refs={integer(p+16):p for i in range(16,272,8)
              for p in items(q(objects+i),limit=20000) if p}
        from terrain import site_shape,is_rock
        self.heights={}
        self.ramps=set()
        self.rocks=set()
        self.rock_tiles=set()
        self.elevations=read(q(x+80)+32,w*h)
        self.slopes=read(q(x+88)+32,w*h)
        self.by_node={}
        self.mirrored=set()
        self.flipped_ids=set()
        self.obstacles=set()
        self.blocked=set()
        config=masks()
        for group in array(q(x+128),'Q'):
            sid=string(q(group+16))
            nodes=array(q(group+32))
            entry=config.get(sid)
            flags=array(q(group+40),'B') if q(group+40) else ()
            if entry and entry[0]:
                for j,node in enumerate(nodes):
                    if 0<=node<w*h:
                        shape=site_shape(sid,j<len(flags) and flags[j]==10)
                        tiles=footprint(node,w,h,shape[0])
                        if is_rock(sid):self.rock_tiles.update(tiles)
                        self.obstacles.update(tiles)
                continue
            ids=array(q(group+24))
            if site_shape(sid):
                self.flipped_ids.update(oid for oid,flag in zip(ids,flags) if flag==10)
            for oid,node in zip(ids,nodes):
                if oid in refs and 0<=node<w*h:
                    self.by_node.setdefault(node,[]).append((oid,sid,refs[oid]))
        self.features={}
        self.paths=set()
        self.pending={}
        self.bank_candidates={}
        self.visit_candidates={}
        self.hire_candidates={}
        self.stock={}
        self.visits={}
        self.bank_sizes={}
        self.scanned=set()

    def update(self,seen,stamp):
        from adventure import integer,items
        changed=False
        for n in seen-self.scanned:
            if hasattr(self,'heights') and 0<=n<len(self.elevations):
                if self.elevations[n]:
                    self.heights[n]=self.elevations[n]
                    changed=True
                if self.slopes[n]:
                    self.ramps.add(n)
                    changed=True
                if n in self.rock_tiles:self.rocks.add(n)
            if n<len(self.roads) and self.roads[n]:
                self.paths.add(n)
                changed=True
            elif n in self.obstacles:
                self.blocked.add(n)
                changed=True
            for oid,sid,p in self.by_node.get(n,()):
                if read(p+32,1)!=b'\0':continue
                amount=None
                if sid.startswith('resource_') and name(q(p))=='ObjRes':
                    amounts=items(q(p+104))
                    if len(amounts)==1:amount=integer(amounts[0]+24)
                if oid in self.flipped_ids:self.mirrored.add(n)
                self.features[oid]=[n,sid,amount,None]
                self.pending[oid]=p
                if sid.startswith('barracks_') and name(q(p)) in ('ObjHire','ObjHireWithGrownGuard'):
                    from banks import mark
                    self.hire_candidates[mark(n,sid)]=p
                if name(q(p))=='ObjEventBank':
                    from banks import variants,mark
                    self.visit_candidates[mark(n,sid)]=p
                    if sid.removeprefix('custom_') in variants():
                        self.bank_candidates[mark(n,sid)]=p
                changed=True
        self.scanned.update(seen)
        for oid,p in list(self.pending.items()):
            if read(p+32,1)==b'\1':
                self.features[oid][3]=stamp
                del self.pending[oid]
                changed=True
        return changed

    def check_visits(self,side,stamp,initial=False):
        from banks import visited_empty,hire_count
        changed=False
        for key,p in self.hire_candidates.items():
            try:amount=hire_count(p,side)
            except (ValueError,IndexError,struct.error,OSError):continue
            history=self.stock.get(key,[])
            if amount!=(history[-1][1] if history else None):
                self.stock.setdefault(key,[]).append([stamp,amount])
                changed=True
        for key,p in tuple(self.visit_candidates.items()):
            if key not in self.visits:
                try:
                    if not visited_empty(p,side):continue
                except (ValueError,IndexError,struct.error,OSError):continue
                self.visits[key]=0 if initial else stamp
                changed=True
            del self.visit_candidates[key]
        return changed

    def inspect_banks(self,side):
        from banks import inspect_bank
        for key,p in tuple(self.bank_candidates.items()):
            try:value=inspect_bank(p,side)
            except (OSError,ValueError,struct.error,IndexError):continue
            if value is not None:
                self.bank_sizes={**self.bank_sizes,key:value}
                del self.bank_candidates[key]

    def save(self,path,partial=False,guards=None):
        target=path.with_suffix('.map.json')
        tmp=target.with_suffix('.tmp')
        from scout_journal import compact_line,MAP_FIELDS
        tmp.write_text(compact_line(dict(roads=sorted(self.paths),objects=list(self.features.values()),
                                       blocked=sorted(self.blocked),mirrored=sorted(getattr(self,'mirrored',())),
                                       oriented=True,rocks=sorted(getattr(self,'rocks',())),
                                       heights=getattr(self,'heights',{}),ramps=sorted(getattr(self,'ramps',())),
                                       guards=guards,stock=getattr(self,'stock',{}),visits=getattr(self,'visits',{}),
                                       partial=partial),MAP_FIELDS),encoding='utf8')
        tmp.replace(target)

def track(d,path,state,latest,stop,journal):
    try:
        from fairplay import require_play
        from adventure import integer
        require_play(d)
        from fairplay import player_index
        side=player_index(q(d+32))
        atlas=Atlas(d,state['w'],state['h'],path.parent)
        atlas.bank_sizes=latest[1]
        previous_map=path.with_suffix('.map.json')
        saved_objects=[]
        if previous_map.exists():
            from scout_journal import unpack_payload
            previous=unpack_payload(json.loads(previous_map.read_bytes()))
            saved_objects=previous.get('objects',[])
            atlas.visits=previous.get('visits',{})
            atlas.stock=previous.get('stock',{})
        guards=GuardLog()
        prev=None
        pending=False
        retry_at=0
        while not stop.is_set():
            require_play(d)
            seen,stamp=latest[0]
            if stamp!=prev:
                if guards.update(d,seen,stamp):
                    require_play(d)
                    journal.update_guards(guards.active,stamp)
                changed=atlas.update(seen,stamp)
                if atlas.check_visits(side,stamp,prev is None) or changed or prev is None:
                    require_play(d)
                    if saved_objects:
                        present={(obj[0],obj[1]) for obj in atlas.features.values()}
                        for i,obj in enumerate(saved_objects):
                            if obj[0] in seen and (obj[0],obj[1]) not in present:
                                if obj[3] is None:obj[3]=stamp
                                atlas.features[('saved',i)]=obj
                        saved_objects=[]
                    pending=True
                prev=stamp
            if pending and time.monotonic()>=retry_at:
                require_play(d)
                try:
                    atlas.save(path)
                except PermissionError:
                    # Windows readers can briefly deny atomic replacement. Keep
                    # collecting discoveries and retry even if the hero stands still.
                    retry_at=time.monotonic()+.2
                else:
                    pending=False
            atlas.inspect_banks(side)
            latest[1]=atlas.bank_sizes
            stop.wait(.12)
    except (ValueError,IndexError,struct.error,OSError) as exc:
        (path.parent.parent/'map-error.txt').write_text(str(exc),encoding='utf8')
