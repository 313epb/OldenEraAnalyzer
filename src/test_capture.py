import importlib.util
import os,sys,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from tempfile import TemporaryDirectory

class CaptureTest(unittest.TestCase):
    def test_first_world_search_with_allocator_pages(self):
        spec=importlib.util.spec_from_file_location('test_adventure',Path(__file__).with_name('adventure.py'))
        with patch.dict(sys.modules,{'oe_log':Mock(pid=1)}):
            a=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(a)
        pool=16 << 20
        blocks=[(300,256 << 20),(200,pool+8192),(100,pool)]
        self.assertEqual(sorted(blocks,key=lambda x:(a.heap_priority(x[1]),-x[0])),blocks[1:]+blocks[:1])
        a.read=Mock(return_value=b'')
        with patch.object(a.time,'sleep') as pause:
            list(a.matches(b'12345678',[(i,1 << 20) for i in range(65)],startup=True))
            pause.assert_called_once_with(0)

    def test_startup_records_initial_cell_before_immediate_move(self):
        import json
        from campaigns import Session
        from scout_journal import decode,unpack_payload
        s=Session(Path('20.12.26-15.18.39-log.txt'))
        for line in ('[GameLoading] Start loading','[Config] StartInfo:','play: Local',
                     'mySides: [0]','showLastDayMode: False','settings: { RandomSeed: 123 }'):
            s.feed(line)
        self.assertTrue(s.can_prepare_local())
        self.assertFalse(s.can_record())
        spec=importlib.util.spec_from_file_location('early_adventure',Path(__file__).with_name('adventure.py'))
        with TemporaryDirectory() as tmp,patch.dict(sys.modules,{'oe_log':Mock(pid=1),'fairplay':Mock()}):
            a=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(a)
            sys.modules['fairplay'].network_owner.return_value=None
            a.ROOT=Path(tmp)/'scouting'
            monitor=Mock(session=s)
            a.Monitor=Mock(return_value=monitor)
            a.find=Mock(return_value=17)
            a.game_seed=Mock(return_value='123')
            transitions=iter([None,'[GameLoading] All players ready','Start new day: 1'])
            def refresh():
                line=next(transitions,None)
                if line:
                    self.assertFalse(list(a.ROOT.glob('*.jsonl')))
                    s.feed(line)
            monitor.read.side_effect=refresh
            def frame(node):
                return dict(day=1,w=3,h=1,heroes={'2':{'node':node}},active='2',res={'gold':10},battle=False),bytes([1,1,1])
            a.snapshot=Mock(side_effect=[frame(0),frame(1),StopIteration])
            with patch.object(a.threading,'Thread'),patch.object(a.time,'sleep'),patch.object(a.time,'monotonic',side_effect=iter(range(0,100,3))):
                with self.assertRaises(StopIteration):a.record_session()
            self.assertEqual(a.find.call_args_list,[unittest.mock.call(None,'123',preparing=True),unittest.mock.call(1,'123',hint=17)])
            state=None
            nodes=[]
            for line in next(a.ROOT.glob('*.jsonl')).read_bytes().splitlines():
                state=decode(unpack_payload(json.loads(line)),state)
                if not nodes:self.assertEqual(state['zone'],[0,1,2])
                nodes.append(state['heroes']['2']['node'])
            self.assertEqual(nodes,[0,1])
            s.day=None
            monitor.read.side_effect=lambda:s.feed('[GameLoading] Start loading')
            self.assertEqual(a.prepare_local(monitor,s),(False,None))
            s.feed('play: Net')
            s.feed('settings: { RandomSeed: 456 }')
            s.feed('mySides: [0]')
            s.feed('showLastDayMode: False')
            self.assertFalse(s.can_prepare_local())

    def test_summon_enters_real_queue_only_once(self):
        from replay import mark_summons,initiative_entries
        u=dict(uid=7,cell=[1,2],placement=None,full_stacks=2,top_hp=7)
        frames=[dict(units=[]),dict(units=[u]),dict(units=[u],queue=[7,7]),
                dict(units=[u],active=7,secondary_queue=[7]),dict(units=[u]),
                dict(units=[dict(u,top_hp=0)],queue=[7])]
        mark_summons(frames)
        for lang,labels in [('ru',('Призыв','Далее','Ход')),('en',('Summon','Next','Turn'))]:
            with self.subTest(lang=lang),patch('localization.LANG',lang):
                summon,next_up,turn=labels
                self.assertEqual([list(initiative_entries(f,{v['uid']:v for v in f['units']})) for f in frames],
                                 [[],[(summon,7)],[(next_up,7)],[(turn,7)],[],[]])

    def test_spell_object_lifetime_and_visibility(self):
        spec=importlib.util.spec_from_file_location('positions_test',Path(__file__).with_name('positions.py'))
        with patch.dict(sys.modules,{'oe_log':Mock(),'battle_stats':Mock()}):
            mod=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.q=lambda p:{132:1,156:11,124:200,216:300,340:400}[p]
            mod.uint=lambda p:17
            mod.cell=lambda p:[2,3]
            mod.items=lambda p:[100]
            for sid,solid in [('magic_space_trap_jaws_summon_1',False),('magic_primal_wall_of_flame_summon',False),('crystal_crown',True)]:
                mod.text=lambda p:sid
                self.assertEqual(mod.spell_object(100,[11,12],None)['solid'],solid)
                if not solid:self.assertIsNone(mod.spell_object(100,[12,11],0))
                mod.items=lambda p:[]
                self.assertIsNone(mod.spell_object(100,[11,12],None))
                mod.items=lambda p:[100]

    def test_laws_delta(self):
        from scout_journal import encode,decode
        first=dict(day=1,w=2,h=2,time=1,heroes={},battle=False,active='0',res={},new=[],laws=dict(levels={},spent=0))
        second=dict(first,time=2,laws=dict(levels={'fraction_law_demon_2':2},spent=3))
        changed=decode(encode(second,first),first)
        self.assertEqual(changed,second)
        self.assertEqual(decode(encode(dict(second,time=3),second),changed)['laws'],second['laws'])

    def test_tactics_panel_rejects_mixed_sides_and_finished_placement(self):
        spec=importlib.util.spec_from_file_location('positions_test',Path(__file__).with_name('positions.py'))
        with patch.dict(sys.modules,{'oe_log':Mock(),'battle_stats':Mock()}):
            mod=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            refs={1016:1,1344:2000,2016:3000,3240:2000,3184:4000,4056:5000,
                  1368:6000,1376:7000,6016:3000,7016:3000,6024:81,7024:82}
            mod.q=lambda p:refs.get(p,0)
            mod.kind=lambda p:{1000:'BhBattleTacticsView',99:'Unit'}.get(p,'')
            mod.array=lambda p:(81,82)
            mod.valid_battle=lambda p:p==3000
            self.assertEqual(mod.tactics_battle(1000),3000)
            refs[7024]=83
            self.assertEqual(mod.tactics_battle(1000),0)
            refs[7024]=82
            refs[4072]=99
            self.assertEqual(mod.tactics_battle(1000),0)

    def test_late_wall_is_not_in_starting_formation(self):
        from action_view import Actions
        frame=dict(after_event=2,time='T',size=[12,10],heroes=[dict(mana=18,start_mana=30)],
                   units=[dict(uid=1,unit='trogl',side=0,placement=[0,2],cell=[2,2],transfer_count=10)],
                   objects=[dict(cell=[3,4])])
        replay=Mock(frames=[frame])
        replay.frame.return_value=frame
        with patch('action_view.timeline',return_value=[dict(end=i,frame=0) for i in range(3)]):
            actions=Actions(replay)
        self.assertEqual(actions.frame(0)['objects'],[])
        self.assertEqual(actions.frame(0)['heroes'][0]['mana'],30)
        self.assertEqual(actions.frame(1)['units'][0]['cell'],[0,2])
        self.assertIs(actions.frame(2),frame)
        self.assertEqual(frame['objects'],[dict(cell=[3,4])])

    def test_fragmented_pool_keeps_priority_without_reading_gaps(self):
        spec=importlib.util.spec_from_file_location('test_reader',Path(__file__).with_name('oe_log.py'))
        with patch.dict(sys.modules,{'game_process':Mock(connect=Mock(return_value=(123,0)))}):
            reader=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(reader)
        base=1<<27
        pool=16<<20
        reader.memory_ranges=lambda:iter([(base,base,4096,4096,4,131072),
                          (base+4096,base,pool-8192,8192,0,131072),
                          (base+pool-4096,base,4096,4096,4,131072)])
        self.assertEqual(list(reader.heap_regions()),[(base,4096,pool),(base+pool-4096,4096,pool)])

    def test_cold_class_lookup_in_fragment_and_padded_arena(self):
        spec=importlib.util.spec_from_file_location('test_reader',Path(__file__).with_name('oe_log.py'))
        with patch.dict(sys.modules,{'game_process':Mock(connect=Mock(return_value=(123,0)))}):
            reader=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(reader)
        size=256<<20
        reader.heap_regions=Mock(return_value=[(1,8,2<<20),(100,8,size+4096),(200,size,2*size)])
        reader.read=lambda addr,n:(42).to_bytes(8,'little')
        refs=reader.battle_refs(42,preferred=size,quick=True)
        self.assertEqual([next(refs),next(refs)],[100,200])
        self.assertEqual(next(reader.battle_refs(42,preferred=size,quick=True)),100)
        reader.heap_regions.assert_called_once()

    def test_warmed_ui_class_requires_current_name_and_namespace(self):
        spec=importlib.util.spec_from_file_location('cold_direct',Path(__file__).with_name('direct.py'))
        api=Mock(pid=1)
        api.battle_refs.return_value=[116]
        api.name.return_value='BhBattleLogMini'
        with TemporaryDirectory() as tmp,patch.dict(sys.modules,{'oe_log':api}):
            recorder=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(recorder)
            recorder.root=Path(tmp)
            api.read.return_value=recorder.MINI[1]
            self.assertEqual(recorder.ui_class(*recorder.MINI,False),100)
            api.battle_refs.return_value=[]
            self.assertEqual(recorder.ui_class(*recorder.MINI,True),100)
            api.battle_refs.assert_called_once()
            api.read.return_value=b'wrong'
            self.assertIsNone(recorder.ui_class(*recorder.MINI,True))
            api.read.return_value=recorder.MINI[1]
            api.name.return_value='wrong'
            self.assertIsNone(recorder.ui_class(*recorder.MINI,True))

    def test_rematch_ignores_frozen_world_with_shared_seed(self):
        import json
        spec=importlib.util.spec_from_file_location('rematch',Path(__file__).with_name('adventure.py'))
        modules={'oe_log':Mock(pid=45),'fairplay':Mock()}
        modules['fairplay'].network_owner.return_value=0
        with TemporaryDirectory() as tmp,patch.dict(sys.modules,modules):
            a=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(a)
            a.ROOT=Path(tmp)/'scouting'
            cache=Path(tmp)/'adventure-session.json'
            cache.write_text(json.dumps(dict(pid=45,address=100,owner=0,seed='555',match_start=1,map_id=300)))
            a.valid=lambda d:True
            a.integer=lambda addr:1 if addr in (252,352) else 300
            a.game_seed=lambda d:'555'
            ticks=iter([10,10.2])
            a.clock_value=lambda d:9 if d==100 else next(ticks)
            a.meta=lambda:1000
            a.read=lambda p,n:bytes(8) if p==1024 else b'\0Data\0Hex.Session.Data\0'
            self.assertEqual(a.class_priority((0,256<<20,(512<<20)-4096)),0)
            self.assertEqual(a.class_priority((0,4096,256<<20)),0)
            a.heap_regions=lambda:[]
            a.matches=Mock(side_effect=[[40],[100,200]])
            a.name=lambda p:'Data'
            with patch.object(a.time,'sleep'):
                self.assertEqual(a.find(1,'555',match_start=2),200)
                self.assertEqual(a.find(1,'555',match_start=2),200)
            self.assertEqual(json.loads(cache.read_bytes())['match_start'],2)
            self.assertEqual(a.matches.call_count,2)

    def test_live_stats_require_same_world_and_hero(self):
        import struct
        spec=importlib.util.spec_from_file_location('stat_reader',Path(__file__).with_name('adventure.py'))
        with patch.dict(sys.modules,{'oe_log':Mock(pid=1)}):
            a=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(a)
            a._hero_managers[100]=200
            pointers={232:100,304:400,416:500,516:600,640:700,716:800,892:200,868:1000}
            a.q=lambda p:pointers.get(p,0)
            a.integer=lambda p:2
            a.name=lambda p:'HeroStat'
            a.read=lambda p,n:struct.pack('<6i',3,2,4,5,-2,1)
            self.assertEqual(a.hero_stats(100,1,800),dict(attack=3,defence=2,power=4,knowledge=5,luck=-2,morale=1))
            self.assertIsNone(a.hero_stats(100,1,801))
            pointers[232]=300
            self.assertIsNone(a.hero_stats(100,1,800))

    def test_tracker_writes_complete_field_once(self):
        import json
        spec=importlib.util.spec_from_file_location('positions_test',Path(__file__).with_name('positions.py'))
        with TemporaryDirectory() as tmp,patch.dict(sys.modules,oe_log=Mock(),fairplay=Mock(),battle_stats=Mock()):
            mod=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            tracker=mod.Tracker(Path(tmp))
            tracker.b=tracker.world=1
            mod.valid_battle=lambda _:True
            mod.q=lambda p:p
            mod.array=lambda p:[100,200,300]
            mod.cell=lambda p:[p//100,0]
            mod.read=Mock(side_effect=[bytes([1,0]),bytes([0,0]),bytes([0,1])])
            mod.snapshot=Mock(side_effect=ValueError)
            with patch.object(Path,'write_text',autospec=True) as write:
                tracker.tick(0)
                tracker.tick(0)
                write.assert_called_once()
                self.assertEqual(json.loads(write.call_args.args[1]),
                                 {'blockedByMap':[[1,0]],'blockedFromAll':[[3,0]]})
                self.assertEqual(mod.read.call_count,3)

    def test_network_identity_never_enables_capture(self):
        from campaigns import Session
        session=Session(Path('19.12.26-log.txt'))
        session.feed('play: Network')
        session.feed('mySides: [1]')
        session.feed('sides: [{eType: Player, heroSid: other}, {eType: Player, heroSid: own}]')
        session.feed('[12:00:00.000] ModeBattle.Activate')
        self.assertEqual(session.player,{'heroSid':'own'})
        self.assertFalse(session.local)
        self.assertIsNone(session.active)
        session.feed('mySides: [0, 1]')
        self.assertIsNone(session.side)
        self.assertEqual(session.player,{})

    def test_two_network_clients_only_save_their_own_points(self):
        import json
        from campaigns import Session
        from scouting import network_turn
        with TemporaryDirectory() as tmp,patch('campaigns.template_size',return_value=(176,176)):
            root=Path(tmp)
            log=root/'19.12.26-log.txt'
            shared=['play: Net','settings: RandomSeed: 48','showLastDayMode: False',
                    '[10:01:00.001][1] [LOG] [GameLoading] All players ready',
                    '[10:01:00.002][1] [LOG] [SessionWorld] Start new day: 1']
            for side,node in ((1,801),(0,701),(0,702),(1,802)):
                shared.extend(['[23:01:01.123][1] [LOG] [SessionWorld] Complete interaction hero and object,',
                    'object type: Item, sid: ignored',
                    f'hero id: {50+side}, sid: hero_{side}, side id: {side}, node: {node}'])
            paths=[]
            for side in (0,1):
                log.write_text(f'mySides: [{side}]\n'+'\n'.join(shared)+'\n','utf8')
                session=Session(log)
                session.refresh()
                path=session.save_points(root)
                paths.append(path)
                rows=list(map(json.loads,path.read_bytes().splitlines()))
                self.assertEqual(rows[0]['owner'],side)
                self.assertEqual([r['point'] for r in rows],[[f'hero_{side}',n+100*side] for n in (701,702)])
                stats,_,seen,*_=network_turn(rows,0,len(rows))
                self.assertEqual(list(stats),[str(50+side)])
                self.assertEqual(seen,{701+100*side,702+100*side})
                self.assertNotIn(f'hero_{1-side}',path.read_text('utf8'))
            self.assertNotEqual(*paths)

    def test_network_points_are_personal_and_idempotent(self):
        from campaigns import Session
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            log=root/'19.12.26-log.txt'
            header="""[10:00:00.010][1] [LOG] [Config] StartInfo:
play: Net
title: Demo
mySides: [1]
settings: RandomSeed: 432
showLastDayMode: False
[10:00:00.011][1] [LOG] [GameLoading] All players ready
[10:00:00.012][1] [LOG] [SessionWorld] Start new day: 1
"""
            def event(side,sid):
                return ("[10:00:01.123][1] [LOG] [SessionWorld] Complete interaction hero and object,\n"
                        "object type: Item, sid: ignored\n"
                        f"hero id: 2, sid: {sid}, side id: {side}, node: 21\n")
            log.write_text(header+event(0,'foreign')+event(1,'own')+event(11,'another'),'utf8')
            with patch('campaigns.template_size',return_value=(10,10)):
                for _ in range(2):
                    s=Session(log)
                    s.refresh()
                    self.assertEqual(len(s.points),1)
                    data=s.save_points(root).read_bytes()
                    self.assertEqual(data.count(b'\n'),1)
                    self.assertNotIn(b'foreign',data)
                    self.assertNotIn(b'ignored',data)
                with log.open('a',encoding='utf8') as out:
                    out.write('[10:02:01.000][1] [LOG] [SessionWorld] Start new day: 2\n'+event(0,'foreign'))
                s.refresh()
                self.assertEqual(s.day,2)
                self.assertEqual(len(s.points),1)
                with log.open('a',encoding='utf8') as out:out.write(event(1,'own'))
                s.refresh()
                self.assertEqual([row[1] for row in s.points],[1,2])
                self.assertEqual(s.save_points(root).read_bytes().count(b'\n'),2)
                for bad in ('mySides: [0,1]','mySides: []','mySides: [1]\nshowLastDayMode: True'):
                    log.write_text(header+bad+'\n'+event(1,'own'),'utf8')
                    s=Session(log)
                    s.refresh()
                    self.assertFalse(s.points)

    def test_network_battle_requires_fresh_personal_participation(self):
        from campaigns import Session
        from factions import archive_heading
        for owner in (0,1):
            s=Session(Path('19.12.26-log.txt'))
            for line in ('play: Net','title: Jebus Cross',f'mySides: [{owner}]',
                         'settings: RandomSeed: 432','showLastDayMode: False',
                         '[GameLoading] All players ready','Start new day: 2'):
                s.feed(line)
            self.assertTrue(s.can_record())
            self.assertEqual(archive_heading(s.recording_title(),'unfrozen','hero',
                {'unfrozen_name':'Раскол','hero':'Янхей'}),'JC - M - Раскол - Янхей')
            start='[10:00:02.000][1] [LOG] SPAM ModeBattle.Activate'
            s.feed(start)
            self.assertIsNone(s.active)
            def marker(side,flag=True):
                return f'[10:00:01.000][1] [LOG] [Battle] Battle simulation imInBattle: {flag}, myWorldSideIndex: {side}, myBattleSideIndex: 1'
            for line in [marker(1-owner),marker(owner,False)]:
                s.feed(line)
                s.feed(start)
                self.assertIsNone(s.active)
            s.feed(marker(owner))
            s.feed(start.replace('10:00:02','10:01:02'))
            self.assertIsNone(s.active)
            s.feed(marker(owner))
            s.feed(start)
            self.assertEqual((s.active['owner'],s.active['battle_side']),(owner,1))
            s.feed('[10:02:00.000] ModeBattle.OnEnd')
            s.feed(start)
            self.assertIsNone(s.active)

    def test_placement_is_saved_while_log_is_still_loading(self):
        for network in (False,True):
            with self.subTest(network=network):
                self.check_early_frame(network)

    def check_early_frame(self,network):
        import threading
        spec=importlib.util.spec_from_file_location('early_direct',Path(__file__).with_name('direct.py'))
        recorder=importlib.util.module_from_spec(spec)
        positions=Mock()
        positions.battle.return_value=51
        positions.tactics_battle.return_value=51
        written=threading.Event()
        log_ready=threading.Event()
        tracker=positions.Tracker.return_value
        tracker.tick.side_effect=lambda view,seq:written.set() if not view else None
        calls=[]
        def delayed_log(quick=False):
            calls.append(quick)
            if len(calls)==1:raise RuntimeError('UI loading')
            if not written.wait(2):raise RuntimeError('journal blocked the first frame')
            log_ready.set()
            return 82
        modules=dict(oe_log=Mock(pid=1),positions=positions,adventure=Mock(),fairplay=Mock())
        with TemporaryDirectory() as tmp,patch.dict(sys.modules,modules),patch.dict(os.environ,OE_CAPTURE_KEY='session'),patch('campaigns.Monitor') as monitor:
            spec.loader.exec_module(recorder)
            recorder.root=Path(tmp)
            recorder.find=delayed_log
            recorder.tactics_view=Mock(side_effect=[None,71])
            recorder.pool=lambda view:1
            recorder.q=lambda address:0
            recorder.EndSignal=Mock()
            recorder.EndSignal.return_value.ended.side_effect=log_ready.is_set
            monitor.return_value.session.local=not network
            monitor.return_value.session.side=1
            info={'key':'session'}
            if network:info.update(multiplayer=True,owner=1,battle_side=0)
            monitor.return_value.read.return_value=info
            recorder.record()
            self.assertEqual(calls,[True,True])
            if network:modules['fairplay'].bind_session.assert_called_once_with(monitor.return_value.session)
            self.assertTrue(written.is_set())
            self.assertEqual(tracker.tick.call_args_list[0],unittest.mock.call(0,0))
            self.assertEqual(tracker.b,51)
            positions.tactics_battle.assert_called_with(71)
            self.assertEqual(recorder.tactics_view.call_count,2)

    def test_multiple_log_updates_keep_same_session(self):
        spec=importlib.util.spec_from_file_location('capture_test',Path(__file__).with_name('direct.py'))
        recorder=importlib.util.module_from_spec(spec)
        positions=Mock()
        positions.battle.return_value=1
        modules=dict(oe_log=Mock(pid=1),positions=positions,cast_sync=Mock(),adventure=Mock(),fairplay=Mock())
        with TemporaryDirectory() as tmp, patch.dict(sys.modules,modules), patch.dict(os.environ,OE_CAPTURE_KEY='session'), patch('campaigns.Monitor') as monitor:
            spec.loader.exec_module(recorder)
            recorder.root=Path(tmp)
            recorder.find=lambda:1
            recorder.pool=lambda view:1
            recorder.q=Mock(side_effect=[1,2,3,4,1,2,3,5,1,2,3,5])
            recorder.u=lambda address:1
            recorder.message=Mock(side_effect=['first','second'])
            recorder.EndSignal=Mock()
            recorder.EndSignal.return_value.ended.side_effect=[False,False,False,True]
            monitor.return_value.read.return_value={'key':'session'}
            with patch('time.sleep'):
                recorder.record()
            path=next(Path(tmp).glob('*/battle.txt'))
            self.assertEqual(path.read_text(encoding='utf-8-sig').splitlines(),['first','second'])

class NetworkRecoveryTest(unittest.TestCase):
    def test_retry_after_temporary_failure(self):
        import logger
        app=Mock()
        s=app.monitor.session
        s.side=0
        s.network=True
        s.active=None
        s.can_record.return_value=True
        app.adventure_generation=(s.file,s.generation)
        app.adventure.poll.return_value=24
        app.adventure.returncode=24
        app.proc=None
        app.auto=True
        app.resume_log=None
        app.scouting.paths=[]
        app.scouting.library.root.glob.return_value=[]
        s.save_points.return_value=None
        with patch.object(logger.time,'monotonic',side_effect=[100,109]):
            logger.App.adventure_tick(app)
            self.assertTrue(app.points_only)
            app.launch_capture.assert_not_called()
            logger.App.adventure_tick(app)
            app.launch_capture.assert_called_once()
            self.assertFalse(app.points_only)


    def test_controller_is_exclusive_across_processes(self):
        import game_process as g,subprocess
        pid=os.getpid()
        cmd=[sys.executable,'-B','-c',f"import game_process as g;print(bool(g.claim_recorder({pid},'controller')))"]
        handle=g.claim_recorder(pid,'controller')
        self.assertTrue(handle)
        try:self.assertEqual(subprocess.check_output(cmd).strip(),b'False')
        finally:g.kernel.CloseHandle(handle)
        self.assertEqual(subprocess.check_output(cmd).strip(),b'True')

    def test_restart_network_writer(self):
        import json,game_process,scout_journal as sj
        session=Mock(network=True,side=0,seed='123',generation=2,ready_at=100,player={},day=1)
        session.recording_title.return_value='Test'
        state=dict(day=1,w=3,h=1,heroes={'2':{'node':0}},active='2',res={'gold':10},battle=False)
        modules={'oe_log':Mock(pid=os.getpid()),'landmarks':Mock(),'fairplay':Mock()}
        modules['fairplay'].network_owner.return_value=0
        spec=importlib.util.spec_from_file_location('test_adventure',Path(__file__).with_name('adventure.py'))
        with TemporaryDirectory() as tmp,patch.dict(sys.modules,modules):
            a=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(a)
            a.ROOT=Path(tmp)/'scouting'
            a.Monitor=Mock()
            monitor=a.Monitor.return_value
            a.find=Mock(return_value=1)
            a.game_seed=Mock(return_value='123')
            def run(mask):
                monitor.session=session
                a.snapshot=Mock(return_value=(state.copy(),mask))
                with patch.object(a.threading,'Thread'),patch.object(a.time,'sleep',side_effect=StopIteration):
                    with self.assertRaises(StopIteration):a.capture()
            run(b'\1\0\0')
            path=sj.match_path(a.ROOT,session)
            self.assertIsNotNone(path)
            before=path.read_bytes()
            run(b'\1\0\0')
            self.assertEqual(path.read_bytes(),before)
            state.update(heroes={'2':{'node':1}},res={'gold':20})
            run(b'\1\1\0')
            session.day=state['day']=2
            run(b'\1\1\0')
            self.assertEqual(list(a.ROOT.glob('*.jsonl')),[path])
            rows=list(map(json.loads,path.read_bytes().splitlines()))
            self.assertEqual(len(rows),3)
            self.assertEqual(rows[1]['changes'],{'2':{'node':1}})
            self.assertEqual(rows[1]['new'],[1])
            self.assertEqual(rows[2]['new'],[])
            self.assertEqual(rows[2]['day'],2)
            self.assertIsNone(sj.recover_turn(path,session,state,{0}))
            for key,other in [('side',1),('seed','321'),('ready_at',101)]:
                with patch.object(session,key,other):self.assertIsNone(sj.match_path(a.ROOT,session))
            old=path.read_bytes()
            with patch.object(a,'running_world',return_value=False):
                with self.assertRaises(SystemExit) as stopped:run(b'\0\0\1')
                self.assertEqual(stopped.exception.code,26)
            with patch.object(a,'running_world',return_value=True):
                run(b'\0\0\1')
                run(b'\0\0\1')
            self.assertEqual(path.read_bytes(),old)
            second=sj.match_path(a.ROOT,session)
            self.assertNotEqual(second,path)
            self.assertEqual(len(second.read_bytes().splitlines()),1)
            self.assertEqual(len(list(a.ROOT.glob('*.jsonl'))),2)
            handle=game_process.claim_recorder(os.getpid(),'adventure')
            try:
                with self.assertRaises(SystemExit) as exc:a.capture()
                self.assertEqual(exc.exception.code,25)
            finally:game_process.kernel.CloseHandle(handle)
