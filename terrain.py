"""Translate local map object footprints into blocked ground tiles."""
import json
from functools import lru_cache

@lru_cache(maxsize=1)
def masks():
    from game_assets import z
    masks={}
    for file in ('1_environments','4_interactables','9_blocks'):
        rows=json.loads(z.read('DB/map/objects/'+file+'.json').decode('utf-8-sig'),strict=False)['array']
        for row in rows:
            sid=row['id']
            if 'walkable' in sid or not row.get('nodes'):continue
            w,h=row['sizeX'],row['sizeZ']
            # The object pivot is measured from the southern edge. Node lists
            # start in the north. Interaction cells (2) must stay accessible.
            dx,dz=row.get('pivotX',0),row.get('pivotZ',0)
            offsets=[(i%w-dx,h-1-i//w-dz) for i,v in enumerate(row['nodes']) if v==1]
            # Recorded city anchors are the north-west corner, not the gate.
            if sid.endswith('_city'):
                offsets=[(x,z-h+1) for x,z in offsets]
            if not offsets:continue
            if row.get('canBeMirrored'):
                flip=row.get('flippedOffset',0)
                shared={(flip-x,y) for x,y in offsets}
                offsets=[p for p in offsets if p in shared]
            masks[sid]=(file!='4_interactables',offsets)
    return masks

@lru_cache(maxsize=1)
def site_shapes():
    from game_assets import z
    rows=json.loads(z.read('DB/map/objects/4_interactables.json').decode('utf-8-sig'),strict=False)['array']
    shapes={}
    for row in rows:
        sid=row['id']
        if sid.endswith('_city') or (row.get('nodes') or []).count(1)<2:continue
        width=row['sizeX']
        # The recorded node is on the north row, including for mirrored sites.
        for mirrored in (False,True):
            cells={1:[],2:[]}
            for i,kind in enumerate(row['nodes']):
                if kind not in cells:continue
                dx=i%width-row.get('pivotX',0)
                if mirrored and row.get('canBeMirrored'):dx=row.get('flippedOffset',0)-dx
                cells[kind].append((dx,-(i//width)))
            shapes[sid,mirrored]=(tuple(cells[1]),tuple(cells[2]))
    return shapes

def site_shape(sid,mirrored=False):
    return site_shapes().get((sid.removeprefix('custom_'),mirrored))

def footprint(node,w,h,offsets):
    x,z=node%w,node//w
    return {node+dx+dz*w for dx,dz in offsets if 0<=x+dx<w and 0<=z+dz<h}

def structures(objects,w,h,mirrored=()):
    result=set()
    config=masks()
    for node,sid,count,removed in objects:
        shape=site_shape(sid,node in mirrored)
        if shape:
            result.update(footprint(node,w,h,shape[0]))
            continue
        entry=config.get(sid)
        if entry and not entry[0] and len(entry[1])>1:
            result.update(footprint(node,w,h,entry[1]))
    return result

def city_gate(node,w,roads,positions):
    # The road ends at the left or right southern corner in mirrored towns.
    corners=(node-2*w,node-2*w+2)
    for cells in (positions,roads):
        matches=[n for n in corners if n in cells]
        if len(matches)==1:return matches[0]
    return next((n for n in corners if n-w in roads),None)

def city_slots(records,end,gate):
    # Both slots share a map node. Use arrival order only as a visual estimate.
    present=[k for k,h in records[end-1]['heroes'].items() if h['node']==gate]
    if len(present)<2:return (present[0] if present else None,None)
    for i in range(end-2,-1,-1):
        previous=records[i]['heroes']
        stayed=[k for k in present if previous.get(k,{}).get('node')==gate]
        if len(stayed)==1:
            return next(k for k in present if k!=stayed[0]),stayed[0]
        if not stayed:break
    return present[-1],present[0]
