"""Simulate GitHub downloads and use the device updater's real verifier."""
import gzip
import json
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

fetch = runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/fetch-release'))['fetch']
env = fetch.__globals__
api = env['api']


class FetchReleaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.pub, self.cache = base/'pub', base/'cache'
        key = base/'key'
        subprocess.run(['openssl', 'genpkey', '-algorithm', 'ED25519', '-out', key], check=True)
        subprocess.run(['openssl', 'pkey', '-in', key, '-pubout', '-out', self.pub], check=True)
        root = base/'root'
        root.write_bytes(b'virtual disk' * 4096)
        patcher = patch.dict(api['root_stream'].__globals__, ROOT_SIZE=root.stat().st_size)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in api['FILES']:
            (base/name).write_bytes(gzip.compress(root.read_bytes()) if name=='root.gz' else b'boot')
        info = dict(version=11, target='sm-a260f', layout=api['LAYOUT'], root=api['digest'](root),
                    files={name:api['digest'](base/name) for name in api['FILES']})
        (base/'manifest.json').write_text(json.dumps(info))
        subprocess.run(['openssl', 'pkeyutl', '-sign', '-rawin', '-inkey', key,
                        '-in', base/'manifest.json', '-out', base/'manifest.sig'], check=True)
        self.files = {name:(base/name).read_bytes()
                      for name in (*api['FILES'], 'manifest.json', 'manifest.sig')}

        def copy(version, path, limit):
            self.assertLessEqual(len(self.files[path.name]), limit)
            path.write_bytes(self.files[path.name])

        fake = patch.dict(env, download=copy)
        fake.start()
        self.addCleanup(fake.stop)

    def test_publish_only_verified_files(self):
        dest = fetch(11, self.pub, self.cache)
        self.assertEqual({p.name:p.read_bytes() for p in dest.iterdir()}, self.files)
        with self.assertRaises(FileExistsError):
            fetch(11, self.pub, self.cache)

    def test_tag_mismatch(self):
        with self.assertRaisesRegex(ValueError, 'differs'):
            fetch(12, self.pub, self.cache)
        self.assertFalse(list(self.cache.iterdir()))

    def test_tampered_payload(self):
        self.files['board.dtb'] = b'tampered'
        with self.assertRaisesRegex(ValueError, 'Checksum failed'):
            fetch(11, self.pub, self.cache)
        self.assertFalse(list(self.cache.iterdir()))
