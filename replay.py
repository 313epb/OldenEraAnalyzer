from app_paths import DATA, APP
"""Archive adapter. Original battle data stays immutable."""
from pathlib import Path
import json
from functools import lru_cache
from damage import count, predict
from moves import options
from shackles import update

ROOT = DATA / 'Battles'
URGO = 'Direct-20261216-164215'
NOTES = {
    'Direct-20261216-155313': 'Только позиции • время приблизительное, числа на старте',
    'Direct-20261216-160907': 'Неполная запись • поле до события 35, журнал восстановлен',
    'Direct-20261216-161610': 'Энергия записана отдельно со второй части боя',
    'Direct-20261216-162453': 'Отступление • прогноз по сохранённым параметрам',
    URGO: 'Реконструкция • временные бойцы и бонусы восстановлены',
}

@lru_cache(None)
def labels():
    try:
        from game_assets import z
        return {x['sid']: x['text'] for n in z.namelist()
                if 'russian/texts/' in n and n.endswith('.json')
                for x in json.loads(z.read(n).decode('utf-8-sig'), strict=False)['tokens']}
    except (OSError,ValueError,IndexError):
        return {}

def name(u):
    return labels().get(u['unit']+'_name',u['unit'])

def number(u):
    return count(u) if 'top_hp' in u else u.get('initial_count')

def lines(path):
    if not path.exists():return []
    return path.read_text(encoding='utf-8-sig',errors='replace').splitlines()

def records(path):
    result=[]
    for line in lines(path):
        try:result.append(json.loads(line))
        except ValueError:continue # a live writer may still be appending
    return result

def archive():
    return sorted((d for d in ROOT.glob('Direct-*') if d.is_dir()),reverse=True)

def graph(size,blocked):
    w,h=size
    def neighbors(x,y):
        left=x-y%2
        return [(x-1,y),(x+1,y)]+[(i,j) for i in [left,left+1] for j in (y-1,y+1)]
    return {(x,y):neighbors(x,y) for x in range(w) for y in range(h) if (x,y) not in blocked}

def restore_urgo(f):
    for u in f['units']:
        i=u['uid']
        if 1<=i<=5:u['stats'].update(in_all=-.1,out_all=.1)
        u['temp_full_stacks']={2:2,3:2,5:1}.get(i,0)
        if i in (0,1):u['stats']['tier']=6+i
        if i==8:u['stats'].update(tier_threshold=6,tier_bonus=.5)

class Replay:
    def __init__(self,folder):
        self.folder=folder
        self.note=NOTES.get(folder.name,'Расчётная модель • базовые атаки')
        self.frames=records(folder/'positions.jsonl')
        self.log=lines(folder/'recovered.txt') or lines(folder/'battle.txt')
        self.events=records(folder/'events.jsonl')
        self.energy=records(folder/'energy.jsonl')
        self.field={}
        try:self.field=json.loads((folder/'field.json').read_text(encoding='utf8'))
        except (ValueError,OSError):pass
        self.void=set(map(tuple,self.field.get('blockedFromAll',[])))
        self.walls=set(map(tuple,self.field.get('blockedByMap',[])))
        if not self.frames:return
        self.graph=graph(self.frames[0]['size'],self.walls|self.void)
        prev=0
        frozen=set()
        for f in self.frames:
            if 'after_event' not in f:
                f['after_event']=sum(x['text'][2:10]<=f['time'][11:19] for x in self.events)
            if folder.name==URGO:
                restore_urgo(f)
                update(f,self.log[prev:f['after_event']],frozen)
            prev=f['after_event']
    def frame(self,i):
        f=self.frames[i]
        if '_ready' not in f:
            if self.field and all('stats' in u for u in f['units']):
                f['options']=options(f,self.graph)
                f['predictions']=predict(f,f['options'])
            f['_ready']=True
        return f
    def at_event(self,n):
        return next((i for i,f in enumerate(self.frames) if f['after_event']>=n),len(self.frames)-1)
    def title(self):
        if not self.frames:return 'Ожидание данных'
        h=(self.frames[0].get('heroes') or [None])[0]
        if h:return labels().get(h['hero'],h['hero'])
        return 'Без данных героя'

