"""Semantic replay steps and local sprite lookup."""
import re
from pathlib import Path
from functools import lru_cache
from bisect import bisect_right
from replay import labels
ICONS=Path(__file__).parent/'icons'
@lru_cache(None)
def art_index():
    icons={p.stem for p in ICONS.glob('*.png')}
    result={}
    for key,text in labels().items():
        if len(text)>90:continue
        for candidate in (key,key.removesuffix('_name')):
            if candidate in icons and ('_ability' in key or '_magic_' in key):
                result.setdefault(text,candidate)
    result.update({'Основы призыва аватара':'skill_summoner','Удар героя':'skill_warrior_ability','Оковы':'space_7_magic_shackles'})
    return result

def describe(line):
    s=' '.join(line[13:].split())
    actor=re.search('Отряд «(.+?)»',s)
    who=actor[1] if actor else ''
    cast=re.search(r'(применил[аи]? заклинание|использовал[аи]? способность) «(.+?)»',s)
    if cast:
        if not who:who=s.split('Герой ')[-1].split(cast[1])[0].strip()
        return ('spell' if 'заклинание' in cast[1] else 'skill',who,cast[2],art_index().get(cast[2],'skill_summoner'))
    if 'потерял' in s and 'маны' in s:return ('mana','','Расход маны','skill_summoner')
    if not actor:return None
    if 'призван' in s and 'Огненная личинка' in who:
        return 'hatch','Огненная личинка','Вылупление','lava_larva'
    target=re.search(r'атаковал отряд «(.+?)»',s)
    if target:
        counter='контратаковал' in s
        return ('counter' if counter else 'attack',who,('Контрудар' if counter else 'Атака')+' → '+target[1], 'base_passive_countershot_name' if counter else 'unit_attack')
    for phrase,k,title,icon in [('переместился','move','Перемещение','unit_speed'),('отложил ход','wait','Ожидание','unit_init'),('пропустил ход','skip','Пропуск хода','unit_defence')]:
        if phrase in s:return k,who,title,icon
    return None

def timeline(r):
    # Preserve separate actions even when the game posted several in one UI update.
    blocks=[]
    for n,line in enumerate(r.log,1):
        info=describe(line)
        if not info:
            if not blocks:blocks.append(dict(start=n,kind='effect',actor='',title='Эффект',icons=['unit_moral']))
            continue
        kind,actor,title,icon=info
        last=blocks[-1] if blocks else {}
        if kind in ('wait','skip') and last.get('kind')==kind:
            last['actor']+=', '+actor
            continue
        paired=last.get('kind')=='move' and kind in ('attack','skill') and last['actor'].split(' (')[0]==actor.split(' (')[0] and last['side']==line[13:].split(':')[0]
        mana=last.get('kind')=='mana' and kind=='spell'
        start=blocks.pop()['start'] if paired or mana else n
        blocks.append(dict(start=start,side=line[13:].split(':')[0],kind=kind,actor=actor,title=('Ход + ' if paired else '')+title,icons=(['unit_speed'] if paired else [])+[icon]))
    marks=[f['after_event'] for f in r.frames]
    steps=[dict(start=0,end=0,frame=0,title='Расстановка',actor='',icons=['unit_init'],summary='Первое сохранённое состояние',kind='start')]
    for j,b in enumerate(blocks):
        end=blocks[j+1]['start']-1 if j+1<len(blocks) else len(r.log)
        text=' '.join(' '.join(r.log[b['start']-1:end]).split())
        dmg=sum(map(int,re.findall(r'получил[аи]? (\d+) урона',text)))
        losses=sum(map(int,re.findall(r'погибло: (\d+)',text)))
        effects=re.findall('получил эффект «(.+?)»',text)
        notes=[]
        if 'Удачный удар' in text:notes.append('Удача');b['icons'].append('unit_luck')
        if dmg:notes.append(f'Урон {dmg}')
        if losses:notes.append(f'Погибло {losses}')
        notes.extend(effects)
        if 'призван' in text and b['kind']!='hatch':notes.append('Призыв')
        if 'воскресло' in text:notes.append('Воскрешение')
        if end>marks[-1]:notes.append('Нет снимка после действия')
        i=max(0,bisect_right(marks,end)-1)
        if marks[i]<end<=marks[-1] and i+1<len(marks) and i==steps[-1]['frame'] and marks[i+1]==end+1:i+=1
        if marks[i]!=end and end<=marks[-1]:notes.append('Ближайший снимок')
        b.update(end=end,frame=i,summary='  ·  '.join(notes))
        steps.append(b)
    return steps
