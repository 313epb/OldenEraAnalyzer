from localization import tr
from app_paths import DATA, APP
from pathlib import Path
import os, zipfile, winreg
from game_process import CORE, game_ids, inspect_game

def candidates():
    if os.getenv('OE_GAME'):
        yield Path(os.environ['OE_GAME']).parent
    for pid in game_ids():
        try:yield Path(inspect_game(pid)[2]).parent
        except (OSError,ValueError):pass
    config=(DATA/'game-folder.txt')
    if config.exists():yield Path(config.read_text(encoding='utf-8-sig').strip())
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam') as key:
            steam=Path(winreg.QueryValueEx(key,'SteamPath')[0])
        import re
        libraries=(steam/'steamapps/libraryfolders.vdf').read_text(encoding='utf8')
        for folder in [steam,*map(Path,re.findall(r'"path"\s+"([^"]+)"',libraries))]:
            yield folder/'steamapps/common/Heroes of Might and Magic Olden Era'
    except OSError:pass
    import ctypes
    for letter in 'CDEFGHIJKLMNOPQRSTUVWXYZ':
        if ctypes.windll.kernel32.GetDriveTypeW(letter+':/')==3:
            for folder in ('Steam','SteamLibrary','Program Files (x86)/Steam'):
                yield Path(letter+':/')/folder/'steamapps/common/Heroes of Might and Magic Olden Era'

def locate():
    return next((d/CORE for d in candidates() if (d/CORE).is_file()),None)

core=locate()
if core is None:raise FileNotFoundError(tr('Запустите Olden Era или укажите папку игры в game-folder.txt'))
z=zipfile.ZipFile(core)
