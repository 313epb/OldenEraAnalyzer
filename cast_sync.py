import json,re
from datetime import datetime
CAST=re.compile(r'(применил[аи]? заклинание|использовал[аи]? способность|cast spell|used ability) [«“]([^»”]+?)[.]?[»”]')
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
class CastLog:
 # Keep only cooldown/mana changes and cast events, not whole frames.
 def __init__(self,folder):
  self.path=folder/'casts.json'
  self.previous={}
  self.marks=[]
  self.events=[]
  self.changes=[]
  self.written=None

 def frame(self,frame,seq,stamp):
  current=metrics(frame)
  self.marks.append(seq)
  for key,val in current.items():
   if key in self.previous and self.previous[key]!=val:
    change=dict(frame=len(self.marks),after_event=seq,time=stamp,field=key,before=self.previous[key],after=val)
    self.changes.append((datetime.fromisoformat(stamp),change))
  self.previous=current

 def event(self,e):
  match=CAST.search(' '.join(e['text'].split()))
  if match:self.events.append((e,match[2],datetime.fromisoformat(e['observed'])))

 def rows(self):
  from bisect import bisect_left
  for e,name,stamp in self.events:
   before=bisect_left(self.marks,e['seq'])
   nearby=[row for t,row in self.changes if abs((t-stamp).total_seconds())<=1.5]
   yield dict(seq=e['seq'],observed=e['observed'],name=name,text=e['text'],prior_frame=before or None,
              next_frame=before+1 if before<len(self.marks) else None,nearby_changes=nearby)

 def save(self):
  data=list(self.rows())
  if data!=self.written:
   self.path.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf8')
   self.written=data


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
 from replay import records
 data=list(synchronize(records(folder/'events.jsonl'),records(folder/'positions.jsonl')))
 (folder/'casts.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
 return data
