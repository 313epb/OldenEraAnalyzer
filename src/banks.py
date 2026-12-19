"""Reveal only the size of banks inspected by the local player."""
import json
from functools import lru_cache

def guard_sizes(options):
    groups={}
    by_value={}
    for opt in options:
        guard=tuple(sorted((u['sid'],u['amount']) for u in opt['guardUnits']))
        rank=groups.setdefault(guard,len(groups)+1)
        by_value.setdefault(opt['value'],set()).add(rank)
    return {value:next(iter(ranks)) if len(ranks)==1 and len(groups)<=4 else 0
            for value,ranks in by_value.items()}

@lru_cache(maxsize=1)
def variants():
    from game_assets import z
    result={}
    for path in z.namelist():
        if not path.startswith('DB/objects_logic/event_banks/guarded_') or not path.endswith('.json'):continue
        for row in json.loads(z.read(path).decode('utf-8-sig'),strict=False)['array']:
            options=row.get('variants',[])
            if any(opt.get('guardUnits') for opt in options):
                result[row['id']]=guard_sizes(options)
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

def mark(node,sid):
    return str(node)+':'+sid

def visible_sizes(records,end):
    return records[end-1].get('banks',{}) if end else {}
