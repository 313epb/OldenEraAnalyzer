from localization import tr
"""Semantic replay steps and local sprite lookup."""
import re
from pathlib import Path
from functools import lru_cache
from bisect import bisect_right
from localization import game_text,display_name
ICONS=Path(__file__).parent/'icons'
@lru_cache(None)
def art_index():
    icons={p.stem for p in ICONS.glob('*.png')}
    result={}
    for key,text in game_text('ru').items():
        if len(text)>90:continue
        for candidate in (key,key.removesuffix('_name')):
            if candidate in icons and ('_ability' in key or '_magic_' in key):
                result.setdefault(text,candidate)
    for key,text in game_text('en').items():
        if key.endswith('_name') and key[:-5] in icons:result.setdefault(text,key[:-5])
    result.update({'Основы призыва аватара':'skill_summoner','Удар героя':'skill_warrior_ability','Оковы':'space_7_magic_shackles'})
    return result

def describe(line):
    s=' '.join(line[13:].split())
    actor=re.search('Отряд «(.+?)»',s)
    who=actor[1] if actor else ''
    cast=re.search(r'(применил[аи]? заклинание|использовал[аи]? способность) «(.+?)»',s)
    if not actor and not cast:
        msg=s.partition(': ')[2] or s
        used=re.fullmatch(r'(.+?) (cast spell|used ability) [“"](.*?)[.]?[”"][.]?',msg)
        if used:
            who,verb,title=used.groups()
            return ('spell' if verb=='cast spell' else 'skill',display_name(who),display_name(title),art_index().get(title,'skill_summoner'))
        hit=re.fullmatch(r'(.+?) (attacked|counterattacked) (.+?)\.',msg)
        if hit:
            counter=hit[2]=='counterattacked'
            return ('counter' if counter else 'attack',hit[1],(tr('Контрудар') if counter else tr('Атака'))+' → '+hit[3], 'base_passive_countershot_name' if counter else 'unit_attack')
        for suffix,kind,label,icon in [(' moved.','move','Перемещение','unit_speed'),(' waited.','wait','Ожидание','unit_init'),(' skipped turn.','skip','Пропуск хода','unit_defence')]:
            if msg.endswith(suffix):return kind,msg[:-len(suffix)],tr(label),icon
        if re.search(r' lost \d+ mana\.',msg):return 'mana','',tr('Расход маны'),'skill_summoner'
    if cast:
        if not who:who=s.split('Герой ')[-1].split(cast[1])[0].strip()
        return ('spell' if 'заклинание' in cast[1] else 'skill',who,display_name(cast[2]),art_index().get(cast[2],'skill_summoner'))
    if 'потерял' in s and 'маны' in s:return ('mana','',tr('Расход маны'),'skill_summoner')
    if not actor:return None
    if 'призван' in s and 'Огненная личинка' in who:
        return 'hatch','Огненная личинка',tr('Вылупление'),'lava_larva'
    target=re.search(r'атаковал отряд «(.+?)»',s)
    if target:
        counter='контратаковал' in s
        return ('counter' if counter else 'attack',who,(tr('Контрудар') if counter else tr('Атака'))+' → '+display_name(target[1]), 'base_passive_countershot_name' if counter else 'unit_attack')
    for phrase,k,title,icon in [('переместился','move',tr('Перемещение'),'unit_speed'),('отложил ход','wait',tr('Ожидание'),'unit_init'),('пропустил ход','skip',tr('Пропуск хода'),'unit_defence')]:
        if phrase in s:return k,who,title,icon
    return None

def timeline(r):
    # Preserve separate actions even when the game posted several in one UI update.
    blocks=[]
    for n,line in enumerate(r.log,1):
        info=describe(line)
        if not info:
            if not blocks:blocks.append(dict(start=n,kind='effect',actor='',title=tr('Эффект'),icons=['unit_moral']))
            continue
        kind,actor,title,icon=info
        last=blocks[-1] if blocks else {}
        if kind in ('wait','skip') and last.get('kind')==kind:
            last['actor']+=', '+actor
            continue
        paired=last.get('kind')=='move' and kind in ('attack','skill') and last['actor'].split(' (')[0]==actor.split(' (')[0] and last['side']==line[13:].split(':')[0]
        mana=last.get('kind')=='mana' and kind=='spell'
        start=blocks.pop()['start'] if paired or mana else n
        blocks.append(dict(start=start,side=line[13:].split(':')[0],kind=kind,actor=actor,title=(tr('Ход + ') if paired else '')+title,icons=(['unit_speed'] if paired else [])+[icon]))
    marks=[f['after_event'] for f in r.frames]
    steps=[dict(start=0,end=0,frame=0,title=tr('Расстановка'),actor='',icons=['unit_init'],summary=tr('Первое сохранённое состояние'),kind='start')]
    for j,b in enumerate(blocks):
        end=blocks[j+1]['start']-1 if j+1<len(blocks) else len(r.log)
        text=' '.join(' '.join(r.log[b['start']-1:end]).split())
        dmg=sum(map(int,re.findall(r'получил[аи]? (\d+) урона',text)))
        losses=sum(map(int,re.findall(r'погибло: (\d+)',text)))
        effects=re.findall('получил эффект «(.+?)»',text)
        dmg+=sum(map(int,re.findall(r'took (\d+) Damage',text)))
        losses+=sum(map(int,re.findall(r'(\d+) unit\(s\) died',text)))
        effects.extend(re.findall(r'gained effect “(.+?)[.]?”',text))
        notes=[]
        if 'Удачный удар' in text or 'Lucky Strike!' in text:notes.append(tr('Удача'));b['icons'].append('unit_luck')
        if dmg:notes.append(f'{tr('Урон')} {dmg}')
        if losses:notes.append(f'{tr('Погибло')} {losses}')
        notes.extend(map(display_name,effects))
        if b['kind'] in ('wait','skip'):
            b['actor']=', '.join(display_name(x) for x in b['actor'].split(', '))
        else:b['actor']=display_name(b['actor'])
        if ('призван' in text or 'was summoned' in text) and b['kind']!='hatch':notes.append(tr('Призыв'))
        if 'воскресло' in text or 'Units revived:' in text:notes.append(tr('Воскрешение'))
        if end>marks[-1]:notes.append(tr('Нет снимка после действия'))
        i=max(0,bisect_right(marks,end)-1)
        if marks[i]<end<=marks[-1] and i+1<len(marks) and i==steps[-1]['frame'] and marks[i+1]==end+1:i+=1
        if marks[i]!=end and end<=marks[-1]:notes.append(tr('Ближайший снимок'))
        b.update(end=end,frame=i,summary='  ·  '.join(notes))
        steps.append(b)
    return steps
