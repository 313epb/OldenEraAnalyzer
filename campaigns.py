from app_paths import DATA, APP
"""Session lifecycle and explicitly attributed personal map interactions."""
import json,re,datetime as dt
import os
from pathlib import Path
from functools import lru_cache
LOGS=Path.home()/'AppData/LocalLow/Unfrozen/HeroesOldenEra/Logs/General'
INDEX=DATA/'outputs'/'session-index'
PREFIXES=(b'play: ',b'title: ',b'mySides:',b'sides:')
class Session:
    def __init__(self,file):
        self.file=file
        self.date=dt.datetime.strptime(file.name[:8],'%d.%m.%y').date()
        self.prev=''
        self.offset=0
        self.history=[]
        self.generation=0
        self.loading=False
        self.clear()
    def clear(self):
        self.battle_ticket=None
        self.points=[]
        self.net_mode=self.ready=self.normal=False
        self.ready_at=None
        self.pending_point=0
        self.point_stamp=None
        self.point_file=None
        self.written=0
        self.local=False
        self.network=False
        self.title='Карта'
        self.side=None
        self.player={}
        self.seed=None
        self.day=None
        self.active=None
    def feed(self,line):
        stamp=re.match(r'^\[(\d\d:\d\d:\d\d\.\d+)\]',line)
        if stamp:
            now=stamp[1]
            if self.prev.startswith('23:') and now.startswith('00:'):
                self.date+=dt.timedelta(days=1)
            self.prev=now
        if '[Config] StartInfo:' in line:
            self.generation+=1
            self.clear()
        if '[GameLoading] Start loading' in line:
            self.clear()
            self.loading=True
            self.day=None
            self.generation+=1
        if '[GameLoading] All players ready' in line:
            self.loading=False
            self.ready=True
            if stamp and self.ready_at is None:
                self.ready_at=dt.datetime.fromisoformat(self.date.isoformat()+"T"+self.prev).timestamp()
        if line.startswith('showLastDayMode:'):
            self.normal=line=='showLastDayMode: False'
        if line.startswith('play: '):
            self.net_mode=line=='play: Net'
            if line.strip()!='play: Local':self.network=True
            self.local=not self.network
            if self.network:self.active=None
        if line.startswith('title: '):self.title=line[7:].strip() or 'Карта'
        if line.startswith('mySides:'):
            match=re.fullmatch(r'mySides:\s*\[\s*(\d+)\s*\]',line.strip())
            if self.network and self.side is not None and (not match or int(match[1])!=self.side):
                self.active=self.battle_ticket=None
                self.normal=False
                self.points.clear()
                self.point_file=None
                self.written=0
            self.side=int(match[1]) if match else None
            self.player={}
            if not match:
                self.network=True
                self.local=False
                self.active=None
        if line.startswith('sides:'):
            sides=re.findall(r'\{([^{}]*)\}',line)
            players=[s for s in sides if 'eType: Player,' in s]
            if len(players)>1:
                self.network=True
                self.local=False
                self.active=None
            side=next(iter(players)) if self.local and len(players)==1 else ''
            if self.side is not None and self.side<len(sides):
                side=sides[self.side]
            fields=dict(re.findall(r'(fractionSid|heroSid):\s*([\w-]+)',side))
            self.player={k:v for k,v in fields.items() if v.lower() not in ('null','random','none')}
        seed=re.search(r'settings:.*?RandomSeed: (-?\d+)',line)
        if seed:self.seed=seed[1]
        day=re.search(r'Start new day: (\d+)',line)
        if day:self.day=int(day[1])
        if 'Battle simulation imInBattle:' in line:
            if self.network:self.active=None
            self.battle_ticket=None
            hit=re.search(r'imInBattle: True, myWorldSideIndex: (\d+), myBattleSideIndex: ([01])\s*$',line)
            if hit and stamp and self.can_log_points() and int(hit[1])==self.side:
                self.battle_ticket=(self.side,self.day,int(hit[2]),dt.datetime.fromisoformat(self.date.isoformat()+'T'+self.prev))
        if 'ModeBattle.OnEnd' in line:self.battle_ticket=None
        if 'ModeBattle.Activate' in line and stamp and not self.active:
            start=self.date.isoformat()+'T'+self.prev
            ticket,self.battle_ticket=self.battle_ticket,None
            extra={}
            if not self.local:
                if not (ticket and self.can_log_points() and ticket[:2]==(self.side,self.day)):return
                if not 0<=(dt.datetime.fromisoformat(start)-ticket[3]).total_seconds()<=30:return
                extra=dict(owner=self.side,battle_side=ticket[2],multiplayer=True)
            self.active=dict(title=self.recording_title(),seed=self.seed or self.file.stem,day=self.day,
                             start=start,key=self.file.name+'@'+start,**self.player,**extra)
            self.history.append(self.active)
        if 'ModeBattle.OnEnd' in line and self.active:
            self.active['end']=self.date.isoformat()+'T'+self.prev
            self.active=None
    def recording_title(self):
        return self.title+(' · Сеть' if self.network else '')

    def can_prepare_local(self):
        # The ready line precedes the first day by several frames.
        return bool(self.local and not self.network and self.normal and self.seed
                    and self.side is not None and not self.day and (self.loading or self.ready))

    def can_record(self):
        return bool(not self.loading and self.day and (self.local or self.can_log_points()))

    def can_log_points(self):
        return (self.network and self.net_mode and self.normal and self.ready and not self.loading
                and self.side is not None and self.day and self.seed and not self.local)

    def point_line(self,line):
        if not self.can_log_points():return
        if line.endswith(b'[SessionWorld] Complete interaction hero and object,'):
            self.pending_point=2
            return
        if not self.pending_point:return
        self.pending_point-=1
        if self.pending_point or not line.startswith(b'hero id: '):return
        if b', side id: %d, '%self.side not in line:return
        match=re.fullmatch(rb'hero id: (\d{1,9}), sid: ([\w-]{1,100}), side id: (\d{1,3}), node: (\d{1,8})',line)
        if not match or int(match[3])!=self.side:return
        stamp=dt.datetime.fromisoformat(self.date.isoformat()+'T'+self.prev).timestamp()
        self.points.append((stamp,self.day,match[1].decode(),match[2].decode(),int(match[4])))

    def save_points(self,root):
        if not self.can_log_points():return None
        if not self.points or self.written==len(self.points):return self.point_file
        size=template_size(self.title)
        if not size:return None
        w,h=size
        first=dt.datetime.fromtimestamp(self.points[0][0])
        if self.point_file is None:root.mkdir(exist_ok=True,parents=True)
        path=root/(first.strftime('%Y%m%d-%H%M%S-%f')+'%03d.jsonl'%self.side)
        try:
            stat=path.stat()
            current=(stat.st_ino,stat.st_size,stat.st_mtime_ns)
        except FileNotFoundError:current=None
        start=self.written if current and path==self.point_file and current==self.point_stamp else 0
        rows=[]
        for stamp,day,key,sid,node in self.points[start:]:
            if node>=w*h:return None
            row=dict(day=day,time=stamp,active=key,point=[sid,node])
            if not start and not rows:
                row.update(network=True,owner=self.side,title=self.title+' · Сеть',seed=str(self.seed),w=w,h=h,**self.player)
            rows.append(json.dumps(row,separators=(',',':'))+'\n')
        data=''.join(rows).encode()
        # A restarted Logger may replay the same log. Append only an exact continuation.
        if current and not start:
            previous=path.read_bytes()
            if not data.startswith(previous):
                # Preserve a v1.15.19 archive that predates the explicit owner header.
                legacy=json.loads(rows[0])
                legacy.pop('owner')
                data=(json.dumps(legacy,separators=(',',':'))+'\n'+''.join(rows[1:])).encode()
            if not data.startswith(previous) or not previous.endswith(b'\n'):return None
            data=data[len(previous):]
        if data:
            with path.open('ab' if current else 'xb') as out:
                if current and out.tell()!=current[1]:return None
                out.write(data)
        stat=path.stat()
        self.point_stamp=(stat.st_ino,stat.st_size,stat.st_mtime_ns)
        self.written=len(self.points)
        self.point_file=path
        return path

    def refresh(self):
        with self.file.open('rb') as f:
            end=f.seek(0,2)
            if end==self.offset:return
            if end<self.offset:self.__init__(self.file)
            f.seek(self.offset)
            for raw in f:
                if not raw.endswith(b'\n'):break
                self.offset+=len(raw)
                # Most log lines are unrelated to the session. Keep midnight
                # transitions even if no battle occurred near midnight.
                line=raw.lstrip()
                if line.startswith(b'\xef\xbb\xbf'):line=line[3:].lstrip()
                if self.net_mode:
                    if b'[SessionWorld] Complete interaction hero and object,' in line:
                        self.feed(line.decode('utf8',errors='replace').strip())
                    if self.pending_point or b'Complete interaction hero and object,' in line:
                        self.point_line(line.strip())
                    if b'[GameLoading]' in line or b'[Config] StartInfo:' in line:self.pending_point=0
                    if any(token in line for token in (b'[SessionWorld] Game over',b'[SessionWorld] Game ended',b'[Cheat]')):
                        self.normal=False
                        self.active=self.battle_ticket=None
                if not (line.startswith(PREFIXES) or line.startswith(b'showLastDayMode:') or b'ModeBattle.' in line or b'Battle simulation imInBattle:' in line or
                        b'Start new day:' in line or b'RandomSeed:' in line or
                        b'[Config] StartInfo:' in line or b'[GameLoading]' in line):
                    if line.startswith((b'[23:',b'[00:')):
                        hour=line[1:4].decode()
                        if hour=='00:' and self.prev.startswith('23:'):
                            self.date+=dt.timedelta(days=1)
                        stamp=re.match(rb'^\[(\d\d:\d\d:\d\d\.\d+)\]',line)
                        if stamp:self.prev=stamp[1].decode()
                    continue
                self.feed(line.decode('utf-8',errors='replace').strip())

