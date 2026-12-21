"""Run locally during development. Changes during a build trigger another pass."""
from pathlib import Path
import msvcrt, os
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent
WORK=ROOT/'work'

def snapshot():
    # Windows provides size and timestamps in directory entries. Avoid a stat per icon.
    files=[]
    def visit(folder,recursive=False):
        with os.scandir(folder) as entries:
            for e in entries:
                if e.name=='__pycache__' or e.is_symlink():continue
                if e.is_dir(follow_symlinks=False):
                    if recursive and not getattr(e,'is_junction',lambda:False)():visit(e.path,True)
                    continue
                if folder==ROOT and not (e.name.endswith(('.py','.cmd')) or e.name in
                        ('README.md','README.en.md','requirements.txt','Logger.ico','Launcher.cs')):continue
                meta=e.stat(follow_symlinks=False)
                files.append((e.path,meta.st_mtime_ns,meta.st_size))
    visit(ROOT)
    for folder in (ROOT/'docs',ROOT/'.github/workflows',ROOT/'icons',ROOT/'.viewer_deps/PIL',
                   *(ROOT/'.viewer_deps').glob('pillow-*.dist-info')):
        if folder.is_dir():visit(folder,True)
    return tuple(sorted(files))

def watch():
    last=None
    while not (WORK/'stop-publish').exists():
        try:
            current=snapshot()
            if current!=last:
                time.sleep(15)
                if snapshot()!=current:continue
                result=subprocess.run([sys.executable,'-B',ROOT/'publish_github.py'],cwd=ROOT)
                if result.returncode:
                    print('Build failed. Retrying in 60 seconds.',flush=True)
                    for _ in range(12):
                        time.sleep(5)
                        if (WORK/'stop-publish').exists() or snapshot()!=current:break
                    continue
                last=current
        except OSError as error:
            print(error,flush=True)
        time.sleep(4)

if __name__=='__main__':
    WORK.mkdir(exist_ok=True)
    with (WORK/'watch.lock').open('a+b') as lock:
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:sys.exit('Already watching')
        (WORK/'stop-publish').unlink(missing_ok=True)
        watch()
