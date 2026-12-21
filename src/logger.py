from localization import LANG,tr,language_menu,display_title,display_event,trash_title
from app_paths import DATA, APP
import game_process
"""Native viewer for local combat recordings. Monitor local manual battles while open."""
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
from transfer import export_game,import_game
from datetime import datetime
import math,sys,subprocess,os,json,time
from pathlib import Path
from factions import faction,hero_faction
from campaigns import Monitor,backfill,metadata,recorded_players
from action_view import Actions
from steps import ICONS
sys.path.insert(0,str(ICONS.parent/'.viewer_deps'))
from PIL import Image,ImageTk
from replay import Replay,archive,ROOT,URGO,name,number,labels

IMPORTED_BATTLES=DATA/'Imports'/'Battles'

from scout_archive import battle_in_day

def game_heading(meta):
    key=meta.get('key','')
    if key and 'heroSid' not in meta:
        meta={**recorded_players(key.partition('@')[0]).get(key,{}),**meta}
    title='JC' if meta['title']=='Jebus Cross' else meta['title']
    hero=meta.get('heroSid')
    from factions import archive_heading
    fac=faction(meta.get('fractionSid')) or hero_faction(hero)
    return fac,archive_heading(title,fac,hero,labels())

BG='#0c131d'; PANEL='#141f2d'; TILE='#1d3041'; EDGE='#32495c'
INK='#edf3fa'; DIM='#a0b2c7'; GOLD='#f6c56a'; BLUE='#69d9d4'; RED='#ff9986'
def span(v):
    return str(v[0]) if v[0]==v[1] else f'{v[0]}–{v[1]}'
def line(parent,bg=PANEL):
    return tk.Frame(parent,bg=bg)
def label(parent,text='',fg=INK,size=10,bold=False,**kw):
    return tk.Label(parent,text=text,fg=fg,bg=parent['bg'],font=('Segoe UI',size,'bold' if bold else 'normal'),anchor='w',**kw)
def button(parent,text,cmd,color=INK):
    return tk.Button(parent,text=text,command=cmd,fg=color,bg=TILE,activebackground=EDGE,activeforeground=INK,
                     relief='flat',bd=0,padx=12,pady=7,font=('Segoe UI',10,'bold'),cursor='hand2',takefocus=False)