@lru_cache(maxsize=32)
def template_size(title):
    try:
        from game_assets import core
        if not title or any(ch in title for ch in '/\\:'):return None
        path=core.parent/'map_templates'/(title+'.rmg.json')
        data=json.loads(path.read_text('utf-8-sig'),strict=False)
        w,h=data['sizeX'],data['sizeZ']
        if data['name']==title and 0<w<=1024 and 0<h<=1024:return w,h
    except (OSError,ValueError,TypeError,KeyError):pass

class Monitor:
    def __init__(self,logs=LOGS):
        self.logs=logs
        self.session=None
    def read(self):
        if not self.logs.is_dir():
            self.session=None
            return None
        with os.scandir(self.logs) as entries:
            latest=max((e for e in entries if e.name.endswith('-log.txt')),
                       key=lambda e:e.stat().st_mtime_ns,default=None)
        if not latest:
            self.session=None
            return None
        if latest.stat().st_ctime < getattr(self,'since',0):
            self.session=None
            return None
        latest=Path(latest.path)
        if not self.session or latest!=self.session.file:self.session=Session(latest)
        self.session.refresh()
        return self.session.active

def save_meta(folder,info):
    path=folder/'session.json'
    if not path.exists():path.write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8')
def backfill(dirs,logs=LOGS):
    todo=[d for d in dirs if not (d/'session.json').exists() and (d/'positions.jsonl').exists()]
    if not todo:return
    for log in sorted(logs.glob('*-log.txt'),reverse=True):
        if not todo:break
        try:
            session=Session(log)
            session.refresh()
        except (OSError,ValueError):continue
        for d in todo.copy():
            try:stamp=dt.datetime.strptime(d.name[:22],'Direct-%Y%m%d-%H%M%S').isoformat(timespec='milliseconds')
            except ValueError:continue
            for b in session.history:
                if b['start']<=stamp<=b.get('end',b['start']):
                    save_meta(d,b)
                    todo.remove(d)
                    break
