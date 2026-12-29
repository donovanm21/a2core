"""Only temporary host files, never invoke mkfs or allocate the real store."""
import os
from pathlib import Path
import runpy
from types import SimpleNamespace
import tempfile
from unittest import TestCase
from unittest.mock import patch

module = runpy.run_path(str(Path(__file__).resolve().parents[1]/'containers/prepare-store'))
prepare = module['prepare']


class Store(TestCase):
    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.store = self.base/'.a2core-apps'
        self.target = self.store/'store.ext4'
        real = Path.lstat

        def as_root(path):
            values = list(real(path))
            values[4] = 0
            return os.stat_result(values)

        for mock in (patch.object(Path, 'lstat', as_root),
                     patch.dict(prepare.__globals__, SIZE=4096, RESERVE=8192),
                     patch('os.chown'), patch('os.sync')):
            mock.start()
            self.addCleanup(mock.stop)
        runner = patch('subprocess.run')
        self.mkfs = runner.start()
        self.addCleanup(runner.stop)
        free = patch('os.statvfs',return_value=SimpleNamespace(f_bavail=3, f_frsize=4096))
        self.space = free.start()
        self.addCleanup(free.stop)

    def test_preserve_store(self):
        prepare(self.base)
        self.mkfs.assert_called_once()
        self.assertEqual(self.target.stat().st_size, 4096)
        with self.target.open('r+b') as f:
            f.write(b'keep')
        self.space.return_value.f_bavail = 0
        prepare(self.base)
        self.mkfs.assert_called_once()
        self.assertTrue(self.target.read_bytes().startswith(b'keep'))

    def test_low_space(self):
        self.space.return_value.f_bavail = 2
        with self.assertRaisesRegex(RuntimeError, 'Insufficient'):
            prepare(self.base)
        self.mkfs.assert_not_called()
        self.assertFalse(self.target.exists())

    def test_incomplete_store(self):
        self.store.mkdir(mode=0o700)
        self.target.write_bytes(b'partial')
        with self.assertRaisesRegex(RuntimeError,'Invalid'):
            prepare(self.base)
        self.mkfs.assert_not_called()
        self.assertEqual(self.target.read_bytes(),b'partial')

    def test_link_refused(self):
        self.store.symlink_to(self.base)
        with self.assertRaisesRegex(RuntimeError,'Unsafe'):
            prepare(self.base)
        self.mkfs.assert_not_called()

    def test_failed_format(self):
        self.mkfs.side_effect = OSError('failure')
        with self.assertRaises(OSError):
            prepare(self.base)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.store.iterdir()))
