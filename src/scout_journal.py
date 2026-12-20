"""Lossless scouting snapshots and independent, time-stamped guard events."""
import json
from threading import Lock
import base64,zlib


# Only the bulky payload is compressed. Keep the index readable without
# inflating frames, and never depend on an unfinished following record.
MAX_PAYLOAD=8*1024*1024
def compact_line(row,fields):
    payload={k:row[k] for k in fields if k in row}
    if payload:
        raw=json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode()
        if 768<=len(raw)<=MAX_PAYLOAD:
            zipped=base64.b64encode(zlib.compress(raw,1)).decode('ascii')
            if len(zipped)+16<len(raw):
                row={k:v for k,v in row.items() if k not in payload}
                row['_z1']=zipped
    return json.dumps(row,ensure_ascii=False,separators=(',',':'))+'\n'


def unpack_payload(row):
    if not isinstance(row,dict):raise ValueError('invalid record')
    if '_z1' not in row:return row
    try:
        data=base64.b64decode(row.pop('_z1'),validate=True)
        stream=zlib.decompressobj()
        raw=stream.decompress(data,MAX_PAYLOAD+1)
        if not stream.eof or stream.unused_data or len(raw)>MAX_PAYLOAD:
            raise ValueError('invalid compressed frame')
        payload=json.loads(raw)
    except (zlib.error,TypeError) as error:
        raise ValueError('corrupt frame') from error
    if not isinstance(payload,dict) or not payload.keys()<=PAYLOAD_KEYS or payload.keys() & row.keys():
        raise ValueError('invalid frame fields')
    row.update(payload)
    return row


SCOUT_FIELDS=('zone_runs','new','new_runs','heroes','changes','guards')
BATTLE_FIELDS=('heroes','laws','objects','units','unit_changes','options','predictions')
MAP_FIELDS=('roads','objects','blocked','mirrored','rocks','heights','ramps','guards','stock','visits')
PAYLOAD_KEYS=frozenset(SCOUT_FIELDS+BATTLE_FIELDS+MAP_FIELDS)


def scout_line(row):
    if 'delta' in row:
        changes=row.get('changes')
        if changes and len(changes)==1:
            key,fields=next(iter(changes.items()))
            if fields.keys()=={'node','mp'}:
                row=row.copy()
                del row['changes'],row['delta']
                row['move']=[key,fields['node'],fields['mp']]
                return compact_line(row,())
        if not changes and len(row.get('new',()))<128:return compact_line(row,())
    return compact_line(row,SCOUT_FIELDS)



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
    if row.get('laws')!=previous.get('laws'):data['laws']=row.get('laws')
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
    if '_z1' in data:unpack_payload(data)
    if 'move' in data:
        key,node,mp=data.pop('move')
        data.update(delta=1,changes={key:dict(node=node,mp=mp)})
    if 'zone_runs' in data:
        data['zone']=unpack_cells(data.pop('zone_runs'))
        if data.pop('new_zone',False):data['new']=data['zone'].copy()
    if 'new_runs' in data:data['new']=unpack_cells(data.pop('new_runs'))
    if not data.pop('delta',False):return data
    changes=data.pop('changes',None)
    roster=data.pop('roster',None)
    row={k:previous[k] for k in ('battle','active','res','w','h','heroes')}
    row['new']=[]
    if 'laws' in previous:row['laws']=previous['laws']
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
        line=scout_line(data)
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
    unpack_payload(event)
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

def same_snapshot(previous,state):
    # Derived stats can still be loading when the recorder reconnects.
    for key,value in state.items():
        if key!='heroes':
            if previous.get(key)!=value:return False
            continue
        roster=previous.get('heroes',{})
        if value.keys()!=roster.keys():return False
        for uid,hero in value.items():
            prior=roster[uid]
            if hero.get('stats') is None:
                prior={k:v for k,v in prior.items() if k!='stats'}
                hero={k:v for k,v in hero.items() if k!='stats'}
            if hero!=prior:return False
    return True

class DisjointMap(Exception):
    """A complete network journal contains only cells outside the live fog mask."""

def recover_turn(path,session,state,visible,*,local_seed=None,report_disjoint=False):
    previous=None
    seen=set()
    guards=None
    with path.open('rb') as f:
        for line in f:
            if not line.endswith(b'\n'):return
            data=unpack_payload(json.loads(line))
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
    if not previous or previous['day']>state['day']:return
    if report_disjoint and local_seed is None and seen and visible and seen.isdisjoint(visible):
        raise DisjointMap
    if not seen<=visible:return
    if any(previous[key]!=state[key] for key in ('w','h')):return
    if local_seed is not None and (seen!=visible or not same_snapshot(previous,state)):return
    saved={key:previous[key] for key in state if key!='laws'}
    if 'laws' in state:saved['laws']=previous.get('laws')
    saved['banks']=previous.get('banks',{})
    return saved,seen,guards

def resume_snapshot(path,seed,state,seen):
    """Only continue an explicitly selected, unchanged local turn."""
    previous=None
    explored=set()
    with path.open('rb') as f:
        for line in f:
            if not line.endswith(b'\n'):return False
            data=unpack_payload(json.loads(line))
            if 'guards' in data:continue
            if previous is None and data.get('seed')!=seed:return False
            previous=decode(data,previous)
            explored.update(previous['new'])
    return previous is not None and explored==seen and same_snapshot(previous,state)