def recorded_players(filename):
    if not re.fullmatch(r'\d\d\.\d\d\.\d\d-\d\d\.\d\d\.\d\d-log.txt',filename):return {}
    try:
        stat=(LOGS/filename).stat()
        return _players(filename,stat.st_size,stat.st_mtime_ns)
    except OSError:return {}

@lru_cache(maxsize=32)
def _players(filename,size,mtime):
    dest=INDEX/(filename+'.json')
    try:
        item=json.loads(dest.read_bytes())
        if item['stamp']==[size,mtime] and isinstance(item['players'],dict):
            return item['players']
    except (OSError,ValueError,TypeError,KeyError):pass
    try:
        session=Session(LOGS/filename)
        session.refresh()
        players={b['key']:b for b in session.history}
    except (OSError,ValueError):return {}
    try:
        INDEX.mkdir(parents=True,exist_ok=True)
        tmp=dest.with_suffix(f'.{os.getpid()}.tmp')
        tmp.write_text(json.dumps(dict(stamp=[size,mtime],players=players)),encoding='utf8')
        tmp.replace(dest)
    except OSError:pass
    return players

def metadata(folder):
    try:return json.loads((folder/'session.json').read_text(encoding='utf8'))
    except (OSError,ValueError):return dict(title='Без привязки',seed='—',day=None)
