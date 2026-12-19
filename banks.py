"""Local inspection sizes and confirmed visits to empty banks."""
import json
from functools import lru_cache

SIZED=frozenset({
    'boreal_call','jousting_range','petrified_memorial','point_of_balance',
    'ritual_pyre','the_gorge','unforgotten_grave','dragon_utopia',
})

@lru_cache(maxsize=1)
def variants():
    from game_assets import z
    result={}
    for path in z.namelist():
        if not path.startswith('DB/objects_logic/event_banks/guarded_') or not path.endswith('.json'):continue
        for row in json.loads(z.read(path).decode('utf-8-sig'),strict=False)['array']:
            options=row.get('variants',[])
            if row['id'] in SIZED and len(options)==4:
                result[row['id']]={opt['value']:i for i,opt in enumerate(options,1)
                                   if sum(o['value']==opt['value'] for o in options)==1}
    return result

def size(sid,value):
    # A custom garrison does not necessarily follow the standard scale.
    return variants().get(sid,{}).get(value,0)

def inspect_bank(ptr,side):
    from adventure import items,integer,string
    from oe_log import q
    if side not in items(q(ptr+80),'i',32):return None
    sid=string(q(ptr+24))
    if sid.removeprefix('custom_') not in variants():return None
    return size(sid,integer(ptr+56))

def visited_empty(ptr,side):
    from adventure import items,integer
    from oe_log import q,read
    # ObjEventBank.visitorsList is distinct from DataObject.sideScoutings.
    # Only check the garrison after a visit by the recorded side.
    if side not in items(q(ptr+104),'i',32):return False
    if read(ptr+88,1)!=b'\0':return False
    party=q(ptr+64)
    units=q(party+16) if party else 0
    return bool(units and integer(units+24)==0)


def mark(node,sid):
    return str(node)+':'+sid

def visible_sizes(records,end):
    if not end:return {}
    return {key:value for key,value in records[end-1].get('banks',{}).items()
            if key.partition(':')[2].removeprefix('custom_') in SIZED}
