import json,re
from datetime import datetime
CAST=re.compile(r'(применил[аи]? заклинание|использовал[аи]? способность) «([^»]+)»')
def metrics(frame):
 data={}
 for i,h in enumerate(frame['heroes']):
  if not h:continue
  data[f'side{i}.mana']=h.get('mana',h.get('mana_candidates',[None])[0])
  if h.get('energy'):data[f'side{i}.energy']=h['energy']['value']
 for u in frame['units']:
  for j,a in enumerate(u['abilities']):
   raw=a.get('state_raw')
   if raw:data[f"uid{u['uid']}.cd{j}"]=max(0,raw[0])
 return data
def synchronize(events,frames):
 changes=[]
 prev={}
 for i,f in enumerate(frames,1):
  cur=metrics(f)
  for key,val in cur.items():
   if key in prev and prev[key]!=val:
    changes.append(dict(frame=i,after_event=f['after_event'],time=f['time'],field=key,before=prev[key],after=val))
  prev=cur
 for e in events:
  m=CAST.search(' '.join(e['text'].split()))
  if not m:continue
  seq=e['seq']
  before=sum(f['after_event']<seq for f in frames)
  nearby=[c for c in changes if abs((datetime.fromisoformat(c['time'])-datetime.fromisoformat(e['observed'])).total_seconds())<=1.5]
  yield dict(seq=seq,observed=e['observed'],name=m[2],text=e['text'],prior_frame=before or None,
             next_frame=before+1 if before<len(frames) else None,nearby_changes=nearby)
def export(folder):
 def load(name):return [json.loads(l) for l in (folder/name).read_text(encoding='utf8').splitlines()]
 data=list(synchronize(load('events.jsonl'),load('positions.jsonl')))
 (folder/'casts.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
 return data
