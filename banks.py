from localization import tr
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

@lru_cache(maxsize=1)
def rewards():
    result={}
    try:
        from game_assets import z
        def rows(path):
            return json.loads(z.read(path).decode('utf-8-sig'),strict=False)['array']
        for path in z.namelist():
            if not path.startswith('DB/objects_logic/event_banks/guarded_') or not path.endswith('.json'):continue
            for row in rows(path):
                if row['id'] not in SIZED and '/guarded_unit_banks/' not in path:continue
                for level,v in enumerate(row['variants'],1):
                    for r in v['rewardSet']['rewards']:
                        if r['rewardType'] not in ('HeroUnitsReward','SideResReward'):continue
                        unit,num=r['parameters'][:2]
                        if r['rewardType']=='SideResReward':unit='resource_'+unit
                        result[row['id'],level]=(unit,int(num),tr(' + артефакты') if row['id']=='dragon_utopia' else '')
                options=[result.get((row['id'],i)) for i in range(1,len(row['variants'])+1)]
                if options and all(options) and len({o[0] for o in options})==1:
                    result[row['id'],None]=(options[0][0],None,'')
        for row in rows('DB/objects_logic/hires/barracks.json'):
            for group in row['unitsData']['units'][:1]:
                result[row['id'],None]=(group['sids'][0],group['weeklyIncrement'],tr(' в неделю'))
    except (ImportError,OSError,RuntimeError,KeyError,IndexError,TypeError,ValueError):pass
    return result


def reward(sid,level=None,stock=None):
    data=rewards().get((sid.removeprefix('custom_'),level or None))
    if data and stock is not None and sid.startswith('barracks_'):
        return data[0],stock,tr(' доступно')
    return data


def hire_count(ptr,side):
    from adventure import items,integer
    from oe_log import q,name
    if integer(ptr+36)!=side or side not in items(q(ptr+80),'i',32):return None
    assortment=q(ptr+112)
    if name(q(assortment))!='DataHireAssortment':return None
    sets=items(q(assortment+16),limit=16)
    if len(sets)!=1 or name(q(sets[0]))!='HiredUnitSet':return None
    amount=integer(sets[0]+32)
    return amount if 0<=amount<=100000 else None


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
