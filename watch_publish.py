"""Run locally during development. Changes during a build trigger another pass."""
from pathlib import Path
import msvcrt
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent
WORK=ROOT/'work'

def snapshot():
    files=[*ROOT.glob('*.py'),ROOT/'README.md',ROOT/'requirements.txt',ROOT/'Analyzer.ico',ROOT/'Launcher.cs',ROOT/'.github/workflows/release.yml',*ROOT.glob('*.cmd'),*ROOT.glob('docs/*.png')]
    for folder in (ROOT/'icons',ROOT/'.viewer_deps/PIL',*(ROOT/'.viewer_deps').glob('pillow-*.dist-info')):
        files.extend(p for p in folder.rglob('*') if '__pycache__' not in p.parts)
    return tuple(sorted((str(p),p.stat().st_mtime_ns) for p in files))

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
