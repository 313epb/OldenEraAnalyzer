from localization import tr
from pathlib import Path
import math
from steps import timeline
def placement_frame(frame):
    # A late first frame supplies starting cells, not historical HP or initiative.
    units=[]
    for u in frame['units']:
        if not u.get('placement'):continue
        units.append(dict(uid=u['uid'],unit=u['unit'],side=u['side'],cell=u['placement'],
                          initial_count=u.get('transfer_count') or None))
    if not units:return
    heroes=[]
    for hero in frame.get('heroes') or ():
        if not hero:
            heroes.append(None)
            continue
        data={k:v for k,v in hero.items() if k not in ('mana','mana_candidates','energy')}
        if 'start_mana' in hero:data['mana']=hero['start_mana']
        heroes.append(data)
    return dict(time=frame['time'],size=frame['size'],after_event=0,units=units,
                heroes=heroes,laws=frame.get('laws'),objects=[],eggs=[],active=None,
                queue=[],secondary_queue=[],reconstructed=True)

class Actions:
    def __init__(self,r):
        self.raw=r
        self.steps=timeline(r)
        self.frames=[r.frames[s['frame']] for s in self.steps]
        first=r.frames[0]
        if first.get('after_event',0)>0:
            placement=placement_frame(first)
            for i,step in enumerate(self.steps):
                if step['end']>=first['after_event']:break
                if placement:
                    self.frames[i]=placement
                    step['summary']=tr('Расстановка восстановлена по стартовым клеткам') if i==0 else tr('Нет снимка после действия · показана стартовая расстановка')
                else:
                    if i==0:step['title']=tr('Первый снимок')
                    step['summary']=tr('Нет раннего снимка · показан первый доступный кадр')
    def __getattr__(self,key):
        return getattr(self.raw,key)
    def frame(self,i):
        if self.frames[i].get('reconstructed'):return self.frames[i]
        return self.raw.frame(self.steps[i]['frame'])
    def at_event(self,n):
        return next((i for i,s in enumerate(self.steps) if s['end']>=n),len(self.steps)-1)