class App:
    def __init__(self,w,auto=False):
        self.w=w
        ROOT.mkdir(exist_ok=True)
        self.target=None
        self.auto=False
        self.resume_log=None
        self.points_only=False
        self.monitor=Monitor()
        self.process_key=None
        self.done=set()
        self.watching=None
        self.raw=False
        self.images={}
        self.retry=0
        self.sidebar_map={}
        self.stopping=False
        self.capture_job=None
        self.auto_open=True
        initial_archive=archive()
        backfill(initial_archive)
        self.battle_rows={}
        from updater import TAG, Updates
        w.title('Logger   /   Olden Era   ·   '+TAG)
        w.configure(bg=BG)
        w.geometry(f'{min(1640,w.winfo_screenwidth()-60)}x{min(980,w.winfo_screenheight()-90)}')
        w.minsize(1130,690)
        self.proc=None;self.timer=None;self.playing=False;self.follow=False;self.r=None;self.idx=0;self.pick=None;self.centers={}
        self.highlight=None;self.stamp=None;self.known=set()
        w.protocol('WM_DELETE_WINDOW',self.close)
        from scouting import Scouting
        side=tk.Frame(w,bg=PANEL,width=316)
        side.pack(side='left',fill='y',padx=(10,0),pady=8)
        self.selection_key=None
        self.selected_node=None
        self.source_keys={}
        self.source_bar=line(side)
        self.source_bar.pack(fill='x',padx=8,pady=(8,0))
        self.sources=[]
        for i,title in enumerate((tr('Мои партии'),tr('Импортированные'))):
            btn=button(self.source_bar,title,lambda imported=bool(i):self.switch_source(imported))
            btn.config(padx=4,pady=5)
            btn.pack(side='left',expand=True,fill='x',padx=1)
            self.sources.append(btn)
        self.compare=line(side)
        self.player_buttons={}
        self.day_battles={}
        self.last_battle={}
        self.sections=ttk.Notebook(w)
        self.sections.pack(fill='both',expand=True)
        scout=line(self.sections,BG)
        w=line(self.sections,BG)
        self.sections.add(scout,text=tr('   Разбежка   '))
        self.sections.add(w,text=tr('   Боёвка   '))
        self.sections.select(scout)
        self.scouting=Scouting(scout,side)
        self.scouting.on_catalog=self.update_archive
        self.tree=self.scouting.tree
        bar=tk.Menu(self.w)
        games=tk.Menu(bar,tearoff=False)
        games.add_command(label=tr('Экспорт выбранной партии…'),command=self.save_game)
        games.add_command(label=tr('Импорт партии…'),command=self.read_game)
        bar.add_cascade(label=tr('Партия'),menu=games)
        bar.add_command(label=tr('Папка записей'),command=lambda:os.startfile(DATA))
        bar.add_command(label=tr('Инструкция'),command=lambda:subprocess.Popen(['notepad.exe',str(APP/('README.en.md' if LANG=='en' else 'README.md'))]))
        if os.getenv('OE_LAUNCHER') and '--smoke-test' not in sys.argv:
            self.updates=Updates(self,bar)
        self.language_menu=language_menu(bar,self.w)
        self.w.config(menu=bar)
        self.scouting.remove_button.config(command=self.remove_selected)
        self.scouting.trash_button.config(command=self.trash_menu)
        self.scouting.open_battle=self.open_scout_battle
        self.sections.bind('<<NotebookTabChanged>>',self.section_changed)
        self.adventure=None
        self.next_scan=0
        self.scout_button=button(self.scouting.status.master,tr('Выбрать процесс…'),self.capture,BLUE)
        self.scout_button.pack(side='right',padx=12)
        top=line(w,BG);top.pack(fill='x',padx=18,pady=12)
        label(top,tr('◆   БОЁВКА'),GOLD,14,True).pack(side='left',padx=(0,22))
        self.mode=button(top,tr('По действиям  ▾'),self.mode_toggle)
        self.mode.pack(side='left')
        self.record=button(top,tr('Выбрать процесс…'),self.capture,BLUE)
        self.record.pack(side='right')
        button(top,tr('К последнему бою'),self.latest).pack(side='right',padx=8)
        self.status=label(top,tr('Архив'),DIM)
        self.status.pack(side='right',padx=8)
        self.battle_body=w=line(w,BG)
        w.pack(fill='both',expand=True)
        self.empty=[]
        for body in (self.scouting.body,self.battle_body):
            notice=tk.Label(body,bg=BG,fg=DIM,font=('Segoe UI',13),justify='center')
            self.empty.append(notice)
        bar=line(w);bar.pack(side='bottom',fill='x',padx=14,pady=(8,12))
        for txt,cmd in [(tr('Начало'),lambda:self.go(0)),('◀',lambda:self.go(self.idx-1)),('▶',lambda:self.go(self.idx+1))]:
            button(bar,txt,cmd).pack(side='left',padx=2,pady=7)
        self.play=button(bar,tr('Пуск'),self.toggle,GOLD);self.play.pack(side='left',padx=3)
        self.progress=label(bar,'',DIM);self.progress.pack(side='right',padx=12)
        self.scale=ttk.Scale(bar,from_=0,to=1,command=self.scrub)
        self.scale.pack(fill='x',expand=True,side='left',padx=14)
        style=ttk.Style(w)
        style.theme_use('clam')
        from hero_doll import framed
        for tree_style in ('Inset.Treeview','Important.Treeview'):
            style.layout(tree_style,[('Treeview.treearea',{'sticky':'nswe'})])
        style.configure('Important.Treeview',rowheight=34,font=('Segoe UI',9))
        style.configure('TNotebook',bordercolor=PANEL,lightcolor=PANEL,darkcolor=PANEL)
        style.configure('TNotebook.Tab',bordercolor=PANEL,lightcolor=PANEL,darkcolor=PANEL)
        # Shared controls for the archive, both replay tabs and child windows.
        for control,thumb in (('TScrollbar','#49677c'),('TScale','#508e99')):
            style.configure(control,troughcolor=BG,bordercolor=BG,background=thumb,
                            lightcolor=thumb,darkcolor=thumb,arrowcolor=INK,
                            arrowsize=14,gripcount=0,sliderlength=22)
            colors=[('disabled',TILE),('pressed',GOLD),('active',BLUE)]
            style.map(control,background=colors,lightcolor=colors,darkcolor=colors,
                      arrowcolor=[('disabled',EDGE),('pressed',BG),('active',BG)])
        style.configure('Treeview',background=PANEL,foreground=INK,fieldbackground=PANEL,rowheight=34,borderwidth=0,font=('Segoe UI',10))
        style.map('Treeview',background=[('selected',EDGE)],foreground=[('selected',GOLD)])
        style.configure('TNotebook',background=PANEL,borderwidth=0)
        style.configure('TNotebook.Tab',background=TILE,foreground=DIM,padding=(7,6))
        style.map('TNotebook.Tab',background=[('selected',EDGE)],foreground=[('selected',INK)])
        from hero_doll import notebook_trim
        notebook_trim(style,self.w)
        self.ai_window=None
        self.emblems=self.scouting.emblems
        self.tree.tag_configure('map',foreground=GOLD,font=('Segoe UI',9,'bold'))
        self.tree.tag_configure('day',foreground=BLUE)
        self.tree.bind('<Delete>',self.remove_selected)
        self.tree.bind('<<TreeviewSelect>>',self.tree_select)
        self.tree.bind('<ButtonPress-1>',self.reselect_row,add='+')
        right=line(w);right.pack(side='right',fill='y',padx=(0,14))
        self.detail=label(right,'',GOLD,12,True,wraplength=390);self.detail.pack(fill='x',padx=14,pady=(12,3))
        self.stats=label(right,'',INK,10,justify='left');self.stats.pack(fill='x',padx=14,pady=(0,10))
        tab_rim=framed(right)
        tab_rim.pack(expand=True,fill='both',padx=6,pady=5)
        self.tabs=ttk.Notebook(tab_rim,width=393)
        self.tabs.pack(expand=True,fill='both',padx=6,pady=6)
        self.lists=[]
        for title in [tr('Атаки'),tr('Отряды'),tr('Журнал')]:
            pane=line(self.tabs);self.tabs.add(pane,text='  '+title+'  ')
            scroll=ttk.Scrollbar(pane);scroll.pack(side='right',fill='y')
            box=tk.Listbox(pane,bg=PANEL,fg=INK,selectbackground=EDGE,selectforeground=GOLD,font=('Consolas',10),
                           relief='flat',borderwidth=0,highlightthickness=0,exportselection=False,activestyle='none',yscrollcommand=scroll.set)
            box.pack(fill='both',expand=True);scroll.configure(command=box.yview)
            self.lists.append(box)
        self.actions,self.roster,self.log=self.lists
        self.actions.bind('<<ListboxSelect>>',self.choose_action)
        self.roster.bind('<<ListboxSelect>>',self.choose_unit)
        self.log.bind('<Double-Button-1>',self.jump)
        self.hint=label(right,'',DIM,9,wraplength=390,justify='left')
        self.hint.pack(fill='x',padx=12,pady=8)
        self.tabs.bind('<<NotebookTabChanged>>',self.tab_hint)
        left=line(w);left.pack(fill='both',expand=True,padx=14)
        from hero_doll import Laws
        header=line(left)
        header.pack(fill='x',padx=16,pady=(8,0))
        self.laws=Laws(header,button)
        from hero_doll import SpellBook,icon_button
        self.battle_book=SpellBook(header,self.scouting.icons)
        self.book_button=icon_button(button(header,tr('Книга магии'),self.toggle_battle_book),True)
        self.book_button.config(state='disabled')
        self.book_button.bind('<Unmap>',lambda e:self.battle_book.hide(),add='+')
        if self.w.winfo_screenwidth()<980:
            self.battle_book.before_open=self.laws.hide
            self.laws.before_open=self.battle_book.hide
        self.title=label(header,'',INK,15,True)
        self.title.pack(side='left',fill='x',expand=True)
        self.scouting.doll.bind(self.title,lambda e:self.battle_hero())
        self.sub=label(left,'',DIM,10);self.sub.pack(fill='x',padx=16,pady=4)
        board_rim=framed(left)
        board_rim.pack(fill='both',expand=True,padx=2)
        self.board=tk.Canvas(board_rim,bg='#101b28',highlightthickness=0)
        self.board.pack(fill='both',expand=True,padx=6,pady=6)
        self.board.bind('<Configure>',self.resize_board)
        self.board.bind('<Button-1>',self.click)
        self.queue=tk.Canvas(left,height=86,width=1,bg=PANEL,highlightthickness=0,xscrollincrement=12)
        self.queue.pack(fill='x',padx=8,pady=3)
        self.queue.bind('<Configure>',lambda e:self.draw_queue())
        self.queue.bind('<MouseWheel>',lambda e:self.queue.xview_scroll(-3 if e.delta>0 else 3,'units'))
        self.queue.bind('<Motion>',self.queue_hover)
        self.queue.bind('<Leave>',lambda e:self.queue.itemconfigure('hint',text=self.queue_hint))
        self.queue.bind('<Button-1>',self.queue_click)
        self.queue_hint=''
        self.queue_units={}
        card_rim=framed(left)
        card_rim.pack(fill='x',padx=2,pady=(0,4))
        card=line(card_rim,TILE)
        card.pack(fill='x',padx=6,pady=6)
        self.badges=[label(card) for _ in range(3)]
        self.event=label(card,'',INK,10,justify='left',height=3)
        self.event.pack(side='right',fill='x',expand=True,padx=6,pady=6)
        for key,fn in [('<Left>',lambda:self.go(self.idx-1)),('<Right>',lambda:self.go(self.idx+1)),('<space>',self.toggle)]:
            scout_fn={'<Left>':lambda:self.scouting.step(-1),'<Right>':lambda:self.scouting.step(1),
                      '<space>':self.scouting.toggle}[key]
            self.w.bind(key,lambda e,c=fn,s=scout_fn:self.shortcut(e,c,s))
        self.scan(initial_archive)
        if self.scouting.catalog:
            path,game,_,days=self.scouting.catalog[0]
            self.select_context((game,path,days[-1]),load_battle=False)
        elif self.dirs:
            self.sections.select(1)
            self.load(self.dirs[0],True)
        if self.selected_node:
            self.tree.bind('<Map>',self.reveal_selection)
        self.schedule()
    def reveal_selection(self,event=None):
        self.tree.unbind('<Map>')
        if self.selected_node and self.tree.exists(self.selected_node):
            self.tree.yview_moveto(0)
            self.tree.see(self.selected_node)
    def shortcut(self,event,battle,scout):
        tab=self.sections.index('current')
        if self.empty[tab].winfo_manager() or event.widget==self.tree:return
        if tab:battle()
        else:scout()
    def open_scout_battle(self,folder):
        if not (folder/'positions.jsonl').is_file():
            self.scan()
            messagebox.showinfo(tr('Боёвка'),tr('Запись боя недоступна. Проверьте корзину боёв.'),parent=self.w)
            return
        self.scouting.stop()
        self.selected_node=self.battle_nodes.get(folder)
        self.load(folder)
        if self.r and self.r.folder==folder:
            self.sections.select(1)
            self.sync_sidebar()
            self.board.focus_set()

    def section_changed(self,event):
        if self.sections.index('current')==0:
            if self.playing:self.stop()
            self.scouting.refresh()
        else:
            self.scouting.stop()
            self.ensure_battle()
        self.sync_sidebar()

    def restore_tree(self):
        for parent,children in getattr(self,'full_tree',{}).items():
            self.tree.set_children(parent,*children)
        self.tree_view=None

    def player_choices(self):
        """One recording per owner. Prefer this day, then the original local recording."""
        if not self.selection_key:return {}
        game,p,day=self.selection_key
        if not p:return {}
        scout=self.scouting
        owner=scout.library_for(p).index[p]['owner']
        if type(owner) is not int:return {}
        choices={owner:self.selection_key}
        for key in self.day_nodes:
            g,path,n=key
            if not path or g[:2]!=game[:2]:continue
            side=scout.library_for(path).index[path]['owner']
            if type(side) is not int or side==owner:continue
            old=choices.get(side)
            if not old or (n==day,len(g)==2)>(old[2]==day,len(old[0])==2):
                choices[side]=key
        return choices

    def opposite(self,any_day=False):
        for key in self.player_choices().values():
            if key!=self.selection_key and (any_day or key[2]==self.selection_key[2]):return key

    def show_players(self,combat):
        choices={} if combat else self.player_choices()
        if len(choices)<2:
            self.compare.pack_forget()
            return
        if self.player_buttons.keys()!=choices.keys():
            for child in self.compare.winfo_children():child.destroy()
            self.player_buttons={}
            for i,side in enumerate(sorted(choices)):
                col=i%2
                self.compare.columnconfigure(col,weight=1,uniform='players')
                rim=line(self.compare,EDGE)
                rim.grid(row=i//2,column=col,sticky='nsew',padx=2,pady=2)
                btn=button(rim,'',None)
                btn.pack(fill='both',expand=True,padx=1,pady=1)
                self.player_buttons[side]=btn
        for side,key in choices.items():
            _,path,n=key
            info=self.scouting.library_for(path).index[path]
            hero=info['hero']
            fac=info['faction'] or hero_faction(hero)
            selected=key==self.selection_key
            available=n==self.selection_key[2]
            color=GOLD if selected else BLUE if available else DIM
            portrait=self.scouting.icons.get(hero,38,'portrait',color) if hero else None
            name=labels().get(fac+'_name',fac) if fac else f'{tr('Игрок')} {side+1}'
            detail=labels().get(hero) or f'{tr('Игрок')} {side+1}'
            if not available:detail=tr('Нет записи')
            btn=self.player_buttons[side]
            btn.master.config(bg=GOLD if selected else EDGE)
            btn.config(image=portrait or self.scouting.emblems.get(fac) or '',compound='left',
                       text=f' {name}\n {detail}',justify='left',font=('Segoe UI',9,'bold'),
                       padx=2,pady=4,bg=EDGE if selected else TILE,fg=color,
                       state='normal' if available else 'disabled',disabledforeground=DIM,
                       cursor='hand2' if available and not selected else 'arrow',
                       command=lambda target=key:self.show_source(target) if target!=self.selection_key else None)
        self.compare.pack(before=self.scouting.archive_heading,fill='x',padx=7,pady=(5,0))

    def show_source(self,key):
        self.follow=False
        self.stop()
        self.scouting.stop()
        self.sections.select(0 if key[1] else 1)
        self.select_context(key)

    def switch_source(self,imported):
        if self.selection_key and (len(self.selection_key[0])>2)==imported:return
        target=self.source_keys.get(imported)
        if target not in self.day_nodes:target=None
        if not target and self.selection_key:
            game,_,day=self.selection_key
            candidates=[k for k in self.day_nodes if k[1] and k[0][:2]==game[:2] and (len(k[0])>2)==imported]
            if candidates:target=min(candidates,key=lambda k:abs(k[2]-day))
        if target not in self.day_nodes:
            target=next((k for k in self.day_nodes if (len(k[0])>2)==imported),None)
        if target:self.show_source(target)
        elif imported:self.read_game()

    def sync_sidebar(self):
        key=self.selection_key
        if key not in self.day_nodes:return
        combat=self.sections.index('current')==1
        day=self.day_nodes[key]
        imported=len(key[0])>2
        self.source_keys[imported]=key
        view=day if combat else ('days',imported)
        if self.tree_view!=view:
            self.restore_tree()
            if combat:
                child=day
                while child:
                    parent=self.parents[child]
                    self.tree.set_children(parent,child)
                    self.tree.item(child,open=True)
                    child=parent
            else:
                self.tree.set_children('',*(node for game,node in self.scouting.groups.items() if (len(game)>2)==imported))
                for leaf in self.day_nodes.values():
                    self.tree.set_children(leaf)
            self.tree_view=view
            self.scouting.archive_heading.config(text=tr('БОИ ЗА ДЕНЬ') if combat else tr('ПРОХОЖДЕНИЯ'))
        for i,btn in enumerate(self.sources):
            active=bool(i)==imported
            btn.config(bg=EDGE if active else TILE,fg=GOLD if active else DIM,
                       state='normal' if i or any(len(g)==2 for g in self.scouting.groups) else 'disabled')
        self.show_players(combat)
        if combat:
            node=self.battle_nodes.get(self.last_battle.get(key))
            self.selected_node=node if node and self.contexts[node]==key else day
        elif self.selected_node in self.sidebar_map or self.selected_node not in self.contexts:
            self.selected_node=day
        if self.tree.selection()!=(self.selected_node,):
            self.tree.selection_set(self.selected_node)
        self.tree.focus(self.selected_node)
        self.tree.see(self.selected_node)

    def tab_hint(self,event=None):
        self.hint.config(text=[tr('Оценка обычной атаки. Выберите строку, чтобы увидеть направление. ! — риск потерять весь стек.'),
                              tr('Выберите отряд для просмотра характеристик. Числа на поле — количество существ.'),
                              tr('Двойной щелчок — ближайший снимок после события. Один снимок может охватывать несколько действий.')][self.tabs.index('current')])
    def icon(self,key,side):
        size=max(16,min(100,int(side)//2*2))
        cache=(key,size)
        if cache not in self.images:
            path=ICONS/(key+'.png')
            if not path.is_file() or path.parent!=ICONS:return None
            with Image.open(path) as src:
                im=src.convert('RGBA')
                im.thumbnail((size,size),Image.Resampling.LANCZOS)
                self.images[cache]=ImageTk.PhotoImage(im,master=self.w)
        return self.images[cache]
    def update_archive(self,rebuild):
        scout=self.scouting
        if rebuild:
            old=self.selection_key
            follow_day=(old and old[1] and scout.overview and scout.active_path==old[1]
                        and old[2]==max((k[2] for k in self.day_nodes if k[1]==old[1]),default=None))
            previous=self.sidebar_map.get(self.selected_node)
            closed={key for key,node in getattr(self,'branches',{}).items()
                    if self.tree.exists(node) and not self.tree.item(node,'open')}
            # Restore detached nodes so rebuild also deletes hidden rows.
            self.restore_tree()
            scout.rebuild()
            self.sidebar_map={}
            self.battle_nodes={}
            self.contexts={}
            self.day_nodes={}
            self.day_battles={}
            self.branches={}
            by_day={}
            for (p,n),leaf in scout.leaves.items():
                info=scout.library_for(p).index[p]
                game=info['game']+(('import',) if p.parent==scout.imports.root else ())
                key=game,p,n
                by_day.setdefault((game,n),[]).append(key)
                self.day_nodes[key]=leaf
                self.day_battles[key]=[]
                self.contexts[leaf]=key
                row=self.tree.parent(leaf)
                self.branches[p]=row
                self.contexts[row]=key
                self.contexts.setdefault(scout.groups[game],key)
            for d,(_,meta,title) in self.battle_rows.items():
                game=(meta['title'],str(meta['seed']))
                if d.parent==IMPORTED_BATTLES:game+=('import',)
                day=meta.get('day')
                try:start=datetime.fromisoformat(meta['start']).timestamp()
                except (KeyError,ValueError,TypeError,OSError,OverflowError):start=None
                matches=[]
                pending_matches=[]
                imported_days=[]
                for candidate in by_day.get((game,day),()):
                    info=scout.library_for(candidate[1]).index[candidate[1]]
                    if info['owner']!=meta.get('owner'):continue
                    if d.parent==IMPORTED_BATTLES:imported_days.append(candidate)
                    lo,hi=info['intervals'][day]
                    pending=info.get('last_day')==day and info.get('pending_battle')
                    if battle_in_day(start,lo,hi,pending):
                        (pending_matches if start>hi else matches).append(candidate)
                matches.extend(pending_matches)
                # A partial map recording may end well before the exported fight.
                if not matches and len(imported_days)==1:matches=imported_days
                key=matches[0] if matches else (game,None,day)
                if game not in scout.groups:
                    fac,heading=game_heading(meta)
                    scout.groups[game]=self.tree.insert('','end',image=self.emblems.get(fac) or '',
                        text=' '+heading,open=True,tags=('map',))
                group=scout.groups[game]
                self.contexts.setdefault(group,key)
                if key not in self.day_nodes:
                    self.day_nodes[key]=self.tree.insert(group,'end',text=f"{tr('День')} {day or '—'}  {tr('·  только бои')}",
                                                         open=True,tags=('day',))
                    self.contexts[self.day_nodes[key]]=key
                    self.day_battles[key]=[]
                self.day_battles[key].append(d)
                stamp=meta.get('start','')[11:19] or d.name[16:18]+':'+d.name[18:20]
                item=self.tree.insert(self.day_nodes[key],'end',text='⚔  '+stamp+'  '+title.split('‑')[0])
                self.sidebar_map[item]=d
                self.battle_nodes[d]=item
                self.contexts[item]=key
            self.full_tree={n:self.tree.get_children(n) for n in ('',*self.contexts) if n not in self.sidebar_map}
            self.parents={child:n for n,children in self.full_tree.items() for child in children}
            self.tree_view=None
            for key,leaf in self.day_nodes.items():
                if key[1] and self.day_battles[key]:
                    self.tree.item(leaf,text=f'{tr('День')} {key[2]}   ·   ⚔ {len(self.day_battles[key])}')
            self.branches.update(scout.groups)
            self.branches.update(self.day_nodes)
            for branch in closed:
                if branch in self.branches:self.tree.item(self.branches[branch],open=False)
            self.selected_node=None
            if follow_day and old in self.day_nodes and old[2]<max(scout.library.index[old[1]]['days']):
                newest=max((k for k in self.day_nodes if k[1]==old[1]),key=lambda k:k[2])
                self.select_context(newest)
            elif previous in self.battle_nodes:
                node=self.battle_nodes[previous]
                self.select_context(self.contexts[node],node,load_battle=False)
            elif old in self.day_nodes:
                self.select_context(old,load_battle=False)
            elif old is not None or not self.battle_rows:
                key=next((k for k in self.day_nodes if old and k[0]==old[0] and k[2]==old[2]),None)
                if not key and scout.catalog:
                    p,game,_,days=scout.catalog[0]
                    key=game,p,days[-1]
                if not key:key=next(iter(self.day_nodes),None)
                if key:self.select_context(key,load_battle=False)
                else:
                    self.selection_key=None
                    self.compare.pack_forget()
                    self.missing(0,tr('В архиве нет записей'))
                    self.missing(1,tr('В архиве нет записей'))
            if scout.records and self.selection_key and self.selection_key[1]==scout.path:
                scout.select_day(keep=True,select=False)
        if self.selection_key:
            game,p,n=self.selection_key
            if p is not None:
                stat=p.stat()
                if scout.stamp!=(p,stat.st_size,stat.st_mtime_ns) or scout.mapstamp!=scout.atlas_stamp(p):
                    scout.load(p,n,select=False,keep=True)

    def missing(self,tab,text):
        notice=self.empty[tab]
        notice.config(text=text)
        notice.place(x=0,y=0,relwidth=1,relheight=1)
        notice.lift()

    def select_context(self,key,node=None,load_battle=True):
        game,p,day=key
        self.selection_key=key
        self.selected_node=node or self.day_nodes[key]
        self.sync_sidebar()
        scout=self.scouting
        if p is None:
            scout.stop()
            self.missing(0,f"{display_title(game[0])}  {tr('·  День')} {day or '—'}\n\n{tr('Разбежка за этот день не записана')}")
        else:
            self.empty[0].place_forget()
            if (scout.path,scout.day)!=(p,day):scout.load(p,day,select=False)
        if not self.day_battles[key]:
            self.stop()
            self.missing(1,f"{display_title(game[0])}  {tr('·  День')} {day or '—'}\n\n{tr('За этот день нет записанных боёв')}")
        elif load_battle and self.sections.index('current')==1:
            self.ensure_battle()

    def ensure_battle(self):
        key=self.selection_key
        choices=self.day_battles.get(key,[])
        if not choices:return
        d=self.last_battle.get(key)
        if d not in choices:d=choices[0]
        if not self.r or self.r.folder!=d:self.load(d)
        if self.r and self.r.folder==d:self.empty[1].place_forget()
        self.sync_sidebar()

    def reselect_row(self,event):
        # A click on the selected row after a manual tab change does not
        # generate TreeviewSelect. Ignore expansion arrows and empty space.
        node=self.tree.identify_row(event.y)
        if not node or node!=self.selected_node or node not in self.contexts:return
        if 'indicator' in self.tree.identify_element(event.x,event.y):return
        if node not in self.sidebar_map and self.contexts[node][1] is None:
            self.sections.select(1-self.sections.index('current'))
            return 'break'
        if node not in self.sidebar_map and self.sections.index('current')==1:
            self.sections.select(0)
            return 'break'

    def tree_select(self,event=None):
        sel=self.tree.selection()
        if not sel or sel[0]==self.selected_node or sel[0] not in self.contexts:return
        node=sel[0]
        self.follow=False
        if node in self.sidebar_map:
            self.selected_node=node
            self.open_scout_battle(self.sidebar_map[node])
        elif self.sections.index('current')==1:
            self.sections.select(0)
            self.selected_node=self.day_nodes[self.selection_key]
            self.sync_sidebar()
        else:
            key=self.contexts[node]
            self.sections.select(0 if key[1] is not None else 1)
            self.select_context(key,node,load_battle=key[1] is None)

    def remove_selected(self,event=None):
        selected=self.tree.selection()
        if not selected:return
        if selected[0] in self.sidebar_map:self.delete_battle()
        elif selected[0] in self.scouting.nodes:self.scouting.delete()
        else:messagebox.showinfo(tr('Архив'),tr('Выберите конкретный бой для удаления.'),parent=self.w)

    def delete_battle(self,event=None):
        selected=self.tree.selection()
        d=self.sidebar_map.get(selected[0]) if selected else None
        if not d:
            self.status.config(text=tr('Выберите бой в списке'));return
        def recording():
            return self.proc is not None and (d==self.watching or
                (self.process_key and metadata(d).get('key')==self.process_key))
        if recording():
            self.status.config(text=tr('Этот бой ещё записывается'));return
        title=self.tree.item(selected[0],'text')
        if not messagebox.askyesno(tr('Удалить бой?'),f"{display_title(metadata(d)['title'])} {tr('· День')} {metadata(d)['day']} · {title}\n{d.name}\n\n{tr('Переместить бой в корзину Logger? Его можно восстановить.')}",parent=self.w,default='no'):return
        if recording() or d not in self.dirs:return
        index=self.dirs.index(d)
        if not self.move_battle(d,d.parent/'Trash'):return
        self.stop()
        key=self.selection_key
        self.scan()
        if self.day_battles.get(key):self.ensure_battle()
        elif self.dirs and key not in self.day_nodes:self.load(self.dirs[min(index,len(self.dirs)-1)],initial=True)
        else:
            self.r=None;self.follow=False;self.idx=0;self.logmap=[]
            self.scale.set(0)
            for box in self.lists:box.delete(0,'end')
            for canvas in (self.board,self.queue):canvas.delete('all')
            for widget in self.badges:widget.pack_forget()
            for widget in (self.sub,self.event,self.stats,self.detail,self.progress,self.hint):widget.config(text='')
            self.laws.update(None)
            self.battle_book.hide()
            self.book_button.config(state='disabled')
            self.title.config(text=tr('Нет записанных боёв'))
            if self.ai_window:self.ai_window.win.destroy();self.ai_window=None
        self.status.config(text=tr('Бой перемещён в корзину'))

    def move_battle(self,d,dest):
        try:
            dest.mkdir(exist_ok=True)
            if not d.name.startswith('Direct-') or d.is_symlink() or d.resolve().parent!=d.parent.resolve() or not any({d.parent.resolve(),dest.resolve()}=={root.resolve(),root.resolve()/'Trash'} for root in (ROOT,IMPORTED_BATTLES)):
                raise OSError(tr('Недопустимый путь записи'))
            if (dest/d.name).exists():raise FileExistsError(tr('Запись с таким именем уже существует'))
            d.rename(dest/d.name)
            return True
        except OSError as err:
            messagebox.showerror(tr('Не удалось переместить бой'),str(err),parent=self.w)
            return False

    def save_game(self):
        node=next(iter(self.tree.selection()),None)
        key=self.contexts.get(node)
        if not key:
            messagebox.showinfo(tr('Экспорт'),tr('Выберите партию, день или бой в дереве.'),parent=self.w)
            return
        game=key[0]
        path=filedialog.asksaveasfilename(parent=self.w,title=f'{tr('Экспорт ·')} {display_title(game[0])} · {game[1]}',
            initialfile=f'OldenEra-{game[1]}.zip',defaultextension='.zip',filetypes=[('ZIP','*.zip')])
        if not path:return
        try:
            imported=len(game)>2
            library=self.scouting.imports if imported else self.scouting.library
            export_game(path,game[:2],library,{d:v for d,v in self.battle_rows.items() if (d.parent==IMPORTED_BATTLES)==imported})
        except Exception as err:
            messagebox.showerror(tr('Ошибка экспорта'),str(err),parent=self.w)
            return
        messagebox.showinfo(tr('Партия экспортирована'),path,parent=self.w)

    def read_game(self):
        path=filedialog.askopenfilename(parent=self.w,title=tr('Импорт партии'),filetypes=[('ZIP','*.zip')])
        if not path:return
        try:
            game,count,fights=import_game(path,self.scouting.imports.root,IMPORTED_BATTLES,with_counts=True)
            self.follow=False
            self.scan()
            node=self.scouting.groups.get(game+('import',))
            if node:
                paired=self.opposite()
                if count and paired and paired[0]==game+('import',):self.show_source(paired)
                else:self.show_source(self.contexts[node])
                self.tree.item(node,open=True)
                self.tree.see(self.selected_node)
        except Exception as err:
            messagebox.showerror(tr('Ошибка импорта'),str(err),parent=self.w)
            return
        result=f'{tr('Добавлено файлов:')} {count}' if count else tr('Все записи уже есть в архиве.')
        messagebox.showinfo(tr('Импорт партии'),f'{display_title(game[0])} · {game[1]}\n{tr('Боёв в архиве:')} {fights}\n{result}',parent=self.w)

    def trash_menu(self):
        if hasattr(self,'trash_popup'):self.trash_popup.destroy()
        menu=self.trash_popup=tk.Menu(self.w,tearoff=False,bg=TILE,fg=INK)
        imported=self.selection_key and len(self.selection_key[0])>2
        library=self.scouting.imports if imported else self.scouting.library
        root=IMPORTED_BATTLES if imported else ROOT
        def restore_attempt(index):
            library.restore(index)
            self.scouting.refresh()
        if library.trash:
            menu.add_command(label=tr('Восстановить разбежку'),state='disabled')
            for i,item in reversed(list(enumerate(library.trash))):
                menu.add_command(label=trash_title(item['title']),command=lambda i=i:restore_attempt(i))
            menu.add_separator()
        menu.add_command(label=tr('Восстановить бой'),state='disabled')
        for d in sorted((root/'Trash').glob('Direct-*'),reverse=True):
            if not d.is_dir():continue
            meta=metadata(d)
            stamp=d.name
            title=f"{stamp[13:15]}.{stamp[11:13]}  {stamp[16:18]}:{stamp[18:20]}:{stamp[20:22]}   {display_title(meta['title'])} {tr('· День')} {meta['day']}"
            menu.add_command(label=title,command=lambda path=d:self.restore_battle(path))
        if menu.index('end')==0:menu.add_command(label=tr('Корзина пуста'),state='disabled')
        menu.tk_popup(*self.w.winfo_pointerxy())

    def restore_battle(self,d):
        if self.move_battle(d,d.parent.parent):
            self.scan();self.open_scout_battle(ROOT/d.name)
            self.status.config(text=tr('Бой восстановлен'))

    def mode_toggle(self):
        self.raw=not self.raw
        self.mode.config(text=tr('По кадрам  ▾') if self.raw else tr('По действиям  ▾'))
        if self.r and not self.empty[1].winfo_manager():
            n=self.f['after_event']
            self.load(self.r.folder)
            self.go(self.r.at_event(n))
    def scan(self,folders=None):
        rows={}
        local=archive() if folders is None else folders
        for d in [*local,*sorted(IMPORTED_BATTLES.glob('Direct-*'),reverse=True)]:
            positions=d/'positions.jsonl'
            try:stamp=positions.stat()
            except OSError:continue
            try:session_stamp=(d/'session.json').stat().st_mtime_ns
            except OSError:session_stamp=None
            key=stamp.st_size,stamp.st_mtime_ns,session_stamp
            cached=self.battle_rows.get(d)
            if cached and cached[0]==key:
                rows[d]=cached
                continue
            title=tr('Запись…')
            try:
                with positions.open(encoding='utf8') as fp:
                    from scout_journal import unpack_payload
                    f=unpack_payload(json.loads(fp.readline()))
                hero=(f.get('heroes') or [None])[0]
                title=labels().get(hero['hero'],hero['hero']) if hero else tr('Бой')
            except (OSError,ValueError):pass
            rows[d]=(key,metadata(d),title)
        if getattr(self,'dirs',None)==list(rows) and rows==self.battle_rows:
            self.scouting.refresh()
            return
        self.battle_rows=rows
        self.scouting.entries=[(d,meta) for d,(_,meta,_) in rows.items() if meta and meta.get('start')]
        self.dirs=list(rows)
        self.scouting.refresh(force=True)
    def load(self,d,initial=False,live=False):
        r=Replay(d)
        if not r.frames:
            self.status.config(text=tr('Ещё нет снимков'));return
        if not self.raw and r.log:r=Actions(r)
        self.r=r;self.follow=live;self.stop()
        node=self.battle_nodes.get(d)
        if node:
            key=self.contexts[node]
            self.last_battle[key]=d
            self.empty[1].place_forget()
            if key!=self.selection_key or self.selected_node in self.sidebar_map or initial or live:
                self.select_context(key,node,load_battle=False)
        self.scale.configure(to=max(1,len(r.frames)-1))
        self.log.delete(0,'end');self.logmap=[]
        import textwrap
        for n,text in enumerate(r.log,1):
            for j,part in enumerate(textwrap.wrap(display_event(text)[13:].strip(),40)):
                self.log.insert('end',(f'{n:3} ' if not j else '    ')+part)
                self.log.itemconfig('end',fg=BLUE if ('Игрок' in text or 'Player:' in text) else RED)
                self.logmap.append(n)
        self.idx=len(r.frames)-1 if live else r.at_event(22) if initial and d.name==URGO else 0
        if initial and d.name==URGO and self.raw:
            self.idx=next((i for i,f in enumerate(r.frames) if f.get('active')==1 and f['after_event']==37),0)
        self.show()
    def stop(self):
        if self.timer:self.w.after_cancel(self.timer);self.timer=None
        self.playing=False;self.play.config(text=tr('Пуск'))
    def toggle(self):
        if not self.r:return
        if self.playing:self.stop();return
        if self.idx==len(self.r.frames)-1:self.idx=-1
        self.follow=False;self.playing=True;self.play.config(text=tr('Пауза'));self.advance()
    def advance(self):
        if not self.playing:return
        if self.idx>=len(self.r.frames)-1:self.stop();return
        self.idx+=1;self.show();self.timer=self.w.after(1250 if not self.raw else 500,self.advance)
    def go(self,i):
        if not self.r:return
        self.stop();self.follow=False
        self.idx=max(0,min(i,len(self.r.frames)-1));self.show()
    def scrub(self,x):
        if round(float(x))!=self.idx:self.go(round(float(x)))
    def jump(self,e):
        if not self.logmap:return
        n=self.logmap[self.log.nearest(e.y)]
        self.go(self.r.at_event(n))
        if self.f['after_event']<n:self.event.config(text=tr('Для события нет снимка поля. Показан последний доступный.'))
    def battle_book_data(self):
        if not self.r or not getattr(self,'f',None):return
        h=(self.f.get('heroes') or [None])[0]
        if not h:return
        hero=dict(h,sid=h['hero'])
        if h.get('spells') is not None:
            hero['spells']=[[x['id'],x.get('level',0),x.get('learned',True)] if isinstance(x,dict) else x for x in h['spells']]
        day=self.selection_key[2] if self.selection_key else metadata(self.r.folder).get('day','—')
        if 'world_spells' not in hero and self.selection_key and self.selection_key[1]==self.scouting.path:
            stamp=self.f.get('time')
            try:stamp=datetime.fromisoformat(stamp).timestamp()
            except (TypeError,ValueError):stamp=None
            for row in reversed(self.scouting.records):
                if not stamp or row['time']>stamp or row['day']!=day:continue
                previous=next((v for v in row.get('heroes',{}).values() if v['sid']==hero['sid']),{})
                if 'world_spells' in previous:hero['world_spells']=previous['world_spells']
                break
        return hero,None,day,None,None

    def toggle_battle_book(self):
        if self.battle_book.window:return self.battle_book.hide()
        self.stop()
        self.scouting.doll.hide()
        self.battle_book.show(self.battle_book_data())
        if self.battle_book.window:self.battle_book.tabs.select(1)

    def battle_hero(self):
        if not self.r or not self.selection_key:return
        hero=(self.f.get('heroes') or [None])[0]
        if not hero:return
        game,_,day=self.selection_key
        try:stamp=datetime.fromisoformat(self.f['time']).timestamp()
        except (KeyError,ValueError,TypeError):stamp=None
        if hero.get('equipment') is None and stamp and self.selection_key[1]==self.scouting.path:
            for row in reversed(self.scouting.records):
                if row['time']>stamp or row['day']!=day:continue
                if stamp-row['time']>10:break
                previous=next((h for h in row['heroes'].values() if h['sid']==hero['hero']),None)
                if previous and previous.get('equipment') is not None:
                    hero=dict(hero,equipment=previous['equipment'],preset=previous.get('preset'),skills=hero.get('skills') or previous.get('skills'))
                break
        if 'units' in self.f:
            army={}
            for unit in self.f['units']:
                if unit.get('side')!=0 or not unit.get('unit'):continue
                qty=number(unit)
                if qty is None:
                    army=None
                    break
                if qty>0:
                    sid=unit['unit']
                    army[sid]=army.get(sid,0)+qty
            hero=dict(hero,army=army)
        return hero,game[1],day,stamp,None

    def show(self):
        if self.sections.index('current')==1:self.scouting.doll.hide()
        r=self.r;f=self.f=r.frame(self.idx)
        self.laws.update(f.get('laws'))
        self.book_button.config(state='normal' if (f.get('heroes') or [None])[0] else 'disabled')
        if self.battle_book.window:self.battle_book.show(self.battle_book_data())
        self.tab_hint()
        self.units={u['uid']:u for u in f['units']}
        self.pick=f.get('active');self.highlight=None
        self.scale.set(self.idx)
        action=r.steps[self.idx] if isinstance(r,Actions) else None
        n=action['end'] if action else f['after_event']
        unit=tr('Шаг') if action else tr('Кадр')
        self.progress.config(text=f"{unit} {self.idx+1} / {len(r.frames)}   {tr('·   Событие')} {n} / {len(r.log)}")
        hero=(f.get('heroes') or [None])[0]
        extra=''
        if hero:
            energy=hero.get('energy') or next((v['energy'] for v in reversed(r.energy) if v['time']<=f['time']),None)
            mana=hero.get('mana',hero.get('mana_candidates',['?'])[0])
            extra=f"   {tr('·   Ур.')} {hero['level']}    {tr('Мана')} {mana}/{hero['max_mana']}"
            if energy and not f.get('reconstructed'):extra+=f"    {tr('Энергия')} {energy['value']}/{energy['cap']}"
        icon=self.scouting.icons.get(hero['hero'],38,'portrait',GOLD) if hero else None
        if hero and hero.get('preset') in (0,1,2):extra+=f"    {tr('Набор')} {hero['preset']+1}"
        self.title.config(image=icon or '',compound='left',text=('  ' if icon else '')+r.title()+extra,wraplength=max(140,self.board.winfo_width()-160))
        stamp=r.log[action['start']-1][2:10] if action and action['start'] else f['time'][11:19]
        if f.get('reconstructed') and not n:stamp=tr('До первого действия')
        self.sub.config(text=f"{stamp}   •   {r.note}",wraplength=max(420,self.board.winfo_width()-35))
        self.draw_queue()
        if self.ai_window and self.ai_window.win.winfo_exists():
            self.ai_window.sync()
        for widget in self.badges:widget.pack_forget()
        if action:
            for widget,key in zip(self.badges,action['icons']):
                image=self.icon(key,39)
                if image:
                    widget.config(image=image)
                    widget.pack(side='left',padx=4)
            who=action['actor']
            if action['kind'] in ('wait','skip') and ',' in who:who=tr('Отрядов: ')+str(who.count(',')+1)
            text='  •  '.join(x for x in (who,action['title']) if x)
            if action['summary']:text+='\n'+action['summary']
        else:text=display_event(r.log[n-1]) if 0<n<=len(r.log) else tr('Начало записи')
        self.event.config(text=text,wraplength=max(320,self.board.winfo_width()-146))
        self.log.selection_clear(0,'end')
        if n in self.logmap:
            k=self.logmap.index(n)
            start=action['start'] if action else n
            self.log.selection_set(self.logmap.index(start) if start in self.logmap else k,len(self.logmap)-1-self.logmap[::-1].index(n))
            self.log.see(k)
        self.roster.delete(0,'end')
        for u in self.units.values():
            self.roster.insert('end',f" #{u['uid']:<3} {name(u)[:28]:28} {str(number(u) if number(u)!=None else '?'):>4}")
            self.roster.itemconfig('end',fg=self.color(u) if number(u)!=0 else DIM)
        if not f.get('options') and self.tabs.index('current')==0 and not any(g.get('options') for g in r.frames):
            self.tabs.select(1)
        self.choices=f.get('predictions',[])
        self.actions.delete(0,'end')
        self.actions.insert('end',tr(' Цель   Откуда   Урон    Убито  Свои потери'))
        self.actions.itemconfig(0,fg=GOLD)
        for c in self.choices:
            x,y=c['from_cell'];loss=span(c.get('losses',[0,0]))
            dmg=span(c['damage'])+('+' if c.get('follow_up',[0,0])[1] else '')
            self.actions.insert('end',f" #{c['target']:<4} {x:2},{y:<2}  {dmg:<8} {span(c.get('total_kills',c['kills'])):<6} {loss}"+(' !' if c.get('wipe_possible') else ''))
            if c.get('wipe_possible'):self.actions.itemconfig('end',fg=RED)
        if not self.choices:self.actions.insert('end',tr(' Нет расчётных целей') if f.get('options') else tr(' Нет данных для расчёта'))
        self.describe();self.draw()
        if self.choices and self.tabs.index('current')==0 and self.raw:
            self.actions.selection_set(1)
            self.choose_action()
    def color(self,u):return BLUE if u['side']==0 else RED
    def describe(self):
        u=self.units.get(self.pick)
        if not u:
            self.detail.config(text=tr('Выберите отряд на поле'),fg=GOLD)
            self.stats.config(text=tr('Бирюзовые — свои, коралловые — противник.\nЗолотой контур — активный отряд.\nПодсвеченные клетки — оценка движения.'))
            return
        self.detail.config(text=f"#{self.pick}   {name(u)}  × {number(u) if number(u)!=None else '?'}",fg=self.color(u))
        s=u.get('stats',{})
        text=f"{tr('Клетка')} {tuple(u['cell']) if u['cell'] else '—'}   {tr('•   HP верхнего')} {u.get('top_hp','?')}/{s.get('hp','?')}"
        if s:
            text+=f"\n{tr('Атака')} {s['attack']}    {tr('Защита')} {s['defence']}    {tr('Урон')} {s['damage_min']}–{s['damage_max']}\n{tr('Скорость')} {s['speed']}    {tr('Инициатива')} {s['initiative']}    {tr('Удача')} {s['luck']}"
        if u.get('shackled'):text+=tr('   •   Оковы')
        self.stats.config(text=text)
    def choose_action(self,e=None):
        sel=self.actions.curselection()
        if not sel or not 1<=sel[0]<=len(self.choices):return
        c=self.highlight=self.choices[sel[0]-1]
        self.pick=self.f.get('active');self.describe()
        txt=tr('Выстрел') if c['mode']=='shoot' else tr('Ближний бой')
        txt+=f" → {name(self.units[c['target']])}"
        txt+=tr('   •   Урон ')+span(c['damage'])
        if c.get('lucky_damage'):txt+=tr('   •   Удача ')+span(c['lucky_damage'])
        txt+=tr('\nОтветный урон ')+span(c.get('retaliation',[0,0]))
        if c.get('follow_up',[0,0])[1]:txt+=tr('   •   Второй удар ')+span(c['follow_up'])
        if c.get('wipe_possible'):txt+=tr('\nЕсть риск потерять весь атакующий отряд')
        self.hint.config(text=txt);self.draw()
    def choose_unit(self,e=None):
        sel=self.roster.curselection()
        if sel:self.inspect(list(self.units)[sel[0]])
    def inspect(self,uid):
        self.pick=uid;self.highlight=None;self.describe();self.draw()
    def click(self,e):
        if not self.r:return
        for uid,(x,y) in self.centers.items():
            if math.hypot(x-e.x,y-e.y)<self.radius:self.inspect(uid);return
    def resize_board(self,event):
        self.title.config(wraplength=max(140,event.width-160))
        self.sub.config(wraplength=max(420,event.width-35))
        self.draw()

    def draw(self):
        if not self.r or not hasattr(self,'f'):return
        b=self.board
        width,height=b.winfo_width(),b.winfo_height()
        if width<50 or height<50:return
        f=self.f;w,h=f['size']
        R=self.radius=min((width-48)/((w+.5)*math.sqrt(3)),(height-55)/(1.5*h+.5))
        step=R*math.sqrt(3)
        def project(cell):
            x,y=cell
            return width/2+(x-(w-1)/2+(.25-.5*(y%2)))*step,(height-16)/2+((h-1)/2-y)*1.5*R
        # Freeze the grid before drawing any overlays or units.
        geometry=(width,height,w,h,frozenset(self.r.void),frozenset(self.r.walls))
        rebuild=geometry!=getattr(self,'board_geometry',None) or not b.find_withtag('terrain')
        if rebuild:
            b.delete('all')
            self.grid={(x,y):project((x,y)) for y in range(h) for x in range(w)}
            self.board_geometry=geometry
        else:
            b.addtag_all('overlay')
            b.dtag('terrain','overlay')
            b.delete('overlay')
        grid=self.grid
        def center(cell):
            return grid[tuple(cell)] if tuple(cell) in grid else project(cell)
        def hexagon(x,y,r,fill,border,thick=1):
            return b.create_polygon(*[v for i in range(6) for v in (x+r*math.sin(math.pi*i/3),y+r*math.cos(math.pi*i/3))],fill=fill,outline=border,width=thick)
        opt=f.get('options') or {}
        reach={(x,y) for x,y,n in opt.get('ground_estimate',[])}
        self.centers={}
        if rebuild:
            self.tiles={}
            for cell,(cx,cy) in grid.items():
                if cell in self.r.void:continue
                x,y=cell
                if x==0:b.create_text(13,cy,text=y,fill=DIM)
                if y==0:b.create_text(cx,cy+R+8,text=x,fill=DIM)
                wall=cell in self.r.walls
                tile=hexagon(cx,cy,R-1,'#0b111a' if wall else '#214652' if cell in reach else '#192a3a',EDGE)
                if not wall:self.tiles[cell]=tile
                if wall:b.create_text(cx,cy,text='◆',fill=EDGE,font=('Segoe UI',12))
            b.addtag_all('terrain')
        else:
            for cell in self.reach ^ reach:
                if cell in self.tiles:
                    b.itemconfigure(self.tiles[cell],fill='#214652' if cell in reach else '#192a3a')
        self.reach=reach
        spells={'magic_space_trap_jaws':('space_5_magic_trap_jaws',tr('Сферы'),'#503879'),
                'magic_space_trap_snare':('space_15_magic_trap_snare',tr('Силки'),'#214974'),
                'magic_primal_wall_of_flame':('primal_7_magic_wall_of_flame',tr('Огонь'),'#8a3622'),
                'crystal_crown':('primal_5_magic_crystal_crown',tr('Кристалл'),'#206175'),
                'cave_in_obstacle':('primal_8_magic_cave_in',tr('Завал'),'#604432')}
        for obj in f.get('objects',()):
            spec=next((v for k,v in spells.items() if obj['sid'].startswith(k)),None)
            if not spec:continue
            code,caption,bg=spec
            x,y=center(obj['cell'])
            edge={0:BLUE,1:RED}.get(obj['side'],GOLD)
            hexagon(x,y,R-1,bg,edge,2)
            icon=self.scouting.icons.get(code,max(12,int(R*1.25)))
            if icon:b.create_image(x,y-R*.14,image=icon)
            b.create_text(x,y+R*.53,text=caption,fill=INK,font=('Segoe UI',max(6,int(R*.24)),'bold'))
        for egg in f.get('eggs',[]):
            x,y=center(egg['cell'])
            edge=BLUE if egg['side']==0 else RED
            hexagon(x,y,R-1,'#402840',edge,2)
            for dx,dy in ((-.29,-.03),(.29,-.03),(0,-.25)):
                cx,cy=x+R*dx,y+R*dy
                b.create_oval(cx-R*.21,cy-R*.32,cx+R*.21,cy+R*.32,fill='#c45938',outline='#ffcf73',tags='swarm')
                b.create_oval(cx-R*.09,cy-R*.2,cx+R*.03,cy+R*.03,fill='#ffe7a0',outline='')
            b.create_text(x,y+R*.49,text=tr('Кладка'),fill=GOLD,font=('Segoe UI',max(6,int(R*.25)),'bold'))
        if isinstance(self.r,Actions) and self.idx and not self.highlight:
            old={u['uid']:u for u in self.r.frames[self.idx-1]['units']}
            for u in f['units']:
                prev=old.get(u['uid'])
                if not prev or not prev['cell'] or not u['cell']:continue
                if prev['cell']!=u['cell'] and number(u)!=0:
                    sx,sy=center(prev['cell']);tx,ty=center(u['cell'])
                    b.create_oval(sx-4,sy-4,sx+4,sy+4,fill=self.color(u),outline='')
                    b.create_line(sx,sy,tx,ty,fill=self.color(u),width=3,dash=(5,3))
                if prev.get('top_hp') and not u.get('top_hp'):
                    x,y=center(u['cell'])
                    b.create_text(x,y,text='×',fill=RED,font=('Segoe UI',max(12,int(R*.8)),'bold'))
        if self.highlight:
            start=center(self.highlight['from_cell'])
            end=center(self.units[self.highlight['target']]['cell'])
            hexagon(*start,R-2,'#674f2a',GOLD,2)
            b.create_line(*start,*end,fill=GOLD,width=3,arrow=tk.LAST)
            hexagon(*end,R+2,'',GOLD,2)
        for uid,u in self.units.items():
            if not u['cell'] or number(u)==0:continue
            x,y=center(u['cell']);self.centers[uid]=x,y
            c=self.color(u)
            border=GOLD if uid==f.get('active') else INK if uid==self.pick else c
            hexagon(x,y,R-1,'#143e43' if u['side']==0 else '#502b32',border,3 if uid in (f.get('active'),self.pick) else 1)
            icon=self.icon(u['unit'],R*1.52)
            if icon:b.create_image(x,y-.10*R,image=icon)
            else:b.create_text(x,y-R*.13,text=f'#{uid}',fill=c,font=('Segoe UI',9,'bold'))
            if uid in f.get('summoned',()):
                b.create_text(x-R*.59,y-R*.45,text='✦',fill=GOLD,font=('Segoe UI',max(9,int(R*.52)),'bold'))
            value=str(number(u)) if number(u)!=None else '?'
            hp=u.get('top_hp')
            maximum=(u.get('stats') or {}).get('hp')
            if maximum and hp is not None:
                ratio=max(0,min(1,hp/maximum))
                left,top=x-R*.55,y-R*.87
                bar_height=max(3,R*.14)
                fill='#67e299' if ratio>.5 else GOLD if ratio>.25 else '#ff625b'
                b.create_rectangle(left-1,top-1,x+R*.55+1,top+bar_height+1,fill='#382630',outline=BG,tags='health')
                b.create_rectangle(left,top,left+R*1.1*ratio,top+bar_height,fill=fill,outline='',tags='health')
            yy=y+R*.59
            half=max(9,R*.18*len(value)+5)
            b.create_rectangle(x-half,yy-R*.24,x+half,yy+R*.24,fill=BG,outline=c)
            b.create_text(x,yy,text=value,fill=INK,font=('Segoe UI',max(7,int(R*.28)),'bold'))
            if isinstance(self.r,Actions) and self.idx and not self.highlight:
                before=old.get(uid)
                if before and number(before) and number(u) and number(before)!=number(u):
                    delta=number(u)-number(before)
                    b.create_text(x+R*.53,y-R*.56,text=f'{delta:+}',fill=GOLD,font=('Segoe UI',max(8,int(R*.31)),'bold'))
            b.create_text(x-R*.62,y-R*.4,text=str(uid),fill=c,font=('Segoe UI',max(7,int(R*.23)),'bold'))
        for i,(text,color) in enumerate([(tr('● Свои'),BLUE),(tr('● Враги'),RED),(tr('◇ Ход'),GOLD),(tr('▣ Доступно'),'#7ebccb'),(tr('◆ Преграда'),DIM)]):
            b.create_text((i+.5)*width/5,height-11,text=text,fill=color,font=('Segoe UI',9))
    def open_ai(self):
        if not self.day_battles.get(self.selection_key):
            messagebox.showinfo(tr('Разбор целей ИИ'),tr('За выбранный день нет записанных боёв.'),parent=self.w)
            return
        self.ensure_battle()
        if not self.r:return
        from target_window import TargetWindow
        if not self.ai_window or not self.ai_window.win.winfo_exists():
            self.ai_window=TargetWindow(self)
        self.ai_window.win.deiconify()
        self.ai_window.win.lift()
        self.ai_window.sync()

    def queue_entry(self,event):
        q=self.queue
        x=q.canvasx(event.x)
        for item in reversed(q.find_overlapping(x,event.y,x,event.y)):
            for tag in q.gettags(item):
                if tag in self.queue_units:return self.queue_units[tag]

    def queue_hover(self,event):
        entry=self.queue_entry(event)
        self.queue.configure(cursor='hand2' if entry else '')
        self.queue.itemconfigure('hint',text=entry[1] if entry else self.queue_hint)
        self.queue.coords('hint',self.queue.canvasx(6),76)

    def queue_click(self,event):
        entry=self.queue_entry(event)
        if entry:self.inspect(entry[0])

    def draw_queue(self):
        q=self.queue
        q.delete('all')
        self.queue_units={}
        if not self.r or not hasattr(self,'f'):return
        f=self.f
        active=f.get('active')
        from replay import initiative_entries
        entries=list(initiative_entries(f,self.units))
        width=q.winfo_width()
        groups_count=len({t for t,_ in entries})
        step=max(38,min(56,(width-14-10*groups_count)//max(1,len(entries))))
        size=min(44,step-5)
        x=6
        previous=None
        for index,(title,uid) in enumerate(entries):
            u=self.units[uid]
            tag='q'+str(uid)
            color=self.color(u)
            waiting=title==tr('Ждут')
            if title!=previous:
                if previous:
                    x+=10
                    q.create_line(x-7,18,x-7,63,fill=EDGE)
                previous=title
                q.create_text(x,7,anchor='w',text=title,fill=GOLD if title!=tr('Далее') else DIM,font=('Segoe UI',8,'bold'))
            side=tr('Свои') if u['side']==0 else tr('Противник')
            initiative=(u.get('stats') or {}).get('initiative','—')
            amount=number(u)
            count='?' if amount is None else str(amount)
            self.queue_units[tag]=(uid,f'{index+1}. {name(u)} × {count}   ·   {side}   {tr('·   Инициатива')} {initiative}   ·   {title}')
            cx=x+size/2
            y=17 if uid==active else 20
            bottom=y+size
            q.create_rectangle(x,y,x+size,bottom,fill='#143e43' if u['side']==0 else '#502b32',
                               outline=GOLD if uid==active else color,width=3 if uid==active else 1,tags=tag)
            im=self.icon(u['unit'],size-2)
            if im:q.create_image(cx,y+size/2,image=im,tags=tag)
            else:q.create_text(cx,y+size/2,text=name(u)[:2],fill=INK,tags=tag)
            q.create_rectangle(x,y,x+16,y+14,fill=GOLD if uid==active else PANEL,outline='',tags=tag)
            q.create_text(x+8,y+7,text=initiative,fill=BG if uid==active else INK,font=('Segoe UI',8,'bold'),tags=tag)
            q.create_rectangle(x+size-min(size,6+7*len(count)),bottom-13,x+size,bottom,fill=color,outline='',tags=tag)
            q.create_text(x+size-3,bottom-7,anchor='e',text=count,fill=BG,font=('Segoe UI',8,'bold'),tags=tag)
            if uid in f.get('summoned',()):q.create_text(x+7,bottom-7,text='✦',fill=GOLD,font=('Segoe UI',11,'bold'),tags=tag)
            if waiting:q.create_text(x+size-2,y+7,anchor='e',text='Ⅱ',fill=GOLD,font=('Segoe UI',9,'bold'),tags=tag)
            x+=step
        q.configure(scrollregion=(0,0,max(width,x),86))
        q.xview_moveto(0)
        self.queue_hint=tr('Инициатива сверху  ·  Численность снизу')
        if x>width:self.queue_hint+=tr('  ·  Прокрутка колесом')
        if not entries:self.queue_hint=tr('Очередь не записана')
        q.create_text(6,76,anchor='w',fill=DIM,text=self.queue_hint,font=('Segoe UI',9),tags='hint')

    def latest(self):
        self.scan()
        imported=bool(self.selection_key and len(self.selection_key[0])>2)
        latest=next((d for d in self.dirs if (d.parent==IMPORTED_BATTLES)==imported),None)
        if latest:self.load(latest,initial=True,live=not imported)
    def capture(self):
        if self.auto:
            self.auto=False
            self.target=None
            self.shutdown_capture()
            self.follow=False
            self.monitor=Monitor()
            self.status.config(text=tr('Запись выключена'))
            for button_ in (self.record,self.scout_button):
                button_.config(text=tr('Выбрать процесс…'))
            return
        dialog=tk.Toplevel(self.w)
        dialog.title(tr('Выбор процесса Olden Era'))
        dialog.transient(self.w)
        dialog.configure(bg=BG)
        label(dialog,tr('Выберите игру. В сети записываются свои герои и бои.'),INK).pack(padx=18,pady=12)
        from hero_doll import framed
        rim=framed(dialog,BG)
        rim.pack(fill='x',padx=10)
        body=line(rim,BG)
        body.pack(fill='x',padx=9,pady=8)
        def choose(identity):
            try:
                game_process.verify(identity)
            except (OSError,ValueError) as err:
                messagebox.showerror(tr('Запись недоступна'),str(err),parent=dialog)
                return
            lease=game_process.claim_recorder(identity[0],'controller')
            if lease is None:
                messagebox.showwarning(tr('Запись уже идёт'),tr('Эту игру уже записывает другое окно Logger.'),parent=dialog)
                return
            self.recorder_lease=lease
            dialog.destroy()
            self.target=identity
            self.monitor=Monitor()
            self.monitor.since=identity[1]/10000000-11644473600-2
            self.blocked_generation=None
            self.auto=True
            self.retry=self.next_scan=0
            for btn in (self.record,self.scout_button):
                btn.config(text=f'{tr('Стоп · PID')} {identity[0]}')
            self.status.config(text=tr('Ожидаю партию'))
            self.poll()
        def refresh():
            for child in body.winfo_children():child.destroy()
            try:
                ids=game_process.game_ids()
                if not ids:label(body,tr('Запустите HeroesOldenEra.exe и нажмите «Обновить».'),GOLD).pack()
                if len(ids)>1:
                    label(body,tr('Общий журнал. Оставьте открытой одну копию игры.'),GOLD).pack()
                    return
                for pid in ids:
                    identity=game_process.inspect_game(pid)
                    button(body,f'HeroesOldenEra.exe  ·  PID {pid}',lambda i=identity:choose(i),BLUE).pack(fill='x')
                    label(body,identity[2],DIM,wraplength=550).pack()
            except (OSError,ValueError) as err:label(body,str(err),RED).pack()
        button(dialog,tr('Обновить'),refresh).pack(pady=12)
        refresh()
        dialog.grab_set()
    def capture_environment(self):
        env=game_process.environment(self.target)
        for key in ('OE_NET_OWNER','OE_NET_SEED','OE_CAPTURE_KEY','OE_PREPARE_LOCAL'):env.pop(key,None)
        session=self.monitor.session
        if session and session.network:
            env.update(OE_NET_OWNER=str(session.side),OE_NET_SEED=session.seed)
        return env
    def launch_capture(self,*args,**kwargs):
        if self.capture_job is None:self.capture_job=game_process.CaptureJob()
        proc=subprocess.Popen(*args,**kwargs)
        self.capture_job.attach(proc)
        return proc

    @staticmethod
    def stop_worker(proc):
        if proc is None:return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)
        finally:
            if proc.stderr:proc.stderr.close()

    def shutdown_capture(self):
        self.auto=False
        self.target=None
        self.follow=False
        try:
            if self.capture_job:
                self.capture_job.close()
                self.capture_job=None
        finally:
            try:self.stop_adventure()
            finally:
                try:self.halt()
                finally:
                    if getattr(self,'recorder_lease',None):
                        game_process.kernel.CloseHandle(self.recorder_lease)
                        self.recorder_lease=None

    def begin(self,info):
        self.known=set(archive())
        self.process_key=info['key']
        self.watching=None
        self.stamp=None
        self.follow=True
        self.stop()
        self.status.config(text=tr('Подключение к бою…'))
        env=dict(self.capture_environment(),OE_CAPTURE_KEY=info['key'],PYTHONIOENCODING='utf8')
        self.proc=self.launch_capture([sys.executable,'-u',str(APP/'direct.py')],cwd=APP,env=env,
               stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    def halt(self):
        proc,self.proc=self.proc,None
        self.stop_worker(proc)
    def schedule(self):
        if self.stopping:return
        if getattr(self,'poll_id',None):self.w.after_cancel(self.poll_id)
        self.poll_id=self.w.after(450,self.poll)
    def stop_adventure(self):
        proc,self.adventure=self.adventure,None
        self.stop_worker(proc)

    def adventure_tick(self):
        now=time.monotonic()
        session=self.monitor.session
        generation=(session.file,session.generation) if session else None
        if generation!=getattr(self,'adventure_generation',None):
            self.stop_adventure()
            self.next_scan=0
            self.adventure_generation=generation
            self.points_only=False
        from fairplay import BLOCKED
        if self.adventure and self.adventure.poll() is not None:
            if self.adventure.returncode==26:
                self.shutdown_capture()
                text=tr('Запись остановлена · не удалось подтвердить продолжение журнала')
                self.status.config(text=text)
                self.scouting.status.config(text=text)
                for btn in (self.record,self.scout_button):btn.config(text=tr('Выбрать процесс…'))
                return
            if self.adventure.returncode==25:
                self.shutdown_capture()
                self.status.config(text=tr('Эту игру уже записывает другой процесс'))
                self.scouting.status.config(text=tr('Запись открыта в другом окне'))
                for btn in (self.record,self.scout_button):btn.config(text=tr('Выбрать процесс…'))
                return
            if self.adventure.returncode==BLOCKED:self.blocked_generation=generation
            if session and session.network and self.adventure.returncode not in (0,BLOCKED):
                self.points_only=True
            self.adventure=None
            self.next_scan=now+(.25 if session and session.can_prepare_local() and not session.network else 8)
        if self.proc and self.proc.poll()==BLOCKED:
            self.blocked_generation=generation
            self.halt()
        if generation and generation==getattr(self,'blocked_generation',None):
            text=tr('Запись заблокирована · читы, конец игры или режим не подтверждён')
            self.status.config(text=text)
            self.scouting.status.config(text=text)
            self.scouting.active_path=None
            self.follow=False
            return
        if self.auto and session and (session.can_record() or session.can_prepare_local()) and not session.active and not self.proc and not self.adventure and now>=self.next_scan:
            cmd=[sys.executable,str(Path(__file__).with_name('adventure.py'))]
            if self.resume_log:cmd.append(self.resume_log)
            env=self.capture_environment()
            if session.can_prepare_local() and not session.network:env['OE_PREPARE_LOCAL']=session.seed
            self.adventure=self.launch_capture(cmd,env=env,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)|getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0),stderr=subprocess.DEVNULL)
            self.points_only=False
            self.resume_log=None
            self.scan_time=time.time()
        net_path=None
        if self.auto and session and session.network and self.points_only and session.can_log_points():
            from scout_journal import match_path
            try:
                if not match_path(self.scouting.library.root,session):
                    net_path=session.save_points(self.scouting.library.root)
            except (OSError,ValueError):pass
        # The idle archive has no writer. Imports, deletes and restores explicitly refresh it.
        # The fallback writer only changes the archive after a confirmed interaction.
        net_stamp=(net_path,session.written) if net_path else None
        if net_stamp!=getattr(self,'net_stamp',None) or (not net_stamp and (self.auto or self.scouting.active_path)):
            self.scouting.refresh()
        self.net_stamp=net_stamp
        previous=self.scouting.active_path
        self.scouting.active_path=None
        text=tr('Ожидаю партию') if self.auto else tr('Запись выключена')
        if self.auto and session and session.network:
            side=f'{tr('Моя сторона')} {session.side+1}' if session.side is not None else tr('Своя сторона не определена')
            day=f' {tr('· День')} {session.day}' if session.day else ''
            state=tr('Подключение') if session.can_record() else tr('Запись отключена')
            if net_path:
                self.scouting.active_path=net_path
                state=f'{tr('Только точки:')} {session.written}'
                if previous!=net_path and self.scouting.overview and net_path in self.scouting.library.index:
                    info=self.scouting.library.index[net_path]
                    key=info['game'],net_path,max(info['days'])
                    if key in self.day_nodes:self.select_context(key)
            elif self.points_only and session.can_log_points() and not session.points:state=tr('Жду своих взаимодействий')
            text=f'{tr('Сеть ·')} {side}{day} · {state}'
            self.status.config(text=text)
        if self.auto and session and session.loading:text=tr('Загрузка карты · запись на паузе')
        if self.adventure:
            paths=self.scouting.paths
            active_path=None
            if session.network:
                marker=DATA/'outputs'/'active-adventure.txt'
                try:
                    writer,filename=marker.read_text(encoding='utf8').split()
                    if writer==str(self.adventure.pid) and marker.stat().st_mtime>=self.scan_time-1 and Path(filename).name==filename:
                        active_path=self.scouting.library.root/filename
                except (OSError,ValueError):pass
            elif paths and paths[0].stat().st_mtime>=self.scan_time:
                active_path=paths[0]
            if active_path and active_path in self.scouting.library.index:
                text=tr('● Запись') if not session.network else f'{tr('● Сеть · Сторона')} {session.side+1} {tr('· День')} {session.day}'
                self.scouting.active_path=active_path
                if previous!=active_path and self.sections.index('current')==0 and self.scouting.overview and not (self.selection_key and len(self.selection_key[0])>2):
                    info=self.scouting.library.index[active_path]
                    key=info['game'],active_path,max(info['days'])
                    if key in self.day_nodes:self.select_context(key)
            else:text=tr('Подключаюсь к игре…')
        if session and session.network and self.adventure and not self.proc:self.status.config(text=text)
        self.scouting.status.config(text=text)

    def poll(self):
        if self.stopping:return
        try:
            if self.auto and self.target is not None:
                try:game_process.verify(self.target)
                except (OSError,ValueError):
                    self.capture()
                    self.status.config(text=tr('Запись остановлена · выберите процесс заново'))
            active=self.monitor.read() if self.auto else None
            session=self.monitor.session
            if self.auto and session and session.can_prepare_local():
                self.halt()
                self.adventure_tick()
                self.scouting.active_path=None
                for status in (self.status,self.scouting.status):
                    status.config(text=tr('Загрузка · подготовка записи'))
                return
            if self.auto and (not session or not session.can_record()):
                self.stop_adventure()
                self.halt()
                active=None
                if session and session.loading:
                    text=tr('Загрузка карты · запись на паузе')
                    self.status.config(text=text)
                    self.scouting.status.config(text=text)
                    self.scouting.active_path=None
                    return
            self.adventure_tick()
            if self.proc:
                if not self.watching:
                    self.watching=next((d for d in archive() if d not in self.known and metadata(d).get('key')==self.process_key),None)
                if self.watching:
                    if (self.watching/'positions.jsonl').exists():
                        if self.watching not in self.dirs:self.scan()
                        self.status.config(text=tr('Идёт запись'))
                    else:self.status.config(text=tr('Жду первого действия'))
                if self.proc.poll() is not None:
                    failed=self.proc.returncode or not self.watching or not (self.watching/'positions.jsonl').exists()
                    if self.proc.returncode:(ROOT/'capture_error.txt').write_bytes(self.proc.stderr.read())
                    if failed:
                        self.retry=time.monotonic()+5
                        self.status.config(text=tr('Нет данных • повтор через 5 с') if active else tr('Бой без снимков'))
                    else:
                        self.done.add(self.process_key)
                        self.status.config(text=tr('Сохранено • жду боя'))
                    self.halt()
            if session and (session.file,session.generation)==getattr(self,'blocked_generation',None):return
            if self.auto and active and not self.proc and active['key'] not in self.done and time.monotonic()>=self.retry:
                self.begin(active)
            if self.follow and self.dirs:
                d=self.watching if self.proc else next((d for d in self.dirs if d.parent==ROOT),None)
                if d and (d/'positions.jsonl').exists():
                    stamp=(d,*[(d/n).stat().st_size if (d/n).exists() else 0 for n in ('positions.jsonl','battle.txt')])
                    if stamp!=self.stamp:
                        self.load(d,live=True)
                        self.stamp=stamp
        except (OSError,ValueError) as err:
            self.status.config(text=tr('Проверяю журнал…'))
            (ROOT/'viewer_error.txt').write_text(str(err),encoding='utf8')
        finally:self.schedule()
    def close(self):
        if self.stopping:return
        self.stopping=True
        try:
            self.shutdown_capture()
        finally:
            try:
                if getattr(self,'poll_id',None):self.w.after_cancel(self.poll_id)
                self.scouting.stop()
                self.stop()
            finally:self.w.destroy()

def create_root():
    # Give the taskbar its own application group before Tk creates any HWND.
    if sys.platform=='win32':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('OldenEra.Logger')
    root=tk.Tk()
    icon=str(APP/'Logger.ico')
    root.iconbitmap(default=icon)
    root.iconbitmap(icon)
    return root


if __name__=='__main__':
    root=create_root()
    if '--smoke-test' in sys.argv:
        root.withdraw()
        app=App(root)
        root.update_idletasks()
        assert not app.auto and app.target is None
        app.close()
        sys.exit(0)
    try:
        import game_assets
    except FileNotFoundError:
        root.withdraw()
        folder=filedialog.askdirectory(title=tr('Укажите папку с HeroesOldenEra.exe'),parent=root)
        if not folder:sys.exit(0)
        if not (Path(folder)/game_process.CORE).is_file():
            messagebox.showerror('Olden Era',tr('Не найден Core.zip. Запустите игру и откройте Logger заново.'))
            sys.exit(0)
        (DATA/'game-folder.txt').write_text(folder,encoding='utf8')
        root.deiconify()
    app=App(root)
    if '--resume' in sys.argv:
        app.resume_log=sys.argv[sys.argv.index('--resume')+1]
    if '--scouting' in sys.argv:
        app.sections.select(0)
        if app.scouting.catalog:
            path,game,_,days=app.scouting.catalog[0]
            app.select_context((game,path,days[-1]))
    try:root.mainloop()
    finally:app.shutdown_capture()


