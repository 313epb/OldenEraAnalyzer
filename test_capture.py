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
