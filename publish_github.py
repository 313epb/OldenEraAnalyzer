"""Publish the owner's verified, tracked project files only."""
from pathlib import Path
import os, shutil, subprocess, sys
from build_portable import ROOT, MODULES, fingerprint

REMOTE = 'https://github.com/313epb/OldenEraLogger.git'
FILES = {m+'.py' for m in MODULES} | {
    '.gitignore','.github/workflows/release.yml','README.md','README.en.md','Logger.ico','Launcher.cs',
    'docs/adventure.png','docs/adventure.en.png','docs/battle.en.png','docs/battle.png','requirements.txt','Logger.cmd',
    'Publish.cmd','WatchPublish.cmd','StopPublish.cmd','build_portable.py',
    'publish_github.py','watch_publish.py','test_capture.py','test_journal.py','test_updater.py'
}

def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT,text=True,encoding='utf8').strip()

def checked_files():
    return [p for p in git('ls-files','-z').split('\0') if p in FILES or
            (p.startswith('icons/') and p.endswith('.png'))]

def publish():
    os.chdir(ROOT)
    if git('branch','--show-current')!='main' or git('remote','get-url','--push','origin')!=REMOTE:
        raise SystemExit('Publication requires the official main checkout')
    if git('diff','--cached','--name-only'):
        raise SystemExit('Commit staged work explicitly before publishing')
    paths=set(checked_files())
    if FILES-paths:raise SystemExit('Missing tracked files: '+str(FILES-paths))
    def changes():
        names=set(git('diff','--name-only','-z','HEAD').split('\0'))-{''}
        if names-paths:raise SystemExit('Unexpected tracked changes: '+str(names-paths))
        if any(not (ROOT/p).is_file() or (ROOT/p).is_symlink() for p in names):
            raise SystemExit('Review deleted or linked files manually')
        return sorted(names)
    names=changes()
    before=git('diff','--binary','HEAD')
    version=fingerprint()
    import tempfile
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run([sys.executable,'-B','-m','unittest','test_capture','test_journal','test_updater'],
                       check=True,env=dict(os.environ,OE_DATA_DIR=profile))
    subprocess.run([sys.executable,'-B','build_portable.py',*sys.argv[1:]],check=True)
    if not names:return
    gh=shutil.which('gh') or str(Path(os.environ['LOCALAPPDATA'])/'Programs/GitHub CLI/gh.exe')
    if subprocess.check_output([gh,'api','user','--jq','.login'],text=True).strip()!='313epb':
        raise SystemExit('Wrong GitHub account')
    os.environ['GIT_TERMINAL_PROMPT']='0'
    helper="!'"+Path(gh).as_posix()+"' auth git-credential"
    auth=['-c','credential.helper=','-c','credential.helper='+helper]
    remote=git(*auth,'ls-remote','origin','refs/heads/main').split()[0]
    if remote!=git('rev-parse','HEAD'):
        raise SystemExit('Resolve local/remote commit differences before auto-publishing')
    if changes()!=names or git('diff','--binary','HEAD')!=before or version!=fingerprint():
        raise SystemExit('Files changed during verification')
    git('commit','--only','-m','Update OldenEraLogger '+version[:12],'--',*names)
    print(git(*auth,'push','origin','HEAD:main'))

if __name__=='__main__':publish()
