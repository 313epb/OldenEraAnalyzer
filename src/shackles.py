"""Track the counterattack debuff only for unambiguous log targets."""
import json,re
from functools import lru_cache
from damage import count

@lru_cache(None)
def names():
    from game_assets import z
    return {t['sid'][:-5]: t['text'] for n in z.namelist()
            if 'russian/texts/' in n and n.endswith('.json')
            for t in json.loads(z.read(n).decode('utf-8-sig'),strict=False)['tokens']
            if t['sid'].endswith('_name')}

def update(frame,events,blocked):
    for line in events:
        m=re.search(r'Отряд «(.+?)(?: \((\d+)\))?» (получил|потерял) эффект «Оковы»',line)
        if m:
            side=1 if 'Нейтральная армия:' in line else 0 if 'Игрок:' in line else None
            lookup=names()
        else:
            if '“Shackles' not in line:continue
            m=re.search(r'(?:Player|Neutral Squad|Neutral opponent):\s+(.+?)(?: \((\d+)\))? (gained|lost) effect “Shackles\.?”',line)
            if not m:continue
            from localization import game_text
            side=0 if 'Player:' in line else 1
            lookup={u['unit']:game_text('en').get(u['unit']+'_name') for u in frame['units']}
        targets=[u for u in frame['units'] if u['side']==side and lookup.get(u['unit'])==m[1]]
        if m[3] in ('потерял','lost'):
            blocked.difference_update(u['uid'] for u in targets)
        else:
            if len(targets)>1 and m[2]:
                targets=[u for u in targets if count(u)==int(m[2])]
            if len(targets)==1:blocked.add(targets[0]['uid'])
    for u in frame['units']:
        if u['uid'] in blocked:u['shackled']=True
