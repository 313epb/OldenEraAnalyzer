from app_paths import DATA, APP
import time, json, datetime, re
from oe_log import pid,read,name,q,meta,battle_refs
from pathlib import Path
root=DATA/'Battles'
root.mkdir(exist_ok=True)
def u(p):return q(p)&0xffffffff
def label(t):return name(q(t))
def pool(view):
 if label(view)!='BhBattleLogMini' or not q(view+16):return 0
 presenter=q(view+112)
 pools=q(presenter+80)
 texts=q(pools+64)
 if label(q(q(texts+16)+16))=='TextMeshProUGUI[]':return texts
 return 0
def ui_class(kind,namespace,quick):
 # Pre-resolve stable UI types on the map. Validate both names on every reuse.
 cache=root/(kind.decode('ascii')+'.json')
 try:
  saved=json.loads(cache.read_bytes())
  addr=saved['address']
  if (saved['pid']==pid and isinstance(addr,int) and name(addr)==kind.decode('ascii')
      and read(q(addr+24),len(namespace))==namespace):return addr
 except (OSError,ValueError,TypeError,KeyError):pass
 from oe_log import mini_class_name
 for ref in battle_refs(mini_class_name(kind),preferred=256<<20,quick=quick):
  if read(q(ref+8),len(namespace))!=namespace:continue
  addr=ref-16
  try:cache.write_text(json.dumps(dict(pid=pid,address=addr)))
  except OSError:pass
  return addr

MINI=(b'BhBattleLogMini',b'Hex.Session.Battle.BattleLog\0')
TACTICS=(b'BhBattleTacticsView',b'Hex.Session.UI\0')

def find(quick=False):
 cache=root/'mini.json'
 try:
  saved=json.loads(cache.read_bytes())
  if saved['pid']==pid and pool(saved['view']):return saved['view']
 except (OSError,ValueError,TypeError,KeyError):pass
 cls=ui_class(*MINI,quick)
 if cls:
  for v in battle_refs(cls,preferred=48<<20,quick=quick):
   if not q(v+8) and pool(v):
    try:cache.write_text(json.dumps(dict(pid=pid,view=v)))
    except OSError:pass
    return v
 raise RuntimeError('Open manual combat and retry')
def tactics_view(quick=False):
 # The log presenter has no last event during placement. Locate the tactics panel
 # independently so a cold search never blocks event collection.
 cache=root/'tactics.json'
 try:
  saved=json.loads(cache.read_bytes())
  t=saved['view']
  if saved['pid']==pid and label(t)=='BhBattleTacticsView' and q(t+16):return t
 except (OSError,ValueError,TypeError,KeyError):pass
 cls=ui_class(*TACTICS,quick)
 if cls:
  for t in battle_refs(cls,limit=17<<20,preferred=16<<20,quick=quick):
   if not q(t+8) and q(t+16) and label(q(t+288))=='BhBattleTacticsSwords':
    try:cache.write_text(json.dumps(dict(pid=pid,view=t)))
    except OSError:pass
    return t
  return

def prepare_tactics(result):
 # Activation can precede construction of the panel. Retry without delaying the log.
 for delay in (0,.12,.35):
  if delay:time.sleep(delay)
  try:panel=tactics_view(quick=True)
  except (OSError,ValueError,RuntimeError):continue
  if panel:
   result.append(panel)
   return
 try:result.append(tactics_view())
 except (OSError,ValueError,RuntimeError):return

def warm_battle_ui():
 # Resolve UI handles only. No encounter, side or field is read until ModeBattle.
 for locate in (tactics_view,find):
  try:locate(quick=True)
  except (OSError,ValueError,RuntimeError):pass

 # A cold type lookup can outlast an entire fight. Do it before activation.
 for spec in (TACTICS,MINI):
  try:ui_class(*spec,False)
  except (OSError,ValueError,RuntimeError):pass

def prepare_log(result):
 # Activation may precede the presenter. Retry the normal UI pools before
 # committing to a full scan that could pass the presenter before it exists.
 for delay in (0,.12,.35):
  if delay:time.sleep(delay)
  try:
   result.append(find(quick=True))
   return
  except (OSError,ValueError,RuntimeError):pass
 try:result.append(find())
 except (OSError,ValueError,RuntimeError) as err:result.append(err)

def message(t):
 if label(t)!='TextMeshProUGUI':return ''
 s=q(t+224)
 if label(s)!='String' or not 0<u(s+16)<16384:return ''
 return read(s+20,u(s+16)*2).decode('utf-16le','replace')
def rows(view):
 texts=pool(view)
 active=q(texts+24)
 slots=q(active+24)
 if not slots:return []
 return [(i,message(q(slots+40+16*i))) for i in range(min(512,u(active+36))) if u(slots+32+16*i)!=4294967295]
from cursor import Cursor
class EndSignal:
 def __init__(self):
  logs=Path.home()/'AppData/LocalLow/Unfrozen/HeroesOldenEra/Logs/General'
  self.file=max(logs.glob('*log.txt'),key=lambda f:f.stat().st_mtime).open('rb')
  self.file.seek(0,2)
  self.tail=b''
 def ended(self):
  chunk=self.tail+self.file.read()
  self.tail=chunk[-15:]
  return b'ModeBattle.OnEnd' in chunk

