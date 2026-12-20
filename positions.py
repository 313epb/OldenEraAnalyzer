from battle_stats import details,hero_state,text
from moves import board,options
from damage import predict,write_table
from replay import position_line
"""Read tactical placement and live hexes for the current Olden Era build."""
import json,struct,datetime,time
from oe_log import q,read,name
def kind(p):return name(q(p))
def uint(p):return q(p)&0xffffffff
def array(a):
 n=q(a+24)
 if not 0<n<=512:return []
 return struct.unpack('<%dQ'%n,read(a+32,8*n))
def items(p):return array(q(p+16))[:uint(p+24)]
def battle(view):
 last=q(q(view+112)+64)
 side=q(last+24)
 b=q(side+16)
 return b if valid_battle(b) else 0
def tactics_battle(panel):
 # Only accept a live placement panel whose two sides belong to this field.
 if kind(panel)!='BhBattleTacticsView' or not q(panel+16):return 0
 manager=q(panel+344)
 if not manager:return 0
 b=q(manager+16)
 if not b or q(b+240)!=manager or not valid_battle(b):return 0
 team=array(q(q(b+184)+56))
 pair=(q(panel+368),q(panel+376))
 if len(team)!=2 or not all(p and q(p+16)==b for p in pair):return 0
 if {q(p+24) for p in pair}!=set(team):return 0
 if kind(q(q(b+184)+72))=='Unit':return 0
 return b

def valid_battle(b):
 if not b:return False
 sides=array(q(q(b+184)+56))
 return len(sides)>=2 and any(kind(t)=='Unit' and q(t+56) in sides for t in items(q(q(b+96)+24)))
def cell(h):
 if kind(h)!='Hex':return None
 return list(struct.unpack('<ii',read(h+20,8)))
def add_egg(eggs,t,sides):
  sid=text(q(t+32))
  if sid not in ('demons_egg_1','demons_egg_2','demons_egg_3','demons_egg_4','demons_egg_5'):return
  side=q(t+56)
  tile=q(q(t+24)+16)
  pos=cell(tile)
  if side in sides and pos and t in items(q(tile+40)):
   eggs.append(dict(uid=uint(t+52),side=sides.index(side),cell=pos,unit=sid))

def spell_object(t,sides,own):
 # The same field-object layout is shared by traps and solid obstacles.
 sid=text(q(t+32))
 if not sid.startswith(('magic_space_trap_jaws_summon','magic_space_trap_snare_summon',
                        'magic_primal_wall_of_flame_summon','crystal_crown','cave_in_obstacle')):return
 owner=q(t+56)
 side=sides.index(owner) if owner in sides else None
 solid=sid.startswith(('crystal_crown','cave_in_obstacle'))
 if own is not None and not solid and side!=0:return
 tile=q(q(t+24)+16)
 point=cell(tile)
 if point and t in items(q(tile+40)):
  return dict(uid=uint(t+52),side=side,cell=point,sid=sid,solid=solid)

