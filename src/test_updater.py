import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import updater as u


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.exe=Path(tmp.name)/'Analyzer.exe'
        self.exe.write_bytes(b'old')
        self.original=u.digest(self.exe)
        self.info=dict(tag='v99.0.10-1',size=3,sha256=hashlib.sha256(b'new').hexdigest())

    def test_numeric_version(self):
        self.assertTrue(u.validate(self.info,'v99.0.9-10'))
        self.assertIsNone(u.validate(self.info,self.info['tag']))
        self.assertIsNone(u.validate(self.info,'v99.0.10-2'))
        with self.assertRaises(ValueError):u.version('../bad')

    def test_corrupt(self):
        for data in [b'bad',b'ne',b'new extra']:
            with patch.object(u,'fetch',return_value=io.BytesIO(data)):
                with self.assertRaises(ValueError):u.download(self.info,self.exe)
            self.assertEqual(list(self.exe.parent.iterdir()),[self.exe])
            self.assertEqual(self.exe.read_bytes(),b'old')

    def test_replace(self):
        with patch.object(u,'fetch',return_value=io.BytesIO(b'new')):
            source=u.download(self.info,self.exe)
        with patch.object(u.subprocess,'Popen') as start:
            u.install(source,self.exe,self.info['sha256'],self.original)
            start.assert_called_once()
        self.assertEqual(self.exe.read_bytes(),b'new')

    def test_rollback(self):
        with patch.object(u,'fetch',return_value=io.BytesIO(b'new')):
            source=u.download(self.info,self.exe)
        with patch.object(u.subprocess,'Popen',side_effect=OSError):
            with self.assertRaises(OSError):u.install(source,self.exe,self.info['sha256'],self.original)
        self.assertEqual(self.exe.read_bytes(),b'old')
