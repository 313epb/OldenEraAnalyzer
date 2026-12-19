"""Build and validate a clean Windows x64 distribution before publishing."""
from pathlib import Path
import hashlib, msvcrt, os, shutil, subprocess, sys, tempfile, zipfile

ROOT = Path(__file__).resolve().parent
PUBLISH = ROOT / 'publish'
ARCHIVE = PUBLISH / 'OldenEra-Win64.zip'
MODULES = """
action_view adventure analyzer artifact_effects battle_stats campaigns cast_sync
cursor damage direct factions forecast game_assets game_process guard_log
landmarks moves oe_log positions relief replay scout_archive scout_icons
scout_journal scout_map scouting shackles steps terrain transfer target_window
""".split()
LAUNCH = r"""@echo off
cd /d "%~dp0" || exit /b 1
set "TCL_LIBRARY=runtime/tcl/tcl8.6"
set "TK_LIBRARY=runtime/tcl/tk8.6"
"runtime\python.exe" -B analyzer.py
if errorlevel 1 pause
"""
IGNORE = shutil.ignore_patterns('site-packages','__pycache__','test','tests',
                                'ensurepip','idlelib','*.pyc')

def inputs():
    yield Path(__file__).resolve()
    yield ROOT/'README.md'
    yield ROOT/'requirements.txt'
    for module in MODULES:
        yield ROOT / (module+'.py')
    for folder in (ROOT/'icons', ROOT/'.viewer_deps/PIL', *sorted((ROOT/'.viewer_deps').glob('pillow-*.dist-info'))):
        for p in sorted(folder.rglob('*')):
            if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc':
                yield p

def fingerprint():
    digest=hashlib.sha256(sys.version.encode())
    for p in inputs():
        digest.update(p.relative_to(ROOT).as_posix().encode()+b'\0')
        digest.update(hashlib.sha256(p.read_bytes()).digest())
    return digest.hexdigest()

def stage(out,version):
    runtime=out/'runtime'
    runtime.mkdir(parents=True)
    python=Path(sys.base_prefix)
    for name in ['python.exe','python312.dll','python3.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt']:
        shutil.copy2(python/name,runtime/name)
    for name in ('DLLs','tcl','Lib'):
        shutil.copytree(python/name,runtime/name,ignore=IGNORE)
    (runtime/'python312._pth').write_text('Lib\nDLLs\n..\n',encoding='ascii')
    for src in inputs():
        if src==Path(__file__).resolve():continue
        rel=src.relative_to(ROOT)
        if rel.parts[0]=='icons' and src.suffix.lower()!='.png':continue
        if rel.suffix=='.py':compile(src.read_bytes(),str(rel),'exec')
        (out/rel).parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(src,out/rel)
    (out/'Analyzer.cmd').write_text(LAUNCH,encoding='ascii')
    (out/'version.txt').write_text(version+'\n',encoding='ascii')

def publish():
    if sys.version_info[:2]!=(3,12) or sys.maxsize<2**32:
        raise RuntimeError('Python 3.12 x64 required')
    PUBLISH.mkdir(exist_ok=True)
    with (ROOT/'work'/'publish.lock').open('a+b') as lock:
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        version=fingerprint()
        if ARCHIVE.exists() and '--force' not in sys.argv:
            try:
                with zipfile.ZipFile(ARCHIVE) as z:
                    if z.read('OldenEra/version.txt').decode().strip()==version and z.testzip() is None:
                        print('Up to date:',ARCHIVE)
                        return
            except (zipfile.BadZipFile,KeyError,ValueError):pass
        print('Building',version[:12],flush=True)
        with tempfile.TemporaryDirectory(dir=ROOT/'work',prefix='release-') as tmp:
            out=Path(tmp)/'OldenEra'
            stage(out,version)
            candidate=Path(tmp)/ARCHIVE.name
            with zipfile.ZipFile(candidate,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
                for p in sorted(out.rglob('*')):
                    if p.is_file():z.write(p,p.relative_to(tmp))
            with zipfile.ZipFile(candidate) as z:
                bad=z.testzip()
                if bad:raise ValueError(bad)
                if any('/Battles/' in n or '/outputs/' in n for n in z.namelist()):
                    raise ValueError('Private data in package')
            env=dict(os.environ,TCL_LIBRARY='runtime/tcl/tcl8.6',TK_LIBRARY='runtime/tcl/tk8.6')
            subprocess.run([out/'runtime/python.exe','-B','-c',
                'import analyzer as a, scouting, target_window; w=a.tk.Tk(); w.withdraw(); '
                'app=a.App(w); w.update_idletasks(); assert not app.auto and app.target is None; app.close()'],
                cwd=out,env=env,check=True,timeout=60)
            if fingerprint()!=version:raise RuntimeError('Sources changed during build')
            candidate.replace(ARCHIVE)
            print('Published:',ARCHIVE)

if __name__=='__main__':
    (ROOT/'work').mkdir(exist_ok=True)
    publish()
