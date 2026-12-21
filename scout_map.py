from localization import tr
"""Adventure map and route overlays. Only draw cells revealed at this step."""
import tkinter as tk
from functools import lru_cache
from replay import labels
from artifact_effects import artifact_effect
from banks import mark as bank_mark,reward
from terrain import masks,site_shape,footprint,cliff_edges

GOLD='#ffd178'
MINT='#78e4c8'
SKY='#8dc3ff'
LILAC='#cca6fe'
INK='#eff6fa'
BASE='#101c28'

def bounds(cells,w):
    xs=[n%w for n in cells]
    zs=[n//w for n in cells]
    return min(xs)-2,max(xs)+2,min(zs)-2,max(zs)+2

def project(node,w,frame,scale,ox,oy):
    # Game Z increases northward. Tk canvas rows increase southward.
    x0,_,_,z1=frame
    return ox+(node%w-x0+.5)*scale,oy+(z1-node//w+.5)*scale

# School order from DB/objects_logic/magic_mines.
AMPLIFIERS={
    'magic_amplifier_1':(tr('Усилитель магии ночи'),'#c395ff'),
    'magic_amplifier_2':(tr('Усилитель магии дня'),'#ffce62'),
    'magic_amplifier_3':(tr('Усилитель арканной магии'),'#91baff'),
    'magic_amplifier_4':(tr('Усилитель первородной магии'),'#ff8165'),
}
FRAMES={
    'Банк':('#ff895c','jousting_range'),
    'Трофеи':('#58ceff','black_tower'),
    'Нычка':('#78e887','barracks_demon_2'),
    'Пандора':('#d395ff','pandora_box'),
    'Артефакт':('#ffda53','shoddy_shield_artifact'),
    'Привал':('#ff91bc','stables'),
    'Усилитель':('#c395ff','magic_amplifier_1'),
}

@lru_cache(maxsize=2)
def guarded_banks(reward='unit'):
    try:from game_assets import z
    except FileNotFoundError:return set()
    return {path.rsplit('/',1)[1][:-5] for path in z.namelist()
            if path.startswith(f'DB/objects_logic/event_banks/guarded_{reward}_banks/')
            and path.endswith('.json')}

@lru_cache(maxsize=4096)
def category(sid):
    if sid in AMPLIFIERS:return 'Усилитель'
    if sid in ('mana_well','tavern','stables','watchtower'):return 'Привал'
    if sid.startswith('barracks_'):return 'Нычка'
    if sid=='pandora_box':return 'Пандора'
    if sid.endswith('_artifact'):return 'Артефакт'
    if sid.removeprefix('custom_') in guarded_banks():return 'Банк'
    if sid.removeprefix('custom_') in guarded_banks('res'):return 'Трофеи'
    if sid.startswith('resource_'):return 'Куча ресурсов'
    if sid.startswith('mine_'):return 'Шахта'
    if sid.endswith('_city'):return 'Город'
    if sid in ('chest','camp_fire'):return 'Награда'
    return 'Объект'

def caption(sid):
    if sid in AMPLIFIERS:return AMPLIFIERS[sid][0]
    if sid=='fountain_2':return labels().get('fountain_2_name') or labels().get('fountain_name',tr('Фонтан'))
    return labels().get(sid+'_name',labels().get(sid,tr('Город') if sid.endswith('_city') else sid.replace('_',' ')))

@lru_cache(maxsize=24)
def layout(anchors,targets,scale):
    # Index centres by the largest diameter. Only adjacent bins can overlap.
    span=max((d for _,_,d in anchors+targets),default=16)
    bins={}
    def reserve(x,y,d):
        bins.setdefault((x//span,y//span),[]).append((x,y,d))
    def place(x,y,size):
        for d in (size,max(12,size-4),12):
            for dx,dy in ((0,0),(0,-.52),(.52,0),(-.52,0),(0,.52),(.5,.5),(-.5,-.5),(.5,-.5),(-.5,.5)):
                px,py=x+round(dx*d),y+round(dy*d)
                a,b=px//span,py//span
                if not any(abs(px-u)*2<d+t and abs(py-v)*2<d+t
                           for i in (a,a-1,a+1) for j in (b,b-1,b+1)
                           for u,v,t in bins.get((i,j),())):
                    return px,py,d
        return x,y,max(8,min(12,scale))
    for anchor in anchors:reserve(*anchor)
    result=[]
    for target in targets:
        point=place(*target)
        reserve(*point)
        result.append(point)
    return tuple(result)

class MapSurface:
    # Render dense terrain and sites into an opaque bitmap. Tk keeps the
    # clickable geometry and draws interactive markers and portraits on top.
    def __init__(self,raster,x,y):
        from PIL import Image,ImageDraw
        self.x,self.y=x-64,y-64
        self.bitmap=Image.new('RGB',(raster.width+128,raster.height+128),BASE)
        self.bitmap.paste(raster,(64,64))
        self.pen=ImageDraw.Draw(self.bitmap)
        self.draws=[]

    def paint(self,kind,coords,opts):
        tags=opts.get('tags')
        if kind=='image':
            tile=getattr(opts['image'],'tile_bitmap',None)
            if tile is None:return
            x,y=coords
            l,t=round(x)-tile.width//2,round(y)-tile.height//2
            self.draws.append((self.bitmap.paste,(tile,(l-self.x,t-self.y),tile)))
            return 'rectangle',(l,t,l+tile.width,t+tile.height),dict(fill='',outline='',width=0)
        if tags not in (None,'site_cell','rock','cliff','slope','city','bank_entry'):return
        if kind not in ('polygon','rectangle','line','oval'):return
        if kind=='oval' and len(coords)==4 and coords[2]-coords[0]>10:return
        points=[(round(x-self.x),round(y-self.y)) for x,y in zip(coords[::2],coords[1::2])]
        fill=opts.get('fill') or None
        width=max(1,round(opts.get('width',1)))
        if kind=='line':
            if opts.get('dash'):
                (x,y),(a,b)=points
                length=max(1,round(((a-x)**2+(b-y)**2)**.5))
                on,off=opts['dash']
                for i in range(0,length,on+off):
                    part=[(round(x+(a-x)*j/length),round(y+(b-y)*j/length)) for j in (i,min(i+on,length))]
                    self.draws.append((self.pen.line,(part,fill,width)))
            else:self.draws.append((self.pen.line,(points,fill,width)))
            if tags:
                (x,y),(a,b)=points
                return 'rectangle',(min(x,a)+self.x-1,min(y,b)+self.y-1,max(x,a)+self.x+1,max(y,b)+self.y+1),dict(fill='',outline='',width=0,tags=tags)
        else:
            draw=self.pen.ellipse if kind=='oval' else getattr(self.pen,kind)
            args=points,fill,opts.get('outline') or None,width
            if tags=='bank_entry':draw(*args)
            else:self.draws.append((draw,args))
            if tags in ('rock','site_cell','bank_entry'):
                return kind,coords,dict(fill='',outline='',width=0,tags=tags)
        return False

    def photo(self,canvas):
        for draw,args in self.draws:draw(*args)
        header=f'P6\n{self.bitmap.width} {self.bitmap.height}\n255\n'.encode()
        return tk.PhotoImage(master=canvas,data=header+self.bitmap.tobytes(),format='PPM')


class Overlay:
    """Retain equal canvas items, including repeated identical route segments."""
    def __init__(self,canvas,previous):
        self.canvas=canvas
        self.previous=previous
        self.surface=None
        self.items={}
        self.entries=[]
        self.order=[]

    def item(self,kind,*coords,**options):
        if self.surface is not None:
            result=self.surface.paint(kind,coords,options)
            if result is False:return
            if result is not None:kind,coords,options=result
        signature=kind,coords,tuple(options.items())
        copies=self.items.setdefault(signature,[])
        old=self.previous.get(signature,())
        if len(copies)<len(old):
            item=old[len(copies)]
        else:
            item=getattr(self.canvas,'create_'+kind)(*coords,**options)
        copies.append(item)
        if options.get('tags')=='bank_entry':self.entries.append(item)
        else:self.order.append(item)
        return item

    def finish(self):
        canvas=self.canvas
        removed=[item for key,ids in self.previous.items()
                 for item in ids[len(self.items.get(key,())):]]
        if removed:canvas.delete(*removed)
        # New items start on top. Walk downwards, moving only out-of-order
        # items, so a newly drawn road never covers a hero or a tooltip.
        if self.previous:
            positions={item:i for i,item in enumerate(canvas.find_all())}
            above=None
            limit=len(positions)
            for item in reversed(self.order):
                if positions[item]>limit:canvas.tag_lower(item,above)
                else:limit=positions[item]
                above=item
        # Entrances lie below the compass and all other objects.
        if self.entries:
            old=[i for (kind,coords,opts),ids in self.previous.items()
                 if ('tags','bank_entry') in opts for i in ids]
            if old!=self.entries:
                for item in self.entries:canvas.tag_raise(item,'fog')
        return self.items


class Map(tk.Canvas):
    def __init__(self,parent):
        super().__init__(parent,bg=BASE,highlightthickness=0,width=200,height=200)
        self.mapping={}
        self.guard_zones={}
        self.tip=None
        self.bind('<Motion>',self.hover)
        self.bind('<Leave>',lambda e:self.clear_hover())
        self.bind('<ButtonPress-1>',lambda e:self.scan_mark(e.x,e.y))
        self.bind('<B1-Motion>',lambda e:self.scan_dragto(e.x,e.y,gain=1))
        self.backgrounds={}
        self.pixels=0

    def clear_hover(self):
        self.delete('tip')
        self.delete('control_zone')

    def hero_at(self,e):
        x,y=self.canvasx(e.x),self.canvasy(e.y)
        heroes=getattr(self,'hero_items',{})
        return next((heroes[i] for i in reversed(self.find_overlapping(x-1,y-1,x+1,y+1)) if i in heroes),None)

    def hover(self,e):
        self.clear_hover()
        x,y=self.canvasx(e.x),self.canvasy(e.y)
        if self.hero_at(e):return
        ids=[i for i in reversed(self.find_overlapping(x-1,y-1,x+1,y+1)) if i in self.mapping]
        hits=[self.mapping[i] for i in ids]
        if ids and ids[0] in self.guard_zones:
            zone,guard=self.guard_zones[ids[0]]
            for rect in zone:
                shade=self.create_rectangle(*rect,fill='#fc795f',stipple='gray25',
                                            outline='#f99880',tags='control_zone')
                self.tag_lower(shade,f'{self.visible_layer}&&guard')
            self.guard_tip(x,y,guard)
            return
        if not hits and hasattr(self,'barrier_view'):
            ox,oy,scale,x0,z1,w,blocked=self.barrier_view
            col=x0+int((x-ox)//scale)
            row=z1-int((y-oy)//scale)
            if 0<=col<w and row*w+col in blocked:
                hits.append(('', tr('Преграда · клетка занята')))
        if not hits:return
        sid,title=hits[0]
        effect=artifact_effect(sid)
        if effect:title+='\n'+effect
        prize=self.prizes.get(ids[0]) if ids else None
        if category(sid) in ('Нычка','Банк','Трофеи'):
            self.site_tip(x,y,sid,title,prize)
            return
        self.pointer=self.icons.get(sid,48,'tooltip')
        if self.pointer:self.create_image(x+39,y+40,image=self.pointer,tags='tip')
        self.create_text(x+(68 if self.pointer else 18),y+40,anchor='w',text=title,
                         width=245,font=('Segoe UI',10,'bold'),fill=INK,tags='tip')
        l,u,r,b=self.bbox('tip')
        box=self.create_rectangle(l-8,u-5,r+8,b+5,fill='#08121c',outline='#537089',tags='tip')
        self.tag_lower(box)
        self.tag_raise('tip')
        self.move('tip',min(0,self.canvasx(self.winfo_width())-r-12),min(0,self.canvasy(self.winfo_height())-b-10))

    def site_tip(self,x,y,sid,title,prize):
        # Fixed slots keep the frame and icons stable across scouting states.
        w,h=min(380,self.winfo_width()-8),56
        left,top=self.canvasx(4),self.canvasy(4)
        l=max(left,min(x+12,left+self.winfo_width()-w-8))
        t=max(top,min(y+12,top+self.winfo_height()-h-8))
        cy=t+h/2
        self.create_rectangle(l,t,l+w,t+h,fill='#08121c',outline='#537089',tags='tip')
        self.pointer=self.icons.get(sid,40,'tooltip')
        if self.pointer:self.create_image(l+28,cy,image=self.pointer,tags='tip')
        edge=l+w-10
        if prize:
            unit,num,suffix=prize
            art=self.icons.get(unit,36)
            edge=l+w-92
            if num is not None:
                count=self.create_text(l+w-9,cy,anchor='e',text=f'×{num}{suffix}',
                                       font=('Segoe UI',-13,'bold'),fill=MINT,tags='tip')
                edge=min(edge,self.bbox(count)[0]-44)
            if art:self.create_image(edge+22,cy,image=art,tags='tip')
        label=self.create_text(l+56,cy,anchor='w',text=title,font=('Segoe UI',-13,'bold'),fill=INK,tags='tip')
        for size in (12,11):
            if self.bbox(label)[2]<=edge:break
            self.itemconfigure(label,font=('Segoe UI',-size,'bold'))
        while title and self.bbox(label)[2]>edge:
            title=title[:-1]
            self.itemconfigure(label,text=title+'…')

    def guard_tip(self,x,y,guard):
        units=guard['units']
        if not units:return
        bands=guard.get('ranges') or {}
        left,top=self.canvasx(0),self.canvasy(0)
        right=left+self.winfo_width()
        bottom=top+self.winfo_height()
        cols=min(len(units),4,max(1,(self.winfo_width()-20)//70))
        rows=(len(units)+cols-1)//cols
        w,h=cols*70+16,rows*76+16
        x0=x+24 if x+24+w<right else x-w-24
        x0=max(left+3,min(right-w-3,x0))
        y0=max(top+3,min(bottom-h-3,y-h/2))
        def frame(l,t,r,b,cut,fill,outline):
            self.create_polygon(l+cut,t,r-cut,t,r,t+cut,r,b-cut,r-cut,b,l+cut,b,l,b-cut,l,t+cut,
                                fill=fill,outline=outline,tags='tip')
        frame(x0,y0,x0+w,y0+h,9,'#171b2c','#a68d5b')
        frame(x0+4,y0+4,x0+w-4,y0+h-4,7,'','#504a40')
        for index,sid in enumerate(units):
            row,col=divmod(index,cols)
            row_size=min(cols,len(units)-row*cols)
            cx=x0+w/2+(col-(row_size-1)/2)*70
            ty=y0+11+row*76
            frame(cx-31,ty,cx+31,ty+70,6,'#0e1220','#b79a5c')
            icon=self.icons.get(sid,52)
            if icon:self.create_image(cx,ty+26,image=icon,tags='tip')
            else:self.create_text(cx,ty+25,text=labels().get(sid+'_name',sid),width=58,
                                  justify='center',fill=INK,font=('Segoe UI',8),tags='tip')
            self.create_text(cx,ty+59,text=bands.get(sid,'—'),fill='#fff5db',
                             font=('Segoe UI',11,'bold'),tags='tip')

    def center_hero(self,key):
        if not getattr(self,'camera',None):return
        # The portrait is registered before its number badge. Its actual
        # position accounts for city occupants and heroes standing at gates.
        item=next((i for i,k in self.hero_items.items() if k==key),None)
        box=self.bbox(item) if item is not None else None
        if box:
            left,top,right,bottom=box
            self.center_at((left+right)/2,(top+bottom)/2)

    def center_at(self,x,y):
        width,height=self.winfo_width(),self.winfo_height()
        left,top,right,bottom=map(float,self.tk.splitlist(self.cget('scrollregion')))
        vx,vy=round(x-width/2),round(y-height/2)
        left,top=min(left,vx),min(top,vy)
        right,bottom=max(right,vx+width),max(bottom,vy+height)
        self.configure(scrollregion=(left,top,right,bottom))
        self.xview_moveto((vx-left)/(right-left))
        self.yview_moveto((vy-top)/(bottom-top))
        cx,cy=self.canvasx(23),self.canvasy(23)
        self.move('compass',cx-self.compass_xy[0],cy-self.compass_xy[1])
        self.compass_xy=cx,cy
        self.clear_hover()
        self.delete('locator')

    def center_object(self,node,sid,index,total):
        if not getattr(self,'camera',None):return
        ox,oy,scale,x0,y1,w,_=self.barrier_view
        x,y,radius=self.object_centers.get((node,sid),
            (ox+(node%w-x0+.5)*scale,oy+(y1-node//w+.5)*scale,12))
        self.center_at(x,y)
        if getattr(self,'locator_job',None):self.after_cancel(self.locator_job)
        r=max(16,radius+5)
        for color,stroke in ((BASE,5),(GOLD,2)):
            self.create_oval(x-r,y-r,x+r,y+r,outline=color,width=stroke,tags='locator')
        if total>1:
            self.create_rectangle(x-32,y+r+2,x+32,y+r+23,fill=BASE,outline=GOLD,tags='locator')
            self.create_text(x,y+r+12,text=f'{index+1} / {total}',fill=GOLD,tags='locator')
        self.locator_job=self.after(2000,lambda:self.delete('locator'))

    def paint(self,view,anchor=None,zoom_only=False):
        self.delete('locator')
        self.object_centers={}
        self.prizes={}
        previous=getattr(self,'camera',None)
        width,height=self.winfo_width(),self.winfo_height()
        valid=bool(view.records and view.seen and min(width,height)>=60)
        layer=f'level{view.zoom}'
        reuse=(valid and previous and previous[4:6]==(width,height)
               and self.find_withtag('fog') and self.visible_layer in self.layers)
        switching=reuse and zoom_only and layer!=self.visible_layer
        if switching:
            self.clear_hover()
            self.delete('fog')
            self.delete('compass')
            self.itemconfigure(self.visible_layer,state='hidden')
        elif reuse and layer==self.visible_layer:
            self.clear_hover()
        else:
            self.delete('all')
            self.layers={}
            reuse=False

        self.hero_items={}
        self.mapping={}
        self.guard_zones={}
        self.icons=view.icons
        if not valid:
            self.camera=None
            return
        w=view.records[0]['w']
        frame=view.zone_frame if view.full else view.day_frame
        x0,x1,y0,y1=frame
        cols,rows=x1-x0+1,y1-y0+1
        scale=max(2,min((width-12)//cols,(height-12)//rows,25))*view.zoom
        ox=(width-cols*scale)//2
        oy=(height-rows*scale)//2
        camera=(view.path,view.day,view.full,frame,width,height,scale)
        if camera!=getattr(self,'camera',None):
            previous=getattr(self,'camera',None)
            cx=cy=.5
            if previous and camera[:4]==previous[:4]:
                cx=sum(self.xview())/2
                cy=sum(self.yview())/2
            sw=max(width,cols*scale)
            sh=max(height,rows*scale)
            left,top=min(0,ox),min(0,oy)
            right,bottom=left+sw,top+sh
            vx,vy=left+cx*sw-width/2,top+cy*sh-height/2
            if anchor and previous and camera[:6]==previous[:6] and view.zoom>1:
                px,py=anchor
                old_x,old_y,old_scale=self.barrier_view[:3]
                ux=(self.canvasx(px)-old_x)/old_scale
                uy=(self.canvasy(py)-old_y)/old_scale
                if 0<=ux<cols and 0<=uy<rows:
                    vx=round(ox+ux*scale-px)
                    vy=round(oy+uy*scale-py)
                    left,top=min(left,vx),min(top,vy)
                    right,bottom=max(right,vx+width),max(bottom,vy+height)
            self.camera=camera
            self.configure(scrollregion=(left,top,right,bottom))
            self.xview_moveto((vx-left)/(right-left))
            self.yview_moveto((vy-top)/(bottom-top))
        def xy(n):return project(n,w,frame,scale,ox,oy)
        blocked={n for n in view.blocked if x0<=n%w<=x1 and y0<=n//w<=y1} if view.show_blocks else set()
        self.barrier_view=ox,oy,scale,x0,y1,w,blocked
        roads=view.roads & view.seen
        key=(view.path,w,frame,scale,frozenset(view.zone),frozenset(view.seen),frozenset(roads),
             frozenset(view.new_cells),frozenset(blocked))
        batch=len(view.visible)>=40 and cols*rows*scale*scale<=1800000
        key+=(batch,)
        self.image=self.backgrounds.pop(key,None)
        if self.image is None:
            colors=[bytes.fromhex(c) for c in ('101c28','182a39','243d4e','284354','315c63','34646b')]
            def cell(x,y):
                if not 0<=x<w:return colors[0]
                n=y*w+x
                if n not in view.zone:return colors[0]
                if n not in view.seen:return colors[1]
                return colors[(4 if n in view.new_cells else 2)+int((n*17%19)<4)]
            from relief import background
            rgb=b''.join(cell(x,z) for z in range(y1,y0-1,-1) for x in range(x0,x1+1))
            raster=background(rgb,cols,rows,blocked,w,x0,y1,scale)
            from PIL import ImageDraw
            pen=ImageDraw.Draw(raster)
            stroke=max(2,round(scale*.32))
            for n in roads:
                x,y=xy(n)
                for off in (1,w,w-1,w+1):
                    if n+off in roads and abs((n+off)%w-n%w)<2:
                        a,b=xy(n+off)
                        pen.line((x-ox,y-oy,a-ox,b-oy),fill='#8d7962',width=stroke)
            header=f'P6\n{raster.width} {raster.height}\n255\n'.encode()
            self.image=raster if batch else tk.PhotoImage(master=self,data=header+raster.tobytes(),format='PPM')
            # Retain all three typical zoom levels within a 48 MiB pixel budget.
            self.pixels+=cols*rows*scale*scale
            while self.backgrounds and (self.pixels>12_582_912 or len(self.backgrounds)>=12):
                old=self.backgrounds.pop(next(iter(self.backgrounds)))
                self.pixels-=old.width()*old.height() if isinstance(old,tk.PhotoImage) else old.width*old.height
        self.backgrounds[key]=self.image
        cached=switching and layer in self.layers
        surface=MapSurface(self.image,ox,oy) if batch and not cached else None
        if not reuse or switching:
            self.create_image(ox,oy,image='' if batch else self.image,anchor='nw',tags='fog')
            self.tag_lower('fog')
        elif not batch and (self.image is not self.displayed or self.origin!=(ox,oy)):
            self.coords('fog',ox,oy)
            self.itemconfigure('fog',image=self.image)
        self.displayed=self.image
        self.origin=ox,oy
        sx,sy=self.canvasx(23),self.canvasy(23)
        if reuse and not switching:
            dx,dy=sx-self.compass_xy[0],sy-self.compass_xy[1]
            if dx or dy:self.move('compass',dx,dy)
        else:
            self.create_oval(sx-17,sy-17,sx+17,sy+17,fill=BASE,outline='#557387',tags='compass')
            self.create_polygon(sx,sy-14,sx-6,sy-2,sx,sy-5,sx+6,sy-2,fill=GOLD,tags='compass')
            self.create_text(sx,sy+6,text=tr('С'),fill=INK,font=('Segoe UI',9,'bold'),tags='compass')
            self.tag_raise('compass','fog')
        self.compass_xy=sx,sy
        self.visible_layer=layer
        if cached:
            self.hero_items,self.mapping,self.guard_zones,_,self.object_centers,self.prizes,flat=self.layers[layer]
            if flat:
                self.coords('fog',ox-64,oy-64)
                self.itemconfigure('fog',image=flat)
            self.itemconfigure(layer,state='normal')
            self.tag_raise(f'{layer}&&bank_entry','fog')
            return
        old=self.layers[layer][3] if layer in self.layers else {}
        scene=Overlay(self,old)
        scene.surface=surface
        if view.show_blocks:
            for n in blocked & getattr(view,'rocks',set()):
                x,y=xy(n)
                r=scale*.48
                item=scene.item('polygon',x-r,y+r*.7,x-r*.3,y-r,x+r*.1,y-r*.22,x+r*.45,y-r*.55,x+r,y+r*.7,
                                         fill='#81756c',outline='#e3caa2',tags='rock')
                self.mapping[item]=('', tr('Скала · клетка занята'))
            if getattr(view,'heights',None):
                # Compute elevation boundaries once per atlas, then filter by fog.
                cached=getattr(self,'cliffs',None)
                if cached is None or cached[0] is not view.heights or cached[1]!=w:
                    possible={n+d for n in view.heights for d in (0,-1,1,-w,w)}
                    self.cliffs=(view.heights,w,tuple(cliff_edges(possible,w,view.heights,view.ramps)))
                for a,b,ramp in self.cliffs[2]:
                    if a not in view.seen or b not in view.seen:continue
                    ax,ay=xy(a)
                    bx,by=xy(b)
                    x,y=(ax+bx)/2,(ay+by)/2
                    dx,dy=(by-ay)/2,(bx-ax)/2
                    if ramp:
                        line=scene.item('line',ax,ay,bx,by,fill=MINT,width=max(2,scale*.20),dash=(3,2),tags='slope')
                        self.mapping[line]=('', tr('Спуск / подъём'))
                    else:
                        line=scene.item('line',x-dx,y-dy,x+dx,y+dy,fill='#edac68',width=max(2,scale*.19),tags='cliff')
                        self.mapping[line]=('', tr('Обрыв · перепад высоты'))
        for k,st in sorted(view.stats.items(),key=lambda i:i[0]==view.key):
            path=view.segment if k==view.key and view.segment else st['route']
            active=k==view.key
            if active or view.overview:
                for a,b in zip(path,path[1:]):
                    if a not in view.seen or b not in view.seen:continue
                    gap=getattr(view,'network',False) or max(abs(a%w-b%w),abs(a//w-b//w))>1
                    if active:scene.item('line',*xy(a),*xy(b),fill='#142332',width=6,dash=(4,4) if gap else ())
                    scene.item('line',*xy(a),*xy(b),fill=GOLD if active else '#94b0bf',width=3 if active else 1,dash=(4,4) if gap else ())
                if path[0] in view.seen and len(path)>1:
                    x,y=xy(path[0])
                    scene.item('oval',x-4,y-4,x+4,y+4,fill=BASE,outline=GOLD if active else INK,width=2)
        # Keep hero anchors fixed. Give neighbouring objects room without moving the route.
        heroes=[(k,st['route'][-1]) for k,st in view.stats.items() if st['route'][-1] in view.seen]
        badge=max(20,min(36,scale+13))
        objects=sorted(view.visible,key=lambda o:(o[3] is not None and o[3]<=view.until,
                         not o[1].endswith('_city'),category(o[1]) not in FRAMES))
        size=max(16,min(34,scale+9))
        slots={}
        empty=[]
        for town,(gate,visitor,resident) in view.city_slots.items():
            gx,gy=xy(gate)
            side=1 if gate==town-2*w else -1
            inset=max(1.7*scale,16)
            for key,px,py,title in ((visitor,gx,gy,tr('У ворот')),
                                    (resident,gx+side*inset,gy-inset,tr('В городе'))):
                if key is None:empty.append((px,py,title))
                else:slots[key]=(px,py,title)
        anchors=tuple((*(slots[k][:2] if k in slots else xy(n)),badge) for k,n in heroes)
        guards=view.guards if view.show_guards else {}
        blade=max(6,min(13,scale*.77))
        anchors+=tuple((*xy(n),blade*2) for n in guards)
        finished={}
        if view.show_guards:
            for n in sorted(getattr(view,'completed',())):
                x,y=xy(n)
                # Keep the crossed swords visible under a stationary hero.
                if any(abs(x-u)<(d/2+blade) and abs(y-v)<(d/2+blade) for u,v,d in anchors):
                    y-=badge/2+blade+2
                finished[n]=(x,y)
        anchors+=tuple((x,y,blade*2) for x,y in finished.values())
        # Place large sites on their actual ground area, before loose pickups.
        fixed={}
        approaches={}
        bodies={}
        mirrored=getattr(view,'mirrored',set())
        movable=[]
        for obj in objects:
            n,sid,_,removed=obj
            kind=category(sid)
            shape=site_shape(sid,n in mirrored)
            if (not shape and kind not in ('Город','Банк')) or (removed is not None and removed<=view.until):
                movable.append(obj)
                continue
            if shape and len(shape[0])==1:
                minimum=22 if sid in AMPLIFIERS else 9
                fixed[n,sid]=(*xy(n),max(minimum,min(32,scale)))
                continue
            if shape and kind!='Город':
                for tile in footprint(n,w,view.records[0]['h'],shape[0]) & view.seen:
                    bodies[tile]=sid
                for tile in footprint(n,w,view.records[0]['h'],shape[1]) & view.seen:
                    approaches.setdefault(tile,[]).append(sid)
            offsets=shape[0] if shape else masks().get(sid.removeprefix('custom_'),(None,()))[1]
            if not offsets:
                movable.append(obj)
                continue
            x,y=xy(n)
            if kind=='Город':
                cx,cy=x+scale,y+scale
                radius=1.5*scale
                scene.item('rectangle',cx-radius,cy-radius,cx+radius,cy+radius,
                                      outline='#e5bb6e',width=max(1,min(3,scale//6)),tags='city')
                d=max(10,min(88,round(2.45*scale)))
            else:
                cx=x+scale*sum(u for u,v in offsets)/len(offsets)
                cy=y-scale*sum(v for u,v in offsets)/len(offsets)
                span=min(len({u for u,v in offsets}),len({v for u,v in offsets}))
                d=max(8,min(56,round((span-.3)*scale)))
            fixed[n,sid]=(cx,cy,d)
        for node,sid in bodies.items():
            x,y=xy(node)
            r=scale*.5
            item=scene.item('rectangle',x-r,y-r,x+r,y+r,outline='#8a7962',fill='#433b32',tags='site_cell')
            self.mapping[item]=(sid,caption(sid)+tr(' · Занятая клетка'))
        for node in set(bodies)|set(guards)|view.blocked:approaches.pop(node,None)
        anchors+=tuple(fixed.values())+tuple((*xy(n),scale) for n in approaches)
        targets=tuple((*xy(n),size+2 if category(sid) in FRAMES else max(12,size-3)) for n,sid,_,_ in movable)
        placements=iter(layout(anchors,targets,scale))
        for n,sid,count,removed in objects:
            kind=category(sid)
            if (n,sid) in fixed:
                px,py,d=fixed[n,sid]
                x,y=px,py
            else:
                px,py,d=next(placements)
                x,y=xy(n)
            self.object_centers[n,sid]=(px,py,d/2)
            new=n in view.new_cells
            gone=(removed is not None and removed<=view.until) or (n,sid) in getattr(view,'cleared',())
            border=FRAMES[kind][0] if kind in FRAMES else '#54858a' if new else '#425769'
            if sid in AMPLIFIERS:border=AMPLIFIERS[sid][1]
            if gone:border='#384e60'
            if kind=='Город':border=GOLD
            if (px,py)!=(x,y):
                scene.item('line',x,y,px,py,fill='#a3bfca',width=1)
                scene.item('oval',x-1,y-1,x+1,y+1,fill=INK,outline='')
            icon=self.icons.get(sid,d,'tile',border,gone)
            if icon:item=scene.item('image',px,py,image=icon)
            else:
                r=d/2
                item=scene.item('polygon',px,py-r,px+r,py,px,py+r,px-r,py,fill=SKY,outline=border)
            bank_empty=(n,sid) in getattr(view,'empty_banks',())
            status_text=tr('Посещено · Пусто') if bank_empty else tr('Собрано')
            if gone:
                r=d*.39
                strike=scene.item('line',px-r,py+r,px+r,py-r,fill='#edf3fa',width=max(2,d*.10),tags='collected')
                self.mapping[strike]=(sid,caption(sid)+' · '+status_text)
            if new and not gone and kind in FRAMES:
                r=d*.36
                scene.item('oval',px+r-2,py-r-2,px+r+2,py-r+2,outline=BASE,fill=MINT)
            prefix=tr(kind)+' · ' if kind in FRAMES and sid not in AMPLIFIERS else ''
            self.mapping[item]=(sid,prefix+caption(sid)+(f' ×{count}' if count else '')+('  ·  '+status_text if gone or bank_empty else tr('  ·  открыто') if new else ''))
            level=getattr(view,'bank_sizes',{}).get(bank_mark(n,sid))
            prize=reward(sid,level,getattr(view,'hire_stock',{}).get(bank_mark(n,sid))) if kind in ('Банк','Нычка','Трофеи') and not (bank_empty or gone) else None
            if prize:self.prizes[item]=(prize[0],None,'') if kind=='Нычка' else prize
            if level is not None:
                title=prefix+caption(sid)+(f' ({level})' if level else tr(' · размер не определён'))
                if gone or bank_empty:title+=' · '+status_text
                self.mapping[item]=(sid,title)
                bx,by=px+(-1 if n not in mirrored else 1)*d*.38,py-d*.38
                for badge_id in (scene.item('oval',bx-8,by-8,bx+8,by+8,fill=BASE,outline=GOLD),
                                 scene.item('text',bx,by,text=str(level or '✓'),fill=GOLD,font=('Segoe UI',9,'bold'))):
                    self.mapping[badge_id]=self.mapping[item]
                    if prize:self.prizes[badge_id]=prize
        for node,sites in approaches.items():
            x,y=xy(node)
            r=max(2,scale*.37)
            item=scene.item('rectangle',x-r,y-r,x+r,y+r,outline=MINT,fill='#1d4746',tags='bank_entry')
            self.mapping[item]=(sites[0],tr('Подход · ')+' / '.join(map(caption,sites)))
        scene.surface=None
        flat=None
        if surface:
            flat=surface.photo(self)
            self.coords('fog',surface.x,surface.y)
            self.itemconfigure('fog',image=flat)
        for node,(x,y) in finished.items():
            r=blade
            if (x,y)!=xy(node):scene.item('line',*xy(node),x,y,fill='#8495a4')
            parts=[scene.item('oval',x-r,y-r,x+r,y+r,fill='#283748',outline='#899aaa',tags='completed')]
            for sign in (-1,1):
                parts.append(scene.item('line',x-sign*r*.6,y+r*.6,x+sign*r*.6,y-r*.6,
                                        width=max(2,r*.24),fill='#aab4bf',tags='completed'))
                parts.append(scene.item('line',x-sign*r*.64,y+r*.04,x-sign*r*.04,y+r*.64,
                                        width=max(1,r*.17),fill='#aab4bf',tags='completed'))
            for color,weight in ((BASE,5),(INK,2)):
                parts.append(scene.item('line',x-r,y+r*.48,x+r,y-r*.48,fill=color,width=weight,tags='completed'))
            for part in parts:self.mapping[part]=('', tr('Бой пройден'))
        for node,guard in guards.items():
            x,y=xy(node)
            zone=[]
            for dz in (-1,0,1):
                for dx in (-1,0,1):
                    other=node+dx+dz*w
                    if not 0<=node%w+dx<w or other not in view.seen or other in view.blocked:continue
                    cx,cy=xy(other)
                    half=scale/2
                    zone.append((cx-half,cy-half,cx+half,cy+half))
            r=blade
            parts=[scene.item('oval',x-r,y-r,x+r,y+r,fill='#4c2330',outline='#ff937d',tags='guard')]
            for sign in (-1,1):
                parts.append(scene.item('line',x-sign*r*.58,y+r*.58,x+sign*r*.56,y-r*.56,
                                              width=max(2,r*.24),fill='#fff0da',tags='guard'))
                parts.append(scene.item('line',x-sign*r*.64,y+r*.04,x-sign*r*.04,y+r*.64,
                                              width=max(1,r*.17),fill=GOLD,tags='guard'))
            for part in parts:
                self.guard_zones[part]=zone,guard
                self.mapping[part]=('', tr('Охрана'))
        if getattr(view,'current_cast',None) and view.segment and view.segment[0] in view.seen:
            from scouting import spell_title
            x,y=xy(view.segment[0])
            target=getattr(view,'cast_target',None)
            if target in view.seen and target!=view.segment[0]:
                tx,ty=xy(target)
                scene.item('line',x,y,tx,ty,fill=LILAC,width=2,dash=(6,4),arrow='last',tags='map_magic')
            r=badge*.58
            scene.item('oval',x-r,y-r,x+r,y+r,outline=LILAC,width=3,tags='map_magic')
            x+=r*.84
            y-=r*.84
            for part in (scene.item('oval',x-10,y-10,x+10,y+10,fill='#382557',outline=LILAC,tags='map_magic'),
                         scene.item('text',x,y,text='✦',fill='#ead7ff',font=('Segoe UI',12,'bold'),tags='map_magic')):
                self.mapping[part]=('',spell_title(view.current_cast))
        for x,y,title in empty:
            r=max(3,min(7,scale*.37))
            mark=scene.item('oval',x-r,y-r,x+r,y+r,fill=BASE,outline=GOLD,width=1,tags='city_slot')
            self.mapping[mark]=('',title+tr(' · нет отмеченного героя'))
        for k,node in sorted(heroes,key=lambda entry:entry[0]==view.key):
            x,y=xy(node)
            sid=view.stats[k]['hero']['sid']
            active=k==view.key
            size=badge+(6 if active else 0)
            if node in approaches:size=min(size,max(15,scale-2))
            if k in slots:
                x,y,title=slots[k]
                size=min(size,max(16,round(scale*1.5)))
            color=GOLD if active else INK
            portrait=self.icons.get(sid,size,'portrait',color)
            tags='city_slot' if k in slots else ()
            if portrait:item=scene.item('image',x,y,image=portrait,tags=tags)
            else:item=scene.item('oval',x-10,y-10,x+10,y+10,fill=BASE,outline=color,tags=tags)
            name=labels().get(sid,sid)
            if node in approaches:
                name+=tr(' · У входа · ')+' / '.join(map(caption,approaches[node]))
                r=size/2+1
                scene.item('oval',x-r,y-r,x+r,y+r,outline=MINT,width=2,tags='bank_hero')
            if k in slots:
                name+=' · '+title+tr(' (оценка)')
            self.mapping[item]=(sid,name)
            self.hero_items[item]=k
            if portrait:x,y=x+size*.36,y+size*.36
            number=scene.item('oval',x-7,y-7,x+7,y+7,fill=color,outline=BASE)
            digit=scene.item('text',x,y,text=str(view.keys.index(k)+1),fill=BASE,font=('Segoe UI',8,'bold'))
            self.hero_items[number]=self.hero_items[digit]=k
        target=getattr(view,'cast_target',None)
        if target in view.seen and view.segment and target!=view.segment[0]:
            tx,ty=xy(target)
            r=max(scale*.6,badge*.66)
            scene.item('oval',tx-r,ty-r,tx+r,ty+r,outline=LILAC,width=2,dash=(5,3),tags='cast_target')
            scene.item('text',tx,ty-r-9,text=tr('Цель'),fill=LILAC,font=('Segoe UI',9,'bold'),tags='cast_target')
        items=scene.finish()
        # A guard tooltip or an icon position at another scale can change
        # even when this scale draws exactly the same shapes.
        if not switching:
            for other in list(self.layers):
                if other!=layer:
                    self.delete(other)
                    del self.layers[other]
        self.addtag_withtag(layer,'!overlay&&!fog&&!compass')
        self.addtag_withtag('overlay',layer)
        self.layers[layer]=(self.hero_items,self.mapping,self.guard_zones,items,self.object_centers,self.prizes,flat)