def record(b=0):
 began=time.monotonic()
 end=EndSignal()
 from positions import Tracker,battle
 import os
 from campaigns import Monitor,save_meta
 key=os.environ.get('OE_CAPTURE_KEY')
 session=Monitor()
 info=session.read() if key else None
 if key and (not info or info['key']!=key):return
 from fairplay import require_play,bind_session
 if info and info.get('multiplayer'):
    if not session.session.can_record() or info.get('owner')!=session.session.side:return
    bind_session(session.session)
 from adventure import find as find_world
 if info and info.get('multiplayer'):
    world=find_world(info.get('day'),info.get('seed'),match_start=session.session.ready_at)
 else:world=find_world(info.get('day'),info.get('seed')) if info else None
 if not world and info and info.get('multiplayer'):return
 require_play(world)
 panels=[]
 logs=[]
 # Network battles reach here only after ticket, owner and world validation.
 if info and (info.get('multiplayer') or getattr(session.session,'local',False) is True):
    import threading
    threading.Thread(target=prepare_tactics,args=(panels,),daemon=True).start()
    threading.Thread(target=prepare_log,args=(logs,),daemon=True).start()
    view=None
 else:view=find()
 require_play(world)
 if key and (session.read() or {}).get('key')!=key:return
 folder=root/datetime.datetime.now().strftime('Direct-%Y%m%d-%H%M%S-%f')
 folder.mkdir()
 if info:save_meta(folder,info)
 print('Connected',pid,folder,flush=True)
 measured=set()
 def mark(stage):
  if stage in measured:return
  measured.add(stage)
  try:
   with (root/'connection.log').open('a',encoding='ascii') as out:
    print(folder.name,stage,round(time.monotonic()-began,3),file=out)
  except OSError:pass
 mark('validated')
 tracker=Tracker(folder)
 tracker.b=b
 tracker.session_info=info
 tracker.world=world
 cursor=Cursor()
 sig=None
 due=0
 cache={}
 started=False
 with (folder/'events.jsonl').open('w',encoding='utf8') as out,(folder/'battle.txt').open('w',encoding='utf-8-sig') as log:
  while True:
   require_play(world)
   if panels and panels[0]:mark('panel')
   if logs and not isinstance(logs[0],Exception):mark('log')
   if 'frame' not in measured and tracker.path.exists():mark('frame')
   if end.ended() or (key and (session.read() or {}).get('key')!=key):
    if view and (not info or not info.get('multiplayer')):tracker.tick(view,cursor.seq)
    if tracker.path.exists():tracker.casts.save()
    print('Battle ended',cursor.seq)
    break
   if view is None and logs:
    if isinstance(logs[0],Exception):raise logs[0]
    view=logs[0]
    due=0
   now=time.monotonic()
   if view is not None and not pool(view):
    print('Disconnected from battle UI')
    break
   current=battle(view) if view else 0
   if not current and not cursor.seq and panels and panels[0]:
    from positions import tactics_battle
    current=tactics_battle(panels[0])
   if view is None:
    # The log can take much longer to locate than the live tactics panel.
    # This loop is the only writer. Never stamp post-placement play as event 0.
    if current and now>=due:
     if tracker.b and current!=tracker.b:break
     tracker.b=current
     tracker.tick(0,0)
     due=now+.06
    time.sleep(.015)
    continue
   if current:
    if tracker.b and current!=tracker.b:
     print("Battle instance changed")
     break
    if not started:due=0
    started=True
    tracker.b=current
   # Round markers may temporarily replace the last unit event.
   active=q(pool(view)+24)
   slots=q(active+24)
   refs=[]
   for i in range(min(512,u(active+36))):
    if u(slots+32+i*16)==4294967295:continue
    t=q(slots+40+i*16)
    ptr=q(t+224)
    refs.append((i,t,ptr,u(ptr+16)))
   if refs!=sig:
    blocks={}
    for ref in refs:
     value=cache[ref] if ref in cache else message(ref[1])
     if not value and ref[3]:break
     blocks[ref]=value
    else:
     cache=blocks
     sig=refs
     for entry in cursor.delta((k[0],v) for k,v in blocks.items()):
      if '«Оковы»' in entry['text'] or '“Shackles' in entry['text']:tracker.effects.append(entry['text'])
      entry['observed']=datetime.datetime.now().isoformat(timespec='milliseconds')
      require_play(world)
      out.write(json.dumps(entry,ensure_ascii=False,separators=(',',':'))+'\n')
      tracker.casts.event(entry)
      log.write(entry['text']+'\n')
     log.flush()
     out.flush()
     due=0
   if now>=due:
    tracker.tick(view,cursor.seq)
    if cursor.seq and tracker.path.exists() and due==0:tracker.casts.save()
    due=now+(.8 if cursor.seq else .12)
   time.sleep(.10 if cursor.seq else .03)
if __name__=='__main__':
 try:record()
 except KeyboardInterrupt:pass

