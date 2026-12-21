from localization import tr
"""Shared hover card for the hero at the selected replay instant."""
import queue, json
from functools import lru_cache
from tkinter import ttk
import threading
import tkinter as tk
from equipment import saved_equipment
from replay import labels

GOLD='#ffcb70'
TEAL='#74ded6'
INK='#edf3fa'
DIM='#96acbf'
BASE='#101c2a'
# Index into the ordered hero_doll slots. Keep left and right on the corresponding screen sides.
LAYOUT=[
    (5,46,58,tr('Плащ')),(3,132,58,tr('Голова')),(13,218,58,tr('Особый')),
    (0,46,114,tr('Левая рука')),(1,218,114,tr('Правая рука')),
    (7,46,170,tr('Кольцо I')),(2,132,170,tr('Доспех')),(8,218,170,tr('Кольцо II')),
    (6,89,228,tr('Пояс')),(4,175,228,tr('Обувь')),
    *[(9+i,34+65*i,285,tr('Предмет ')+str(i+1)) for i in range(4)]
]


def item_name(sid):
    names=labels()
    if sid.startswith(('magic_scroll_artifact_','enchanted_magic_scroll_artifact_')):
        magic=sid.split('magic_scroll_artifact_',1)[1]
        prefix=tr('Зачарованный свиток') if sid.startswith('enchanted_') else tr('Свиток')
        return prefix+' · '+names.get(magic,names.get(magic+'_name',magic))
    return names.get(sid+'_name',names.get(sid,sid))


@lru_cache(maxsize=1)
def skill_names():
    result={}
    try:
        from game_assets import z
        for kind in ('skills','sub_skills'):
            path=f'DB/heroes_skills/{kind}/{kind}.json'
            for row in json.loads(z.read(path).decode('utf-8-sig'),strict=False)['array']:
                result[row['id']]=row['name']
    except (ImportError,OSError,KeyError,ValueError,RuntimeError):pass
    return result


def skill_rows(skills):
    if not isinstance(skills,list):return []
    names=skill_names()
    def title(code):
        return labels().get(names.get(code,code+'_name'),code)
    rows=[]
    for row in skills[:12]:
        if not isinstance(row,list) or len(row)!=3:continue
        code,level,chosen=row
        if not isinstance(code,str) or not isinstance(level,int) or not 1<=level<=5:continue
        if not isinstance(chosen,list):continue
        rows.append((title(code),level,[title(b) for b in chosen[:5] if isinstance(b,str)]))
    return rows


def framed(host,bg=BASE):
    rim=tk.Canvas(host,bg=bg,highlightthickness=0,bd=0,width=1,height=1)
    def paint(event):
        w,h=event.width-1,event.height-1
        rim.delete('trim')
        rim.create_rectangle(2,2,w-2,h-2,outline='#416077',tags='trim')
        for x,dx in ((2,1),(w-2,-1)):
            for y,dy in ((2,1),(h-2,-1)):
                rim.create_line(x+16*dx,y,x+5*dx,y,x,y+5*dy,x,y+16*dy,fill='#cf9e57',tags='trim')
                rim.create_rectangle(x-1,y-1,x+1,y+1,outline=GOLD,tags='trim')
    rim.bind('<Configure>',paint)
    return rim


def notebook_trim(style,root):
    # Nine-slice borders keep every tab the same height, including the selected tab.
    def tile(fill,edge,accent):
        im=tk.PhotoImage(master=root,width=17,height=17)
        im.put(edge,to=(1,1,16,16))
        im.put(fill,to=(2,2,15,15))
        im.put(accent,to=(4,14,13,16))
        for x in (1,13):im.put(accent,to=(x,1,x+3,3))
        return im
    root.tab_skins=[tile('#1d3041','#39536a','#50748a'),tile('#29415a','#79bdbd',TEAL),tile('#284357','#a88a55',GOLD)]
    idle,hover,selected=root.tab_skins
    style.element_create('Logger.tab','image',idle,('selected',selected),('active',hover),border=6,sticky='nsew')
    style.layout('TNotebook.Tab',[('Logger.tab',dict(sticky='nsew',children=[
        ('Notebook.padding',dict(sticky='nsew',children=[('Notebook.label',dict(sticky=''))]))]))])
    style.configure('TNotebook.Tab',expand=(0,0,0,0),padding=(8,7))
    style.map('TNotebook.Tab',expand=[('selected',(0,0,0,0))],foreground=[('selected',GOLD),('active',TEAL)])

