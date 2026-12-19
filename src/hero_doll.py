"""Shared hover card for the hero at the selected replay instant."""
import queue, json
from functools import lru_cache
import threading
import tkinter as tk
from equipment import saved_equipment
from replay import labels

GOLD='#ffcb70'
TEAL='#74ded6'
INK='#edf3fa'
DIM='#96acbf'
BASE='#101c2a'
# Index into the ordered hero_doll slots. Left and right are the hero's.
LAYOUT=[
    (5,64,76,'Плащ'),(3,180,76,'Голова'),(13,296,76,'Особый'),
    (1,64,154,'Правая рука'),(0,296,154,'Левая рука'),
    (7,64,232,'Кольцо I'),(2,180,232,'Доспех'),(8,296,232,'Кольцо II'),
    (6,122,309,'Пояс'),(4,238,309,'Обувь'),
    *[(9+i,51+86*i,394,'Предмет '+str(i+1)) for i in range(4)]
]


def item_name(sid):
    names=labels()
    if sid.startswith('magic_scroll_artifact_'):
        magic=sid[len('magic_scroll_artifact_'):]
        return 'Свиток · '+names.get(magic,names.get(magic+'_name',magic))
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


class Doll:
    def __init__(self,parent,icons,pinned=False):
        self.pinned=pinned
        self.army=None
        self.parent=parent
        self.icons=icons
        self.key=self.timer=self.win=None
        self.generation=0

    def bind(self,widget,lookup):
        for event in ('<Enter>','<Motion>'):
            widget.bind(event,lambda e:self.motion(e,lookup(e)),add='+')
        for event in ('<Leave>','<ButtonPress>','<Unmap>'):
            widget.bind(event,lambda e:self.hide(),add='+')

    def hide(self):
        self.generation+=1
        self.key=None
        if self.timer:self.parent.after_cancel(self.timer)
        self.timer=None
        if self.win:self.win.destroy()
        self.win=None

    def motion(self,event,data):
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
        key=(event.widget,sid,identity,seed,day,stamp,self.army,hero.get('skills'),hero.get('equipment'),hero.get('preset'))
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
        self.key=(hero.get('skills'),gear,hero.get('preset'))
        self.title=f"Разбежка · {labels().get(sid,sid)} · День {day} · {datetime.fromtimestamp(stamp):%H:%M:%S}"
        self.show(sid,gear,seed,day,stamp,identity,allow_save=not network)

    def show(self,sid,gear,seed,day,stamp,identity,allow_save=True):
        self.timer=None
        if (isinstance(gear,list) and len(gear)==14 and all(
                v is None or (isinstance(v,list) and len(v)==2 and isinstance(v[0],str)
                and isinstance(v[1],int)) for v in gear)):
            preset=self.key[-1]
            self.draw(sid,gear,f'Набор {preset+1} из 3 · в записи' if preset in (0,1,2) else 'Экипировка в записи',self.key[-3])
            return
        if not allow_save:
            self.draw(sid,None,'Экипировка не записана',self.key[-3])
            return
        # Older recordings can lack gear. Don't delay the recorded army/skills
        # while local saves are being scanned.
        self.draw(sid,None,'Поиск экипировки в сохранениях…',self.key[-3])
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
            items,source,skills=result.get() or (None,'Экипировка не записана',None)
            if self.win:self.win.destroy()
            self.draw(sid,items,source,self.key[-3] if self.key[-3] is not None else skills)
        threading.Thread(target=load,daemon=True).start()
        done()

    def draw(self,sid,gear,source,skills=None):
        root=self.parent.winfo_toplevel()
        screen=root.winfo_screenheight()
        count=sum(bool(x) for x in gear or ())
        step=min(18,max(14,(screen-480)//max(1,count)))
        height=447+max(1,count)*step
        rows=skill_rows(skills)
        width=706
        army=self.army
        stacks=list(army.items()) if isinstance(army,dict) else []
        army_height=36+max(1,(len(stacks)+1)//2)*37
        lines=sum(max(1,len(b)) for _,_,b in rows)
        height=max(height,min(screen-54,64+len(rows)*32+lines*19+army_height))
        # Prefer an overlay within Logger so hover never depends on the window
        # manager raising a separate popup, including on secondary monitors.
        if not self.pinned:
            px=self.x-root.winfo_rootx()
            py=self.y-root.winfo_rooty()
            space=root.winfo_width()-px
            embedded=(max(px,space)>=width+22 and root.winfo_height()>=height+4)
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

        c=tk.Canvas(win,width=width,height=height,bg=BASE,highlightthickness=1,highlightbackground='#537089')
        c.pack()
        def text(x,y,value,color=DIM,size=9,anchor='center',bold=False):
            return c.create_text(x,y,text=value,anchor=anchor,fill=color,font=('Segoe UI',size,'bold' if bold else 'normal'))
        text(14,17,labels().get(sid,sid),GOLD,11,'w',True)
        text(346,17,f'{count} / 14' if gear else '—',TEAL,10,'e',True)
        text(14,37,source,DIM,9,'w')
        c.create_line(180,70,180,260,122,309,238,309,180,260,fill='#304963',width=2)
        c.create_line(64,232,64,76,180,154,296,76,296,232,fill='#304963',width=2)
        c.create_line(64,154,296,154,fill='#304963',width=2)
        c.create_line(15,352,345,352,fill='#354e64')
        portrait=self.icons.get(sid,76,'portrait',GOLD)
        if portrait:c.create_image(180,154,image=portrait)
        shown=0
        for index,x,y,caption in LAYOUT:
            item=gear[index] if gear else None
            c.create_rectangle(x-22,y-22,x+22,y+22,fill='#1d3043',outline=GOLD if item else '#3a5064')
            if item:
                code,level=item
                icon=self.icons.get(code,40) or self.icons.get(code.removeprefix('magic_scroll_artifact_'),38)
                if icon:c.create_image(x,y,image=icon)
                else:text(x,y,'◆',GOLD,14)
                if level>1:
                    c.create_oval(x+7,y+6,x+24,y+23,fill=BASE,outline=GOLD)
                    text(x+15,y+14,str(level),GOLD,8,bold=True)
                row=451+step*shown
                text(12,row,caption,DIM,8,'w')
                title=item_name(code)
                line=text(100,row,title,INK,9,'w')
                if c.bbox(line)[2]>354:c.itemconfigure(line,font=('Segoe UI',8))
                shown+=1
            else:text(x,y,'·' if gear else '?','#66829a',13)
            text(x,y+33,caption,GOLD if item else DIM,8)
        if not shown:text(180,451,'Нет надетых артефактов' if gear else 'Нет данных для этого момента',DIM)
        c.create_rectangle(360,0,width,height,fill='#142436',outline='#354e64')
        army_top=height-army_height if rows else 0
        if rows:
            text(377,18,'Навыки',GOLD,11,'w',True)
            text(width-16,18,'Выбранные бонусы',TEAL,9,'e')
            y=40
            gap=min(32,(army_top-48)//(len(rows)+lines))
            sub=min(19,(army_top-48-gap*len(rows))//lines)
            for title,level,bonuses in rows:
                c.create_line(376,y,width-14,y,fill='#354e64')
                cy=y+gap//2
                c.create_polygon(386,cy-11,398,cy,386,cy+11,374,cy,fill='#473d2c',outline=GOLD)
                text(386,cy,level,GOLD,9,bold=True)
                name=text(407,cy,title,INK,10,'w',True)
                if c.bbox(name)[2]>625:c.itemconfigure(name,font=('Segoe UI',8,'bold'))
                for i in range(5):
                    x=633+i*12
                    c.create_rectangle(x,cy-3,x+8,cy+3,fill=GOLD if i<level else '#344b60',outline='')
                y+=gap
                for bonus in bonuses or [None]:
                    text(386,y+sub//2,'◆' if bonus else '·',TEAL if bonus else DIM,8)
                    label=text(407,y+sub//2,bonus or 'Бонусы не выбраны',TEAL if bonus else DIM,9,'w')
                    if c.bbox(label)[2]>width-10:c.itemconfigure(label,font=('Segoe UI',8))
                    y+=sub
        c.create_line(371,army_top,width-10,army_top,fill='#354e64')
        text(376,army_top+17,'Армия',GOLD,11,'w',True)
        if not stacks:
            text(376,army_top+48,'Нет отрядов' if army=={} else 'Армия не записана',DIM,9,'w')
        for i,(unit,quantity) in enumerate(stacks):
            x=370+168*(i%2)
            y=army_top+51+37*(i//2)
            icon=self.icons.get(unit,30)
            if icon:c.create_image(x+15,y,image=icon)
            title=labels().get(unit+'_name',labels().get(unit,unit))
            label=text(x+34,y-8,title,INK,9,'w')
            while len(title)>2 and c.bbox(label)[2]>x+161:
                title=title[:-1]
                c.itemconfigure(label,text=title+'…')
            text(x+34,y+8,'× '+str(quantity),TEAL,10,'w',True)
        if embedded:
            x=px+16 if space>=width+22 else px-width-18
            y=max(0,min(py-40,root.winfo_height()-height-3))
            win.place(x=x,y=y)
            win.lift()
            return
        if self.pinned:
            x=root.winfo_rootx()+(root.winfo_width()-width)//2
            y=root.winfo_rooty()+(root.winfo_height()-height)//2
            win.geometry(f'+{max(0,min(x,win.winfo_screenwidth()-width-8))}+{max(0,min(y,win.winfo_screenheight()-height-44))}')
            win.deiconify()
            win.lift()
            win.focus_set()
            return
        x=self.x+18 if self.x+width+25<win.winfo_screenwidth() else self.x-width-20
        y=max(0,min(self.y-40,win.winfo_screenheight()-height-38))
        win.geometry(f'+{max(0,x)}+{y}')
        win.deiconify()
        win.lift()