def snapshot(b,own=None):
 w,h=struct.unpack('<ii',read(q(b+120)+16,8))
 if not (0<w<=100 and 0<h<=100):raise ValueError()
 sides=array(q(q(b+184)+56))
 if own is not None:
  if len(sides)!=2 or own not in (0,1):raise ValueError()
  sides=(sides[own],sides[1-own])
 start={}
 for s in array(q(q(b+240)+24)):
  for e in items(q(q(s+40)+32)):
   if kind(q(e+16))=='Unit':start[q(e+16)]=cell(q(e+24))
 units=[]
 objects=[]
 eggs=[]
 for t in items(q(q(b+96)+24)):
  cls=kind(t)
  if cls!='Unit':
   if kind(q(t+32))=='String':
    obj=spell_object(t,sides,own)
    if obj:objects.append(obj)
    elif cls=='Obstacle':add_egg(eggs,t,sides)
   continue
  sid=q(t+32)
  if kind(sid)!='String':continue
  code=read(sid+20,2*min(128,uint(sid+16))).decode('utf-16le')
  tr=q(t+144)
  data=q(t+168)
  hp=uint(data+64)
  full=uint(data+52)
  side=q(t+56)
  units.append(dict(**details(t),basic_attack=text(q(q(q(q(t+64)+40)+72)+48)),uid=uint(t+52),side=sides.index(side) if side in sides else None,
                    unit=code,full_stacks=full,temp_full_stacks=uint(data+68),top_hp=hp,transfer_count=uint(tr+24) if kind(tr)=='TransferUnit' else None,
                    placement=start.get(t),cell=cell(q(q(t+24)+16))))
 queue=q(b+192)
 def ids(off):return [uint(t+52) for t in items(q(queue+off)) if kind(t)=='Unit']
 active=q(q(b+184)+72)
 return dict(heroes=[hero_state(s) if own is None or i==0 else None for i,s in enumerate(sides)],size=[w,h],eggs=eggs,objects=objects,units=units,active=uint(active+52) if kind(active)=='Unit' else None,
             queue=ids(40),secondary_queue=ids(48))
class Tracker:
 def __init__(self,folder):
  self.path=folder/'positions.jsonl'
  self.b=0
  self.prev=None
  self.frame_step=0
  self.graph=None
  self.session_info=None
  self.gear=None
  self.effects=[]
  self.shackled=set()
  from cast_sync import CastLog
  self.casts=CastLog(folder)
 def tick(self,view,seq=0):
  try:
   if not self.b:self.b=battle(view)
   if not valid_battle(self.b):self.b=0;return
   if not getattr(self,'field_saved',False):
    tiles=array(q(q(self.b+120)+24))
    if tiles:
     field={'blockedByMap':[],'blockedFromAll':[]}
     for tile in tiles:
      wall,void=read(tile+56,2)
      if wall==1 or void==1:
       point=cell(tile)
       if wall==1:field['blockedByMap'].append(point)
       if void==1:field['blockedFromAll'].append(point)
     from fairplay import require_play
     require_play(self.world)
     (self.path.parent/'field.json').write_text(json.dumps(field))
     self.field_saved=True
   own=(self.session_info or {}).get('battle_side')
   frame=snapshot(self.b,own)
   if not view and not seq:
    if frame['active'] is not None or not frame['queue']:return
    if not {0,1}<={u['side'] for u in frame['units'] if u.get('cell')}:return
   if not hasattr(self,'laws'):
    from adventure import battle_laws
    self.laws=battle_laws(self.world)
   frame['laws']=self.laws
   hero=(frame['heroes'] or [None])[0]
   if hero and self.session_info:
    if self.gear is None:
     from equipment import battle_equipment
     self.gear=battle_equipment(self.session_info,hero['hero'],self.world)
    if self.gear:hero.update(self.gear)
   if self.prev and all(frame[k]==self.prev.get(k) for k in frame) and not self.effects:return
   from shackles import update
   update(frame,self.effects,self.shackled)
   self.effects.clear()
   if self.graph is None:self.graph=board(self.b)
   frame["options"]=options(frame,self.graph)
   frame['predictions']=predict(frame,frame['options'])
   if frame!=self.prev:
    from fairplay import require_play
    require_play(self.world)
    stamp=datetime.datetime.now().isoformat(timespec='milliseconds')
    line,next_step=position_line(frame,self.prev,self.frame_step,seq,stamp,getattr(self,'field_saved',False))
    with self.path.open('a',encoding='utf8',newline='\n') as f:
     f.write(line)
    self.frame_step=next_step
    self.casts.frame(frame,seq,stamp)
    if (not self.prev or frame['active']!=self.prev['active']
        or frame['predictions']!=self.prev['predictions']
        or any(u.get('shackled') for u in frame['units']+self.prev['units'])):
     write_table(self.path.parent/"current_turn.txt",frame)
    self.prev=frame
  except (ValueError,struct.error):return
