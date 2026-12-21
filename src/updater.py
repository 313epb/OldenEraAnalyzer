from localization import tr
"""Check the official release in the background. Install only after consent."""
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from urllib.parse import urlsplit

BASE = 'https://github.com/313epb/OldenEraLogger/releases/'
APP = Path(__file__).resolve().parent
TAG = (APP/'release.txt').read_text(encoding='ascii').strip() if (APP/'release.txt').exists() else 'v1.15.0-0'


def version(tag):
    match = re.fullmatch(r'v([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,10})-([0-9]{1,6})',tag)
    if not match:
        raise ValueError(tr('Некорректная версия выпуска'))
    return tuple(map(int,match.groups()))


def validate(info, current=TAG):
    if version(info['tag']) <= version(current):
        return None
    if not re.fullmatch('[0-9a-fA-F]{64}',info['sha256']) or not 0 < info['size'] <= 200_000_000:
        raise ValueError(tr('Некорректные данные обновления'))
    return info


class GitHubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        url=urlsplit(newurl)
        if url.scheme!='https' or url.hostname not in ('github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'):
            raise ValueError(tr('Неизвестный адрес загрузки'))
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def fetch(path):
    return urllib.request.build_opener(GitHubRedirect()).open(BASE+path,timeout=12)


def check():
    with fetch('latest/download/update.json') as response:
        return validate(json.loads(response.read(4096)))


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def download(info, target):
    if not validate(info):raise ValueError(tr("Устаревший выпуск"))
    with tempfile.NamedTemporaryFile(dir=target.parent,prefix='.oe-',suffix='.tmp',delete=False) as out:
        path=Path(out.name)
    try:
        with fetch('download/'+info['tag']+'/Logger.exe') as src,path.open('wb') as out:
            while chunk:=src.read(262144):
                if out.tell()+len(chunk)>info['size']:
                    raise ValueError(tr('Превышен размер файла'))
                out.write(chunk)
        if path.stat().st_size!=info['size'] or digest(path)!=info['sha256'].lower():
            raise ValueError(tr('Не совпадает размер или SHA-256 файла'))
        return path
    except Exception:
        path.unlink(missing_ok=True)
        raise


def install(path,target,expected,original):
    if path.parent!=target.parent or digest(path)!=expected or digest(target)!=original:
        raise ValueError(tr('Файл приложения изменился'))
    with tempfile.NamedTemporaryFile(dir=target.parent,prefix='.oe-backup-',delete=False) as f:
        backup=Path(f.name)
    try:
        shutil.copyfile(target,backup)
        if digest(backup)!=original:
            raise ValueError(tr('Не удалось проверить резервную копию'))
        for attempt in range(100):
            try:
                os.replace(path,target)
                break
            except PermissionError:
                if attempt==99:raise
                time.sleep(.15)
        try:
            subprocess.Popen([str(target)],cwd=target.parent)
        except OSError:
            os.replace(backup,target)
            raise
    finally:
        backup.unlink(missing_ok=True)


class Updates:
    def __init__(self,app,menu):
        import tkinter as tk
        from tkinter import messagebox
        self.tk,self.messages=tk,messagebox
        self.app,self.root=app,app.w
        self.busy=False
        self.target=Path(os.environ['OE_LAUNCHER'])
        menu.add_command(label=tr('Проверить обновления'),command=lambda:self.start(True))
        self.root.after(900,lambda:self.start(False))

    def background(self,fn,done):
        result=queue.SimpleQueue()
        def run():
            try:result.put((fn(),None))
            except Exception as exc:result.put((None,exc))
        def poll():
            if result.empty():self.root.after(150,poll)
            else:done(*result.get())
        threading.Thread(target=run,daemon=True).start()
        poll()

    def start(self,manual):
        if self.busy:return
        self.busy=True
        def ready(info,err):
            if not info:
                self.busy=False
                if manual:
                    self.messages.showinfo(tr('Обновления'),tr('Не удалось проверить GitHub. Попробуйте позже.') if err else tr('Установлена актуальная версия ')+TAG,parent=self.root)
                return
            if self.app.auto or self.root.grab_current():
                if manual:
                    self.busy=False
                    self.messages.showinfo(tr('Доступна ')+info['tag'],tr('Остановите запись перед обновлением.'),parent=self.root)
                else:self.root.after(3000,lambda:ready(info,None))
                return
            self.offer(info)
        self.background(check,ready)

    def offer(self,info):
        tk=self.tk
        win=tk.Toplevel(self.root)
        win.title(tr('Обновление Logger'))
        win.transient(self.root)
        win.resizable(False,False)
        win.configure(bg='#141f2d')
        tk.Label(win,text=TAG+'   →   '+info['tag'],font=('Segoe UI',15,'bold'),bg='#141f2d',fg='#69d9d4').pack(pady=(20,6))
        from hero_doll import framed
        rim=framed(win,'#141f2d')
        rim.pack(fill='x',padx=10)
        label=tk.Label(rim,text=tr('Приложение перезапустится. Записи сохранятся.'),font=('Segoe UI',10),bg='#141f2d',fg='white')
        label.pack(padx=26,pady=8)
        def dismiss():
            self.busy=False
            win.destroy()
        def complete(path,err):
            if not err:
                try:
                    subprocess.Popen([sys.executable,'-B',str(APP/'updater.py'),str(path),str(self.target),
                        info['sha256'].lower(),digest(self.target)],cwd=APP,creationflags=subprocess.CREATE_NO_WINDOW,
                        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    win.destroy()
                    self.app.close()
                    return
                except OSError as e:
                    path.unlink(missing_ok=True)
                    err=e
            dismiss()
            self.messages.showerror(tr('Обновление не установлено'),str(err),parent=self.root)
        def accept():
            for button in buttons:button.config(state='disabled')
            win.protocol('WM_DELETE_WINDOW',lambda:None)
            label.config(text=tr('Загрузка и проверка Logger.exe…'))
            self.background(lambda:download(info,self.target),complete)
        buttons=[tk.Button(win,text=tr('Обновить приложение'),command=accept,bg='#69d9d4',width=16),
                 tk.Button(win,text=tr('Позже'),command=dismiss,width=16)]
        for b in buttons:b.pack(side='left',padx=24,pady=18)
        win.protocol('WM_DELETE_WINDOW',dismiss)
        win.grab_set()


if __name__=='__main__':
    source,target=map(Path,sys.argv[1:3])
    if (len(sys.argv)!=5 or not source.match('.oe-*.tmp') or source.parent!=target.parent
            or target.suffix.lower()!='.exe' or str(target)!=os.environ.get('OE_LAUNCHER')):
        sys.exit(2)
    try:
        install(source,target,*sys.argv[3:])
    except Exception as error:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None,tr('Не удалось обновить приложение. Закройте другие копии и повторите попытку.\n')+str(error),'Logger',16)
    finally:
        source.unlink(missing_ok=True)
