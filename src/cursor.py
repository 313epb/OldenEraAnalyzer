from collections import Counter
import re
def clean(line):
 return re.sub(r'</?(?:b|i|color|size|sprite|link|u)(?:[ =][^>]*)?>','',line)
class Cursor:
 def __init__(self):
  self.seen=Counter()
  self.seq=0
 def delta(self,blocks):
  occurrences=Counter()
  for i,raw in blocks:
   for line in raw.splitlines():
    text=clean(line)
    key=' '.join(text.split())
    if not key:continue
    occurrences[key]+=1
    if occurrences[key]<=self.seen[key]:continue
    self.seen[key]=occurrences[key]
    self.seq+=1
    yield dict(seq=self.seq,block=i,raw=line,text=text)
