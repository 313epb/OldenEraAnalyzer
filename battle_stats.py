import struct
from oe_log import q,read
def ints(p,n):
 return struct.unpack('<%di'%n,read(p,n*4))
def text(p):
 n=q(p+16)&0xffffffff
 return read(p+20,2*n).decode('utf-16le','replace') if 0<n<180 else ''
def hero_state(side):
 from positions import items,kind,uint
 h=q(q(side+40)+72)
 if kind(h)!='TransferHero':return None
 spells=[]
 for obj in items(q(q(h+56)+24)):
  m=q(obj+16)
  if kind(m)=='MagicData':
   spells.append(dict(id=text(q(m+16)),level=uint(m+24),learned=read(m+28,1)==b'\1'))
 return dict(hero=text(q(h+16)),level=uint(h+32),start_mana=uint(h+24),max_mana=uint(h+28),
             mana=uint(side+216),mana_candidates=ints(side+216,3),energy=energy_state(side),stats=dict(zip(('attack','defence','power','knowledge','luck','morale'),ints(q(side+72)+16,6))),
             spells=spells,abilities=[text(q(a+16)) for a in items(q(q(side+128)+16))])
def details(t):
 from positions import array,kind,uint,items
 st=ints(q(t+88)+40,38)
 stats={key:st[(off-40)//4] for key,off in dict(damage_min=44,damage_max=48,defence=52,attack=72,hp=80,initiative=84,luck=136,morale=164,counters=176,speed=188).items()}
 incoming,outgoing=struct.unpack('<ff',read(q(t+88)+300,8))
 stats.update(tier=uint(q(t+152)+80),tier_threshold=uint(q(t+88)+200),
              tier_bonus=round(struct.unpack('<f',read(q(t+88)+256,4))[0],6))
 stats.update(in_all=round(incoming,6),out_all=round(outgoing,6))
 abilities=[]
 for a in array(q(q(t+152)+120)):
  if kind(a)=='AbilityLogicConfig':
   rank,cd,charges,energy=ints(a+24,4)
   abilities.append(dict(rank=rank,base_cd=cd,charges=charges,energy_level=energy))
 d=q(q(t+64)+32)
 for j in range(min(32,uint(d+32))):
  arr=q(q(d+24)+48+j*24)
  if kind(arr)!='ejh[]':continue
  for a in array(arr):
   if kind(a)!='ejh':continue
   for idx,config in enumerate(array(q(q(t+152)+120))):
    if config==q(a+72) and idx<len(abilities):
     abilities[idx]['cooldown_counter']=ints(a+24,1)[0]
     abilities[idx]['cooldown_turns']=max(0,abilities[idx]['cooldown_counter'])
     abilities[idx]['state_raw']=ints(a+24,4)+ints(a+112,2)
 return dict(counter_candidate=ints(q(t+168)+40,1)[0],stats=stats,abilities=abilities,effect_list_sizes=[uint(q(q(t+72)+off)+24) for off in (24,32,48,56)])
def energy_state(side):
 from positions import uint,kind
 a=q(side+200)
 if kind(a)!='eup':return None
 return dict(value=uint(a+16),cap=uint(a+40),thresholds=ints(q(a+32)+32,3))
