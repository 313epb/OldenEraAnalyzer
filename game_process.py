from localization import tr
"""Windows game selection. Enumeration never requests VM access."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import os

kernel=c.WinDLL('kernel32',use_last_error=True)
kernel.OpenProcess.restype=w.HANDLE
kernel.CreateToolhelp32Snapshot.restype=w.HANDLE
EXE='heroesoldenera.exe'
CORE=Path('HeroesOldenEra_Data/StreamingAssets/Core.zip')

class Entry(c.Structure):
    _fields_=[('size',w.DWORD),('usage',w.DWORD),('pid',w.DWORD),
              ('heap',c.c_size_t),('module',w.DWORD),('threads',w.DWORD),
              ('parent',w.DWORD),('priority',w.LONG),('flags',w.DWORD),
              ('name',w.WCHAR*260)]

def game_ids():
    handle=w.HANDLE(kernel.CreateToolhelp32Snapshot(2,0))
    if handle.value==w.HANDLE(-1).value:raise c.WinError(c.get_last_error())
    try:
        entry=Entry(c.sizeof(Entry))
        ok=kernel.Process32FirstW(handle,c.byref(entry))
        ids=[]
        while ok:
            if entry.name.lower()==EXE:ids.append(entry.pid)
            ok=kernel.Process32NextW(handle,c.byref(entry))
        if c.get_last_error()!=18:raise c.WinError(c.get_last_error())
        return ids
    finally:
        kernel.CloseHandle(handle)

def inspect_game(pid,expected=None,reading=False):
    if not 0<pid<2**32:raise ValueError(tr('Некорректный PID'))
    h=w.HANDLE(kernel.OpenProcess(0x410 if reading else 0x1000,False,pid))
    if not h:raise c.WinError(c.get_last_error())
    try:
        buf=c.create_unicode_buffer(32768)
        stamps=(c.c_uint64*4)()
        if not kernel.QueryFullProcessImageNameW(h,0,buf,c.byref(w.DWORD(len(buf)))):
            raise c.WinError(c.get_last_error())
        if not kernel.GetProcessTimes(h,*(c.byref(stamps,i*8) for i in range(4))):
            raise c.WinError(c.get_last_error())
        path=Path(buf.value)
        if stamps[1] or path.name.lower()!=EXE or not (path.parent/CORE).is_file():
            raise ValueError(tr('Процесс завершён или не найдены ресурсы Olden Era.'))
        identity=(pid,stamps[0],str(path))
        if expected is not None and identity!=expected:
            raise ValueError(tr('Игра перезапущена. Выберите процесс заново.'))
        if reading:return h
        return identity
    except Exception:
        if reading:kernel.CloseHandle(h)
        raise
    finally:
        if not reading:kernel.CloseHandle(h)

def verify(identity):
    if game_ids()!=[identity[0]]:
        raise ValueError(tr('Для записи нужен один запущенный экземпляр игры. Журнал общий.'))
    inspect_game(identity[0],identity)

def environment(identity):
    verify(identity)
    pid,start,path=identity
    return dict(os.environ,OE_PID=str(pid),OE_START=str(start),OE_GAME=path)

def claim_recorder(pid, role):
    """Keep the handle open for the lifetime of the controller or writer."""
    create=kernel.CreateMutexW
    create.argtypes=(w.LPVOID,w.BOOL,w.LPCWSTR)
    create.restype=w.HANDLE
    c.set_last_error(0)
    handle=w.HANDLE(create(None,False,fr'Local\OldenEraLogger-{pid}-{role}'))
    error=c.get_last_error()
    if not handle:raise c.WinError(error)
    if error==183:
        kernel.CloseHandle(handle)
        return None
    return handle

def connect():
    if not os.getenv('OE_PID'):
        raise RuntimeError(tr('Выберите процесс в логгере'))
    identity=int(os.environ['OE_PID']),int(os.environ['OE_START']),os.environ['OE_GAME']
    verify(identity)
    from campaigns import Monitor
    monitor=Monitor()
    monitor.since=identity[1]/10000000-11644473600-2
    monitor.read()
    session=monitor.session
    preparing=(session and session.can_prepare_local()
               and os.getenv('OE_PREPARE_LOCAL')==session.seed)
    if not session or not (session.can_record() or preparing):
        raise RuntimeError(tr('Не удалось подтвердить свою сторону'))
    if session.network:
        if os.getenv('OE_NET_OWNER')!=str(session.side) or os.getenv('OE_NET_SEED')!=session.seed:
            raise RuntimeError(tr('Изменилась сетевая партия'))
        key=os.getenv('OE_CAPTURE_KEY')
        if key and (session.active or {}).get('key')!=key:
            raise RuntimeError(tr('Свой бой не подтверждён'))
    elif os.getenv('OE_NET_OWNER') is not None:
        raise RuntimeError(tr('Изменился режим игры'))
    return identity[0],inspect_game(identity[0],identity,True)


# A private Windows job owns only Logger's capture children. Never assign the game
# or the updater. Windows closes the job even on an abrupt GUI process exit.
class _JobLimits(c.Structure):
    _fields_=[('process_time',c.c_int64),('job_time',c.c_int64),('flags',w.DWORD),
              ('minimum',c.c_size_t),('maximum',c.c_size_t),('processes',w.DWORD),
              ('affinity',c.c_size_t),('priority',w.DWORD),('scheduling',w.DWORD)]

class _ExtendedLimits(c.Structure):
    _fields_=[('base',_JobLimits),('io',c.c_uint64*6),('memory',c.c_size_t*4)]

class CaptureJob:
    def __init__(self):
        kernel.CreateJobObjectW.restype=w.HANDLE
        self.handle=w.HANDLE(kernel.CreateJobObjectW(None,None))
        if not self.handle:raise c.WinError(c.get_last_error())
        limits=_ExtendedLimits()
        limits.base.flags=0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(self.handle,9,c.byref(limits),c.sizeof(limits)):
            error=c.WinError(c.get_last_error())
            self.close()
            raise error

    def attach(self,proc):
        if not kernel.AssignProcessToJobObject(self.handle,w.HANDLE(int(proc._handle))):
            error=c.WinError(c.get_last_error())
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=3)
                raise error

    def close(self):
        if self.handle:
            kernel.CloseHandle(self.handle)
            self.handle=None
