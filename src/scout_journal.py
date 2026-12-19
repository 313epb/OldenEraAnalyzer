"""Lossless scouting snapshots and independent, time-stamped guard events."""
import json
from itertools import groupby
from threading import Lock


def encode(row,previous=None):
    if previous is None or row['day']!=previous['day']:
        data=row.copy()
        if 'zone' in row:
            # Consecutive cells in each map strip need only a start and length.
            data['zone_runs']=[]
            for _,group in groupby(enumerate(data.pop('zone')),lambda pair:pair[1]-pair[0]):
                cells=[n for _,n in group]
                data['zone_runs'].extend((cells[0],len(cells)))
        return data
    data={'day':row['day'],'time':row['time'],'delta':1}
    if row['new']:data['new']=row['new']
    if row.get('banks')!=previous.get('banks'):
        old_banks=previous.get('banks',{})
        data['checked']={k:v for k,v in row.get('banks',{}).items() if old_banks.get(k)!=v}
    for key in ('battle','active','res','w','h'):
        if row[key]!=previous[key]:data[key]=row[key]
    heroes=row['heroes']
    old=previous['heroes']
    if list(heroes)!=list(old):
        data['heroes']=heroes
    elif heroes!=old:
        data['changes']={k:{field:value for field,value in h.items() if old[k].get(field)!=value}
                         for k,h in heroes.items() if h!=old[k]}
    return data


def decode(data,previous=None):
    if 'zone_runs' in data:
        runs=data.pop('zone_runs')
        data['zone']=[n for a,length in zip(runs[::2],runs[1::2]) for n in range(a,a+length)]
    if not data.pop('delta',False):return data
    changes=data.pop('changes',None)
    row={k:previous[k] for k in ('battle','active','res','w','h','heroes')}
    row['new']=[]
    if 'banks' in previous:row['banks']=previous['banks']
    if 'checked' in data:row['banks']={**row.get('banks',{}),**data.pop('checked')}
    row.update(data)
    if changes:
        heroes=row['heroes'].copy()
        for k,fields in changes.items():heroes[k]={**heroes[k],**fields}
        row['heroes']=heroes
    return row


class Journal:
    def __init__(self,out):
        self.out=out
        self.lock=Lock()
        self.guards={}
        self.guards_started=False

    def write(self,data):
        line=json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n'
        with self.lock:
            self.out.write(line)
            self.out.flush()

    def update_guards(self,active,stamp):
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
