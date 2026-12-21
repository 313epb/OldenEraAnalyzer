from localization import tr
"""The equipped hero_doll container, in the order of the game's slot definitions."""
from functools import lru_cache
import gzip
import json
from pathlib import Path
import struct
import time

SLOTS = ((1,1),(2,1),(3,1),(4,1),(5,1),(7,1),(6,1),(8,2),(9,4),(10,1))


def unpack_doll(slots, lookup):
    result=[]
    if len(slots)!=len(SLOTS):raise ValueError('incomplete doll')
    for slot,(kind,count) in zip(slots,SLOTS):
        ids=slot['items']
        if slot['type']!=kind or len(ids)!=count:raise ValueError('unknown layout')
        for index in ids:
            if index==-1:
                result.append(None)
                continue
            if index<0:raise ValueError('invalid item')
            obj=lookup(index)
            if obj['id']!=index or not obj['configSid']:raise ValueError('invalid item')
            result.append([obj['configSid'],obj['level']])
    return result


def read_doll(world,hero):
    from oe_log import q,read,name
    def number(addr):
        return struct.unpack('<i',read(addr,4))[0]
    def string(addr):
        size=number(addr+16)
        if not 0<size<=180:raise ValueError
        return read(addr+20,size*2).decode('utf-16le')
    def sequence(addr,fmt,limit):
        # Both array and List<T> occur in the local session data.
        n=number(addr+24)
        if not 0<=n<=limit:raise ValueError
        base=addr if name(q(addr)).endswith('[]') else q(addr+16)
        if not n<=number(base+24)<=65536:raise ValueError
        return struct.unpack('<'+str(n)+fmt,read(base+32,n*struct.calcsize('<'+fmt)))
    doll=q(hero+128)
    if string(q(doll+16))!='hero_doll':raise ValueError
    slots=[]
    for slot in sequence(q(doll+32),'Q',10):
        slots.append(dict(type=number(slot+16),items=sequence(q(slot+32),'i',4)))
    store=q(world+64)
    def lookup(index):
        items=q(store+16)
        if not 0<=index<number(items+24)<=65536:raise ValueError
        base=items if name(q(items)).endswith('[]') else q(items+16)
        if index>=number(base+24):raise ValueError
        obj=q(base+32+8*index)
        return dict(id=number(obj+16),level=number(obj+20),configSid=string(q(obj+24)))
    return unpack_doll(slots,lookup)


def equipment(world,hero):
    try:return read_doll(world,hero)
    except (OSError,ValueError,struct.error,IndexError):return None


def hero_skills(hero):
    import adventure as a
    try:
        container=a.q(hero+160)
        if a.name(a.q(container))!='HeroSkills':return None
        rows=[]
        for skill in a.items(a.q(container+16),limit=16):
            if a.name(a.q(skill))!='HeroSkill':return None
            sid=a.string(a.q(skill+16))
            level=a.integer(skill+24)
            if not level:continue
            if not sid or not 1<=level<=5:return None
            chosen=[]
            for bonus in a.items(a.q(skill+32),limit=32):
                if a.integer(bonus+28)==2:
                    chosen.append(a.string(a.q(bonus+16)))
            rows.append([sid,level,chosen])
        return rows
    except (OSError,ValueError,struct.error,IndexError):return None


def battle_equipment(info,sid,world=None):
    """Reuse the local adventure session only when its identity still matches."""
    import adventure as a
    try:
        d=world
        if d is None:
            hint=json.loads((a.ROOT.parent/'adventure-session.json').read_bytes())
            if hint['pid']!=a.pid:return None
            d=hint['address']
        if (not a.valid(d) or a.game_seed(d)!=str(info['seed'])
                or a.integer(d+152)!=info['day']):return None
        sides=a.q(d+32)
        from fairplay import player_index
        idx=player_index(sides)
        array=a.q(sides+32)
        if not 0<=idx<a.integer(array+24):return None
        side=a.q(array+32+8*idx)
        roster=a.items(a.q(a.q(d+40)+24))
        for index in a.items(a.q(a.q(side+112)+16),'i'):
            if not 0<=index<len(roster):continue
            hero=roster[index]
            if a.integer(hero+20)==idx and a.string(a.q(hero+40))==sid:
                preset=a.integer(a.q(hero+248)+16)
                gear=equipment(d,hero)
                if gear is not None and 0<=preset<3 and preset==a.integer(a.q(hero+248)+16):return dict(equipment=gear,preset=preset,skills=hero_skills(hero),world_spells=a.map_magic(hero)[1])
    except (OSError,KeyError,ValueError,TypeError,struct.error,IndexError):pass


@lru_cache(maxsize=12)
def saved_dolls(path,mtime):
    with gzip.open(path,'rb') as f:
        data=f.read(64*1024*1024)
    start=data.index(b'{"objects":{"resObjs"')
    state=json.JSONDecoder().raw_decode(data[start:].decode('utf8',errors='replace'))[0]
    info=state['startInfo']
    players=[i for i,s in enumerate(info['sides']) if s['eType']==0]
    if info['play']!=0 or len(players)!=1:return None
    own=players[0]
    if info.get('showLastDayMode') or state['sides']['array'][own].get('cheats') or state['sides']['array'][own].get('status')!=0:return None
    gear={}
    for h in state['heroes']['list']:
        if h['sideId']!=own or h['node']<0:continue
        slots=h['slots']
        if slots['sid']!='hero_doll':continue
        gear[h['configSid']]=(str(h['id']),unpack_doll(slots['itemSlots'],state['items']['list'].__getitem__),h.get('equipmentPresets',{}).get('activeIndex'),saved_skills(h))
    return str(info['settings']['RandomSeed']),state['daysInGameCount']+1,gear


def saved_skills(h):
    if 'skills' not in h:return None
    return [[s['sid'],s['level'],[b['sid'] for b in s['subSkills'] if b['status']==2]]
            for s in h['skills']['list'] if s['level']>0]


def saved_equipment(seed,day,stamp,sid,identity=None):
    if not seed or not day or not stamp:return None
    root=Path.home()/'AppData/LocalLow/Unfrozen/HeroesOldenEra/users'
    candidates=[]
    for p in root.rglob('*.saveskirmish'):
        try:t=p.stat().st_mtime
        except OSError:continue
        if 0<=stamp-t<=12*3600:candidates.append((t,p))
    for t,p in sorted(candidates,reverse=True)[:12]:
        try:
            state=saved_dolls(p,t)
            if not state or state[:2]!=(str(seed),day):continue
            entry=state[2].get(sid)
            if not entry or (identity is not None and entry[0]!=identity):return None
            prefix=f'{tr('Набор')} {entry[2]+1} · ' if entry[2] in (0,1,2) else ''
            return entry[1],prefix+time.strftime(tr('По сохранению · %H:%M:%S'),time.localtime(t)),entry[3]
        except (ValueError,KeyError,IndexError,TypeError,EOFError,OSError):continue
