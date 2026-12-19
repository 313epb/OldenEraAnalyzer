"""Read adventure landmarks from the current local game, keeping only explored cells."""
import json, struct, time
from pathlib import Path
from oe_log import q, name, read, meta, regions, pid
from terrain import masks,footprint
from guard_log import GuardLog

def array(ptr,fmt='i'):
    n=struct.unpack('<i',read(ptr+24,4))[0]
    if not 0<=n<=1000000:raise ValueError('array length')
    spec=f'<{n}{fmt}'
    return struct.unpack(spec,read(ptr+32,struct.calcsize(spec)))

def locate(d,w,h,cache):
    from adventure import integer,items,matches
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
    blocks=[(a,s) for a,s,k,p in regions() if k==131072 and p==4]
    pattern=struct.pack('<QQ',ptr(b'MapData'),ptr(b'Hex.Map'))
    for ref in matches(pattern,sorted(blocks,key=lambda x:abs(x[1]-268435456))):
        for x in matches(struct.pack('<Q',ref-16),sorted(blocks,key=lambda t:(t[1]!=16777216,abs(t[0]-d)))):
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
        self.by_node={}
        self.obstacles=set()
        self.blocked=set()
        config=masks()
        for group in array(q(x+128),'Q'):
            sid=string(q(group+16))
            nodes=array(q(group+32))
            entry=config.get(sid)
            if entry and entry[0]:
                for node in nodes:
                    if 0<=node<w*h:
                        tiles=footprint(node,w,h,entry[1])
                        self.obstacles.update(tiles)
                continue
            for oid,node in zip(array(q(group+24)),nodes):
                if oid in refs and 0<=node<w*h:
                    self.by_node.setdefault(node,[]).append((oid,sid,refs[oid]))
        self.features={}
        self.paths=set()
        self.pending={}
        self.scanned=set()

    def update(self,seen,stamp):
        from adventure import integer,items
        changed=False
        for n in seen-self.scanned:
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
                self.features[oid]=[n,sid,amount,None]
                self.pending[oid]=p
                changed=True
        self.scanned.update(seen)
        for oid,p in list(self.pending.items()):
            if read(p+32,1)==b'\1':
                self.features[oid][3]=stamp
                del self.pending[oid]
                changed=True
        return changed

    def save(self,path,partial=False,guards=None):
        target=path.with_suffix('.map.json')
        tmp=target.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(roads=sorted(self.paths),objects=list(self.features.values()),
                                       blocked=sorted(self.blocked),
                                       guards=guards,
                                       partial=partial),separators=(',',':')),encoding='utf8')
        tmp.replace(target)

def track(d,path,state,latest,stop,journal):
    try:
        atlas=Atlas(d,state['w'],state['h'],path.parent)
        guards=GuardLog()
        prev=None
        while not stop.is_set():
            seen,stamp=latest[0]
            if stamp!=prev:
                if guards.update(d,seen,stamp):
                    journal.update_guards(guards.active,stamp)
                if atlas.update(seen,stamp) or prev is None:
                    atlas.save(path)
                prev=stamp
            stop.wait(.12)
    except (ValueError,IndexError,struct.error,OSError) as exc:
        (path.parent.parent/'map-error.txt').write_text(str(exc),encoding='utf8')
