import io
import json
import unittest
from scout_journal import Journal,encode,decode,apply_guards


class LanguageTests(unittest.TestCase):
    def test_language_setting_and_archive_identity(self):
        import localization as loc
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as tmp,patch.object(loc,'SETTING',Path(tmp)/'language.txt'):
            self.assertEqual(loc.read_language(),'ru')
            loc.SETTING.write_text('en',encoding='ascii')
            self.assertEqual(loc.read_language(),'en')
            with patch.object(loc,'LANG','en'):
                self.assertEqual(loc.tr('   Разбежка   '),'   Adventure   ')
                self.assertEqual(loc.display_title('JC · Сеть'),'JC · Multiplayer')
                self.assertEqual(loc.tr('  Банк'),'  Bank')
            loc.SETTING.write_text('invalid',encoding='ascii')
            self.assertEqual(loc.read_language(),'ru')

    def test_english_ui_catalog(self):
        import ast
        from pathlib import Path
        import localization as loc
        from unittest.mock import patch
        root=Path(__file__).parent
        build=ast.parse((root/'build_portable.py').read_text(encoding='utf8'))
        # Read the package list without executing the Windows build script.
        manifest=next(n.value for n in build.body if isinstance(n,ast.Assign)
                      and getattr(n.targets[0],'id',None)=='MODULES')
        modules=ast.literal_eval(manifest.func.value).split()
        with patch.object(loc,'LANG','en'):
            for module in modules:
                tree=ast.parse((root/(module+'.py')).read_text(encoding='utf8'))
                for call in ast.walk(tree):
                    if not isinstance(call,ast.Call) or getattr(call.func,'id',None)!='tr':continue
                    if not isinstance(call.args[0],ast.Constant):continue
                    text=call.args[0].value
                    self.assertNotRegex(loc.tr(text),'[а-яА-ЯёЁ]',f'{module}:{call.lineno}')
            for key,value in loc.EN.items():
                self.assertTrue(value.strip(),key)
                self.assertNotRegex(value,'[а-яА-ЯёЁ]',key)
            self.assertEqual(loc.display_number(1.5),'1.5')
            self.assertEqual(loc.display_title('Карта · Сеть'),'Map · Multiplayer')
            self.assertEqual(loc.trash_title('12:15 · День 2'),'12:15 · Day 2')
        with patch.object(loc,'LANG','ru'):
            self.assertEqual(loc.display_number(1.5),'1,5')

    def test_russian_replay_in_english(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        import localization as loc
        from steps import timeline
        ru={'battle_log_player_name':'Игрок','battle_log_spell_used':'Герой {0}\xa0применил заклинание «{1}»',
            'ice_hero_11':'Лёд, король','spell_name_spec':'Чары','skill_name_2':'Призыв'}
        en={'battle_log_player_name':'Player','battle_log_spell_used':'{0} cast spell “{1}.”',
            'ice_hero_11':'Ice King','spell_name_spec':'Charm','skill_name_2':'Summon'}
        prefix=' '*13
        line=prefix+'Игрок:  Герой Лёд, король применил заклинание «Чары»'
        for fn in (loc.translated_names,loc.battle_templates):
            fn.cache_clear()
            self.addCleanup(fn.cache_clear)
        with patch.object(loc,'LANG','en'),patch.object(loc,'game_text',side_effect={'ru':ru,'en':en}.get),patch('steps.art_index',return_value={}):
            self.assertEqual(loc.display_event(line),prefix+'Player: Ice King cast spell “Charm.”')
            self.assertEqual(loc.display_event(line.replace('Игрок','Alice')),prefix+'Alice: Ice King cast spell “Charm.”')
            self.assertEqual(loc.display_name('Призыв (3)'),'Summon (3)')
            self.assertEqual(loc.display_event(prefix+'Игрок: неизвестно'),prefix+'Игрок: неизвестно')
            raw=SimpleNamespace(log=[line],frames=[dict(after_event=1)])
            step=timeline(raw)[-1]
            self.assertEqual((step['actor'],step['title']),('Ice King','Charm'))
            self.assertEqual(raw.log,[line])
        with patch.object(loc,'LANG','ru'):
            self.assertEqual(loc.display_event(line),line)

    def test_english_combat_lines(self):
        from unittest.mock import patch
        from steps import describe,timeline
        from types import SimpleNamespace
        from cast_sync import CAST
        import localization as loc
        def event(text):return ' '*13+'Player: '+text
        cast=event('Hero cast spell “Fireball.”')
        with patch.object(loc,'LANG','en'),patch('steps.art_index',return_value={}),patch.object(loc,'translated_names',return_value={}):
            self.assertEqual(describe(cast)[:3],('spell','Hero','Fireball'))
            self.assertEqual(CAST.search(cast)[2],'Fireball')
            log=[event('A (1) moved.'),event('A (1) attacked B (2).'),event('B (2) took 9 Damage. 1 unit(s) died.')]
            step=timeline(SimpleNamespace(log=log,frames=[dict(after_event=3)]))[-1]
            self.assertEqual(step['kind'],'attack')
            self.assertIn('Damage 9',step['summary'])
            self.assertIn('Killed 1',step['summary'])


class JournalTests(unittest.TestCase):
    def test_battle_activation_after_final_map_frame(self):
        from datetime import datetime
        from scouting import battle_links
        row=dict(time=1700000100,day=1,active='1',heroes={},battle=True,seed='42',owner=0)
        def links(t,owner=0):
            meta=dict(seed='42',day=1,owner=owner,start=datetime.fromtimestamp(1700000000+t).isoformat())
            return battle_links([row],1,[('folder',meta)])
        self.assertEqual(len(links(103)),1)
        self.assertFalse(links(103,1))
        self.assertFalse(links(131))
        row['battle']=False
        self.assertFalse(links(103))

    def test_local_replay_beyond_legacy_start_zone(self):
        from scouting import turn
        first=dict(zone=[0,1],new=[0],day=1,time=1,heroes={},battle=False,res={},active='-1')
        second=dict(first,new=[8],time=2)
        third=dict(first,new=[10],day=2,time=3)
        self.assertEqual(turn([first],1)[2],{0})
        self.assertEqual(turn([first,second,third],1)[2:4],({0,8},{8}))
        self.assertEqual(turn([first,second,third],2)[2],{0,8,10})

    def test_fountain_variant_caption(self):
        from unittest.mock import patch
        from scout_map import caption
        with patch('scout_map.labels',return_value={'fountain_name':'Фонтан'}):
            self.assertEqual(caption('fountain_2'),'Фонтан')

    def test_hire_stock_only_for_own_scouted_dwelling(self):
        import banks,sys
        from unittest.mock import Mock,patch
        api,memory=Mock(),Mock()
        memory.q.side_effect={180:1,212:2,2:3,18:4,5:6}.__getitem__
        memory.name.side_effect={3:'DataHireAssortment',6:'HiredUnitSet'}.__getitem__
        api.integer.side_effect={136:0,37:0}.__getitem__
        api.items.side_effect=lambda p,*a,**kw:{1:[0],4:[5]}[p]
        with patch.dict(sys.modules,adventure=api,oe_log=memory):
            self.assertIsNone(banks.hire_count(100,1))
            self.assertEqual(banks.hire_count(100,0),0)

    def test_bank_preview_hides_quantity(self):
        import banks
        from unittest.mock import patch
        for lang,weekly,available in [('ru',' в неделю',' доступно'),('en',' per week',' available')]:
            table={('jousting_range',None):('sunlight_cavalry',None,''),
                   ('jousting_range',2):('sunlight_cavalry',8,''),
                   ('barracks_unfrozen_5',None):('succubus',3,weekly)}
            with self.subTest(lang=lang),patch('localization.LANG',lang),patch.object(banks,'rewards',return_value=table):
                for level in (None,0):
                    self.assertEqual(banks.reward('jousting_range',level),('sunlight_cavalry',None,''))
                self.assertEqual(banks.reward('jousting_range',2),('sunlight_cavalry',8,''))
                self.assertEqual(banks.reward('barracks_unfrozen_5'),('succubus',3,weekly))
                self.assertEqual(banks.reward('barracks_unfrozen_5',stock=0),('succubus',0,available))

    def test_visited_empty_requires_local_visit_and_no_garrison(self):
        import banks,sys
        from unittest.mock import Mock,patch
        api=Mock()
        memory=Mock()
        memory.q.side_effect={204:300,164:400,416:500}.__getitem__
        memory.read.return_value=bytes(1)
        api.items.return_value=[2]
        with patch.dict(sys.modules,adventure=api,oe_log=memory):
            self.assertFalse(banks.visited_empty(100,0))
            api.integer.assert_not_called()
            api.integer.return_value=3
            self.assertFalse(banks.visited_empty(100,2))
            api.integer.return_value=0
            self.assertTrue(banks.visited_empty(100,2))
            memory.read.return_value=bytes([1])
            self.assertFalse(banks.visited_empty(100,2))

    def test_completed_fights(self):
        from scouting import completed_fights
        from unittest.mock import patch
        sid='jousting_range'
        def row(t,xp,battle):
            return dict(time=t,w=10,h=10,active='h',battle=battle,
                        heroes={'h':dict(node=45,sid='hero',xp=xp)},banks={'43:'+sid:1})
        rows=[row(1,0,False),row(2,0,True),row(3,10,False)]
        def marks(end,history=(),active=()):
            return completed_fights(rows,0,end,history,active,{43,44,45},[(43,sid,None,None)],set())
        with patch('scouting.category',return_value='Банк'),patch('terrain.site_shape',return_value=((),((2,0),))):
            self.assertEqual(marks(1),(set(),set()))
            self.assertEqual(marks(2),(set(),set()))
            self.assertEqual(marks(3),({45},{(43,sid)}))
            self.assertEqual(marks(3,[dict(node=44,end=3)]),({44},set()))
            rows[-1]['heroes']={}
            self.assertEqual(marks(3),(set(),set()))

    def test_book_pages(self):
        from hero_doll import book_pages
        from unittest.mock import patch
        with patch('hero_doll.world_ids',return_value={'map'}):
            hero=dict(world_spells=['unused','map'],spells=[['map',1,True],['battle',2,True]])
            for lang,level in [('ru','Ур.'),('en','Lv.')]:
                with self.subTest(lang=lang),patch('localization.LANG',lang):
                    self.assertEqual(book_pages(hero),({'unused':'','map':level+' 1'},{'battle':level+' 2'}))
            self.assertEqual(book_pages({'magic':{'old':[1,2]}}),({'old':''},{}))

    def test_lossless_history(self):
        hero=dict(node=9,sid='hero',army={'u':3},mp=25,xp=0)
        first=dict(day=1,w=20,h=20,zone=[0,1,2,20,21,50],active='1',time=1,
                   heroes={'1':hero},battle=False,res={'gold':30},new=[0,1])
        moved={**first,'time':2,'new':[],'heroes':{'1':dict(hero,node=10,mp=24)}}
        moved.pop('zone')
        joined={**moved,'time':3,'heroes':{'1':hero,'2':dict(hero,node=11)}}
        lost={**moved,'time':4,'battle':True,'res':{'gold':0}}
        rows=[first,moved,joined,lost,{**lost,'time':5,'day':2}]
        history=[]
        for row in rows:
            previous=history[-1] if history else None
            event=encode(row,previous)
            if row is moved:
                self.assertEqual(event['changes'],{'1':{'node':10,'mp':24}})
                self.assertNotIn('res',event)
            history.append(decode(json.loads(json.dumps(event)),previous))
        self.assertEqual(history,rows)
        packed=encode(joined,moved)
        self.assertNotIn('heroes',packed)
        self.assertEqual(packed['changes']['1'],{'node':9,'mp':25})
        self.assertEqual(packed['changes']['2'],joined['heroes']['2'])
        self.assertEqual(encode(lost,joined)['changes'],{'1':{'node':10,'mp':24}})
        for keys in (['2','1'],['1'],[]):
            row=dict(joined,heroes={k:joined['heroes'][k] for k in keys})
            self.assertNotIn('changes',encode(row,joined))
            restored=decode(encode(row,joined),joined)
            self.assertEqual(list(restored['heroes']),keys)
            self.assertEqual(restored,row)

    def test_guard_events(self):
        out=io.StringIO()
        writer=Journal(out)
        one={'start':1,'ranges':{'elf_tracker_upg':'10–19'}}
        two={'start':2,'ranges':{'esquire':'10–19','esquire_upg_alt':'20–49'}}
        writer.update_guards({1:one},1)
        writer.update_guards({1:one,2:two},2)
        writer.update_guards({2:two},3)
        history=[]
        active={}
        for line in out.getvalue().splitlines():
            apply_guards(history,active,json.loads(line))
        self.assertEqual(len(history),2)
        self.assertEqual(history[0]['end'],3)
        self.assertEqual(active[2]['ranges'],two['ranges'])
        self.assertEqual(active[2]['units'],list(two['ranges']))

class EquipmentTests(unittest.TestCase):
    def test_equipment_frames(self):
        from equipment import unpack_doll,SLOTS
        slots=[dict(type=t,items=[-1]*n) for t,n in SLOTS]
        slots[7]['items']=[1,0]
        slots[8]['items'][3]=2
        gear=unpack_doll(slots,lambda i:dict(id=i,configSid='artifact'+str(i),level=i+1))
        self.assertEqual(len(gear),14)
        self.assertEqual(gear[7:9],[['artifact1',2],['artifact0',1]])
        self.assertEqual(gear[12],['artifact2',3])
        before=dict(day=1,time=1,active='0',res={},w=4,h=4,new=[],battle=False,heroes={'0':dict(equipment=gear)})
        after=dict(before,time=2,heroes={'0':dict(equipment=[None]*14)})
        self.assertEqual(decode(encode(after,before),before),after)
        self.assertIsNotNone(before['heroes']['0']['equipment'][7])
        with self.assertRaises(ValueError):unpack_doll(slots[:-1],None)

    def test_live_doll_layout(self):
        import struct,sys
        from types import SimpleNamespace
        from unittest.mock import patch
        from equipment import equipment,SLOTS
        data=bytearray(16000)
        def put(addr,fmt,*args):struct.pack_into('<'+fmt,data,addr,*args)
        def string(addr,value):
            put(addr+16,'i',len(value))
            data[addr+20:addr+20+len(value)*2]=value.encode('utf-16le')
        put(100+128,'Q',400)
        put(416,'Q',500)
        string(500,'hero_doll')
        put(432,'Q',600)
        put(624,'i',10)
        for i,(kind,n) in enumerate(SLOTS):
            addr=1000+i*200
            put(632+i*8,'Q',addr)
            put(addr+16,'i',kind)
            put(addr+32,'Q',addr+100)
            put(addr+124,'i',n)
            put(addr+132,str(n)+'i',*([0] if kind==4 else [-1]*n))
        put(4000+64,'Q',5000)
        put(5016,'Q',6000)
        put(6024,'i',1)
        put(6032,'Q',7000)
        put(7016,'iiQ',0,2,8000)
        string(8000,'helmet_artifact')
        api=SimpleNamespace(name=lambda _: 'T[]',q=lambda p:struct.unpack_from('<Q',data,p)[0],
                            read=lambda p,n:bytes(data[p:p+n]))
        with patch.dict(sys.modules,oe_log=api):
            self.assertEqual(equipment(4000,100)[3],['helmet_artifact',2])
            put(624,'i',9)
            self.assertIsNone(equipment(4000,100))

class LoggerTests(unittest.TestCase):
    def test_archive_opposite_requires_other_side_and_same_day(self):
        from logger import App
        from types import SimpleNamespace
        app=App.__new__(App)
        game=('Jebus Cross','1392897215')
        imported=game+('import',)
        lib=SimpleNamespace(index={'mine':{'owner':0},'theirs':{'owner':1},'copy':{'owner':0}})
        app.scouting=SimpleNamespace(library_for=lambda p:lib)
        app.selection_key=game,'mine',2
        app.day_nodes=[app.selection_key,(imported,'copy',2),(imported,None,2),
                       (('Other','2','import'),'theirs',2),(imported,'theirs',3)]
        self.assertIsNone(app.opposite())
        self.assertEqual(app.opposite(any_day=True),app.day_nodes[-1])
        app.day_nodes.append((imported,'theirs',2))
        self.assertEqual(app.opposite(),app.day_nodes[-1])
        app.selection_key=app.day_nodes[-1]
        self.assertEqual(app.opposite(),app.day_nodes[0])

        app.day_nodes=[k for k in app.day_nodes if k[0]==imported]
        self.assertEqual(app.opposite(),(imported,'copy',2))
        self.assertEqual(set(app.player_choices()),{0,1})
        app.selection_key=imported,'theirs',3
        self.assertIsNone(app.opposite())
        self.assertEqual(app.opposite(any_day=True),(imported,'copy',2))

    def test_scoped_inspection(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch
        import banks
        api=SimpleNamespace(items=lambda ptr,fmt,limit:[2],integer=lambda p:24400,string=lambda p:'dragon_utopia')
        addresses=[]
        memory=SimpleNamespace(q=lambda p:addresses.append(p) or p)
        with patch.dict(sys.modules,adventure=api,oe_log=memory),patch.object(banks,'variants',return_value={'dragon_utopia':{13750:1,24400:2,35600:3,41900:4}}):
            self.assertIsNone(banks.inspect_bank(100,0))
            self.assertEqual(addresses,[180])
            self.assertEqual(banks.inspect_bank(100,2),2)
            self.assertEqual([banks.size('dragon_utopia',v) for v in banks.variants()['dragon_utopia']],[1,2,3,4])

    def test_only_selected_banks(self):
        from banks import visible_sizes
        self.assertEqual(visible_sizes([{'banks':{'1:black_tower':1,'2:ritual_pyre':3}}],1),
                         {'2:ritual_pyre':3})

    def test_bank_rewind_and_presets(self):
        from banks import visible_sizes
        from scouting import movements
        hero=dict(node=3,preset=0,equipment=[])
        a=dict(day=1,time=1,active='h',res={},w=4,h=4,new=[],battle=False,heroes={'h':hero},banks={})
        b=dict(a,time=2,banks={'4:dragon_utopia':4})
        c=dict(b,time=3,heroes={'h':dict(hero,preset=2)})
        d=dict(c,time=4,banks={**b['banks'],'5:boreal_call':1})
        rows=[a]
        for r in (b,c,d):
            rows.append(decode(json.loads(json.dumps(encode(r,rows[-1]))),rows[-1]))
        self.assertEqual(rows,[a,b,c,d])
        runs=movements(rows,1)
        self.assertEqual([r['end'] for r in runs],[2,3,4])
        self.assertEqual(visible_sizes(rows,4),d['banks'])
        self.assertEqual(visible_sizes(rows,2),b['banks'])
        self.assertEqual(visible_sizes(rows,1),{})
        self.assertEqual(rows[1]['heroes']['h']['preset'],0)
        self.assertEqual(rows[2]['heroes']['h']['preset'],2)

    def test_skill_pick_without_movement(self):
        from equipment import saved_skills
        from scouting import movements,settled
        skill=dict(sid='skill_protection',level=2,subSkills=[
            dict(status=n,sid='bonus'+str(n)) for n in range(3)])
        skills=saved_skills(dict(skills=dict(list=[skill])))
        self.assertEqual(skills,[['skill_protection',2,['bonus2']]])
        h=dict(node=3,army={},skills=[])
        a=dict(day=1,time=1,active='h',res={},w=4,h=4,new=[],battle=False,heroes={'h':h})
        b=dict(a,time=1.01,heroes={'h':dict(h,skills=skills)})
        rows=list(settled([a,decode(encode(b,a),a)]))
        self.assertEqual(rows,[a,b])
        self.assertEqual(movements(rows,1)[0]['end'],2)

    def test_swarm_hatch(self):
        from steps import timeline
        from types import SimpleNamespace
        log=['[ 23:56:25 ] Игрок:  Отряд «Огненная личинка (1)» призван',
             '[ 23:56:25 ] Игрок:  Отряд «Огненная личинка (4)» получил эффект «Временный отряд»']
        frames=[dict(after_event=0,eggs=[dict(cell=[3,6])]),dict(after_event=2,eggs=[])]
        steps=timeline(SimpleNamespace(frames=frames,log=log))
        self.assertEqual([(s['kind'],s['frame']) for s in steps],[('start',0),('hatch',1)])

    def test_gorge_at_northern_anchor(self):
        from terrain import site_shape,footprint,structures
        try:site_shape('the_gorge')
        except FileNotFoundError:self.skipTest('Requires installed game data')
        self.assertEqual(site_shape('resource_gold')[0],((0,0),))
        self.assertEqual(len(site_shape('resource_gold')[1]),8)
        w=176
        obj=[(27432,'the_gorge',None,None)]
        body=structures(obj,w,w)
        self.assertEqual(body,{27432,27433,27256,27257})
        entries=footprint(27432,w,w,site_shape('the_gorge')[1])
        self.assertEqual(entries,{154+154*w,154+153*w,153+153*w})
        self.assertFalse(body & entries)
        self.assertEqual(len(site_shape('dragon_utopia')[0]),9)
        self.assertIn((-1,-1),site_shape('the_gorge',True)[1])

    def test_cliffs_respect_fog_and_ramps(self):
        from terrain import cliff_edges,is_rock
        self.assertTrue(is_rock('mountain_lava_1'))
        self.assertFalse(is_rock('bridge_stone'))
        heights={1:1,2:1,5:1}
        self.assertEqual(set(cliff_edges({0,1,2,3},3,heights,set())),{(0,1,False)})
        self.assertEqual(set(cliff_edges({0,1},3,heights,{0})),{(0,1,True)})

    def test_mana_and_targets(self):
        from scouting import cast_details
        from unittest.mock import patch
        cases=[
            ('ru','Расход 14 маны · Клетка прибытия [5, 3]','Расход 0 маны · На себя [1, 1]','Расход неизвестен · Цель не определена'),
            ('en','Cost 14 mana · Destination [5, 3]','Cost 0 mana · Self [1, 1]','Unknown cost · Unknown target'),
        ]
        for lang,destination,on_self,unknown in cases:
            with self.subTest(lang=lang),patch('localization.LANG',lang):
                a=dict(sid='h',node=11,mana=30)
                b=dict(a,node=35,mana=16)
                frames=[dict(heroes={'h':hero},w=10,time=i,new=[]) for i,hero in enumerate((a,b))]
                run=dict(hero='h',start=1,end=2,casts=[('neutral_magic_dimension_door',1)])
                self.assertEqual(cast_details(frames,run),(destination,35))
                run['casts']=[('change_use_necromancy',1)]
                b.update(a)
                self.assertEqual(cast_details(frames,run),(on_self,11))
                del a['mana']
                run['casts']=[('space_17_magic_reinforcements',1)]
                self.assertEqual(cast_details(frames,run),(unknown,None))

    def test_world_spell_counter(self):
        from scouting import movements
        hero=dict(sid='hero',node=42,magic={})
        def frame(t,n,battle=False,node=42):
            magic={'change_use_necromancy':[n,2]} if n else {}
            return dict(day=2,time=t,battle=battle,active='x',heroes={'h':dict(hero,node=node,magic=magic)})
        rows=[frame(0,0),frame(1,1),frame(2,1),frame(3,3),frame(4,3,node=43)]
        runs=movements(rows,2)
        self.assertEqual([r.get('casts') for r in runs],
                         [[('change_use_necromancy',1)],[('change_use_necromancy',2)],None])
        self.assertEqual(runs[0]['hero'],'h')
        self.assertEqual(runs[0]['path'],[42])
        self.assertEqual(movements(rows[:1],2),[])
        self.assertEqual(movements([frame(0,0),frame(1,1,True)],2),[])
        self.assertEqual(movements([frame(0,1),frame(1,1)],2),[])

    def test_blocked_modes(self):
        from fairplay import allowed,require_play
        import struct,sys
        from types import SimpleNamespace
        from unittest.mock import patch
        ptr={100:1,284:400,400:2,132:600,448:700,632:800,832:900,900:3}
        values={416:0,520:0,616:0,724:1,732:0,824:1,932:0,936:0,1196:0}
        api=SimpleNamespace(q=ptr.get,name={1:'Data',2:'StartInfo',3:'Side'}.get,
                            read=lambda p,n:struct.pack('<i',values[p])[:n])
        with patch.dict(sys.modules,oe_log=api):
            self.assertTrue(allowed(100))
            import fairplay
            with patch.object(fairplay,'_owner',1),patch.object(fairplay,'_seed','42'),patch.dict(
                    ptr,{488:1200,1200:4,840:900}),patch.dict(values,{416:1,824:2,732:1,932:1,1216:42}):
                api.name={1:'Data',2:'StartInfo',3:'Side',4:'GameStartInfo'}.get
                self.assertTrue(allowed(100))
                for field,val in [(416,0),(724,2),(732,0),(932,0),(936,1),(1196,1),(1216,43),(520,1)]:
                    with patch.dict(values,{field:val}):self.assertFalse(allowed(100))
            for field in (416,520,936,1196):
                with patch.dict(values,{field:1}):
                    self.assertFalse(allowed(100))
                    with self.assertRaises(SystemExit):require_play(100)

class OverlayTests(unittest.TestCase):
    def test_partial_draw_preserves_order_and_removes_stale_items(self):
        import tkinter as tk
        from scout_map import Overlay
        root=tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        c=tk.Canvas(root)
        fog=c.create_rectangle(0,0,20,20,tags='fog')
        compass=c.create_text(1,1,text='N')
        first=Overlay(c,{})
        road=first.item('line',0,0,12,12)
        first.item('line',0,0,12,12)
        hero=first.item('oval',4,4,8,8,fill='red')
        guard=first.item('rectangle',2,2,6,6,tags='guard')
        entry=first.item('rectangle',3,3,7,7,tags='bank_entry')
        second=Overlay(c,first.finish())
        self.assertEqual(second.item('oval',4,4,8,8,fill='red'),hero)
        route=second.item('line',1,1,6,6)
        self.assertEqual(second.item('line',0,0,12,12),road)
        self.assertEqual(second.item('rectangle',3,3,7,7,tags='bank_entry'),entry)
        second.finish()
        self.assertEqual(c.find_all(),(fog,entry,compass,hero,route,road))
        self.assertFalse(c.find_withtag('guard'))

class HeroCardTests(unittest.TestCase):
    def test_scout_card_shows_recorded_army_without_waiting_for_saves(self):
        import tkinter as tk
        from unittest.mock import Mock,patch
        import hero_doll
        root=tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        icons=Mock()
        icons.get.return_value=None
        card=hero_doll.Doll(root,icons,pinned=True)
        self.addCleanup(card.hide)
        hero={'sid':'hero','army':{'skeleton':25,'flicker':8}}
        with patch.object(hero_doll.threading,'Thread'),patch.object(hero_doll,'labels',return_value={}):
            card.open_snapshot((hero,'1',2,1000,'0'))
            rim=card.win.winfo_children()[0]
            canvas=next(c for c in rim.winfo_children() if isinstance(c,tk.Canvas))
            text=[canvas.itemcget(i,'text') for i in canvas.find_all() if canvas.type(i)=='text']
            self.assertIn('× 25',text)
            self.assertIn('× 8',text)
            self.assertIsNotNone(card.timer)
            card.hide()
            self.assertIsNone(card.timer)

    def test_battle_card_counts_only_own_living_units(self):
        from types import SimpleNamespace
        from logger import App
        frame=dict(heroes=[dict(hero='example',equipment=[None]*14)],
                   time='2026-01-01T12:00:00',units=[
                       dict(unit='a',side=0,initial_count=3),
                       dict(unit='a',side=0,initial_count=5),
                       dict(unit='b',side=0,initial_count=0),
                       dict(unit='other',side=1,initial_count=20)])
        view=SimpleNamespace(f=frame,selection_key=(('game','1'),None,2),r=True)
        self.assertEqual(App.battle_hero(view)[0]['army'],{'a':8})

class ImportantObjectsTests(unittest.TestCase):
    def test_grouping_excludes_trophies_and_resources(self):
        from scouting import important_objects
        from banks import mark
        from unittest.mock import patch
        kinds={'p':'Пандора','a':'Артефакт','b':'Банк','r':'Трофеи','gold':'Куча ресурсов'}
        objects=[(n,sid,None,None) for n,sid in enumerate(('p','a','b','r','gold','a'))]
        with patch('scouting.category',side_effect=kinds.get),patch('scouting.caption',side_effect=str):
            groups=important_objects(objects+objects,{mark(2,'b'):3,mark(3,'r'):2})
        self.assertEqual(groups,((((0,'p'),None),),(((2,'b'),3),),
                                 (((1,'a'),None),((5,'a'),None))))

class CompactLogsTests(unittest.TestCase):
    def test_v1_frozen_import_and_replay(self):
        # Independent of the current writers. Do not regenerate when the encoders change.
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from zipfile import ZipFile
        from transfer import import_game
        from replay import position_records
        scout='scouting/20261220-110000.jsonl'
        fight='Battles/Direct-20261220-110100/'
        files={
            scout:('{"day":1,"title":"JC","seed":"123","time":1,"active":"1","w":20,"h":10,"new_zone":true,'
                   '"battle":false,"res":{},"_z1":"eAGrVspILcpPLVayqlYyBBF5+SmpSlaGBjpKuQVKVkYGtbU6SlX5eanxRaV5QFXRQBmj2FoA31ERDg=="}\n'
                   '{"day":1,"time":2,"move":["1",11,15]}\n'),
            fight+'session.json':'{"title":"JC","seed":"123","day":1}',
            fight+'positions.jsonl':('{"units":[{"uid":42,"count":20}],"time":"t"}\n'
                                     '{"frame_step":1,"unit_changes":{"0":{"count":17}},"time":"u"}\n')}
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/'fixture.zip'
            with ZipFile(path,'w') as archive:
                archive.writestr('game.json',json.dumps(dict(game=['JC','123'],version=1,files=list(files))))
                for key,value in files.items():archive.writestr(key,value)
            for count in (3,0):
                self.assertEqual(import_game(path,root/'scouting',root/'Battles'),(('JC','123'),count))
            a,b=(root/scout).read_bytes().splitlines()
            first=decode(json.loads(a))
            self.assertEqual(first['zone'],[10,11])
            self.assertEqual(decode(json.loads(b),first)['heroes']['1'],dict(node=11,mp=15))
            frames=list(position_records((root/(fight+'positions.jsonl')).read_bytes().splitlines()))
            self.assertEqual([f['units'][0]['count'] for f in frames],[20,17])

    def test_effects_use_recorded_level(self):
        from unittest.mock import patch
        import artifact_effects as effects
        with patch.object(effects,'definitions',return_value={
                'law':dict(desc='d',parametersPerLevel=[{},dict(bonuses=[dict(parameters=['gold',500])])]),
                'magic':dict(description=['a','b'],manaCost=[12,9])}),patch.object(
                effects,'labels',return_value={'d':'<b>+{0}</b> золота','b':'Лечение'}):
            self.assertEqual(effects.law_effect('law',2),'+500 золота')
            text,meta=effects.spell_effect('magic',2)
            self.assertEqual(text,'Лечение')
            self.assertIn('9',meta)


    def test_map_surface_hit_area_and_label(self):
        import tkinter as tk
        from scout_map import MapSurface
        from scout_icons import Image
        from types import SimpleNamespace
        root=tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        c=tk.Canvas(root)
        surface=MapSurface(Image.new('RGB',(50,50),'#123456'),0,0)
        tile=SimpleNamespace(tile_bitmap=Image.new('RGBA',(12,12),'#cc7700'))
        kind,coords,opts=surface.paint('image',(25,25),{'image':tile})
        item=c.create_rectangle(*coords,**opts)
        self.assertIn(item,c.find_overlapping(25,25,25,25))
        self.assertIsNone(surface.paint('text',(25,25),{'text':'2'}))
        photo=surface.photo(c)
        self.assertEqual(photo.get(89,89),(204,119,0))

    def test_compressed_import_resume_and_guard_index(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from scout_archive import Library
        from scout_journal import recover_turn
        from transfer import export_game,import_game
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/'20261220-110000.jsonl'
            state=dict(w=50,h=50,day=2,active='1',heroes={'1':dict(node=1,skills=['a']*600)},
                       res={},battle=False)
            with path.open('w',encoding='utf8') as out:
                log=Journal(out)
                log.write(encode(dict(state,seed=123,title='Test',new=[1],zone=[1],time=1)))
                log.write(dict(time=2,guards={str(i):{'esquire':'10–19'} for i in range(90)}))
            lib=Library(root)
            lib.update([path])
            self.assertEqual(lib.index[path]['days'],{2})
            export_game(root/'game.zip',('Test','123'),lib,{})
            import_game(root/'game.zip',root/'import',root/'battles')
            saved,seen,guards=recover_turn(root/'import'/path.name,None,state,{1},local_seed=123)
            self.assertEqual(len(guards),90)
            self.assertEqual(saved['heroes'],state['heroes'])
            self.assertEqual(seen,{1})

    def test_large_atlas_roundtrip(self):
        from scout_journal import compact_line,MAP_FIELDS,unpack_payload
        atlas=dict(objects=[[n,'jousting_range',None,None] for n in range(250)],
                   roads=list(range(800)),visits={'1:jousting_range':0},stock={},partial=False)
        line=compact_line(atlas,MAP_FIELDS)
        self.assertLess(len(line),len(json.dumps(atlas))//2)
        self.assertEqual(unpack_payload(json.loads(line)),atlas)

    def test_compressed_snapshots_moves_and_guards(self):
        from scout_journal import scout_line,unpack_payload
        first=dict(day=1,time=1,heroes={'7':dict(node=10,mp=20,skills=['example']*450)},
                   res={},active='7',battle=False,w=20,h=20,new=[10],zone=[10,11])
        second=dict(first,time=2,heroes={'7':dict(first['heroes']['7'],node=11,mp=19)},new=[11])
        del second['zone']
        packed=json.loads(scout_line(encode(first)))
        self.assertIn('_z1',packed)
        self.assertEqual(decode(packed),first)
        move=json.loads(scout_line(encode(second,first)))
        self.assertEqual(move['move'],['7',11,19])
        self.assertEqual(decode(move,first),second)
        guards={'time':3,'guards':{str(k):{'esquire':'10–19'} for k in range(100)}}
        self.assertEqual(unpack_payload(json.loads(scout_line(guards))),guards)

    def test_compressed_battle_and_damage_fallback(self):
        import replay
        frame=dict(units=[dict(uid=i,stats={'hp':10}) for i in range(80)],
                   options={'uid':1},predictions=[{'target':2}])
        first,step=replay.position_line(frame,None,0,1,'t',False)
        self.assertIn('_z1',first)
        self.assertEqual(list(replay.position_records([first])),[dict(frame,time='t',after_event=1)])
        complete,_=replay.position_line(frame,None,0,2,'u',True)
        changed,_=replay.position_line(frame,frame,step,3,'v',True)
        restored=list(replay.position_records([first,'{"_z1":"?"}',changed,complete]))
        self.assertEqual(len(restored),2)
        self.assertNotIn('predictions',restored[-1])
        self.assertEqual(restored[-1]['units'],frame['units'])

    def test_live_cast_matches_archive(self):
        from cast_sync import CastLog,synchronize
        from pathlib import Path
        log=CastLog(Path('.'))
        times=['2026-01-01T10:00:00.001','2026-01-01T10:00:01.100']
        events=[dict(text='Герой применил заклинание «Сон»',seq=2,observed=times[0])]
        frames=[dict(heroes=[dict(mana=10-i)],units=[],time=t,after_event=i+1) for i,t in enumerate(times)]
        for f in frames:log.frame(f,f['after_event'],f['time'])
        for e in events:log.event(e)
        self.assertEqual(list(log.rows()),list(synchronize(events,frames)))

    def test_positions_recover_after_missing_or_partial_line(self):
        from replay import pack_position,position_records,POSITION_INTERVAL
        rows=[]
        frames=[]
        previous=None
        for i in range(POSITION_INTERVAL+3):
            unit=dict(uid=1,cell=[i,0],stats={'hp':10},top_hp=10)
            frame=dict(active=1,heroes=[None,None],units=[unit],queue=[1],options=None)
            data=pack_position(frame,previous,i%POSITION_INTERVAL)
            rows.append(json.dumps(dict(time=str(i),after_event=i,**data)))
            frames.append(dict(time=str(i),after_event=i,**frame))
            previous=frame
        self.assertIn('unit_changes',rows[1])
        self.assertEqual(list(position_records(rows)),frames)
        self.assertEqual(list(position_records(rows[:1]+rows[2:])),frames[:1]+frames[POSITION_INTERVAL:])
        self.assertEqual(list(position_records(rows+['{"frame_'])),frames)
        self.assertEqual(list(position_records([json.dumps(f) for f in frames])),frames)

    def test_stack_replacement_and_effect_removal(self):
        from replay import pack_position,position_records
        rows=[]
        previous=None
        for step,units in enumerate([[dict(uid=2,shackled=True)],[dict(uid=2)],
                                     [dict(uid=4)],[],[dict(uid=4)]]):
            frame=dict(units=units,heroes=[None,None])
            rows.append(json.dumps(pack_position(frame,previous,step)))
            previous=frame
        restored=list(position_records(rows))
        self.assertNotIn('shackled',restored[1]['units'][0])
        self.assertEqual(restored[2]['units'],[dict(uid=4)])
        self.assertEqual(restored[3]['units'],[])
        self.assertEqual(restored[4],frame)

    def test_exploration_ranges(self):
        cells=list(range(4,45))+[78,91]
        first=dict(day=1,w=20,h=20,zone=cells,active='1',time=1,
                   heroes={},battle=False,res={},new=cells)
        event=encode(first)
        self.assertTrue(event['new_zone'])
        self.assertEqual(decode(event),first)
        second=dict(first,time=2,new=list(range(100,150)))
        del second['zone']
        event=encode(second,first)
        self.assertEqual(event['new_runs'],[100,50])
        self.assertEqual(decode(event,first),second)
        with self.assertRaises(ValueError):decode({'new_runs':[0,1000001]})
