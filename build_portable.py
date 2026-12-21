"""Build and validate a clean Windows x64 distribution before publishing."""
from pathlib import Path
import hashlib, msvcrt, os, shutil, subprocess, sys, tempfile, zipfile

ROOT = Path(__file__).resolve().parent
PUBLISH = ROOT / 'publish'
ARCHIVE = PUBLISH / 'OldenEra-Win64.zip'
MODULES = """
localization banks fairplay equipment hero_doll updater app_paths action_view adventure logger artifact_effects battle_stats campaigns cast_sync
cursor damage direct factions forecast game_assets game_process guard_log
landmarks moves oe_log positions relief replay scout_archive scout_icons
scout_journal scout_map scouting shackles steps terrain transfer target_window
""".split()
TAG = os.getenv('OE_RELEASE_TAG','v1.15.0-0')
EXE = PUBLISH/'Logger.exe'
IGNORE = shutil.ignore_patterns('site-packages','__pycache__','test','tests',
                                'ensurepip','idlelib','*.pyc')

def inputs():
    yield Path(__file__).resolve()
    for name in ('README.md','README.en.md','Logger.ico','Launcher.cs','docs/battle.png','docs/adventure.png','docs/adventure.en.png','docs/battle.en.png'):
        yield ROOT/name
    yield ROOT/'requirements.txt'
    for module in MODULES:
        yield ROOT / (module+'.py')
    for folder in (ROOT/'icons', ROOT/'.viewer_deps/PIL', *sorted((ROOT/'.viewer_deps').glob('pillow-*.dist-info'))):
        for p in sorted(folder.rglob('*')):
            if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc':
                yield p

def fingerprint():
    digest=hashlib.sha256((sys.version+TAG).encode())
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
        if src==Path(__file__).resolve() or src.name=='Launcher.cs':continue
        rel=src.relative_to(ROOT)
        if rel.parts[0]=='icons' and src.suffix.lower()!='.png':continue
        if rel.suffix=='.py':compile(src.read_bytes(),str(rel),'exec')
        (out/rel).parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(src,out/rel)
    (out/'release.txt').write_text(TAG,encoding='ascii')
    (out/'version.txt').write_text(version+'\n',encoding='ascii')

def publish():
    if sys.version_info[:2]!=(3,12) or sys.maxsize<2**32:
        raise RuntimeError('Python 3.12 x64 required')
    PUBLISH.mkdir(exist_ok=True)
    with (ROOT/'work'/'publish.lock').open('a+b') as lock:
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        version=fingerprint()
        if ARCHIVE.exists() and EXE.exists() and '--force' not in sys.argv:
            try:
                with zipfile.ZipFile(ARCHIVE) as z:
                    if (z.namelist()==['Logger.exe'] and z.comment==version.encode()
                            and z.read('Logger.exe')==EXE.read_bytes()):
                        print('Up to date:',ARCHIVE)
                        return
            except (zipfile.BadZipFile,KeyError,ValueError):pass
        print('Building',version[:12],flush=True)
        with tempfile.TemporaryDirectory(dir=ROOT/'work',prefix='release-') as tmp:
            tmp=Path(tmp)
            out=tmp/'OldenEra'
            stage(out,version)
            with zipfile.ZipFile(tmp/'payload.zip','w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
                for p in sorted(out.rglob('*')):
                    if p.is_file():
                        rel=p.relative_to(out)
                        if rel.parts[0] in ('outputs','Battles','work'):raise ValueError(rel)
                        z.write(p,rel)
            compiler=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
            exe=tmp/EXE.name
            subprocess.run([compiler,'/nologo','/target:winexe','/platform:x64','/optimize+',
                '/reference:System.IO.Compression.dll','/reference:System.IO.Compression.FileSystem.dll',
                '/resource:payload.zip,payload','/resource:OldenEra/version.txt,version',
                '/win32icon:OldenEra/Logger.ico','/out:Logger.exe',ROOT/'Launcher.cs'],
                cwd=tmp,check=True)
            for _ in range(2):
                result=subprocess.run([exe,'--smoke-test'],cwd=tmp,timeout=100)
                if result.returncode:
                    error=tmp/'smoke-error.txt'
                    raise RuntimeError(error.read_text(encoding='utf-8-sig') if error.exists() else result.returncode)
            candidate=tmp/ARCHIVE.name
            with zipfile.ZipFile(candidate,'w') as z:
                z.write(exe,exe.name)
                z.comment=version.encode()
            with zipfile.ZipFile(candidate) as z:
                if z.testzip():raise RuntimeError('ZIP failed validation')
            if fingerprint()!=version:raise RuntimeError('Sources changed during build')
            # Create files in publish so Windows inherits its ACL, not the
            # private ACL of the temporary build directory.
            for src,dest in ((exe,EXE),(candidate,ARCHIVE)):
                pending=PUBLISH/(tmp.name+'-'+dest.name+'.tmp')
                try:
                    with src.open('rb') as f, pending.open('xb') as out_file:
                        shutil.copyfileobj(f,out_file)
                    pending.replace(dest)
                finally:
                    pending.unlink(missing_ok=True)
            print('Published:',ARCHIVE)

if __name__=='__main__':
    (ROOT/'work').mkdir(exist_ok=True)
    publish()