def icon_button(btn,kind):
    btn.image=control_icon(btn,kind)
    btn.config(image=btn.image,width=32,height=32,highlightthickness=1,
               highlightbackground='#47647b',highlightcolor=GOLD,relief='flat',bd=0)
    btn.bind('<Enter>',lambda e:btn.config(highlightbackground=GOLD),add='+')
    btn.bind('<Leave>',lambda e:btn.config(highlightbackground='#47647b'),add='+')
    btn.pack(side='right',padx=(4,1))
    return btn

def control_icon(parent,book):
    from scout_icons import Image,ImageTk,ImageDraw
    im=Image.new('RGBA',(96,96))
    d=ImageDraw.Draw(im)
    if book=='laws':
        d.rounded_rectangle((19,10,77,83),7,'#ffdea2',GOLD,3)
        for y in (22,33,44):d.line((29,y,66,y),'#855326',4)
        d.rounded_rectangle((9,4,87,16),6,GOLD,BASE,3)
        d.rounded_rectangle((9,74,87,86),6,GOLD,BASE,3)
        d.polygon([(49,62),(72,62),(76,93),(61,85),(49,94)],TEAL)
        d.ellipse((41,44,80,83),'#9d3646',GOLD,4)
        d.polygon([(61,51),(72,63),(61,75),(50,63)],GOLD)
    elif book:
        for side in (-1,1):
            def points(*pairs):return [(48+side*x,y) for x,y in pairs]
            d.polygon(points((0,27),(43,14),(43,77),(0,86)),GOLD)
            d.polygon(points((2,25),(37,10),(37,69),(2,81)),BASE)
            d.polygon(points((4,28),(34,15),(34,66),(4,77)),'#ffdea2')
            for y in (36,47,58):d.line(points((9,y),(29,y-8)),'#855326',4)
        d.line((48,27,48,85),TEAL,5)
    else:
        d.ellipse((33,4,63,34),GOLD)
        d.polygon([(9,44),(29,34),(48,46),(67,34),(87,44),(92,62),(72,58),(63,76),(70,89),(26,89),(33,76),(24,58),(4,62)],GOLD)
        d.polygon([(25,44),(48,54),(71,44),(59,73),(37,73)],BASE)
        d.polygon([(48,50),(56,60),(48,70),(40,60)],TEAL)
    return ImageTk.PhotoImage(im.resize((24,24),Image.Resampling.LANCZOS),master=parent)


@lru_cache(maxsize=1)
def world_ids():
    result=set()
    try:
        from game_assets import z
        for path in z.namelist():
            if path.startswith('DB/magics/world_') and path.endswith('.json'):
                result.update(m['id'] for m in json.loads(z.read(path).decode('utf-8-sig'),strict=False)['array'])
    except (ImportError,OSError,KeyError,ValueError,RuntimeError):pass
    return result


def book_pages(hero):
    world,battle={},{}
    for sid in hero.get('world_spells',hero.get('magic',{})):
        world[sid]=''
    for sid,level,learned in hero.get('spells') or []:
        page=world if sid in world or sid in world_ids() else battle
        page[sid]=(f'{tr('Ур.')} {level}' if level else '')+('' if learned else '  ◇')
    return world,battle


DOLL_WIDTH=536
BOOK_WIDTH=376
BOOK_HEIGHT=368


def panel_position(root,height,book=False):
    # Leave space for both windows, regardless of which one opens first.
    screen=root.winfo_screenwidth()
    offset=DOLL_WIDTH+36
    center=root.winfo_rootx()+(root.winfo_width()-DOLL_WIDTH)//2
    left=max(8,min(center,screen-offset-BOOK_WIDTH-16))
    x=max(0,min(left+offset,screen-BOOK_WIDTH-16)) if book else left
    y=root.winfo_rooty()+(root.winfo_height()-height)//2
    return f'+{x}+{max(0,min(y,root.winfo_screenheight()-height-56))}'


