from app_paths import DATA, APP
"""Archive adapter. Original battle data stays immutable."""
from pathlib import Path
import json
from functools import lru_cache
from damage import count, predict
from moves import options
from shackles import update
from scout_journal import compact_line,unpack_payload,BATTLE_FIELDS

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

POSITION_INTERVAL=32


def pack_position(frame,previous,step):
    """Keep regular complete frames and write only changed fields between them."""
    if not previous or not step or previous.keys()!=frame.keys():return frame
    data={'frame_step':step}
    for key,value in frame.items():
        old=previous[key]
        if value==old:continue
        if key=='units' and len(old)==len(value):
            changes={}
            for i,(before,after) in enumerate(zip(old,value)):
                if before==after:continue
                if before.get('uid')!=after.get('uid') or before.keys()!=after.keys():break
                changes[i]={k:v for k,v in after.items() if before[k]!=v}
            else:
                data['unit_changes']=changes
                continue
        data[key]=value
    return data


def position_line(frame,previous,step,seq,stamp,has_field):
    # Replay.frame already derives these two fields from the board and stats.
    # Preserve them for incomplete recordings where that is not possible.
    row=pack_position(frame,previous,step)
    if has_field and all('stats' in u for u in frame['units']):
        row={k:v for k,v in row.items() if k not in ('options','predictions')}
    return compact_line(dict(time=stamp,after_event=seq,**row),BATTLE_FIELDS), (row.get('frame_step',0)+1)%POSITION_INTERVAL


def position_records(lines):
    """Read both full JSONL and compact records. Never patch across a gap."""
    previous=None
    step=0
    for line in lines:
        try:
            row=json.loads(line)
            if not isinstance(row,dict):raise ValueError('invalid battle frame')
            if '_z1' in row:unpack_payload(row)
            if 'frame_step' in row:
                index=row.pop('frame_step')
                if previous is None or index!=step+1 or not 1<=index<POSITION_INTERVAL:
                    previous=None
                    continue
                changes=row.pop('unit_changes',{})
                if 'units' not in row:
                    units=[unit.copy() for unit in previous['units']]
                    for key,fields in changes.items():
                        i=int(key)
                        if not 0<=i<len(units):raise ValueError('invalid unit index')
                        units[i].update(fields)
                    row['units']=units
                row={**previous,**row}
                step=index
            else:step=0
        except (ValueError,TypeError,KeyError,IndexError,AttributeError):
            previous=None
            continue
        previous=row
        yield row


def records(path):
    if path.name=='positions.jsonl':
        if not path.exists():return []
        with path.open(encoding='utf-8-sig',errors='replace') as source:
            return list(position_records(source))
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

def mark_summons(frames):
    if not frames:return
    original={u['uid'] for u in frames[0]['units']}
    ordered=set()
    for f in frames:
        ordered.update(f.get('queue') or ())
        ordered.update(f.get('secondary_queue') or ())
        ordered.add(f.get('active'))
        summoned=[u['uid'] for u in f['units'] if u['uid'] not in original and
                  u.get('placement') is None and u.get('cell') and number(u)]
        if summoned:
            f['summoned']=summoned
            f['pending_summons']=[uid for uid in summoned if uid not in ordered]

def initiative_entries(frame,units):
    seen=set()
    for title,ids in [('Ход',[frame.get('active')]),('Далее',frame.get('queue')),
                      ('Ждут',frame.get('secondary_queue')),('Призыв',frame.get('pending_summons'))]:
        for uid in ids or ():
            if uid in seen or uid not in units or number(units[uid])==0:continue
            seen.add(uid)
            yield title,uid

class Replay:
    def __init__(self,folder):
        self.folder=folder
        self.note=NOTES.get(folder.name,'Расчётная модель • базовые атаки')
        self.frames=records(folder/'positions.jsonl')
        mark_summons(self.frames)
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

