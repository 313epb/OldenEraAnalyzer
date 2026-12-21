from localization import tr
"""Archive-based comparison of enemy attacks with ordinary attack options."""
import json,re,tkinter as tk,webbrowser
from functools import lru_cache
from tkinter import ttk
from replay import name,number
from localization import display_name
from steps import timeline
from damage import profile,predict
from moves import options
from forecast import next_enemy,rank

@lru_cache(None)
def settings(level):
    from game_assets import z
    data=json.loads(z.read('DB/ai_battle/battle_ai_'+level+'.json').decode('utf-8-sig'))
    return {row['id']:row for row in data['array']}

def attacks(raw):
    for step in timeline(raw):
        if step['kind']!='attack':continue
        for line in raw.log[step['start']-1:step['end']]:
            m=re.search(r'Нейтральная армия:\s+Отряд «(.+?)» атаковал отряд «(.+?)»',line)
            if not m:m=re.search(r'(?:Neutral Squad|Neutral opponent):\s+(.+?) attacked (.+?)\.$',line)
            if m:
                yield step['start'],step['end'],*map(display_name,m.groups())
                break

def match(units,side,title,active=None):
    hits=[u for u in units if u['side']==side and f"{name(u)} ({number(u)})"==title]
    if len(hits)==1:return hits[0]
    return next((u for u in hits if u['uid']==active),None)

def position(raw,attack):
    start,end,actor,target=attack
    f=next((x for x in reversed(raw.frames) if x['after_event']<start),None)
    if not f:return None,None,None
    return f,match(f['units'],1,actor,f.get('active')),match(f['units'],0,target)

def candidates(raw,f,a):
    if not a or not raw.field or not all(u.get('stats') for u in f['units']):return {}
    view=dict(f,active=a['uid'])
    groups={}
    for p in predict(view,options(view,raw.graph)):
        groups.setdefault(p['target'],[]).append(p)
    return groups

def interval(rows,key):
    vals=[v for p in rows for v in p.get(key,[])]
    if not vals:return '—'
    return str(min(vals)) if min(vals)==max(vals) else f'{min(vals)}–{max(vals)}'

