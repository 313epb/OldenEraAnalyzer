"""Translate local map object footprints into blocked ground tiles."""
import json
from functools import lru_cache

@lru_cache(maxsize=1)
def catalog():
    """Each node map is ordered north to south, relative to its own pivot."""
    from game_assets import z
    masks,shapes={},{}
    for path in z.namelist():
        if not path.startswith('DB/map/objects/') or not path.endswith('.json'):continue
        physical=path.endswith(('1_environments.json','9_blocks.json','8_test.json'))
        for row in json.loads(z.read(path).decode('utf-8-sig'),strict=False)['array']:
            sid=row['id']
            if 'walkable' in sid or 1 not in (row.get('nodes') or []):continue
            width=row['sizeX']
            for mirrored in (False,True):
                cells={1:[],2:[]}
                for i,kind in enumerate(row['nodes']):
                    if kind not in cells:continue
                    dx=i%width-row.get('pivotX',0)
                    if mirrored and row.get('canBeMirrored'):dx=row.get('flippedOffset',0)-dx
                    cells[kind].append((dx,row.get('pivotZ',0)-i//width))
                shapes[sid,mirrored]=(tuple(cells[1]),tuple(cells[2]))
            masks[sid]=(physical,shapes[sid,False][0])
    return masks,shapes

def masks():
    return catalog()[0]

def site_shape(sid,mirrored=False):
    return catalog()[1].get((sid.removeprefix('custom_'),mirrored))

def is_rock(sid):
    return any(part.startswith(('rock','cliff','mountain','crag','boulder')) for part in sid.split('_'))

def cliff_edges(seen,w,heights,ramps):
    for n in seen:
        for step in (1,w):
            other=n+step
            if other not in seen or (step==1 and other%w==0):continue
            if heights.get(n,0)==heights.get(other,0):continue
            yield n,other,n in ramps or other in ramps

def footprint(node,w,h,offsets):
    x,z=node%w,node//w
    return {node+dx+dz*w for dx,dz in offsets if 0<=x+dx<w and 0<=z+dz<h}

def structures(objects,w,h,mirrored=()):
    result=set()
    config=masks()
    for node,sid,count,removed in objects:
        shape=site_shape(sid,node in mirrored)
        if shape and sid.endswith('_city'):
            # Both gate corners stay open until the recording identifies the entrance.
            common=set(shape[0]).intersection(site_shape(sid,True)[0])
            result.update(footprint(node,w,h,common))
            continue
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
