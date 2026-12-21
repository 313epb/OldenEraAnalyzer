from localization import tr,display_title
from app_paths import DATA, APP
"""View recorded local adventure samples, with per-hero turn summaries."""
import json, tkinter as tk
from collections import Counter, defaultdict
from pathlib import Path
from tkinter import ttk
from tkinter.font import Font
from replay import labels
from artifact_effects import artifact_effect
from scout_journal import decode,apply_guards,unpack_payload

ROOT=DATA/'outputs'/'scouting'
RES=dict(gold=tr('Золото'),wood=tr('Дерево'),ore=tr('Руда'),mercury=tr('Ртуть'),
         crystals=tr('Кристаллы'),gemstones=tr('Самоцветы'),dust=tr('Пыль'))
BG,PANEL,INK,GOLD,TEAL,DIM='#0c131d','#141f2d','#edf3fa','#f6c56a','#69d9d4','#a0b2c7'

def describe(items,names):
    return ', '.join(f'{names.get(k+"_name",names.get(k,k))} ×{v}' for k,v in items.items() if v) or '—'

def delta(a,b):
    result=Counter(b)
    result.subtract(a)
    return result

def settled(records):
    """Wait for both sides of an army edit across adjacent memory reads."""
    for i,row in enumerate(records):
        armies={}
        for j in range(i+1,min(i+12,len(records))):
            nxt=records[j]
            if (nxt['time']-row['time']>.045 or nxt['day']!=row['day']
                    or nxt['battle'] or row['battle'] or nxt['heroes'].keys()!=row['heroes'].keys()
                    or nxt['res']!=row['res'] or any(nxt['heroes'][k]['node']!=h['node']
                                                      for k,h in row['heroes'].items())):
                break
            armies=nxt['heroes']
        if armies:
            armies={k:dict(h,army=armies[k]['army']) if armies[k].get('army')!=h.get('army') and 'army' in armies[k]
                    else h for k,h in row['heroes'].items()}
        yield dict(row,heroes=armies) if armies else row

def network_turn(records,start,end):
    stats={}
    seen=set()
    for i in range(start,end):
        row=records[i]
        key=row['active']
        sid,node=row['point']
        seen.add(node)
        if key not in stats:stats[key]=dict(route=[])
        st=stats[key]
        st['hero']=dict(sid=sid,node=node)
        if not st['route'] or st['route'][-1]!=node:st['route'].append(node)
    return stats,{},seen,set(),{},{}

def turn(records,day):
    zone=set(records[0]['zone'])
    seen=set(records[0]['new'])
    fresh=set()
    stats={}
    log=defaultdict(list)
    totals=Counter()
    unknown=Counter()
    prev=None
    recent=None
    today=[]
    for row in records:
        if row['day']>day:break
        if row['day']<day:seen.update(row['new'])
        else:today.append(row)
    for row in settled(today):
        heroes=row['heroes']
        if prev:fresh.update(set(row['new']) & zone)
        seen.update(row['new'])
        moved=[]
        armies={}
        for k,h in heroes.items():
            if k not in stats:
                stats[k]=dict(route=[],gain=Counter(),lost=Counter(),upgrades=Counter(),
                              exchanges=defaultdict(Counter),res=Counter(),mp=0,xp=0)
            st=stats[k]
            if st.get('hero')==h:continue
            st['hero']=h
            if not st['route'] or st['route'][-1]!=h['node']:st['route'].append(h['node'])
            if not prev:continue
            if k not in prev['heroes']:
                log[k].append(tr('Герой появился · ')+describe(h['army'],labels()))
                continue
            old=prev['heroes'][k]
            if h['node']!=old['node'] or h['mp']<old['mp']:moved.append(k)
            st['mp']+=max(0,old['mp']-h['mp'])
            st['xp']+=h['xp']-old['xp']
            if old['army']!=h['army']:armies[k]=delta(old['army'],h['army'])
        if prev:
            resources=+delta(prev['res'],row['res'])
            totals.update(resources)
            if moved:
                recent=(moved[0],row['time']) if len(moved)==1 else None
            if row['battle'] or prev['battle'] or (not moved and recent and row['active']!=recent[0]):recent=None
            if recent and (moved or (row['active']==recent[0] and row['time']-recent[1]<=1.5)):
                stats[recent[0]]['res'].update(resources)
            else:unknown.update(resources)
            for k,change in armies.items():
                for unit,n in list(change.items()):
                    if n>=0:continue
                    for other,plus in armies.items():
                        amount=min(-change[unit],plus[unit])
                        if amount<=0:continue
                        text=describe({unit:amount},labels())
                        def who(i):
                            sid=heroes[i]['sid']
                            return labels().get(sid,sid)
                        if prev['battle'] or row['battle']:continue
                        stats[k]['exchanges'][who(other)][unit]-=amount
                        stats[other]['exchanges'][who(k)][unit]+=amount
                        log[k].append(f'{tr('Передал →')} {who(other)} · {text}')
                        log[other].append(f'{tr('Получил ←')} {who(k)} · {text}')
                        change[unit]+=amount
                        plus[unit]-=amount
            for k,change in armies.items():
                for unit,n in list(change.items()):
                    base=unit.partition('_upg')[0]
                    if n>0 and base!=unit and change[base]<0:
                        count=min(n,-change[base])
                        stats[k]['upgrades'][unit]+=count
                        change[base]+=count
                        change[unit]-=count
                stats[k]['gain'].update(+change)
                stats[k]['lost'].update(-change)
        prev=row
    return stats,log,seen & zone,fresh,totals,unknown


from tkinter import messagebox
from scout_archive import Library
from scout_icons import Icons
from factions import FACTIONS
from scout_map import Map,caption,bounds,FRAMES,category,AMPLIFIERS
from terrain import structures,city_gate,city_slots
from datetime import datetime