class TargetWindow:
    def __init__(self,app):
        self.app=app
        self.win=w=tk.Toplevel(app.w,bg='#141f2d')
        w.title(tr('Разбор целей ИИ'))
        w.geometry('805x660')
        w.minsize(630,430)
        nav=tk.Frame(w,bg=w['bg'])
        nav.pack(fill='x',padx=14,pady=10)
        for title,fn in [('◀',lambda:self.shift(-1)),('▶',lambda:self.shift(1)),(tr('К атаке'),self.jump)]:
            tk.Button(nav,text=title,command=fn,bg='#32495c',fg='white',relief='flat',padx=12).pack(side='left',padx=3)
        self.current=tk.BooleanVar(w,value=bool(app.follow))
        tk.Checkbutton(nav,text=tr('Текущая позиция'),variable=self.current,command=self.render,bg=w['bg'],fg='white',selectcolor='#32495c',activebackground=w['bg'],activeforeground='white').pack(side='right')
        self.title=tk.Label(nav,bg=w['bg'],fg='#f6c56a',font=('Segoe UI',11,'bold'))
        self.title.pack(side='left',padx=10)
        links=tk.Frame(w,bg=w['bg'])
        links.pack(side='bottom',fill='x',padx=14,pady=7)
        for caption,url in [(tr('Правила боя · официальная вики ↗'),'https://wiki.hoodedhorse.com/Heroes_of_Might_and_Magic_Olden_Era/Combat_System'),(tr('Приманки · Heavenly Forge ↗'),'https://heavenlyforge.gg/guides/beginner/piles-a-une-unite')]:
            tk.Button(links,text=caption,command=lambda u=url:webbrowser.open(u),fg='#69d9d4',bg=w['bg'],relief='flat',cursor='hand2').pack(side='left')
        from hero_doll import framed
        rim=framed(w)
        rim.pack(fill='both',expand=True,padx=8)
        scroll=ttk.Scrollbar(rim)
        scroll.pack(side='right',fill='y',padx=(0,6),pady=6)
        self.box=t=tk.Text(rim,bg='#0c131d',fg='#edf3fa',bd=0,highlightthickness=0,padx=15,pady=10,wrap='word',font=('Segoe UI',11),spacing3=5,yscrollcommand=scroll.set,tabs=('290','390','490','590'))
        scroll.configure(command=t.yview)
        t.pack(fill='both',expand=True,padx=(6,0),pady=6)
        for tag,color in [('gold','#f6c56a'),('dim','#a0b2c7'),('blue','#69d9d4')]:
            t.tag_configure(tag,foreground=color)
        self.items=[]
        self.index=0

    def sync(self):
        r=self.app.r
        if not r:return
        self.raw=getattr(r,'raw',r)
        self.items=list(attacks(self.raw))
        event=self.app.f['after_event']
        self.index=next((i for i,x in enumerate(self.items) if x[1]>=event),max(0,len(self.items)-1))
        self.render()

    def shift(self,d):
        self.current.set(False)
        self.index=max(0,min(self.index+d,len(self.items)-1))
        self.render()

    def jump(self):
        self.current.set(False)
        if self.items:self.app.go(self.app.r.at_event(self.items[self.index][1]))

    def render(self):
        t=self.box
        t.config(state='normal')
        t.delete('1.0','end')
        def put(s,tag=''):
            t.insert('end',s+'\n',tag)
        f=self.app.f
        victim=None
        reviewing=self.items and not self.current.get()
        if reviewing:
            item=self.items[self.index]
            start,end,actor,target=item
            self.title.config(text=f'{tr('Атака')} {self.index+1} {tr('из')} {len(self.items)}   {tr('·   События')} {start}–{end}')
            put(f'{tr('По журналу')}   {actor}   →   {target}','gold')
            f,a,victim=position(self.raw,item)
            if f:put(f"{tr('Позиция перед действием, после события')} {f['after_event']}{tr('. Ответные удары исключены.')}",'dim')
        else:
            self.title.config(text=tr('Текущая позиция'))
            a=next_enemy(f)
            if not self.items:put(tr('В журнале пока нет обычных атак нейтральной армии.'),'dim')
            if a:put(f"{tr('По очереди ·')} {name(a)} × {number(a)}   {a['cell']}   {tr('•   Позиция ещё может измениться')}",'gold')
            else:put(tr('В очереди нет видимых противников.'),'dim')
        groups=candidates(self.raw,f,a)
        if groups:
            ranked=rank(f,a,groups)
            by_id={u['uid']:u for u in f['units']}
            best=by_id[ranked[0]['uid']]
            verified=reviewing and f['after_event']==start-1 and a['uid']==f.get('active') and victim is not None
            verdict=(tr('совпало') if best is victim else tr('промах')) if verified else (tr('вне проверки') if reviewing else tr('если атакует сейчас'))
            put(f"{tr('Прогноз  →')}  {name(best)} {tuple(best['cell'])}   ·   {verdict}",'blue' if not verified or best is victim else 'gold')
            put(tr('Выше в списке — выгоднее обмен для ИИ по модели. Учитываем ценность потерь, урон и риск ответа.'),'dim')
            put(tr('Обычная атака · оценка по всем доступным клеткам удара'),'blue')
            put(tr('Цель и клетка\tУрон\tПогибнет\tОтвет, HP\tПотери ИИ'),'dim')
            for item in ranked:
                u=by_id[item['uid']]
                rows=groups.get(u['uid'])
                if not rows:continue
                prefix='✓ ' if u is victim else ''
                put(prefix+name(u)+' '+str(tuple(u['cell']))+'\t'+'\t'.join(interval(rows,k) for k in ('damage','kills','retaliation','losses')),'gold' if prefix else '')
            if victim and victim['uid'] in groups:
                rows=groups[victim['uid']]
                reasons=[]
                if len(groups)==1:reasons.append(tr('Единственная доступная цель обычной атаки.'))
                if all(p.get('counter_possible') is False for p in rows):reasons.append(tr('Модель не ожидает ответного удара.'))
                if min(p['kills'][0] for p in rows)>=number(victim):reasons.append(tr('Даже минимального урона хватает на весь отряд.'))
                elif max(p['kills'][1] for p in rows)>=number(victim):reasons.append(tr('Есть шанс уничтожить весь отряд.'))
                if victim['uid'] in (f.get('secondary_queue') or []):reasons.append(tr('Цель ожидает хода.'))
                if len(groups)>1 and max(p['damage'][1] for p in rows)<max(p['damage'][1] for g in groups.values() for p in g):
                    reasons.append(tr('По другой цели верхняя граница урона выше.'))
                put(' '.join(reasons) or tr('Однозначного преимущества по этим признакам не видно.'),'blue')
            elif reviewing:put(tr('Цель из журнала не удалось однозначно сопоставить с расчётом.'),'gold')
        else:put(tr('Для сравнения целей не хватает данных или модель не нашла обычных атак.'),'dim')
        if a:
            ai=profile(a['unit']).get('ai')
            try:cfg=[settings(l).get(f'{ai}_{l}') for l in ('simple','normal','hard')]
            except (OSError,ValueError,KeyError):cfg=[]
            if cfg and all(cfg):
                put(tr('\nНастройки игры · ')+str(ai),'blue')
                put(tr('Фактор\tЛегко\tНорма\tТяжело'),'dim')
                for desc,key in [(tr('Убийство существа'),'killValue'),(tr('Уничтожение отряда'),'killStackValue'),(tr('Эффективный урон'),'damageEffectiveValue'),(tr('Ответный урон'),'effectiveCounterDamageValue'),(tr('Цель без ответа'),'targetNoCounterValue'),(tr('Цель ждёт'),'targetWaitValue'),(tr('Слабый отряд'),'targetLowPowerValue'),(tr('Блокировка стрелков'),'blockRangersValue')]:
                    put(desc+'\t'+'\t'.join(str(c.get(key,'—')) for c in cfg))
        put(tr('Источник — Core.zip / DB/ai_battle. Сложность в записи неизвестна. Коэффициенты применяются к разным величинам, складывать их напрямую нельзя. Внутренние оценки ИИ не записаны.'),'dim')
        t.config(state='disabled')