class EffectTip:
    """One popup per view, with lazy detail lookup and no focus transfer."""
    def __init__(self,widget,lookup):
        self.widget=widget
        self.key=self.popup=self.timer=None
        def motion(e):
            key=lookup(e)
            if self.key==key:return
            self.hide()
            if key:
                self.key=key
                self.timer=widget.after(140,self.show)
        widget.bind('<Motion>',motion,add='+')
        for event in ('<Leave>','<Unmap>','<Destroy>','<ButtonPress>','<MouseWheel>','<Configure>'):
            widget.bind(event,self.hide,add='+')

    def hide(self,event=None):
        self.key=None
        if self.timer:self.widget.after_cancel(self.timer)
        self.timer=None
        if self.popup:self.popup.destroy()
        self.popup=None

    def show(self):
        from artifact_effects import effect_details
        self.timer=None
        if not self.key:return
        kind,sid,level,title=self.key
        body,meta=effect_details(kind,sid,level)
        w=self.widget
        pop=self.popup=tk.Toplevel(w,bg=BASE)
        pop.withdraw()
        pop.overrideredirect(True)
        pop.transient(w.winfo_toplevel())
        rim=framed(pop)
        rim.pack()
        if level and (kind!='item' or level>1):title+=f'  {tr('·  Ур.')} {level}'
        for value,color,bold in ((title,GOLD,True),(body or tr('Описание недоступно'),INK,False),(meta,TEAL,False)):
            if value:
                tk.Label(rim,text=value,bg=BASE,fg=color,font=('Segoe UI',10,'bold' if bold else 'normal'),
                         wraplength=304,justify='left').pack(anchor='w',padx=13,pady=(10 if bold else 3,0))
        tk.Frame(rim,bg=BASE,height=10).pack()
        pop.update_idletasks()
        if self.popup is not pop:return
        width,height=pop.winfo_reqwidth(),pop.winfo_reqheight()
        x,y=w.winfo_pointerxy()
        sw,sh=w.winfo_screenwidth(),w.winfo_screenheight()
        x=x+16 if x+width+22<=sw else x-width-16
        y=y+18 if y+height+24<=sh else y-height-12
        pop.geometry(f'+{max(0,x)}+{max(0,y)}')
        pop.deiconify()
        pop.lift()


def row_tips(tree,bar):
    tree.effects={}
    tree.tip=EffectTip(tree,lambda e:tree.effects.get(tree.identify_row(e.y)))
    def scroll(a,b):
        tree.tip.hide()
        bar.set(a,b)
    tree.configure(yscrollcommand=scroll)


class Laws:
    def __init__(self,parent,make_button):
        self.window=self.data=None
        self.button=make_button(parent,tr('Законы'),self.toggle)
        icon_button(self.button,'laws')
        self.button.config(state='disabled')
        self.button.bind('<Unmap>',lambda e:self.hide(),add='+')

    def hide(self):
        if self.window:self.window.destroy()
        self.window=None

    def toggle(self):
        if self.window:return self.hide()
        if hasattr(self,'before_open'):self.before_open()
        w=self.window=tk.Toplevel(self.button,bg=BASE)
        w.title(tr('Законы фракции'))
        root=self.button.winfo_toplevel()
        w.transient(root)
        w.geometry('400x320'+panel_position(root,320))
        w.minsize(320,180)
        w.protocol('WM_DELETE_WINDOW',self.hide)
        w.bind('<Escape>',lambda e:self.hide())
        self.title=tk.Label(w,bg=BASE,fg=GOLD,font=('Segoe UI',11,'bold'))
        self.title.pack(anchor='w',padx=14,pady=9)
        rim=framed(w)
        rim.pack(fill='both',expand=True,padx=8,pady=(0,8))
        tree=self.tree=ttk.Treeview(rim,style='Inset.Treeview',show='tree',columns=('level',),selectmode='none')
        tree.column('#0',width=270,minwidth=170)
        tree.column('level',width=70,anchor='center',stretch=False)
        bar=ttk.Scrollbar(rim,command=tree.yview)
        bar.pack(side='right',fill='y',padx=(0,6),pady=6)
        row_tips(tree,bar)
        tree.pack(fill='both',expand=True,padx=6,pady=6)
        self.render()

    def update(self,data):
        if self.data==data:return
        self.data=data
        self.button.config(state='normal' if data is not None else 'disabled')
        if data is None:self.hide()
        elif self.window:self.render()

    def render(self):
        self.tree.tip.hide()
        self.tree.effects.clear()
        levels=self.data['levels']
        self.title.config(text=f"{tr('Законы  ·')}  {len(levels)}     {tr('Потрачено очков  ·')}  {self.data['spent']}")
        self.tree.delete(*self.tree.get_children())
        if not levels:self.tree.insert('','end',text=tr('  Законы пока не приняты'))
        for sid,level in levels.items():
            title=labels().get(sid+'_name',sid)
            item=self.tree.insert('','end',text='  '+title,values=(f'{tr('Ур.')} {level}',))
            self.tree.effects[item]=('law',sid,level,title)


