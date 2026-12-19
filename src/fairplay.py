"""Fair-play checks shared by the local adventure and combat recorders."""
import struct

BLOCKED=23

# Capture workers are separate processes. The default permits only Local.
_owner=None
_seed=None

def bind_session(session):
    global _owner,_seed
    if not session.can_record():raise SystemExit(BLOCKED)
    _owner=session.side if session.network else None
    _seed=str(session.seed) if session.network else None

def network_owner():
    return _owner

def player_index(sides):
    from oe_log import read
    return _owner if _owner is not None else struct.unpack('<i',read(sides+16,4))[0]

def allowed(world):
    from oe_log import q,read,name
    def number(addr):
        return struct.unpack('<i',read(addr,4))[0]
    try:
        if not world or name(q(world))!='Data':return False
        start=q(world+184)
        if name(q(start))!='StartInfo' or read(start+120,1)!=b'\0':return False
        if number(start+16)!=(1 if _owner is not None else 0):return False
        if _owner is not None:
            settings=q(start+88)
            if name(q(settings))!='GameStartInfo' or str(number(settings+16))!=_seed:return False
        sides=q(world+32)
        idx=player_index(sides)
        mine=q(start+48)
        array=q(sides+32)
        if number(mine+24)!=1 or number(mine+32)!=idx or not 0<=idx<number(array+24):return False
        side=q(array+32+8*idx)
        return (name(q(side))=='Side' and number(side+32)==idx and number(side+36)==0
                and read(side+296,1)==b'\0')
    except (OSError,ValueError,struct.error):
        return False

def require_play(world):
    if not allowed(world):raise SystemExit(BLOCKED)
