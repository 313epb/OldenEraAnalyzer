"""Fair-play checks shared by the local adventure and combat recorders."""
import struct

BLOCKED=23

def allowed(world):
    from oe_log import q,read,name
    def number(addr):
        return struct.unpack('<i',read(addr,4))[0]
    try:
        if not world or name(q(world))!='Data':return False
        start=q(world+184)
        if name(q(start))!='StartInfo' or number(start+16)!=0 or read(start+120,1)!=b'\0':return False
        sides=q(world+32)
        idx=number(sides+16)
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
