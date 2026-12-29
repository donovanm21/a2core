"""Loopback HTTPS, temporary Ed25519 key, no block devices or system actions."""
import json
from pathlib import Path
import runpy
import ssl
import subprocess as sp
import tempfile
import time
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
pull = runpy.run_path(str(ROOT/'updates/a2core-pull'))
api = pull['api']


class PullTests(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        base = Path(tmp.name)
        cls.bundle = base/'bundle'
        cls.bundle.mkdir()
        cls.feed = base/'127.0.0.1'
        for name in (*api['FILES'],'manifest.json','manifest.sig'):
            (cls.bundle/name).write_text(name)
        cls.key, cls.pub = base/'key', base/'pub'
        sp.run(['openssl','genpkey','-algorithm','ED25519','-out',cls.key],check=True)
        sp.run(['openssl','pkey','-in',cls.key,'-pubout','-out',cls.pub],check=True)
        server = sp.Popen([ROOT/'scripts/serve-updates',cls.bundle,'--config',base,'--port','0'],
                          stdout=sp.PIPE,stderr=sp.DEVNULL)
        cls.addClassCleanup(server.stdout.close)
        cls.addClassCleanup(server.wait,5)
        cls.addClassCleanup(server.terminate)
        assert server.stdout.readline().startswith(b'Serving ')

    def setUp(self):
        self.state = dict(phase='idle', latest=None, received=0, error=None)
        self.globals = pull['pull'].__globals__
        self.enterContext(patch.dict(self.globals, FEED=self.feed, state=self.state))
        def read(path):
            if path == '/etc/a2core-target':
                return 'virt'
            if path in (api['META'], api['STATE']/'highest'):
                return '1'
            return Path(path).read_text().strip()
        self.enterContext(patch.dict(api, PUB=self.pub, read=read))
        self.sign(2)
        self.commands = []
        self.fail = False
        run = sp.run

        def simulate(command, **kwargs):
            if command[0] == 'openssl':
                return run(command, **kwargs)
            self.commands.append(command[1])
            if command[0] == pull['UPDATE']:
                self.assertEqual(command[1], 'install')
                self.assertEqual((command[2]/'root.gz').read_bytes(), b'root.gz')
                if self.fail:
                    raise sp.CalledProcessError(1, command)
            else:
                self.assertEqual(command, ['systemctl','--no-block','reboot'])
        self.enterContext(patch.object(sp, 'run', side_effect=simulate))

    def sign(self, version):
        manifest = self.bundle/'manifest.json'
        manifest.write_text(json.dumps(dict(target='virt', layout=api['LAYOUT'], version=version,
            files={name:api['digest'](self.bundle/name) for name in api['FILES']})))
        sp.run(['openssl','pkeyutl','-sign','-rawin','-inkey',self.key,'-in',manifest,
                '-out',self.bundle/'manifest.sig'],check=True)

    def tearDown(self):
        self.assertFalse(list(self.feed.glob('incoming-*')))

    def test_check_and_stage_no_reboot(self):
        pull['pull']('check', None)
        self.assertEqual(self.state['latest'], 2)
        self.assertEqual(self.commands, [])
        pull['pull']('stage', 2)
        self.assertEqual(self.state['phase'], 'staged')
        self.assertEqual(self.commands, ['install'])

    def test_reboot_requires_successful_install(self):
        self.fail = True
        pull['worker']('upgrade', 2)
        self.assertEqual(self.state['phase'], 'error')
        self.assertEqual(self.commands, ['install'])
        self.fail = False
        pull['pull']('upgrade', 2)
        self.assertEqual(self.commands, ['install','install','--no-block'])

    def test_untrusted_feed(self):
        endpoint = pull['endpoint']()
        with self.assertRaises(ssl.SSLCertVerificationError):
            pull['fetch']((*endpoint[:2], ssl.create_default_context()), self.feed,
                          'manifest.json', 8192, time.monotonic()+10)

    def test_bad_signature(self):
        (self.bundle/'manifest.sig').write_bytes(b'bad')
        with self.assertRaises(sp.CalledProcessError):
            pull['pull']('upgrade', 2)
        self.assertFalse(self.commands)

    def test_changed_and_stale_versions(self):
        for offered, expected in [(3,2),(1,1)]:
            self.sign(offered)
            with self.assertRaisesRegex(ValueError, 'changed'):
                pull['pull']('upgrade', expected)
        self.assertFalse(self.commands)

    def test_response_limits_and_no_directory_access(self):
        for name in ('manifest.json','../key','key'):
            with self.assertRaisesRegex(ValueError,'Invalid response'):
                pull['fetch'](pull['endpoint'](), self.feed, name, 1, time.monotonic()+10)

    def test_allowlist_and_conflict(self):
        dispatch = pull['dispatch']
        for bad in ([], {}, {'action':'reboot'}, {'action':'stage','version':True},
                    {'action':'check','url':'https://example.com'}):
            with self.assertRaises(ValueError):
                dispatch(bad)
        self.assertEqual(dispatch({'action':'upgrade','version':2})[0], 409)
        self.state.update(phase='downloading',latest=2)
        self.assertEqual(dispatch({'action':'check'})[0], 409)
        self.assertEqual(dispatch({'action':'stage','version':2})[0], 409)
        self.assertEqual(dispatch({'action':'status'})[1]['phase'], 'downloading')
