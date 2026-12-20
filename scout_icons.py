"""Small cached viewer icons, owned by a single Tcl interpreter."""
import sys
from pathlib import Path
from functools import lru_cache
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'.viewer_deps'))
from PIL import Image,ImageTk,ImageDraw,ImageOps,ImageEnhance,ImageChops,ImageFilter

def expand_shadow(alpha):
    # A square 5x5 maximum is the horizontal maximum followed by the vertical one.
    w,h=alpha.size
    for dx,dy in ((1,0),(0,1)):
        source=alpha
        for offset in (-2,-1,1,2):
            x,y=dx*offset,dy*offset
            alpha=ImageChops.lighter(alpha,source.crop((x,y,x+w,y+h)))
    return alpha

class Icons:
    def __init__(self,parent):
        self.parent=parent
        self.cache={}
        self.files={p.stem:p for p in (ROOT/'icons'/'adventure').glob('*.png')}
        for p in (ROOT/'icons').glob('*.png'):self.files.setdefault(p.stem,p)

    @staticmethod
    @lru_cache(maxsize=240)
    def source(path):
        with Image.open(path) as im:return im.convert('RGBA')

    @staticmethod
    @lru_cache(maxsize=240)
    def map_sprite(path):
        """Mask scenery connected to the sprite edges only, at render time."""
        src=Icons.source(path)
        if src.getextrema()[3][0]<240:return src
        w,h=src.size
        hsv=src.convert('HSV')
        pixels=hsv.load()
        edge=[(x,y) for x in range(w) for y in (0,h-1)]
        edge.extend((x,y) for y in range(h) for x in (0,w-1))
        # The map sprites use several ground palettes. Estimate the dominant
        # edge hue instead of treating every green or brown pixel as scenery.
        from collections import Counter
        groups=Counter(pixels[x,y][0]//12 for x,y in edge if pixels[x,y][1]>35)
        if not groups:return src
        group,freq=groups.most_common(1)[0]
        if freq<len(edge)*.23:return src
        samples=[pixels[x,y] for x,y in edge if pixels[x,y][0]//12==group]
        hue,sat,val=[sorted(ch)[len(ch)//2] for ch in zip(*samples)]
        seen=set()
        mask=Image.new('L',src.size,255)
        alpha=mask.load()
        todo=edge.copy()
        while todo:
            x,y=todo.pop()
            if not (0<=x<w and 0<=y<h) or (x,y) in seen:continue
            seen.add((x,y))
            a,b,c=pixels[x,y]
            dh=min(abs(a-hue),256-abs(a-hue))
            if dh>15 or abs(b-sat)>92 or abs(c-val)>76:continue
            alpha[x,y]=0
            todo.extend(((x-1,y),(x+1,y),(x,y-1),(x,y+1)))
        if mask.histogram()[0]>.87*w*h:return src
        art=src.copy()
        art.putalpha(mask.filter(ImageFilter.GaussianBlur(.65)))
        return art

    def get(self,sid,size,style='plain',border=None,gone=False):
        if sid.startswith('resource_') and 'reward_'+sid[9:] in self.files:
            sid='reward_'+sid[9:]
        path=self.files.get(sid)
        if path is None:return None
        key=(sid,size,style,border,gone)
        if key in self.cache:return self.cache[key]
        img=self.map_sprite(path) if style in ("tile","tooltip") else self.source(path)
        if sid.startswith('magic_amplifier_') and style in ('tile','tooltip'):
            # These four 64px icons share a central scroll and a noisy grass border.
            img=img.crop((12,3,54,61))
        if gone:img=ImageEnhance.Color(img).enhance(.12)
        img=ImageEnhance.Brightness(img).enhance(.77 if gone else 1.18)
        n=size*3
        base=Image.new('RGBA',(n,n))
        draw=ImageDraw.Draw(base)
        portrait=style=='portrait'
        tile=style=='tile'
        inset=(4 if size<25 else 6) if portrait else 3 if tile else 0
        side=n-2*inset
        if portrait:
            draw.ellipse((0,0,n-1,n-1),fill=border or '#a3b8cc')
            inner=Image.new('RGBA',(side,side),'#101a29')
            inner.alpha_composite(ImageOps.fit(img,(side,side),method=Image.Resampling.LANCZOS))
            mask=Image.new('L',inner.size)
            ImageDraw.Draw(mask).ellipse((0,0,side-1,side-1),fill=255)
            inner.putalpha(mask)
            base.alpha_composite(inner,(inset,inset))
        else:
            thumb=ImageOps.contain(img,(side,side),method=Image.Resampling.LANCZOS)
            pos=((n-thumb.width)//2,(n-thumb.height)//2)
            if tile or style=='tooltip':
                art=Image.new('RGBA',base.size)
                art.alpha_composite(thumb,pos)
                mask=Image.new('L',base.size)
                ImageDraw.Draw(mask).rounded_rectangle((1,1,n-2,n-2),radius=n//4,fill=255)
                alpha=ImageChops.multiply(art.getchannel('A'),mask)
                art.putalpha(alpha)
                shade=Image.new('RGBA',base.size,'#06101a')
                shade.putalpha(expand_shadow(alpha).filter(ImageFilter.GaussianBlur(1.6)))
                base.alpha_composite(shade,(0,2))
                base.alpha_composite(art)
                if tile:
                    from scout_map import category,FRAMES
                    kind=category(sid)
                    line=border or (FRAMES[kind][0] if kind in FRAMES else '#456073')
                    stroke=min(6,n//6) if kind in FRAMES and not gone else 3
                    if kind=='Нычка':
                        draw.ellipse((1,1,n-2,n-2),outline=line,width=stroke)
                    elif kind=='Привал':
                        end=n-2
                        draw.polygon([(1,n//4),(n//2,1),(end,n//4),(end,end),(1,end)],
                                     outline=line,width=stroke)
                    elif kind=='Трофеи':
                        draw.rounded_rectangle((1,1,n-2,n-2),radius=n//6,outline=line,width=min(4,stroke))
                        offset=min(9,n//4)
                        for x in (offset,n-1-offset):
                            draw.line((x,n//4,x,n-1-n//4),fill=line,width=min(3,stroke))
                    elif kind=='Банк':
                        cut=n//4
                        end=n-2
                        draw.polygon([(cut,1),(end-cut,1),(end,cut),(end,end-cut),
                                      (end-cut,end),(cut,end),(1,end-cut),(1,cut)],outline=line,width=stroke)
                    elif kind=='Артефакт':
                        for x,y,dx,dy in ((1,1,1,1),(n-2,1,-1,1),(1,n-2,1,-1),(n-2,n-2,-1,-1)):
                            draw.line([(x+dx*n//3,y+dy*2),(x+dx*2,y+dy*2),(x+dx*2,y+dy*n//3)],fill=line,width=stroke)
                    else:
                        draw.rounded_rectangle((1,1,n-2,n-2),radius=n//9 if kind=='Пандора' else n//4,outline=line,width=stroke)
            else:base.alpha_composite(thumb,pos)
        if gone:
            draw.line((4,n-5,n-5,4),fill='#172433',width=7)
            draw.line((4,n-5,n-5,4),fill='#dce6ef',width=3)
        bitmap=base.resize((size,size),Image.Resampling.LANCZOS)
        photo=ImageTk.PhotoImage(bitmap,master=self.parent)
        if tile:photo.tile_bitmap=bitmap
        self.cache[key]=photo
        return photo
