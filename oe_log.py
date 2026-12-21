"""Read-only Olden Era local battle log probe."""
import ctypes as c, struct, time, threading
from functools import lru_cache
from ctypes import c_void_p as P,c_size_t as S
k=c.WinDLL('kernel32',use_last_error=True)
from game_process import connect
pid,h=connect()

def close_reader():
 global h
 if h:
  k.CloseHandle(h)
  h=None

import atexit
atexit.register(close_reader)
def read(p,n):
 if not 65536<p<2**47 or n>16777216:return b''
 buf=c.create_string_buffer(n)
 return buf.raw if k.ReadProcessMemory(h,P(p),buf,S(n),None) else b''
def q(p):return int.from_bytes(read(p,8),'little')
def name(p):return read(q(p+16),80).split(b'\0')[0].decode('ascii','replace') if p else ''
def memory_ranges():
 p=0
 buf=c.create_string_buffer(48)
 while k.VirtualQueryEx(h,P(p),buf,48):
  addr,base,_,size,state,prot,kind=struct.unpack('<QQI4xQIII4x',buf)
  yield addr,base,size,state,prot,kind
  p=addr+size

def regions():
 for addr,base,size,state,prot,kind in memory_ranges():
  if state==4096 and prot in (2,4,8) and kind!=0x1000000:yield addr,size,kind,prot

def heap_regions():
 # A Unity allocation may contain decommitted pages after garbage collection.
 # Rank by the allocation's full extent, read only its committed RW fragments.
 from itertools import groupby
 for base,group in groupby(memory_ranges(),key=lambda r:r[1]):
  if not base:continue
  parts=[]
  for addr,_,size,state,prot,kind in group:
   extent=addr+size-base
   if state==4096 and prot==4 and kind==0x20000:parts.append((addr,size))
  for addr,size in parts:yield addr,size,extent
def meta():
 for addr,size,kind,prot in regions():
  if size>=23000000 and read(addr,8)==bytes.fromhex('af1bb1fa1f000000'):return addr
@lru_cache(maxsize=4)
def mini_class_name(class_name=b"BhBattleLogMini"):
 m=meta()
 header=read(m+24,8) if m else b''
 if len(header)==8:
  offset,size=struct.unpack('<II',header)
  data=read(m+offset,size)
  pos=data.find(b'\0'+class_name+b'\0')
  if pos>=0:return m+offset+pos+1
 raise RuntimeError('Battle log class missing from game metadata')
def battle_priority(size,preferred):
 if preferred==16<<20 and abs(size-preferred)<=65536:return 0
 if preferred==48<<20:
  # Unity can allocate the mini log in either a scene block or a managed pool.
  if abs(size-(48<<20))<=1<<20:return 0
  if abs(size-(16<<20))<=65536:return 1
  return 2+abs(size-preferred)
 return abs(size-preferred)

_regions_lock=threading.Lock()
_battle_blocks=None
def battle_blocks():
 # Both UI readers start together. Share only the allocation list, never contents.
 global _battle_blocks
 with _regions_lock:
  if _battle_blocks is None or time.monotonic()-_battle_blocks[0]>=.25:
   blocks=list(heap_regions())
   _battle_blocks=time.monotonic(),blocks
  return _battle_blocks[1]

def block_priority(region,preferred):
 _,size,extent=region
 if preferred==256<<20:
  # Unity can add allocator pages or embed this arena in a larger reservation.
  delta=min(abs(size-preferred),abs(extent-preferred))
  return 0 if delta<=65536 else delta
 return battle_priority(extent,preferred)

def battle_refs(target,limit=0,preferred=None,quick=False):
 pat=struct.pack('<Q',target)
 blocks=battle_blocks()
 if preferred:
  blocks=sorted(blocks,key=lambda r:block_priority(r,preferred))
 for addr,size,extent in blocks:
  if limit and extent>limit:continue
  if quick and block_priority((addr,size,extent),preferred)>1:break
  for off in range(0,size,1048576):
   data=read(addr+off,min(1048576,size-off))
   pos=data.find(pat)
   while pos>=0:
    if pos%8==0:yield addr+off+pos
    pos=data.find(pat,pos+1)
if __name__=='__main__':
 target=mini_class_name()
 print(pid,target,read(target,16))
