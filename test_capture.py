import importlib.util
import os,sys,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from tempfile import TemporaryDirectory

class CaptureTest(unittest.TestCase):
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
                shared.extend(['[10:01:01.123][1] [LOG] [SessionWorld] Complete interaction hero and object,',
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
