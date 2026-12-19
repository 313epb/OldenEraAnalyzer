"""Record visible neutral unit types and size bands only."""
import struct


def size_band(count):
    limits=(1,5,10,20,50,100,250,500,1000)
    if count<1:return '—'
    for low,high in zip(limits,limits[1:]):
        if count<high:return f'{low}–{high-1}'
    return '1000+'


class GuardLog:
    def __init__(self):
        self.history=[]
        self.active={}
        self.index=None
        self.last_scan=0
        self.available=False

    def observe(self,visible,stamp,bands=None):
        bands=bands or {}
        changed=False
        for node,entry in list(self.active.items()):
            if visible.get(node)!=entry['units'] or bands.get(node)!=entry.get('ranges'):
                entry['end']=stamp
                del self.active[node]
                changed=True
        for node,units in visible.items():
            if node in self.active:continue
            entry=dict(node=node,start=stamp,units=units)
            if node in bands:entry['ranges']=bands[node]
            self.active[node]=entry
            self.history.append(entry)
            changed=True
        return changed

    def sample(self,d,seen,stamp):
        from adventure import items,integer,string,check
        from oe_log import q,read,name
        # The list changes on spawn or release. Index positions in the map
        # worker, not the high-frequency hero sampler.
        squads=q(d+48)
        check(name(q(squads))=='DataSquads')
        if self.index is None or stamp-self.last_scan>=10:
            index=[]
            squad_type=None
            for ptr in items(q(squads+16),limit=30000):
                if not ptr:continue
                cls=q(ptr)
                if squad_type is None:
                    check(name(cls)=='DataSquad')
                    squad_type=cls
                check(cls==squad_type)
                node=integer(ptr+28)
                if node>=0:index.append((node,ptr))
            self.index=index
            self.last_scan=stamp
        visible={}
        bands={}
        for node,ptr in self.index:
            if node not in seen:continue
            flags=read(ptr+69,2)
            check(len(flags)==2 and max(flags)<=1)
            if any(flags) or integer(ptr+28)!=node:continue
            totals={}
            for unit in items(q(ptr+32),limit=32):
                check(name(q(unit))=='DataSquadUnit')
                sid=string(q(unit+16))
                if sid:totals[sid]=totals.get(sid,0)+integer(unit+24)
            if totals:
                visible[node]=list(totals)
                bands[node]={sid:size_band(count) for sid,count in totals.items()}
        changed=self.observe(visible,stamp,bands)
        first=not self.available
        self.available=True
        return changed or first

    def update(self,d,seen,stamp):
        try:return self.sample(d,seen,stamp)
        except (ValueError,IndexError,struct.error,OSError):
            # A partial read must not erase the previous guards or abort the atlas.
            return False