def completed_fights(records,start,end,history,active,seen,objects,mirrored):
    # Match a vanished adjacent guard to a finished fight. Older recordings
    # without guard events can still show the victorious hero's position.
    removed={}
    until=records[end-1]['time']
    for g in history or ():
        t=g.get('end')
        if t is not None and records[start]['time']<=t<=until and g['node'] not in active:
            removed[g['node']]=t
    result=set()
    cleared=set()
    battle=None
    for i in range(start,end):
        row=records[i]
        if row.get('battle'):
            if battle is None:battle=row
            continue
        if battle is None:continue
        first,battle=battle,None
        key=first.get('active')
        hero=first['heroes'].get(key)
        after=row['heroes'].get(key)
        if not hero or not after or hero['sid']!=after['sid']:continue
        node=hero['node']
        w=first['w']
        if node not in seen:continue
        candidates=[n for n in removed if n in seen and first['time']<=removed[n]<=row['time']
                    and abs(n%w-node%w)<=1 and abs(n//w-node//w)<=1]
        if len(candidates)==1:result.add(candidates[0])
        elif after.get('xp',0)>hero.get('xp',0) and node not in active:
            result.add(node)
            if candidates:continue
            from terrain import site_shape,footprint
            from banks import mark,SIZED
            sites=[]
            for n,sid,_,removed_at in objects:
                if category(sid) not in ('Банк','Трофеи'):continue
                if removed_at is not None and removed_at<first['time']:continue
                shape=site_shape(sid,n in mirrored)
                if shape and node in footprint(n,w,first['h'],shape[1]):sites.append((n,sid))
            if len(sites)==1:
                n,sid=sites[0]
                if sid.removeprefix('custom_') not in SIZED or mark(n,sid) in row.get('banks',{}):
                    cleared.add((n,sid))
    return result,cleared


def battle_links(records,day,entries):
    """Match battle starts to this recording, including multiple fights in one movement."""
    first=records[0]
    rows=[r for r in records if r['day']==day]
    if not rows:return []
    links=[]
    for folder,meta in entries:
        if first.get('owner')!=meta.get('owner'):continue
        if (str(meta.get('seed'))!=str(first.get('seed')) or meta.get('day')!=day
                or not meta.get('start')):continue
        try:stamp=datetime.fromisoformat(meta['start']).timestamp()
        except (OSError,ValueError,TypeError,OverflowError):continue
        if not rows[0]['time']<=stamp<=rows[-1]['time']:continue
        row=next(r for r in reversed(rows) if r['time']<=stamp)
        sid=row['heroes'].get(row['active'],{}).get('sid','')
        links.append((stamp,folder,labels().get(sid,sid)))
    return sorted(links)

def map_casts(previous,current,day):
    if 'magic' not in previous or previous.get('sid')!=current.get('sid'):return []
    result=[]
    for sid,(count,last) in current.get('magic',{}).items():
        if last!=day or count<1:continue
        old,when=previous['magic'].get(sid,(0,0))
        uses=count-old if when==day else max(1,count-old)
        if uses>0:result.append((sid,uses))
    return result

def spell_title(casts):
    names=labels()
    def title(sid):
        key='neutral_1_magic_change_use_necromancy' if sid=='change_use_necromancy' else sid
        return names.get(key+'_name',names.get(key,sid))
    return ', '.join(title(sid)+(f' ×{n}' if n>1 else '') for sid,n in casts)

def cast_details(records,run,guards=()):
    i=run['start']
    k=run['hero']
    before,row=records[i-1],records[i]
    hero=row['heroes'][k]
    prev=before['heroes'][k]
    casts=run['casts']
    sid=casts[0][0] if len(casts)==1 else None
    single=sum(n for _,n in casts)==1
    w=row['w']
    node=None
    label=tr('Цель не определена')
    cost=tr('Расход неизвестен')
    if 'mana' in prev and 'mana' in hero:
        delta=prev['mana']-hero['mana']
        if delta>0:cost=(tr('Расход ') if single else tr('Всего '))+str(delta)+tr(' маны')
        elif sid in ('change_use_necromancy','neutral_1_magic_mana_restore'):
            cost=tr('Расход 0 маны')
            if delta<0:cost+=f' {tr('· восстановлено')} {-delta}'
        elif delta<0:cost=f'{tr('Мана +')}{-delta}'
        else:cost=tr('Мана без изменений')
    if sid in ('day_17_magic_clear_view','primal_17_magic_groundsight'):
        label=tr('Вся карта')
    elif sid in ('change_use_necromancy','neutral_magic_second_sight','neutral_magic_shadow_form',
                 'neutral_1_magic_mana_restore','night_17_magic_read_minds','night_18_magic_nairas_veil'):
        node=prev['node']
        label=tr('На себя') if not sid.startswith('night_') else tr('Вокруг героя')
    elif single and sid in ('neutral_magic_dimension_door','neutral_magic_town_portal',
                            'neutral_1_magic_back_to_garrison','neutral_1_magic_back_to_city'):
        if hero['node']!=prev['node']:
            node=hero['node']
            label=tr('Клетка прибытия')
    elif single and sid in ('neutral_1_magic_mana_transfer','space_18_magic_assemble'):
        targets=[]
        for key,h in row['heroes'].items():
            old=before['heroes'].get(key)
            if key==k or not old or old['sid']!=h['sid']:continue
            if sid=='neutral_1_magic_mana_transfer':
                if 'mana' in old and h.get('mana',0)>old['mana']:targets.append(h)
            elif h.get('army')!=old.get('army') or h.get('equipment')!=old.get('equipment'):
                targets.append(h)
        if len(targets)==1:
            node=targets[0]['node']
            name=targets[0]['sid']
            label=labels().get(name,name)+tr(' (по изменению)')
    elif single and sid=='day_18_magic_farsight' and row.get('new'):
        cells=row['new']
        xs=[n%w for n in cells]
        ys=[n//w for n in cells]
        minx,maxx,miny,maxy=min(xs),max(xs),min(ys),max(ys)
        node=min(cells,key=lambda n:(n%w-(minx+maxx)/2)**2+(n//w-(miny+maxy)/2)**2)
        label=tr('Центр открытой области (оценка)')
    elif single and sid=='primal_18_magic_primordial_chaos':
        end=min(records[run['end']-1]['time'],row['time']+1.5)
        changes={(g['node'],g['start']) for g in guards if row['time']<=g['start']<=end}
        replaced={g['node'] for g in guards if (g['node'],g.get('end')) in changes}
        if len(replaced)==1:
            node=replaced.pop()
            label=tr('Смена охраны (по изменению)')
    if node is not None:label+=f' [{node%w}, {node//w}]'
    return cost+' · '+label,node


def movements(records,day):
    """Contiguous movement by one hero, including the rewards before the next departure."""
    runs=[]
    prev=None
    for i,r in enumerate(records):
        if r['day']!=day:continue
        if prev:
            heroes=r['heroes']
            old=prev['heroes']
            switched=next((k for k,h in heroes.items() if k in old and (
                h.get('skills')!=old[k].get('skills') or h.get('preset')!=old[k].get('preset') or h.get('equipment')!=old[k].get('equipment'))),None)
            casts={}
            if not r['battle'] and not prev['battle']:
                for k,h in heroes.items():
                    if k in old and (used:=map_casts(old[k],h,day)):casts[k]=used
            actor=next(iter(casts),None) or switched or r.get('active')
            if actor not in heroes:actor=next(iter(heroes),None)
            stat_change=next((k for k,h in heroes.items() if k in old and h.get('stats') is not None
                              and old[k].get('stats') is not None and h['stats']!=old[k]['stats']),None)
            if stat_change and not switched and not casts:actor=stat_change
            law_change=r.get('laws')!=prev.get('laws')
            changed=actor is not None and (law_change or stat_change or r.get('banks')!=prev.get('banks') or switched is not None)
            for k,h in heroes.items():
                if k not in old:continue
                moved=old[k]['node']!=h['node']
                event=k in casts or (changed and k==actor)
                if not moved and not event:continue
                if event or not runs or runs[-1]['hero']!=k or runs[-1].get('event'):
                    if runs:runs[-1]['end']=i
                    runs.append(dict(hero=k,start=i,end=i+1,path=[old[k]['node']]))
                    if event:runs[-1]['event']=True
                    if law_change and k==actor:runs[-1]['law_change']=True
                    if stat_change==k:runs[-1]['stat_change']=True
                    if k in casts:runs[-1]['casts']=casts[k]
                if moved:runs[-1]['path'].append(h['node'])
        if runs:runs[-1]['end']=i+1
        prev=r
    return runs

def label(parent,text='',fg=INK,size=10,bold=False,**kw):
    return tk.Label(parent,bg=parent['bg'],fg=fg,text=text,font=('Segoe UI',size,'bold' if bold else 'normal'),**kw)

def button(parent,text,fn,fg=INK):
    return tk.Button(parent,text=text,command=fn,bg='#213449',fg=fg,activebackground='#32526a',
                     activeforeground=INK,relief='flat',bd=0,padx=10,pady=6,font=('Segoe UI',10,'bold'),cursor='hand2')

IMPORTANT=(tr('Пандоры'),tr('Банки'),tr('Артефакты'))
IMPORTANT_KIND={'Пандора':0,'Банк':1,'Артефакт':2}

def important_objects(standing,bank_sizes):
    from banks import mark
    groups=[{} for _ in IMPORTANT]
    for node,sid,_,_ in standing:
        group=IMPORTANT_KIND.get(category(sid))
        if group is not None:
            groups[group][node,sid]=bank_sizes.get(mark(node,sid))
    return tuple(tuple(sorted(entries.items(),key=lambda row:(caption(row[0][1]),row[0][0])))
                 for entries in groups)


class Scouting:
    def __init__(self,parent,sidebar=None):
        self.parent=parent
        self.shared=sidebar
        self.icons=Icons(parent)
        self.emblems={key:self.icons.get('emblem_'+key,30) for key in FACTIONS}
        self.library=Library(ROOT)
        self.imports=Library(DATA/'Imports'/'scouting')
        self.records=[]
        self.path=self.day=self.key=self.stamp=None
        self.paths=[]
        self.catalog=[]
        self.active_path=None
        self.timer=None
        self.full=False
        self.show_blocks=True
        self.show_guards=True
        self.zoom=1
        self.overview=True
        self.stage=0
        self.runs=[]
        self.mapstamp=None
        self.cache={}
        self.nodes={}
        self.battles=[]
        self.open_battle=None
        top=tk.Frame(parent,bg=BG)
        top.pack(fill='x',padx=16,pady=8)
        label(top,tr('◆   РАЗБЕЖКА'),GOLD,14,True).pack(side='left')
        self.info=label(top,'',DIM)
        self.info.pack(side='left',padx=18)
        self.status=label(top,'',TEAL)
        self.status.pack(side='right')
        left=sidebar if sidebar is not None else tk.Frame(parent,bg=PANEL,width=250)
        if sidebar is None:left.pack(side='left',fill='y',padx=(12,0),pady=(0,12))
        left.pack_propagate(False)
        self.archive_heading=label(left,tr('ПРОХОЖДЕНИЯ'),DIM,10,True)
        self.archive_heading.pack(anchor='w',padx=12,pady=12)
        trash=tk.Frame(left,bg=PANEL)
        trash.pack(side='bottom',fill='x',padx=8,pady=8)
        self.remove_button=button(trash,tr('Удалить'),self.delete,'#f8a69e')
        self.remove_button.pack(side='left')
        self.trash_button=button(trash,tr('Корзина  ▾'),self.restore_menu)
        self.trash_button.pack(side='right')
        style=ttk.Style(left)
        style.layout('Inset.Treeview',[('Treeview.treearea',{'sticky':'nswe'})])
        from hero_doll import framed
        archive=framed(left)
        archive.pack(fill='both',expand=True,padx=6)
        inner=tk.Frame(archive,bg=PANEL)
        inner.pack(fill='both',expand=True,padx=6,pady=6)
        self.tree=ttk.Treeview(inner,style='Inset.Treeview',show='tree',selectmode='browse')
        self.tree.column('#0',width=225,minwidth=150)
        self.game_font=Font(root=self.tree,family='Segoe UI',size=9,weight='bold')
        self.tree.tag_configure('game',foreground=GOLD,font=self.game_font)
        self.tree.tag_configure('run',foreground=DIM)
        scroll=ttk.Scrollbar(inner,command=self.tree.yview)
        scroll.pack(side='right',fill='y')
        self.tree.config(yscrollcommand=scroll.set)
        self.tree.pack(fill='both',expand=True)
        self.tree.bind('<<TreeviewSelect>>',self.choose)
        self.tree.bind('<Delete>',self.delete)
        self.days=ttk.Combobox(parent,state='readonly')
        self.body=parent=tk.Frame(parent,bg=BG)
        parent.pack(fill='both',expand=True)
        right=tk.Frame(parent,bg=PANEL,width=305)
        right.pack(side='right',fill='y',padx=(0,12),pady=(0,12))
        right.pack_propagate(False)
        heading=tk.Frame(right,bg=PANEL)
        heading.pack(fill='x',padx=12,pady=(10,3))
        from hero_doll import icon_button,SpellBook,Laws
        self.hero=label(heading,tr('Герои'),GOLD,14,True,anchor='w',compound='left',wraplength=219,justify='left')
        self.hero.pack(fill='x',pady=(0,4))
        tools=tk.Frame(heading,bg=PANEL)
        tools.pack(fill='x')
        self.laws=Laws(tools,button)
        self.book=SpellBook(parent,self.icons)
        self.book_button=button(tools,tr('Книга магии'),self.open_book)
        self.doll_button=button(tools,tr('Кукла'),lambda:self.pinned_doll.hide() if self.pinned_doll.win else self.open_doll(self.key),GOLD)
        for btn in (self.book_button,self.doll_button):
            icon_button(btn,btn is self.book_button)
            btn.config(state='disabled')
        self.laws.before_open=lambda:self.pinned_doll.hide()
        if parent.winfo_screenwidth()<980:
            self.book.before_open=lambda:(self.laws.hide(),self.pinned_doll.hide())
            self.laws.before_open=lambda:(self.book.hide(),self.pinned_doll.hide())
        self.body.bind('<Unmap>',lambda e:self.book.hide(),add='+')
        self.hero.bind('<Button-1>',lambda e:self.open_doll(self.key))
        self.metrics=label(tools,'',TEAL,9,True,anchor='w',justify='left',wraplength=146)
        self.metrics.pack(side='left',fill='x',expand=True)
        self.links=tk.Frame(right,bg=PANEL)
        self.links.pack(fill='x',padx=10)
        roster=framed(right)
        roster.pack(fill='x',padx=10)
        self.list=ttk.Treeview(roster,style='Inset.Treeview',show='tree',selectmode='browse',height=5)
        self.list.column('#0',width=245,minwidth=150)
        self.list.pack(fill='x',padx=6,pady=6)
        self.list.bind('<<TreeviewSelect>>',self.select_hero)
        self.list.bind('<Double-Button-1>',self.center_list_hero)
        self.important_key=None
        self.important_rows={}
        self.important_groups=[[] for _ in IMPORTANT]
        nav=tk.Frame(right,bg=PANEL)
        nav.pack(fill='x',padx=10,pady=(6,0))
        self.important_title=label(nav,tr('Важные объекты'),TEAL,10,True)
        self.important_title.pack(anchor='w',pady=(0,3))
        tabs=tk.Frame(nav,bg=PANEL)
        tabs.pack(fill='x')
        self.important_buttons=[]
        for i,kind in enumerate(('Пандора','Банк','Артефакт')):
            b=button(tabs,IMPORTANT[i],lambda i=i:self.next_important(i),FRAMES[kind][0])
            b.config(font=('Segoe UI',9,'bold'),padx=3,pady=3,state='disabled')
            b.pack(side='left',expand=True,fill='x',padx=1)
            self.important_buttons.append(b)
        style=ttk.Style(nav)
        style.configure('Important.Treeview',rowheight=27,font=('Segoe UI',9))
        style.layout('Important.Treeview',style.layout('Inset.Treeview'))
        self.important_grid=framed(nav)
        grid=tk.Frame(self.important_grid,bg=PANEL)
        grid.pack(fill='x',padx=6,pady=6)
        tree=self.important_list=ttk.Treeview(grid,show='tree',
            height=5,selectmode='browse',style='Important.Treeview',cursor='hand2')
        def fit_lists(event):
            rows=max(3,min(5,(event.height-340)//68))
            if int(tree['height'])!=rows:
                tree.configure(height=rows)
                self.list.configure(height=rows)
        right.bind('<Configure>',fit_lists,add='+')
        tree.column('#0',width=256,minwidth=100,stretch=True)
        bar=ttk.Scrollbar(grid,command=tree.yview)
        bar.pack(side='right',fill='y')
        self.important_tip=None
        self.tip_row=None
        def scroll_important(first,last,scrollbar=bar):
            scrollbar.set(first,last)
            self.hide_important_tip()
        tree.configure(yscrollcommand=scroll_important)
        for event in ('<Motion>','<Enter>'):
            tree.bind(event,self.hover_important)
        for event in ('<Leave>','<Unmap>','<ButtonPress>','<MouseWheel>'):
            tree.bind(event,self.hide_important_tip)
        tree.pack(fill='x',expand=True)
        tree.bind('<ButtonRelease-1>',lambda e:self.goto_important(tree.identify_row(e.y)))
        tree.bind('<Return>',lambda e:self.goto_important(tree.focus()))
        detail_rim=framed(right)
        detail_rim.pack(fill='both',expand=True,padx=10,pady=6)
        box=tk.Frame(detail_rim,bg=PANEL)
        box.pack(fill='both',expand=True,padx=6,pady=6)
        scroll=ttk.Scrollbar(box)
        scroll.pack(side='right',fill='y')
        self.detail=tk.Text(box,bg=PANEL,fg=INK,wrap='word',font=('Segoe UI',10),padx=12,pady=6,
                            highlightthickness=0,bd=0,state='disabled',yscrollcommand=scroll.set)
        scroll.config(command=self.detail.yview)
        self.detail.pack(fill='both',expand=True)
        self.detail.tag_configure('head',foreground=TEAL,font=('Segoe UI',10,'bold'),spacing1=5,spacing3=3)
        self.detail.tag_configure('note',foreground=DIM,font=('Segoe UI',9))
        self.find_links={}
        self.last_find=None
        self.detail.tag_configure('locate',foreground='#9bdcfa')
        self.detail.tag_bind('locate','<Enter>',lambda e:self.detail.config(cursor='hand2'))
        self.detail.tag_bind('locate','<Leave>',lambda e:self.detail.config(cursor=''))
        self.detail.tag_bind('locate','<Button-1>',self.locate_find)
        middle=tk.Frame(parent,bg=PANEL)
        middle.pack(fill='both',expand=True,padx=10,pady=(0,12))
        bar=tk.Frame(middle,bg=PANEL)
        bar.pack(fill='x',padx=9,pady=7)
        self.progress=label(bar,tr('Выберите запись'),INK,11,True)
        self.progress.pack(side='left')
        for title,fn in [('+',lambda:self.magnify(1)),('−',lambda:self.magnify(-1)),(tr('Респ'),self.toggle_map)]:
            b=button(bar,title,fn)
            b.pack(side='right',padx=2)
            if title==tr('Респ'):self.scope=b
        self.barriers=button(bar,tr('▲ Преграды'),self.toggle_blocks,'#edc69c')
        self.barriers.pack(side='right',padx=2)
        self.guard_button=button(bar,tr('⚔ Охрана'),self.toggle_guards,'#ff9986')
        self.guard_button.pack(side='right',padx=2)
        controls=tk.Frame(middle,bg=PANEL)
        controls.pack(side='bottom',fill='x',padx=8,pady=8)
        for txt,fn in [(tr('Начало'),lambda:self.go(0)),('◀',lambda:self.step(-1)),(tr('Пуск'),self.toggle),('▶',lambda:self.step(1)),(tr('Весь ход'),self.summary)]:
            b=button(controls,txt,fn,GOLD if txt==tr('Пуск') else INK)
            b.pack(side='left',padx=2)
            if txt==tr('Пуск'):self.play=b
        self.scale=ttk.Scale(controls,from_=0,to=1,command=self.scrub)
        self.scale.pack(fill='x',expand=True,side='left',padx=(10,4))
        legend=tk.Frame(middle,bg=PANEL)
        legend.pack(side='bottom',pady=(4,0))
        self.legend_buttons={}
        self.legend_targets={}
        self.last_legend=None
        for txt,(color,sid) in FRAMES.items():
            if txt=='Усилитель':continue
            icon=self.icons.get(sid,22,'tile',color)
            b=button(legend,' '+tr(txt),lambda kind=txt:self.next_legend(kind),color)
            b.config(font=('Segoe UI',9),image=icon or '',compound='left',bg=PANEL,
                     padx=3,pady=2,state='disabled',disabledforeground=DIM)
            self.legend_buttons[txt]=b
        def arrange_legend(event):
            cols=len(self.legend_buttons) if event.width>=sum(b.winfo_reqwidth() for b in self.legend_buttons.values())+8 else 4
            for i,b in enumerate(self.legend_buttons.values()):
                b.grid(row=i//cols,column=i%cols)
        middle.bind('<Configure>',arrange_legend,add='+')
        from hero_doll import Doll
        self.doll=Doll(parent,self.icons)
        self.pinned_doll=Doll(parent,self.icons,pinned=True)
        self.body.bind('<Unmap>',lambda e:self.pinned_doll.hide(),add='+')
        self.doll.bind(self.hero,lambda e:self.hero_data(self.key))
        self.doll.bind(self.list,lambda e:self.hero_data(self.list.identify_row(e.y)))
        map_rim=framed(middle)
        map_rim.pack(fill='both',expand=True,padx=3)
        self.canvas=Map(map_rim)
        self.hero_press=None
        self.canvas.bind('<ButtonPress-1>',self.press_hero,add='+')
        self.canvas.bind('<B1-Motion>',self.drag_hero,add='+')
        self.canvas.bind('<ButtonRelease-1>',self.release_hero,add='+')
        self.doll.bind(self.canvas,lambda e:self.hero_data(self.canvas.hero_at(e)))
        self.canvas.pack(fill='both',expand=True,padx=6,pady=6)
        self.canvas.bind('<Configure>',lambda e:self.draw())
        self.canvas.bind('<MouseWheel>',self.zoom_wheel)

    def press_hero(self,event):
        self.doll.hide()
        self.hero_press=(event.x,event.y,self.canvas.hero_at(event))

    def drag_hero(self,event):
        if self.hero_press:
            x,y,_=self.hero_press
            if max(abs(x-event.x),abs(y-event.y))>4:self.hero_press=None

    def release_hero(self,event):
        self.drag_hero(event)
        press,self.hero_press=self.hero_press,None
        if press and press[2] and self.canvas.hero_at(event)==press[2]:
            self.open_doll(press[2])

    def open_book(self):
        if self.book.window:return self.book.hide()
        data=self.hero_data(self.key)
        if not data:return
        self.stop()
        self.doll.hide()
        self.book.show(data)
        self.book.window.lift()

    def open_doll(self,key):
        data=self.hero_data(key)
        if not data:return
        self.stop()
        self.doll.hide()
        self.laws.hide()
        if self.body.winfo_screenwidth()<980:self.book.hide()
        self.pinned_doll.open_snapshot(data,self.records[0].get('multiplayer',False))

    def hero_data(self,key):
        if getattr(self,'network',False):return
        if self.records and key and key in self.stats:
            return self.stats[key]['hero'],self.records[0].get('seed'),self.day,self.until,key

    def library_for(self,path):
        return self.imports if path.parent==self.imports.root else self.library

    def refresh(self,force=False):
        paths=sorted(ROOT.glob('*.jsonl'),key=lambda p:p.stem,reverse=True)
        self.paths=paths
        catalog=self.library.update(paths)
        imported=sorted(self.imports.root.glob('*.jsonl'),reverse=True)
        catalog.extend((p,game+('import',),stamp,days)
                       for p,game,stamp,days in self.imports.update(imported))
        changed=catalog!=self.catalog
        old=self.catalog
        self.catalog=catalog
        if self.shared is not None:
            self.on_catalog(changed or force)
            return
        if changed:self.rebuild()
        if not catalog:
            self.stop()
            self.path=self.day=None
            self.records=[]
            self.runs=[]
            self.clear_links()
            self.list.delete(*self.list.get_children())
            self.canvas.delete('all')
            self.progress.config(text=tr('Нет записей'))
            self.info.config(text=tr('Откройте локальную партию для записи'))
            self.update_important([])
            self.book.hide()
            self.laws.update(None)
            self.book_button.config(state='disabled')
            self.doll_button.config(state='disabled')
            self.hero.config(text=tr('Герои'),image='')
            self.metrics.config(text='')
            self.detail.config(state='normal')
            self.detail.delete('1.0','end')
            self.detail.config(state='disabled')
            return
        available={p:days for p,_,_,days in catalog}
        path=self.path
        if (path not in available or self.day not in available[path] or
            (old and path==old[0][0] and path!=catalog[0][0] and self.overview)):
            path=catalog[0][0]
        stat=path.stat()
        if (self.stamp!=(path,stat.st_size,stat.st_mtime_ns) or self.day not in available[path]
                or self.mapstamp!=self.atlas_stamp(path) or changed):
            self.load(path)

    def rebuild(self):
        tree=self.tree
        tree.delete(*tree.get_children())
        self.nodes={}
        self.leaves={}
        self.groups=games={}
        sides=defaultdict(set)
        for p,game,_,_ in self.catalog:
            owner=self.library_for(p).index[p]['owner']
            if type(owner) is int:sides[game].add(owner)
        for p,game,stamp,days in self.catalog:
            if game not in games:
                title,seed=game[:2]
                from factions import archive_heading
                library=self.library_for(p)
                entries=[(d,m) for d,m in getattr(self,'entries',[]) if (d.parent==DATA/'Imports'/'Battles')==(library is self.imports)]
                faction,hero=library.game_info(game[:2],entries)
                heading=archive_heading(title,faction,hero,labels())
                if len(sides[game])>1:heading=f'{display_title(title)} {tr('· Игроков')} {len(sides[game])}'
                g=tree.insert('','end',image=self.emblems.get(faction) or '',text=' '+heading,open=True,tags=('game',))
                games[game]=g
                self.nodes[g]=[]
            group=games[game]
            title=stamp+' · '+game[1][-5:]+('  ✓' if p.stem.endswith('checked') else '')
            if len(sides[game])>1:
                info=self.library_for(p).index[p]
                fac=info['faction']
                player=labels().get(fac+'_name',fac) if fac else labels().get(info['hero'],tr('Игрок'))
                title=f'{player} · {stamp}'
            row=tree.insert(group,'end',text=title,open=True,tags=('run',))
            self.nodes[row]=[]
            for n in days:
                leaf=tree.insert(row,'end',text=f'{tr('День')} {n}',open=True,tags=('day',))
                self.nodes[leaf]=[(p,n)]
                self.nodes[group].append((p,n))
                self.nodes[row].append((p,n))
                self.leaves[p,n]=leaf

    def choose(self,event=None):
        sel=self.tree.selection()
        if not sel or sel[0] not in self.nodes:return
        p,n=self.nodes[sel[0]][0]
        if (p,n)!=(self.path,self.day):
            self.load(p,n,select=False)

    def delete(self,event=None):
        sel=self.tree.selection()
        if not sel or sel[0] not in self.nodes:return
        rows=self.nodes[sel[0]]
        if any(p==self.active_path and n==max(self.library.index[p]['days']) for p,n in rows):
            messagebox.showinfo(tr('Разбежка'),tr('Идёт запись этого дня. Сначала остановите запись.'),parent=self.parent)
            return
        title=self.tree.item(sel[0],'text')
        if not messagebox.askyesno(tr('Удалить разбежку?'),f'{title} {tr('· дней в корзину:')} {len(rows)}\n\n{tr('Записи боёв и сохранения игры останутся на месте.')}',parent=self.parent,default='no'):return
        p,n=rows[0]
        library=self.library_for(p)
        library.discard(library.index[p]['time']+' · '+title,rows)
        self.refresh()

    def restore_menu(self):
        menu=tk.Menu(self.parent,tearoff=False,bg=PANEL,fg=INK)
        def restore(i):
            self.library.restore(i)
            self.refresh()
        for i,item in reversed(list(enumerate(self.library.trash))):
            menu.add_command(label=item['title'],command=lambda i=i:restore(i))
        if not self.library.trash:menu.add_command(label=tr('Корзина пуста'),state='disabled')
        try:menu.tk_popup(*self.parent.winfo_pointerxy())
        finally:menu.destroy()

    def atlas_stamp(self,p):
        try:return p.with_suffix('.map.json').stat().st_mtime_ns
        except FileNotFoundError:return None

    def load(self,path,day=None,select=True,keep=False):
        if not keep:self.cancel_wheel()
        if path!=self.path and self.path:
            self.stop()
            self.pinned_doll.hide()
            self.book.hide()
            self.laws.hide()
        stat=path.stat()
        same=path==self.path and self.records and self.inode==stat.st_ino and stat.st_size>=self.stamp[1]
        follow=not same or self.day==self.records[-1]['day'] and self.overview
        old_day=self.day
        if not same or (stat.st_size==self.stamp[1] and stat.st_mtime_ns!=self.stamp[2]):
            self.records=[]
            self.offset=0
            self.recorded_guards=None
            self.active_guards={}
            self.cache.clear()
            self.canvas.backgrounds.clear()
            self.canvas.pixels=0
            same=False
        with path.open('rb') as f:
            f.seek(self.offset)
            for raw in f:
                if not raw.endswith(b'\n'):break
                data=unpack_payload(json.loads(raw))
                if 'guards' in data:
                    if self.recorded_guards is None:self.recorded_guards=[]
                    apply_guards(self.recorded_guards,self.active_guards,data)
                elif 'point' in data:
                    data['new']=[data['point'][1]]
                    self.records.append(data)
                else:self.records.append(decode(data,self.records[-1] if self.records else None))
                self.offset+=len(raw)
        if not self.records:return
        self.inode=stat.st_ino
        self.stamp=path,stat.st_size,stat.st_mtime_ns
        self.path=path
        self.network=self.records[0].get('network',False)
        if self.network:
            self.records[0]['zone']={r['point'][1] for r in self.records}
        if self.records[0].get('multiplayer'):
            self.records[0]['zone']={n for r in self.records for n in r['new']}
        self.zone=set(self.records[0]['zone'])
        mapstamp=self.atlas_stamp(path)
        if not same or mapstamp!=self.mapstamp:
            atlas=unpack_payload(json.loads(path.with_suffix('.map.json').read_bytes())) if mapstamp else {}
            self.objects=atlas.get('objects',[])
            self.visits=atlas.get('visits')
            self.stock=atlas.get('stock',{})
            self.mirrored=set(atlas.get('mirrored',[]))
            self.roads=set(atlas.get('roads',[]))
            self.terrain=set(atlas.get('blocked',[]))
            self.oriented=atlas.get('oriented',False)
            self.rocks=set(atlas.get('rocks',[]))
            self.heights={int(n):h for n,h in atlas.get('heights',{}).items()}
            self.ramps=set(atlas.get('ramps',[]))
            self.partial_terrain='blocked' not in atlas
            self.partial=atlas.get('partial',False)
            self.atlas_guards=atlas.get('guards')
            self.mapstamp=mapstamp
        self.guard_log=self.recorded_guards if self.recorded_guards is not None else self.atlas_guards
        # A session already running before range recording can have a supplement.
        supplement=path.with_suffix('.ranges.json')
        if self.guard_log and supplement.exists():
            bands=json.loads(supplement.read_bytes())
            for g in self.guard_log:
                g.setdefault('ranges',bands.get(str(g['start'])+'@'+str(g['node']),{}))
        self.numbers=next(days for p,_,_,days in self.catalog if p==path)
        self.days.config(values=[f'{tr('День')} {n}' for n in self.numbers])
        current=day if day is not None else self.numbers[-1] if follow or old_day not in self.numbers else old_day
        self.days.current(self.numbers.index(current))
        self.select_day(keep=bool(same and (keep or day is None) and old_day==current),select=select)

    def select_day(self,keep=False,select=True):
        self.day=self.numbers[self.days.current()]
        if select:
            leaf=self.leaves[self.path,self.day]
            if self.tree.selection()!=(leaf,):
                self.tree.selection_set(leaf)
                self.tree.focus(leaf)
                self.tree.see(leaf)
        self.day_start=next(j for j,r in enumerate(self.records) if r['day']==self.day)
        self.day_stop=next((j for j in range(self.day_start,len(self.records)) if self.records[j]['day']!=self.day),len(self.records))
        if not self.network:
            self.runs=movements(self.records,self.day)
        else:
            self.runs=[]
            last={}
            for i in range(self.day_start,self.day_stop):
                r=self.records[i]
                k=r['active']
                node=r['point'][1]
                self.runs.append(dict(hero=k,start=i,end=i+1,path=[last[k],node] if k in last else [node]))
                last[k]=node
        for run in self.runs if not self.network else ():
            if run.get('casts'):
                run['detail'],run['target']=cast_details(self.records,run,self.guard_log or ())
        entries=[(d,m) for d,m in getattr(self,'entries',[]) if (d.parent==DATA/'Imports'/'Battles')==(self.path.parent==self.imports.root)]
        self.battles=[] if self.network else battle_links(self.records,self.day,entries)
        w=self.records[0]['w']
        self.zone_frame=bounds(self.zone,w)
        # Size the viewport once for the day; only the fog changes during playback.
        explored={n for r in self.records if r['day']<=self.day for n in r['new'] if n in self.zone}
        self.day_frame=bounds(explored or self.zone,w)
        self.cache.clear()
        if not keep:
            self.stop()
            self.overview=True
            self.key=None
            self.zoom=1
        self.scale.config(to=max(1,len(self.runs)))
        self.show(len(self.runs) if self.overview else min(self.stage,len(self.runs)))
    def stop(self):
        if self.timer:self.parent.after_cancel(self.timer)
        self.timer=None
        self.play.config(text=tr('Пуск'))

    def toggle(self):
        if self.timer:self.stop();return
        if not self.runs:return
        if self.overview or self.stage>=len(self.runs):self.go(0)
        self.play.config(text=tr('Пауза'))
        self.advance()

    def advance(self):
        self.timer=None
        if self.stage<len(self.runs):
            self.show(self.stage+1,follow=True)
        if self.stage>=len(self.runs):self.stop()
        else:self.timer=self.parent.after(1800,self.advance)

    def scrub(self,x):
        if self.runs and round(float(x))!=self.stage:self.go(round(float(x)))

    def step(self,d):
        self.go((0 if d>0 else len(self.runs)+1)+d if self.overview else self.stage+d)

    def go(self,i):
        if not self.records:return
        self.stop()
        self.overview=False
        self.show(max(0,min(i,len(self.runs))),follow=True)

    def summary(self):
        if not self.records:return
        self.stop()
        self.overview=True
        self.show(len(self.runs))

    def show(self,i,follow=False):
        self.doll.hide()
        self.stage=i
        self.scale.set(i)
        run=self.runs[i-1] if i and not self.overview else None
        start,stop=self.day_start,self.day_stop
        end=stop if self.overview else run['end'] if run else start+1
        self.laws.update(self.records[end-1].get('laws'))
        left=run['start'] if run else start
        if end not in self.cache:
            if len(self.cache)>=16:self.cache.pop(next(iter(self.cache)))
            self.cache[end]=network_turn(self.records,start,end) if self.network else turn(self.records[:end],self.day)
        self.stats,self.log,self.seen,self.fresh,total,unknown=self.cache[end]
        self.keys=list(self.stats)
        self.segment=run['path'] if run else []
        self.current_cast=run.get('casts') if run else None
        self.cast_target=run.get('target') if run else None
        self.new_cells=({n for r in self.records[left:end] for n in r['new']} & self.zone
                        if run else self.fresh)
        if not i and not self.overview:self.new_cells=set()
        stamp=self.records[end-1]['time']
        since=self.records[left]['time']
        turn_start=self.records[start]['time']
        self.visible=[o for o in self.objects if o[0] in self.seen and
                      (o[3] is None or o[3]>=turn_start)]
        self.until=stamp
        self.hire_stock={k:next((count for at,count in reversed(history) if at<=stamp),None)
                         for k,history in self.stock.items()}
        from banks import visible_sizes
        self.bank_sizes=visible_sizes(self.records,end)
        self.guards={g['node']:g for g in self.guard_log or ()
                     if g['node'] in self.seen and g['start']<=stamp
                     and (g.get('end') is None or g['end']>stamp)}
        self.completed,self.cleared=(set(),set()) if self.network else completed_fights(
            self.records,start,end,self.guard_log,self.guards,self.seen,self.visible,self.mirrored)
        empty=set()
        if self.visits is not None:
            from banks import mark
            self.cleared=set()
            for n,sid,_,_ in self.visible:
                if category(sid) not in ('Банк','Трофеи'):continue
                visited=self.visits.get(mark(n,sid))
                if visited is None or visited>stamp:continue
                empty.add((n,sid))
                if visited>=turn_start:self.cleared.add((n,sid))
        self.empty_banks=empty
        self.guard_button.config(text='⚔ '+str(len(self.guards)) if self.guard_log is not None else '⚔ —',
                                 state='normal' if self.guard_log is not None or self.completed else 'disabled')
        standing=[o for o in self.visible if o[3] is None or o[3]>stamp]
        self.update_important([o for o in standing if (o[0],o[1]) not in self.cleared and (o[0],o[1]) not in empty])
        buildings=structures(standing,self.records[0]['w'],self.records[0]['h'],self.mirrored) if standing else set()
        visited={h['node'] for row in self.records[:end] for h in row['heroes'].values()} if standing else set()
        self.city_slots={}
        for node,sid,_,_ in standing:
            if not sid.endswith('_city'):continue
            gate=city_gate(node,self.records[0]['w'],self.roads,visited)
            if gate is None and self.oriented:
                gate=node-2*self.records[0]['w']+(2 if node in self.mirrored else 0)
            if gate is not None:
                self.city_slots[node]=(gate,*city_slots(self.records,end,gate))
                buildings.add(node-2*self.records[0]['w']+(2 if gate==node-2*self.records[0]['w'] else 0))
        self.blocked=((self.terrain|buildings)&self.seen)-self.roads-visited
        self.show_links(since,stamp)
        self.discovered=[o for o in self.objects if o[0] in self.new_cells]
        self.total=total
        self.unknown=unknown
        self.key=run['hero'] if run else self.key if self.key in self.keys else next(iter(self.keys),None)
        self.list.delete(*self.list.get_children())
        for n,k in enumerate(self.keys):
            st=self.stats[k]
            sid=st['hero']['sid']
            mana=st['hero'].get('mana')
            suffix=f' {tr('· Мана')} {mana}' if mana is not None else ''
            summary='' if self.network else f"   ·   {st['mp']} {tr('ОД')}{suffix}"
            self.list.insert('','end',iid=k,image=self.icons.get(sid,27,'portrait') or '',
                             text=f"  {n+1}   {labels().get(sid,sid)}{summary}")
        if self.key:
            self.list.selection_set(self.key)
            self.list.see(self.key)
        desc=tr('Весь ход') if self.overview else f'{tr('Этап')} {i} / {len(self.runs)}' if i else tr('Начало хода')
        detail=tr('Законы фракции') if run and run.get('law_change') else '✦ '+spell_title(self.current_cast) if self.current_cast else f'+{len(self.new_cells)} {tr('клеток')}'
        if run and run.get('stat_change') and not self.current_cast and not run.get('law_change'):detail=tr('Характеристики героя')
        if self.network:detail=tr('Свои взаимодействия')
        self.progress.config(text=f'{desc}   ·   {detail}')
        self.info.config(text=f"{display_title(self.records[0]['title'])}   {tr('/   День')} {self.day}    {tr('·    Разведано')} {len(self.seen)} {tr('из')} {len(self.zone)}  ({len(self.seen)/max(1,len(self.zone)):.1%})")
        if self.records[0].get('multiplayer'):
            self.info.config(text=f"{display_title(self.records[0]['title'])} {tr('· День')} {self.day} {tr('· Сторона')} {self.records[0]['owner']+1} {tr('· Открыто')} {len(self.seen)} {tr('клеток')}")
        if self.network:
            side=self.records[0].get('owner')
            owner=f'{tr('Сторона')} {side+1}' if isinstance(side,int) else tr('Только свои точки')
            self.info.config(text=f"{display_title(self.records[0]['title'])} {tr('· День')} {self.day} · {owner}")
        self.show_detail()
        if follow and run:
            self.canvas.center_hero(run['hero'])

    def clear_links(self):
        for item in self.links.winfo_children():item.destroy()

    def show_links(self,since,until):
        self.clear_links()
        if not self.open_battle:return
        for stamp,path,hero in self.battles:
            if not since<=stamp<=until:continue
            title=datetime.fromtimestamp(stamp).strftime('%H:%M:%S')
            link=button(self.links,f'⚔  {title}   {hero}   →',lambda p=path:self.open_battle(p),GOLD)
            link.config(anchor='w',pady=3)
            link.pack(fill='x',pady=(0,4))

    def center_list_hero(self,event):
        key=self.list.identify_row(event.y)
        if not key:return
        self.stop()
        self.cancel_wheel()
        self.doll.hide()
        self.canvas.center_hero(key)
        return 'break'

    def select_hero(self,event=None):
        sel=self.list.selection()
        if not sel:return
        k=sel[0]
        if k==self.key:return
        if not self.overview:
            step=next((j for j,r in enumerate(self.runs,1) if r['hero']==k),None)
            if step:self.go(step);return
            self.summary()
        self.key=k
        self.show_detail()

    def next_legend(self,kind):
        targets=self.legend_targets.get(kind)
        if not targets:return
        key=self.path,self.day,self.stage,self.overview,kind,targets
        index=(self.last_legend[1]+1)%len(targets) if self.last_legend and self.last_legend[0]==key else 0
        self.last_legend=key,index
        target=targets[index]
        self.stop()
        self.cancel_wheel()
        self.canvas.center_object(*target,index,len(targets))
        for item,entry in self.important_rows.items():
            if entry==target:
                self.important_list.focus(item)
                self.important_list.selection_set(item)
                self.important_list.see(item)
                break

    def hide_important_tip(self,event=None):
        if self.important_tip is not None:
            self.important_tip.destroy()
            self.important_tip=None
        self.tip_row=None

    def hover_important(self,event):
        from banks import mark
        tree=self.important_list
        row=tree.identify_row(event.y)
        if row==self.tip_row:return
        self.hide_important_tip()
        if row not in self.important_rows:return
        node,sid=self.important_rows[row]
        kind=category(sid)
        level=self.bank_sizes.get(mark(node,sid))
        body=artifact_effect(sid) if kind=='Артефакт' else ''
        if level is not None:
            body=f'{tr('Размер')} {level} {tr('из 4')}' if level else tr('Разведано · размер не определён')
        elif kind=='Банк':
            body=tr('В записи нет данных о размере')
        root=tree.winfo_toplevel()
        color=FRAMES[kind][0]
        from hero_doll import framed
        outer=self.important_tip=tk.Frame(root,bg=BG)
        rim=framed(outer,BG)
        rim.pack()
        tip=tk.Frame(rim,bg=BG)
        tip.pack(padx=6,pady=6)
        self.tip_row=row
        icon=self.icons.get(sid,42,'tile',color)
        if icon:tk.Label(tip,image=icon,bg=BG).grid(row=0,column=0,rowspan=2,padx=(9,0),pady=8)
        from banks import reward
        prize=reward(sid,level) if (node,sid) not in self.empty_banks else None
        title=f'{tr(kind)} · {caption(sid)} ({level})' if level else caption(sid)
        if prize:
            unit,num,suffix=prize
            art=self.icons.get(unit,30)
            body=f'  ×{num}{suffix}' if num is not None else ''
        label(tip,title,color,10,True,wraplength=242,justify='left').grid(
            row=0,column=1,sticky='w',padx=10,pady=(8,2 if body and not prize else 8))
        if body or prize:label(tip,body,INK,10,wraplength=242,justify='left',image=(art or '') if prize else '',compound='left').grid(
            row=0 if prize else 1,column=2 if prize else 1,sticky='w',padx=(0,10) if prize else 10,pady=8 if prize else (0,9))
        x=tree.winfo_rootx()-root.winfo_rootx()-9
        y=tree.winfo_rooty()-root.winfo_rooty()+event.y
        outer.place(x=x,y=y,anchor='e')
        outer.lift()

    def update_important(self,standing):
        targets=defaultdict(set)
        for node,sid,_,_ in standing:
            kind=category(sid)
            if kind in self.legend_buttons:targets[kind].add((node,sid))
        self.legend_targets={kind:tuple(sorted(values)) for kind,values in targets.items()}
        for kind,b in self.legend_buttons.items():
            enabled=kind in self.legend_targets
            b.config(state='normal' if enabled else 'disabled',cursor='hand2' if enabled else '')
        groups=important_objects(standing,self.bank_sizes if standing else {})
        key=self.path,groups
        if key==self.important_key:return
        self.hide_important_tip()
        self.important_key=key
        tree=self.important_list
        previous=self.important_rows.get(tree.focus())
        tree.delete(*tree.get_children())
        self.important_rows.clear()
        total=sum(map(len,groups))
        self.important_title.config(text=f'{tr('Важные объекты ·')} {total}' if total else tr('Важные объекты · нет видимых'))
        if total:self.important_grid.pack(fill='x',pady=(3,0))
        else:self.important_grid.pack_forget()
        for i,entries in enumerate(groups):
            self.important_buttons[i].config(text=f'{IMPORTANT[i]} {len(entries)}',
                state='normal' if entries else 'disabled')
            ids=self.important_groups[i]
            ids.clear()
            for target,level in entries:
                _,sid=target
                title=caption(sid)
                if level:title+=f' ({level})'
                icon=self.icons.get(sid,22,'tile',FRAMES[category(sid)][0])
                item=tree.insert('','end',text=title,image=icon or '')
                ids.append(item)
                self.important_rows[item]=target
                if target==previous:
                    tree.selection_set(item)
                    tree.focus(item)
                    tree.see(item)

    def next_important(self,group):
        ids=self.important_groups[group]
        if not ids:return
        current=self.important_list.focus()
        pos=(ids.index(current)+1)%len(ids) if current in ids else 0
        self.goto_important(ids[pos])

    def goto_important(self,item):
        if item not in self.important_rows:return
        self.hide_important_tip()
        node,sid=self.important_rows[item]
        self.stop()
        self.cancel_wheel()
        self.important_list.focus(item)
        self.important_list.selection_set(item)
        self.important_list.see(item)
        self.canvas.center_object(node,sid,0,1)

    def locate_find(self,event):
        for tag in self.detail.tag_names(f'@{event.x},{event.y}'):
            targets=self.find_links.get(tag)
            if not targets:continue
            key=self.path,self.day,self.stage,self.overview,targets
            index=(self.last_find[1]+1)%len(targets) if self.last_find and self.last_find[0]==key else 0
            self.last_find=key,index
            self.cancel_wheel()
            self.stop()
            self.canvas.center_object(*targets[index],index,len(targets))
            return 'break'

    def show_detail(self):
        enabled=bool(self.hero_data(self.key))
        self.doll_button.config(state='normal' if enabled else 'disabled')
        self.book_button.config(state='normal' if enabled else 'disabled')
        if self.book.window:self.book.show(self.hero_data(self.key))
        self.hero.config(cursor='hand2' if enabled else '')
        t=self.detail
        if self.find_links:t.tag_delete(*self.find_links)
        self.find_links.clear()
        t.config(state='normal',cursor='')
        def link(start,targets):
            tag=f'find_{len(self.find_links)}'
            self.find_links[tag]=tuple(dict.fromkeys(targets))
            for name in ('locate',tag):t.tag_add(name,start,'end-1c')
        t.delete('1.0','end')
        def block(title,text):
            if not text or text=='—':return
            t.insert('end',title+'\n','head')
            t.insert('end',text+'\n\n')
        def chips(title,values,locations=None):
            if not values:return
            t.insert('end',title+'\n','head')
            for name,amount in values.items():
                start=t.index('end-1c')
                icon=self.icons.get('resource_'+name,23)
                if icon:t.image_create('end',image=icon,align='center')
                else:t.insert('end',RES.get(name,name))
                t.insert('end',f' {amount:,}    '.replace(',',' '))
                if locations:link(start,locations['resource_'+name])
            t.insert('end','\n\n')
        if self.key:
            st=self.stats[self.key]
            h=st['hero']
            self.hero.config(text='  '+labels().get(h['sid'],h['sid']),image=self.icons.get(h['sid'],38,'portrait',GOLD) or '')
            if self.network:
                width=self.records[0]['w']
                points=[self.records[run['start']] for i,run in enumerate(self.runs,1)
                        if run['hero']==self.key and (self.overview or i<=max(1,self.stage))]
                self.metrics.config(text=f'{tr('Подтверждённых взаимодействий:')} {len(points)}')
                block(tr('Точки героя'),'\n'.join(datetime.fromtimestamp(row['time']).strftime('%H:%M:%S')+
                      f"  ·  [{row['point'][1]%width}, {row['point'][1]//width}]" for row in reversed(points)))
                t.insert('end',tr('Пунктир соединяет известные позиции. Промежуточные шаги и бои в сетевой журнал не записываются.'),'note')
                t.config(state='disabled')
                t.yview_moveto(0)
                self.draw()
                return
            preset=f"  {tr('·  Набор')} {h['preset']+1}" if h.get('preset') in (0,1,2) else ''
            if 'mana' in h:preset=f" {tr('· Мана')} {h['mana']}"+preset
            self.metrics.config(text=f"{st['mp']} {tr('ОД · Осталось')} {h['mp']} · {h['xp']} {tr('опыта')}{preset}",wraplength=146)
            if self.current_cast and self.runs[self.stage-1]['hero']==self.key:
                current=self.runs[self.stage-1]
                block('✦ '+spell_title(self.current_cast),current.get('detail',''))
            history=[f"{tr('Этап')} {i} · {spell_title(run['casts'])}\n{run.get('detail','')}"
                     for i,run in enumerate(self.runs,1) if run.get('casts') and run['hero']==self.key
                     and (self.overview or i<=self.stage) and not (self.current_cast and i==self.stage)]
            if history:block(tr('✦ История заклинаний'),'\n'.join(history))
            if st['res']:chips(tr('Собрано за день · оценка'),st['res'])
            else:block(tr('Собрано за день · оценка'),tr('Нет отмеченных наград'))
        else:
            self.hero.config(text=tr('Нет героев'),image='')
            self.metrics.config(text='')
        if not self.mapstamp:
            t.insert('end',tr('В записи пока нет координат объектов.\n\n'),'note')
        else:
            from banks import mark,reward
            def insert_prize(prize):
                if not prize:return
                unit,num,suffix=prize
                art=self.icons.get(unit,24)
                if art:t.image_create('end',image=art,align='center')
                if num is not None:t.insert('end',f' ×{num}{suffix}')
            checked=[]
            for n,sid,_,_ in self.visible:
                if category(sid)!='Банк':continue
                level=self.bank_sizes.get(mark(n,sid))
                if level is not None:checked.append((n,sid,level))
            if checked:
                t.insert('end',tr('Проверенные банки\n'),'head')
                for n,sid,level in checked:
                    start=t.index('end-1c')
                    t.insert('end',caption(sid)+(f' ({level})  ' if level else tr(' · проверено')))
                    prize=reward(sid,level)
                    if (n,sid) in self.empty_banks:t.insert('end',tr(' · Пусто'))
                    else:insert_prize(prize)
                    link(start,[(n,sid)])
                    t.insert('end','\n')
                t.insert('end','\n')
            finds=self.discovered if self.overview or self.stage else self.visible
            resources=Counter()
            sites=Counter()
            locations=defaultdict(list)
            for n,sid,count,_ in finds:
                locations[sid].append((n,sid))
                if sid.startswith('resource_') and count:resources[sid[9:]]+=count
                else:sites[sid]+=1
            t.insert('end',(tr('Открыто на карте') if self.overview or self.stage else tr('Видно на старте'))+'\n','head')
            for sid,amount in sorted(sites.most_common(),key=lambda entry:category(entry[0]) not in FRAMES):
                start=t.index('end-1c')
                border=AMPLIFIERS[sid][1] if sid in AMPLIFIERS else None
                icon=self.icons.get(sid,24,'tile',border)
                if icon:t.image_create('end',image=icon,align='center',pady=2)
                t.insert('end','  '+caption(sid)+(f'  ×{amount}' if amount>1 else ''))
                if category(sid)=='Нычка':
                    unit=reward(sid)
                    if unit:insert_prize((unit[0],None,''))
                elif category(sid)=='Банк':
                    insert_prize(reward(sid))
                t.insert('end','\n')
                link(start,locations[sid])
                if category(sid)=='Артефакт':
                    t.insert('end',artifact_effect(sid)+'\n\n','note')
            chips(tr('Ресурсы на карте'),resources,locations)
            if not finds:t.insert('end',tr('Новых объектов нет\n'))
            if self.partial:t.insert('end',tr('Карта восстановлена частично. Ранее собранные объекты могут отсутствовать.\n\n'),'note')
        if self.key:
            for title,field in [(tr('Пополнение'),'gain'),(tr('Улучшено'),'upgrades'),(tr('Убыло'),'lost')]:
                block(title,describe(st[field],labels()))
            block(tr('Армия'),describe(h['army'],labels()))
        block(tr('Все герои · прирост'),describe(self.total,RES))
        if self.guard_log is None:t.insert('end',tr('В записи нет данных об охране.\n'),'note')
        if self.partial_terrain:t.insert('end',tr('В старой записи отмечены только занятые зданиями клетки.\n\n'),'note')
        t.config(state='disabled')
        t.yview_moveto(0)
        self.draw()

    def toggle_guards(self):
        self.show_guards=not self.show_guards
        self.guard_button.config(fg='#ff9986' if self.show_guards else DIM)
        self.draw()

    def toggle_blocks(self):
        self.show_blocks=not self.show_blocks
        self.barriers.config(text=tr('▲ Преграды') if self.show_blocks else tr('△ Преграды'),
                             fg='#edc69c' if self.show_blocks else DIM)
        self.draw()

    def toggle_map(self):
        self.cancel_wheel()
        self.full=not self.full
        self.scope.config(text=tr('Разведка') if self.full else tr('Респ'))
        self.zoom=1
        self.draw()

    def zoom_wheel(self,event):
        if event.delta and self.records:
            steps=max(1,abs(event.delta)//120)
            target=getattr(self,'wheel_target',self.zoom)
            self.wheel_target=max(1,min(3,target+(steps if event.delta>0 else -steps)))
            self.wheel_anchor=(event.x,event.y)
            if getattr(self,'wheel_job',None) is None:
                self.wheel_job=self.canvas.after(16,self.flush_wheel)
        return 'break'

    def flush_wheel(self):
        self.wheel_job=None
        target=self.wheel_target
        del self.wheel_target
        if self.records:self.magnify(target-self.zoom,self.wheel_anchor)

    def cancel_wheel(self):
        if getattr(self,'wheel_job',None) is not None:
            self.canvas.after_cancel(self.wheel_job)
            self.wheel_job=None
            del self.wheel_target

    def magnify(self,d,anchor=None):
        self.cancel_wheel()
        zoom=max(1,min(3,self.zoom+d))
        if zoom==self.zoom:return
        self.doll.hide()
        self.zoom=zoom
        self.canvas.paint(self,anchor,zoom_only=True)

    def draw(self):
        self.canvas.paint(self)

