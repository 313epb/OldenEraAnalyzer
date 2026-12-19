from pathlib import Path
import math
from steps import timeline
class Actions:
    def __init__(self,r):
        self.raw=r
        self.steps=timeline(r)
        self.frames=[r.frames[s['frame']] for s in self.steps]
    def __getattr__(self,key):
        return getattr(self.raw,key)
    def frame(self,i):
        return self.raw.frame(self.steps[i]['frame'])
    def at_event(self,n):
        return next((i for i,s in enumerate(self.steps) if s['end']>=n),len(self.steps)-1)
