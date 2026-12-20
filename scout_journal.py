"""Lossless scouting snapshots and independent, time-stamped guard events."""
import json
from threading import Lock


def pack_cells(cells):
    runs=[]
    for n in cells:
        if runs and runs[-2]+runs[-1]==n:runs[-1]+=1
        else:runs.extend((n,1))
    return runs


def unpack_cells(runs):
    if len(runs)%2:raise ValueError('incomplete cell run')
    result=[]
    for i in range(0,len(runs),2):
        start,length=runs[i:i+2]
        if not 0<=start<start+length<=1000000 or len(result)+length>1000000:
            raise ValueError('invalid cell run')
        result.extend(range(start,start+length))
    return result


def encode(row,previous=None):
    if previous is None or row['day']!=previous['day']:
        data=row.copy()
        if 'zone' in row:
            if data.get('new')==data['zone']:
                data.pop('new')
                data['new_zone']=True
            data['zone_runs']=pack_cells(data.pop('zone'))
        return data
    data={'day':row['day'],'time':row['time'],'delta':1}
    cells=row['new']
    if cells:
        runs=pack_cells(cells) if len(cells)>=12 else None
        if runs and len(runs)+2<len(cells):data['new_runs']=runs
        else:data['new']=cells
    if row.get('banks')!=previous.get('banks'):
        old_banks=previous.get('banks',{})
        data['checked']={k:v for k,v in row.get('banks',{}).items() if old_banks.get(k)!=v}
    for key in ('battle','active','res','w','h'):
        if row[key]!=previous[key]:data[key]=row[key]
    heroes=row['heroes']
    old=previous['heroes']
    if list(heroes)!=list(old):
        data['roster']=list(heroes)
    if heroes!=old:
        changes={}
        for key,hero in heroes.items():
            prior=old.get(key)
            if prior is None:
                changes[key]=hero
            elif prior.keys()!=hero.keys():
                # Legacy records may lack later fields. Never retain removed keys.
                data.pop('roster',None)
                data['heroes']=heroes
                return data
            elif hero!=prior:
                changes[key]={k:v for k,v in hero.items() if prior[k]!=v}
        if changes:data['changes']=changes
    return data


def decode(data,previous=None):
    if 'zone_runs' in data:
        data['zone']=unpack_cells(data.pop('zone_runs'))
        if data.pop('new_zone',False):data['new']=data['zone'].copy()
    if 'new_runs' in data:data['new']=unpack_cells(data.pop('new_runs'))
    if not data.pop('delta',False):return data
    changes=data.pop('changes',None)
    roster=data.pop('roster',None)
    row={k:previous[k] for k in ('battle','active','res','w','h','heroes')}
    row['new']=[]
    if 'banks' in previous:row['banks']=previous['banks']
    if 'checked' in data:row['banks']={**row.get('banks',{}),**data.pop('checked')}
    row.update(data)
    if changes or roster is not None:
        heroes=row['heroes'].copy()
        for k,fields in (changes or {}).items():heroes[k]={**heroes.get(k,{}),**fields}
        row['heroes']=heroes if roster is None else {k:heroes[k] for k in roster}
    return row


class Journal:
    def __init__(self,out):
        self.out=out
        self.lock=Lock()
        self.guards={}
        self.guards_started=False

    def restore_guards(self,guards):
        self.restored=guards
        self.guards_started=guards is not None

    def write(self,data):
        line=json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n'
        with self.lock:
            self.out.write(line)
            self.out.flush()

    def update_guards(self,active,stamp):
        if getattr(self,'restored',None) is not None:
            self.guards={n:active[n]['start'] if n in active and active[n]['ranges']==ranges else None
                         for n,ranges in self.restored.items()}
            self.restored=None
        changes={str(n):g['ranges'] for n,g in active.items() if self.guards.get(n)!=g['start']}
        changes.update({str(n):None for n in self.guards.keys()-active.keys()})
        if changes or not self.guards_started:self.write({'time':stamp,'guards':changes})
        self.guards_started=True
        self.guards={n:g['start'] for n,g in active.items()}


def apply_guards(history,active,event):
    for key,bands in event['guards'].items():
        node=int(key)
        old=active.pop(node,None)
        if old is not None:old['end']=event['time']
        if bands:
            entry=dict(node=node,start=event['time'],units=list(bands),ranges=bands)
            history.append(entry)
            active[node]=entry

def same_match(header,session):
    if not (header.get('multiplayer') and header.get('owner')==session.side
            and header.get('seed')==session.seed and session.ready_at is not None):
        return False
    if 'match_start' in header:return header['match_start']==session.ready_at
    # Older Logger versions only stored the time of the first snapshot.
    return header.get('time',0)>=session.ready_at and header.get('title')==session.recording_title()

def match_path(root,session):
    if session.ready_at is None:return
    for path in sorted(root.glob('*.jsonl'),reverse=True):
        if path.is_symlink():continue
        try:
            with path.open('rb') as f:header=json.loads(f.readline())
            if isinstance(header,dict) and same_match(header,session):return path
        except (OSError,ValueError,TypeError):continue

def recover_turn(path,session,state,visible,*,local_seed=None):
    previous=None
    seen=set()
    guards=None
    with path.open('rb') as f:
        for line in f:
            if not line.endswith(b'\n'):return
            data=json.loads(line)
            if previous is None:
                if local_seed is not None:
                    if data.get('multiplayer') or data.get('network') or data.get('seed')!=local_seed:return
                elif not same_match(data,session):return
            if 'guards' in data:
                if guards is None:guards={}
                for node,bands in data['guards'].items():
                    if bands:guards[int(node)]=bands
                    else:guards.pop(int(node),None)
                continue
            previous=decode(data,previous)
            seen.update(previous['new'])
    if not previous or previous['day']>state['day'] or not seen<=visible:return
    if any(previous[key]!=state[key] for key in ('w','h')):return
    if local_seed is not None and (seen!=visible or any(previous.get(k)!=v for k,v in state.items())):return
    saved={key:previous[key] for key in state}
    saved['banks']=previous.get('banks',{})
    return saved,seen,guards

def resume_snapshot(path,seed,state,seen):
    """Only continue an explicitly selected, unchanged local turn."""
    previous=None
    explored=set()
    with path.open('rb') as f:
        for line in f:
            if not line.endswith(b'\n'):return False
            data=json.loads(line)
            if 'guards' in data:continue
            if previous is None and data.get('seed')!=seed:return False
            previous=decode(data,previous)
            explored.update(previous['new'])
    return previous is not None and explored==seen and all(previous.get(k)==v for k,v in state.items())