class SpellBook:
    def __init__(self,parent,icons):
        self.parent,self.icons=parent,icons
        self.window=None

    def hide(self):
        if self.window:self.window.destroy()
        self.window=None

    def show(self,data):
        if not data:return self.hide()
        hero,_,day,_,_=data
        if not self.window:
            if hasattr(self,'before_open'):self.before_open()
            w=self.window=tk.Toplevel(self.parent,bg=BASE)
            w.title(tr('Книга магии'))
            w.transient(self.parent.winfo_toplevel())
            w.protocol('WM_DELETE_WINDOW',self.hide)
            w.bind('<Escape>',lambda e:self.hide())
            w.geometry(f'{BOOK_WIDTH}x{BOOK_HEIGHT}'+panel_position(self.parent.winfo_toplevel(),BOOK_HEIGHT,True))
            w.minsize(330,230)
            header=tk.Frame(w,bg=BASE)
            header.pack(fill='x',padx=12,pady=10)
            self.mana=tk.Label(header,bg=BASE,fg=TEAL,font=('Segoe UI',11,'bold'))
            self.mana.pack(side='right',padx=(6,0))
            self.title=tk.Label(header,bg=BASE,fg=GOLD,font=('Segoe UI',11,'bold'),compound='left',wraplength=205,justify='left')
            self.title.pack(side='left')
            self.note=tk.Label(w,bg=BASE,fg=DIM,font=('Segoe UI',9),wraplength=310)
            self.note.pack(side='bottom',pady=5)
            rim=framed(w)
            rim.pack(fill='both',expand=True,padx=8)
            self.tabs=ttk.Notebook(rim)
            self.tabs.pack(fill='both',expand=True,padx=6,pady=6)
            self.rows=[]
            for title in (tr('Походные'),tr('Боевые')):
                frame=tk.Frame(self.tabs,bg=BASE)
                self.tabs.add(frame,text=title)
                tree=ttk.Treeview(frame,style='Inset.Treeview',show='tree',columns=('level',),selectmode='none')
                tree.column('#0',width=225,minwidth=130)
                tree.column('level',width=68,stretch=False,anchor='center')
                bar=ttk.Scrollbar(frame,command=tree.yview)
                row_tips(tree,bar)
                bar.pack(side='right',fill='y')
                tree.pack(fill='both',expand=True)
                self.rows.append(tree)
        names=labels()
        sid=hero['sid']
        self.title.config(text=f'  {names.get(sid,sid)} {tr('· День')} {day}',image=self.icons.get(sid,32,'portrait',GOLD) or '')
        mana=hero.get('mana')
        self.mana.config(text=tr('Мана  ')+(str(mana) if mana is not None else '—'))
        full=hero.get('spells') is not None
        notes=[]
        if 'world_spells' not in hero:notes.append(tr('Походные — только применённые в записи.'))
        if not full:notes.append(tr('Боевые не записаны.'))
        elif any(not s[2] for s in hero['spells']):notes.append(tr('◇  Не изучено постоянно'))
        self.note.config(text=' '.join(notes))
        def title(k):
            key='neutral_1_magic_change_use_necromancy' if k=='change_use_necromancy' else k
            return names.get(key+'_name',names.get(key,k))
        levels={sid:level for sid,level,_ in hero.get('spells') or []}
        for i,page in enumerate(book_pages(hero)):
            tree=self.rows[i]
            tree.tip.hide()
            tree.effects.clear()
            tree.delete(*tree.get_children())
            known=full if i else 'world_spells' in hero
            self.tabs.tab(i,text=(tr('Походные'),tr('Боевые'))[i]+(f'  {len(page)}' if known else ''))
            if not page:tree.insert('','end',text=tr('Нет заклинаний') if known else tr('Нет данных в записи'))
            for k in sorted(page,key=title):
                item=tree.insert('','end',text='  '+title(k),image=self.icons.get(k,22) or '',values=(page[k],))
                tree.effects[item]=('spell',k,levels.get(k),title(k))


