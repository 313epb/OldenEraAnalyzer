from localization import tr
"""Portable archive of one logger game."""
import filecmp
import json
import re
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

SCOUT = r'[0-9]{8}-[0-9]{6}(?:-[0-9]+)?'
BATTLE = r'Direct-[0-9]{8}-[0-9]{6}(?:-[0-9]+)?'
FILES = {'positions.jsonl','events.jsonl','energy.jsonl','session.json',
         'casts.json','field.json','battle.txt','current_turn.txt','mini.json'}
SIDES = ('.map.json','.ranges.json')


def export_game(target, game, library, battles):
    files = {}
    for p, info in library.index.items():
        if info['game'] == game:
            for path in [p, *(p.with_suffix(s) for s in SIDES)]:
                if path.is_file():
                    files['scouting/'+path.name] = path
    for folder, (_, meta, _) in battles.items():
        if (meta['title'], str(meta['seed'])) == game and (folder/'session.json').exists():
            for path in folder.iterdir():
                if path.name in FILES:
                    files[f'Battles/{folder.name}/{path.name}'] = path
    if not files:
        raise ValueError(tr('Нет записей с привязкой к партии.'))
    target = Path(target)
    if target.suffix.lower() != '.zip':
        raise ValueError(tr('Выберите файл с расширением .zip'))
    stamps = {p:p.stat().st_mtime_ns for p in files.values()}
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        result = Path(tmp)/'game.zip'
        with ZipFile(result,'w',ZIP_DEFLATED) as z:
            z.writestr('game.json', json.dumps(dict(version=1,game=game,files=sorted(files))))
            for name, path in files.items():
                z.write(path,name)
        if any(p.stat().st_mtime_ns != stamp for p,stamp in stamps.items()):
            raise ValueError(tr('Запись изменилась во время экспорта. Повторите после остановки записи.'))
        result.replace(target)


def check(ok):
    if not ok:
        raise ValueError(tr('Архив повреждён или содержит данные другой партии.'))


def import_game(source, scouting, battles, *, with_counts=False):
    from scout_archive import Library
    from scout_journal import unpack_payload
    scouting.mkdir(parents=True,exist_ok=True)
    battles.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=battles) as tmp, ZipFile(source) as z:
        stage = Path(tmp)
        check(sum(i.file_size for i in z.infolist()) <= 2**31)
        manifest = json.loads(z.read('game.json'))
        game = tuple(manifest['game'])
        check(manifest['version']==1 and len(game)==2 and all(isinstance(s,str) for s in game))
        names = set(manifest['files'])
        check(names and sorted(z.namelist()) == sorted([*names,'game.json']))
        runs, fights = set(), set()
        for name in names:
            parts = name.split('/')
            if len(parts)==2 and parts[0]=='scouting':
                stem, dot, ext = parts[1].partition('.')
                check(re.fullmatch(SCOUT,stem) and dot+ext in ('.jsonl',*SIDES))
                runs.add(stage/'scouting'/(stem+'.jsonl'))
            else:
                check(len(parts)==3 and parts[0]=='Battles' and
                      re.fullmatch(BATTLE,parts[1]) and parts[2] in FILES)
                fights.add(stage/'Battles'/parts[1])
            path = stage/name
            path.parent.mkdir(parents=True,exist_ok=True)
            with z.open(name) as src, path.open('xb') as dst:
                shutil.copyfileobj(src,dst)
            if path.suffix=='.json':
                obj=json.loads(path.read_bytes())
                if path.name.endswith('.map.json'):unpack_payload(obj)
        lib = Library(stage)
        lib.update(runs)
        for p in runs:
            check(lib.index[p]['game']==game)
            with p.open('rb') as f:
                for line in f:
                    r=unpack_payload(json.loads(line))
                    if 'guards' not in r:
                        check(r.get('title',game[0])==game[0] and str(r.get('seed') or game[1])==game[1])
        for folder in fights:
            meta=json.loads((folder/'session.json').read_bytes())
            check((meta['title'],str(meta['seed']))==game)
            with (folder/'positions.jsonl').open('rb') as f:
                first=json.loads(f.readline())
                check(isinstance(first,dict))
                unpack_payload(first)
        pending = []
        for name in names:
            root, rel = name.split('/',1)
            dest = (scouting if root=='scouting' else battles)/rel
            src = stage/name
            if dest.parent.is_symlink() or dest.parent.is_junction() or dest.is_symlink():
                raise ValueError(tr('Недопустимый путь записи'))
            if dest.exists():
                if not filecmp.cmp(src,dest,shallow=False):
                    raise ValueError(f'{tr('Отличается локальная запись')} {rel}{tr('. Импорт отменён.')}')
            else:
                pending.append((src,dest))
        written, created = [], []
        try:
            for src,dest in pending:
                if not dest.parent.exists():
                    dest.parent.mkdir()
                    created.append(dest.parent)
                with src.open('rb') as f, dest.open('xb') as out:
                    written.append(dest)
                    shutil.copyfileobj(f,out)
        except Exception:
            for p in written:
                p.unlink()
            for d in created:
                d.rmdir()
            raise
        return (game,len(written),len(fights)) if with_counts else (game,len(written))


