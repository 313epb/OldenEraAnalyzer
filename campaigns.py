from app_paths import DATA, APP
"""Read only local session lifecycle lines. No save mutation."""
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
        if line.startswith('play: '):
            if line.strip()!='play: Local':self.network=True
            self.local=not self.network
            if self.network:self.active=None
        if line.startswith('title: '):self.title=line[7:].strip() or 'Карта'
        if line.startswith('mySides:'):
            match=re.search(r'\[\s*(\d+)\s*\]',line)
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
        if 'ModeBattle.Activate' in line and self.local and stamp and not self.active:
            start=self.date.isoformat()+'T'+self.prev
            self.active=dict(title=self.title,seed=self.seed or self.file.stem,day=self.day,
                             start=start,key=self.file.name+'@'+start,**self.player)
            self.history.append(self.active)
        if 'ModeBattle.OnEnd' in line and self.active:
            self.active['end']=self.date.isoformat()+'T'+self.prev
            self.active=None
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
                if not (line.startswith(PREFIXES) or b'ModeBattle.' in line or
                        b'Start new day:' in line or b'RandomSeed:' in line or
                        b'[Config] StartInfo:' in line or b'[GameLoading]' in line):
                    if line.startswith((b'[23:',b'[00:')):
                        hour=line[1:4].decode()
                        if hour=='00:' and self.prev.startswith('23:'):
                            self.date+=dt.timedelta(days=1)
                        self.prev=hour
                    continue
                self.feed(line.decode('utf-8',errors='replace').strip())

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
