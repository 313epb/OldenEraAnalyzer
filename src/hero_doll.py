"""Shared hover card for the hero at the selected replay instant."""
import queue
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


class Doll:
    def __init__(self,parent,icons):
        self.parent=parent
        self.icons=icons
        self.key=self.timer=self.win=None
        self.generation=0

    def bind(self,widget,lookup):
        widget.bind('<Motion>',lambda e:self.motion(e,lookup(e)),add='+')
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
        key=(event.widget,sid,identity,seed,day,stamp,hero.get('equipment'),hero.get('preset'))
        if key==self.key:return
        self.hide()
        self.key=key
        self.timer=self.parent.after(190,lambda:self.show(sid,hero.get('equipment'),seed,day,stamp,identity))

    def show(self,sid,gear,seed,day,stamp,identity):
        self.timer=None
        if (isinstance(gear,list) and len(gear)==14 and all(
                v is None or (isinstance(v,list) and len(v)==2 and isinstance(v[0],str)
                and isinstance(v[1],int)) for v in gear)):
            preset=self.key[-1]
            self.draw(sid,gear,f'Набор {preset+1} из 3 · в записи' if preset in (0,1,2) else 'Экипировка в записи')
            return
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
            self.draw(sid,*(result.get() or (None,'Экипировка не записана')))
        threading.Thread(target=load,daemon=True).start()
        done()

    def draw(self,sid,gear,source):
        win=self.win=tk.Toplevel(self.parent)
        win.withdraw()
        win.overrideredirect(True)
        win.transient(self.parent.winfo_toplevel())
        count=sum(bool(x) for x in gear or ())
        step=min(18,max(14,(win.winfo_screenheight()-480)//max(1,count)))
        height=447+max(1,count)*step
        c=tk.Canvas(win,width=360,height=height,bg=BASE,highlightthickness=1,highlightbackground='#537089')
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
        x=self.x+18 if self.x+385<win.winfo_screenwidth() else self.x-380
        y=max(0,min(self.y-40,win.winfo_screenheight()-height-38))
        win.geometry(f'+{max(0,x)}+{y}')
        win.deiconify()