class Doll:
    def __init__(self,parent,icons,pinned=False):
        self.pinned=pinned
        self.army=None
        self.parent=parent
        self.icons=icons
        self.stats=None
        self.key=self.timer=self.win=self.leave_timer=None
        self.generation=0

    def bind(self,widget,lookup):
        for event in ('<Enter>','<Motion>'):
            widget.bind(event,lambda e:self.motion(e,lookup(e)),add='+')
        widget.bind('<Leave>',self.leave,add='+')
        for event in ('<ButtonPress>','<Unmap>'):
            widget.bind(event,lambda e:self.hide(),add='+')

    def cancel_leave(self,event=None):
        if self.leave_timer:self.parent.after_cancel(self.leave_timer)
        self.leave_timer=None

    def leave(self,event):
        self.cancel_leave()
        if not self.win:return self.hide()
        self.leave_timer=self.parent.after(240,self.hide)

    def hide(self):
        self.cancel_leave()
        self.generation+=1
        self.key=None
        if self.timer:self.parent.after_cancel(self.timer)
        self.timer=None
        if self.win:self.win.destroy()
        self.win=None

    def motion(self,event,data):
        self.cancel_leave()
        if not data:
            self.hide()
            return
        hero,seed,day,stamp,identity=data
        sid=hero.get('sid') or hero.get('hero')
        if not sid:
            self.hide()
            return
        self.x,self.y=event.x_root,event.y_root
        self.army=hero.get('army')
        self.stats=hero.get('stats')
        key=(event.widget,sid,identity,seed,day,stamp,self.army,self.stats,hero.get('skills'),hero.get('equipment'),hero.get('preset'))
        if key==self.key:return
        self.hide()
        self.key=key
        self.timer=self.parent.after(120,lambda:self.show(sid,hero.get('equipment'),seed,day,stamp,identity))

    def open_snapshot(self,data,network=False):
        from datetime import datetime
        hero,seed,day,stamp,identity=data
        self.hide()
        sid=hero['sid']
        gear=hero.get('equipment')
        self.army=hero.get('army')
        self.stats=hero.get('stats')
        self.key=(hero.get('skills'),gear,hero.get('preset'))
        self.title=f"{tr('Разбежка ·')} {labels().get(sid,sid)} {tr('· День')} {day} · {datetime.fromtimestamp(stamp):%H:%M:%S}"
        self.show(sid,gear,seed,day,stamp,identity,allow_save=not network)

    def show(self,sid,gear,seed,day,stamp,identity,allow_save=True):
        self.timer=None
        if (isinstance(gear,list) and len(gear)==14 and all(
                v is None or (isinstance(v,list) and len(v)==2 and isinstance(v[0],str)
                and isinstance(v[1],int)) for v in gear)):
            preset=self.key[-1]
            self.draw(sid,gear,f'{tr('Набор')} {preset+1} {tr('из 3 · в записи')}' if preset in (0,1,2) else tr('Экипировка в записи'),self.key[-3])
            return
        if not allow_save:
            self.draw(sid,None,tr('Экипировка не записана'),self.key[-3])
            return
        # Older recordings can lack gear. Don't delay the recorded army/skills
        # while local saves are being scanned.
        self.draw(sid,None,tr('Поиск экипировки в сохранениях…'),self.key[-3])
        token=self.generation
        result=queue.SimpleQueue()
        def load():
            try:result.put(saved_equipment(seed,day,stamp,sid,identity))
            except Exception:result.put(None)
        def done():
            if token!=self.generation:return
            if result.empty():
                self.timer=self.parent.after(50,done)
                return
            self.timer=None
            items,source,skills=result.get() or (None,tr('Экипировка не записана'),None)
            if self.win:self.win.destroy()
            self.draw(sid,items,source,self.key[-3] if self.key[-3] is not None else skills)
        threading.Thread(target=load,daemon=True).start()
        done()

    def draw(self,sid,gear,source,skills=None):
        root=self.parent.winfo_toplevel()
        count=sum(bool(x) for x in gear or ())
        step=16
        rows=skill_rows(skills)
        width=DOLL_WIDTH
        army=self.army
        stacks=list(army.items()) if isinstance(army,dict) else []
        army_height=30+max(1,(len(stacks)+1)//2)*32
        lines=sum(max(1,len(b)) for _,_,b in rows)
        height=max(316+max(1,count)*step,66+(36+len(rows)*24+lines*16 if rows else 0)+army_height)
        # Prefer an overlay within Logger so hover never depends on the window
        # manager raising a separate popup, including on secondary monitors.
        if not self.pinned:
            px=self.x-root.winfo_rootx()
            py=self.y-root.winfo_rooty()
            space=root.winfo_width()-px
            embedded=(max(px,space)>=width+32 and root.winfo_height()>=height+14)
        else:embedded=False
        if embedded:
            win=self.win=tk.Frame(root,bg=BASE)
        else:
            win=self.win=tk.Toplevel(self.parent)
            win.withdraw()
            if self.pinned:
                win.title(self.title)
                win.protocol('WM_DELETE_WINDOW',self.hide)
                win.bind('<Escape>',lambda e:self.hide())
                win.resizable(False,False)
            else:win.overrideredirect(True)
            win.transient(root)

        viewport=min(height,root.winfo_screenheight()-70)
        rim=framed(win)
        rim.pack(fill='both',expand=True)
        c=tk.Canvas(rim,width=width,height=viewport,bg=BASE,highlightthickness=0)
        if viewport<height:
            c.configure(scrollregion=(0,0,width,height),yscrollincrement=16)
            if self.pinned:
                scroll=ttk.Scrollbar(rim,command=c.yview)
                scroll.pack(side='right',fill='y',padx=(0,6),pady=6)
                c.config(yscrollcommand=scroll.set)
                c.bind('<MouseWheel>',lambda e:c.yview_scroll(-3 if e.delta>0 else 3,'units'))
            else:c.yview_moveto(1)
        c.pack(padx=6,pady=6)
        if not self.pinned:
            c.bind('<Enter>',self.cancel_leave,add='+')
            c.bind('<Leave>',self.leave,add='+')
        slots=[]
        def artifact_at(e):
            y=c.canvasy(e.y)
            return next((data for l,t,r,b,data in slots if l<=e.x<=r and t<=y<=b),None)
        c.tip=EffectTip(c,artifact_at)
        def full_name(event,value):
            c.delete('full_name')
            item=c.create_text(0,0,text=value,font=('Segoe UI',-12),width=width-24,anchor='nw',fill=INK,tags='full_name')
            l,t,r,b=c.bbox(item)
            x=max(6,min(event.x,width-(r-l)-7))
            y=c.canvasy(event.y)+(14 if event.y<120 else -(b-t)-14)
            c.move(item,x,y)
            l,t,r,b=c.bbox(item)
            box=c.create_rectangle(l-4,t-3,r+4,b+3,fill=BASE,outline=GOLD,tags='full_name')
            c.tag_lower(box,item)
        def text(x,y,value,color=DIM,size=12,anchor='center',bold=False,limit=None,expand=True):
            font=('Segoe UI',-size,'bold' if bold else 'normal')
            item=c.create_text(x,y,text=value,anchor=anchor,fill=color,font=font)
            if limit and c.bbox(item)[2]>limit:
                if self.pinned and expand:
                    c.tag_bind(item,'<Enter>',lambda e:full_name(e,str(value)))
                    c.tag_bind(item,'<Leave>',lambda e:c.delete('full_name'))
                title=str(value)
                while len(title)>1 and c.bbox(item)[2]>limit:
                    title=title[:-1]
                    c.itemconfigure(item,text=title+'…')
            return item
        text(10,12,labels().get(sid,sid),GOLD,14,'w',True,208)
        text(256,12,f'{count} / 14' if gear else '—',TEAL,12,'e',True)
        text(10,29,source,DIM,11,'w',limit=258)
        c.create_line(132,58,132,195,89,228,175,228,132,195,fill='#304963',width=2)
        c.create_line(46,170,46,58,132,114,218,58,218,170,fill='#304963',width=2)
        c.create_line(46,114,218,114,fill='#304963',width=2)
        c.create_line(10,261,254,261,fill='#354e64')
        portrait=self.icons.get(sid,58,'portrait',GOLD)
        if portrait:c.create_image(132,114,image=portrait)
        shown=0
        for index,x,y,caption in LAYOUT:
            item=gear[index] if gear else None
            c.create_rectangle(x-17,y-17,x+17,y+17,fill='#1d3043',outline=GOLD if item else '#3a5064')
            if item:
                code,level=item
                icon=self.icons.get(code,31) or self.icons.get(code.split('magic_scroll_artifact_',1)[-1],30)
                if icon:c.create_image(x,y,image=icon)
                else:text(x,y,'◆',GOLD,14)
                if level>1:
                    c.create_oval(x+3,y+3,x+19,y+19,fill=BASE,outline=GOLD)
                    text(x+11,y+11,str(level),GOLD,11,bold=True)
                row=319+step*shown
                title=item_name(code)
                text(10,row,title,INK,12,'w',limit=259,expand=False)
                data=('item',code,level,title)
                slots.extend([(x-17,y-17,x+19,y+19,data),(8,row-8,259,row+7,data)])
                shown+=1
            else:text(x,y,'·' if gear else '?','#66829a',13)
        if not shown:text(132,318,tr('Нет надетых артефактов') if gear else tr('Нет данных для этого момента'),DIM)
        c.create_rectangle(264,0,width,height,fill='#142436',outline='#354e64')
        stats=self.stats or {}
        for i,(key,title) in enumerate((('attack',tr('Атака')),('defence',tr('Защита')),
                ('power',tr('Сила магии')),('knowledge',tr('Знания')),('morale',tr('Мораль')),('luck',tr('Удача')))):
            x=271+131*(i%2)
            y=14+19*(i//2)
            value=stats.get(key)
            c.create_rectangle(x,y-8,x+125,y+8,fill='#1d3043',outline='')
            text(x+6,y,title,INK,12,'w')
            text(x+119,y,'—' if value is None else str(value),
                 DIM if value is None else '#ff9986' if value<0 else TEAL,13,'e',True)
        c.create_line(274,65,width-10,65,fill='#416077')
        army_top=height-army_height if rows else 66
        if rows:
            text(274,80,tr('Навыки'),GOLD,14,'w',True)
            text(width-10,80,tr('Выбранные бонусы'),TEAL,11,'e')
            y=94
            for title,level,bonuses in rows:
                c.create_line(274,y,width-10,y,fill='#354e64')
                cy=y+12
                c.create_polygon(282,cy-9,291,cy,282,cy+9,273,cy,fill='#473d2c',outline=GOLD)
                text(282,cy,level,GOLD,11,bold=True)
                text(297,cy,title,INK,12,'w',True,475)
                for i in range(5):
                    x=480+i*10
                    c.create_rectangle(x,cy-2,x+7,cy+2,fill=GOLD if i<level else '#344b60',outline='')
                y+=24
                for bonus in bonuses or [None]:
                    text(282,y+8,'◆' if bonus else '·',TEAL if bonus else DIM,10)
                    text(297,y+8,bonus or tr('Бонусы не выбраны'),TEAL if bonus else DIM,11,'w',limit=530)
                    y+=16
        c.create_line(274,army_top,width-10,army_top,fill='#354e64')
        text(274,army_top+14,tr('Армия'),GOLD,14,'w',True)
        if not stacks:
            text(274,army_top+41,tr('Нет отрядов') if army=={} else tr('Армия не записана'),DIM,12,'w')
        for i,(unit,quantity) in enumerate(stacks):
            x=271+132*(i%2)
            y=army_top+41+32*(i//2)
            icon=self.icons.get(unit,26)
            if icon:c.create_image(x+13,y,image=icon)
            title=labels().get(unit+'_name',labels().get(unit,unit))
            text(x+29,y-7,title,INK,11,'w',limit=x+129)
            text(x+29,y+7,'× '+str(quantity),TEAL,12,'w',True)
        if embedded:
            x=px+16 if space>=width+32 else px-width-28
            y=max(0,min(py-40,root.winfo_height()-height-13))
            win.place(x=x,y=y)
            win.lift()
            return
        if self.pinned:
            win.geometry(panel_position(root,viewport))
            win.deiconify()
            win.lift()
            win.focus_set()
            return
        x=self.x+18 if self.x+width+35<win.winfo_screenwidth() else self.x-width-30
        y=max(0,min(self.y-40,win.winfo_screenheight()-height-38))
        win.geometry(f'+{max(0,x)}+{y}')
        win.deiconify()
        win.lift()
