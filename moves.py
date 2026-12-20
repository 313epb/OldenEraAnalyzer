"""Ground movement estimates from game hex adjacency, not authoritative targeting."""
from collections import deque
def options(frame,graph):
 units={u['uid']:u for u in frame['units'] if u['top_hp'] and u['cell'] is not None}
 a=units.get(frame['active'])
 if not a:return None
 origin=tuple(a['cell'])
 if origin not in graph:return None
 from damage import distance,profile
 movement=profile(a["unit"]).get("movement","ground")
 occupied={tuple(u['cell']) for u in units.values()}
 occupied.update(tuple(e['cell']) for e in frame.get('eggs',[]))
 occupied.update(tuple(e['cell']) for e in frame.get('objects',[]) if e.get('solid'))
 dist={origin:0}
 todo=deque([origin])
 while todo:
  h=todo.popleft()
  if dist[h]>=a['stats']['speed']:continue
  for n in graph[h]:
   if n in graph and n not in occupied and n not in dist:
    dist[n]=dist[h]+1
    todo.append(n)
 if movement=="teleport":
  dist={h:distance(origin,h) for h in graph if (h==origin or h not in occupied) and distance(origin,h)<=a['stats']['speed']}
 enemies=[u for u in units.values() if u['side']!=a['side']]
 attacks=[dict(target=u['uid'],from_cell=h) for u in enemies for h in dist if tuple(u['cell']) in graph[h]]
 return dict(movement=movement,uid=a['uid'],origin=origin,mode=a.get('basic_attack'),ground_estimate=[[*h,n] for h,n in dist.items() if n],melee_geometry=attacks)
def board(b):
 from positions import q,array,cell,uint
 tiles=array(q(q(b+120)+24))
 return {tuple(cell(t)):[tuple(cell(q(t+i))) for i in range(64,112,8) if q(t+i)] for t in tiles if not uint(t+56)&65535}
