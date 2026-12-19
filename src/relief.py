"""Small connected relief tiles for the adventure map. N/E/S/W are 1/2/4/8."""
from functools import lru_cache
from PIL import Image,ImageDraw

@lru_cache(maxsize=128)
def tile(size,edges):
    # Connected slate silhouettes with a fine rim only along open ground.
    im=Image.new('RGB',(96,96),'#142432')
    d=ImageDraw.Draw(im)
    for bit,line in ((1,(0,0,95,0)),(2,(95,0,95,95)),(4,(0,95,95,95)),(8,(0,0,0,95))):
        if not edges&bit:
            d.line(line,fill='#233b4b',width=22)
            d.line(line,fill='#567483' if bit in (1,8) else '#385361',width=10)
    for x,y in ((26,60),(56,30)):
        d.line((x-8,y+8,x+8,y-8),fill='#2b4352',width=5)
    return im.resize((size,size),Image.Resampling.LANCZOS).tobytes()

def stamp(canvas,image,blocked,w,x0,z1,size):
    import tkinter as tk
    # Keep tile images local to their Tk interpreter and current zoom.
    if getattr(canvas,'tile_size',None)!=size:
        canvas.tile_size=size
        canvas.relief_tiles={}
    cache=canvas.relief_tiles
    for node in blocked:
        x=node%w
        edges=0
        for bit,other in ((1,node+w),(2,node+1),(4,node-w),(8,node-1)):
            if other in blocked and abs(other%w-x)<=1:edges|=bit
        key=edges
        if key not in cache:
            raw=f'P6\n{size} {size}\n255\n'.encode()+tile(size,key)
            cache[key]=tk.PhotoImage(master=canvas,data=raw,format='PPM')
        canvas.tk.call(str(image),'copy',str(cache[key]),'-to',(x-x0)*size,(z1-node//w)*size)
