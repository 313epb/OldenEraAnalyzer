"""Archive index for local recordings. Trash only affects the logger."""
import json
from scout_journal import unpack_payload
from datetime import datetime
from factions import faction,hero_faction

def battle_in_day(start,lo,hi,pending):
    # The last map frame can mark combat before ModeBattle.Activate.
    return start is not None and lo<=start<=hi+(30 if pending else 0)

class Library:
    def __init__(self,root):
        self.root=root
        self.file=root/'trash.json'
        self.index={}
        self.trash=json.loads(self.file.read_bytes()) if self.file.exists() else []

    def update(self,paths):
        for p in set(self.index)-set(paths):del self.index[p]
        for p in paths:
            st=p.stat()
            stamp=st.st_size,st.st_mtime_ns,st.st_ino
            old=self.index.get(p)
            if old and old['stamp']==stamp:continue
            if old and stamp[0]>old['stamp'][0] and stamp[2]==old['stamp'][2]:
                info=old
            else:
                info=dict(days=set(),offset=0,intervals={})
            with p.open('rb') as f:
                f.seek(info['offset'])
                for line in f:
                    if not line.endswith(b'\n'):break
                    try:r=json.loads(line)
                    except ValueError:break
                    if 'guards' in r or ('_z1' in r and 'day' not in r):
                        info['offset']+=len(line)
                        continue
                    if not info['days']:
                        unpack_payload(r)
                        info['game']=(r['title'],str(r.get('seed') or p.stem))
                        info['time']=datetime.fromtimestamp(r['time']).strftime('%d.%m  %H:%M:%S')
                        info['owner']=r.get('owner')
                        info['faction']=faction(r.get('fractionSid'))
                        hero=r.get('heroSid')
                        if not hero and r['day']<=1 and len(r.get('heroes',{}))==1:
                            hero=next(iter(r['heroes'].values())).get('sid')
                        info['hero']=hero
                    info['days'].add(r['day'])
                    info['last_day']=r['day']
                    info['pending_battle']=r.get('battle',info.get('pending_battle',False))
                    info['intervals'].setdefault(r['day'],[r['time'],r['time']])[1]=r['time']
                    info['offset']+=len(line)
            if info['days']:
                info['stamp']=stamp
                self.index[p]=info
            else:self.index.pop(p,None)
        hidden={(name,n) for item in self.trash for name,n in item['rows']}
        return [(p,self.index[p]['game'],self.index[p]['time'],tuple(days))
                for p in paths if p in self.index and
                (days:=[n for n in sorted(self.index[p]['days']) if n>0 and (p.name,n) not in hidden])]

    def game_info(self,game,entries):
        sessions=[v for v in self.index.values() if v['game']==game]
        battles=[m for _,m in entries if (m.get('title'),str(m.get('seed')))==game]
        options={v['faction'] for v in sessions}|{faction(m.get('fractionSid')) for m in battles}
        options.discard(None)
        heroes={v['hero'] for v in sessions}|{m.get('heroSid') for m in battles}
        heroes.discard(None)
        hero=next(iter(heroes)) if len(heroes)==1 else None
        if not options:options={hero_faction(h) for h in heroes}-{None}
        return (next(iter(options)) if len(options)==1 else None),hero

    def commit(self,items):
        tmp=self.file.with_suffix('.tmp')
        tmp.write_text(json.dumps(items,ensure_ascii=False),encoding='utf8')
        tmp.replace(self.file)
        self.trash=items

    def discard(self,title,rows):
        self.commit(self.trash+[dict(title=title,rows=[[p.name,n] for p,n in rows])])

    def restore(self,index):
        self.commit(self.trash[:index]+self.trash[index+1:])
