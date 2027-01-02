"""Loopback HTTPS, temporary Ed25519 key, no block devices or system actions."""
import json
from pathlib import Path
import runpy
import ssl
import subprocess as sp
import tempfile
import time
from unittest import TestCase
from unittest.mock import MagicMock, patch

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
        pull['pull']('check', None, 'private')
        self.assertEqual(self.state['latest'], 2)
        self.assertEqual(self.commands, [])
        pull['pull']('stage', 2, 'private', self.state['manifest'])
        self.assertEqual(self.state['phase'], 'staged')
        self.assertEqual(self.commands, ['install'])

    def test_incompatible_profile_is_not_offered(self):
        settings = self.feed/'features.json'
        settings.write_text('{"containers":true}')
        with patch.dict(api['signed_manifest'].__globals__, PUB=self.pub, FEATURES=settings):
            pull['worker']('check', None, 'private', None)
        self.assertEqual(self.state['phase'], 'error')
        self.assertIn('installed features', self.state['error'])
        self.assertIsNone(self.state['latest'])
        self.assertFalse(self.commands)

    def test_reboot_requires_successful_install(self):
        self.fail = True
        pull['worker']('upgrade', 2, 'private', api['digest'](self.bundle/'manifest.json'))
        self.assertEqual(self.state['phase'], 'error')
        self.assertEqual(self.commands, ['install'])
        self.fail = False
        pull['pull']('upgrade', 2, 'private', api['digest'](self.bundle/'manifest.json'))
        self.assertEqual(self.commands, ['install','install','--no-block'])

    def test_untrusted_feed(self):
        endpoint = pull['endpoint']()
        with self.assertRaises(ssl.SSLCertVerificationError):
            pull['fetch']((*endpoint[:2], ssl.create_default_context()), self.feed,
                          'manifest.json', 8192, time.monotonic()+10)

    def test_bad_signature(self):
        (self.bundle/'manifest.sig').write_bytes(b'bad')
        with self.assertRaises(sp.CalledProcessError):
            pull['pull']('upgrade', 2, 'private', api['digest'](self.bundle/'manifest.json'))
        self.assertFalse(self.commands)

    def test_changed_and_stale_versions(self):
        for offered, expected in [(3,2),(1,1)]:
            self.sign(offered)
            with self.assertRaisesRegex(ValueError, 'changed'):
                pull['pull']('upgrade', expected, 'private', api['digest'](self.bundle/'manifest.json'))
        self.assertFalse(self.commands)

    def test_response_limits_and_no_directory_access(self):
        for name in ('manifest.json','../key','key'):
            with self.assertRaisesRegex(ValueError,'Invalid response'):
                pull['fetch'](pull['endpoint'](), self.feed, name, 1, time.monotonic()+10)

    def test_allowlist_and_conflict(self):
        dispatch = pull['dispatch']
        for bad in ([], {}, {'action':'reboot'}, {'action':'stage','version':True},
                    {'action':'check','url':'https://example.com'},
                    {'action':'check','source':'other'}, {'action':'status','version':3}):
            with self.assertRaises(ValueError):
                dispatch(bad)
        self.assertEqual(dispatch({'action':'upgrade','version':2})[0], 409)
        self.state.update(phase='downloading',latest=2)
        self.assertEqual(dispatch({'action':'check'})[0], 409)
        self.assertEqual(dispatch({'action':'stage','version':2})[0], 409)
        self.assertEqual(dispatch({'action':'status'})[1]['phase'], 'downloading')

    def test_github_default_without_private_feed(self):
        with tempfile.TemporaryDirectory() as empty, patch.dict(self.globals, FEED=Path(empty)), \
                patch('threading.Thread') as thread:
            code, data = pull['dispatch']({'action':'check'})
            self.assertEqual((code, data['source'], data['private']), (200, 'github', False))
            self.assertEqual(thread.call_args.kwargs['args'], ('check', None, 'github', None))
            self.state.update(phase='ready', latest=2)
            code, _ = pull['dispatch']({'action':'check','source':'private'})
            self.assertEqual(code, 409)
        self.assertEqual(pull['dispatch']({'action':'stage','source':'private','version':2})[0],409)

    def test_recheck_same_version_changed_manifest(self):
        pull['pull']('check', None, 'private')
        (self.bundle/'board.dtb').write_bytes(b'changed')
        try:
            self.sign(2)
            with self.assertRaisesRegex(ValueError, 'changed'):
                pull['pull']('upgrade', 2, 'private', self.state['manifest'])
        finally:
            (self.bundle/'board.dtb').write_bytes(b'board.dtb')
        self.assertFalse(self.commands)

    def redirect(self, location, status=302):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = status
        response.getheader.return_value = location
        return response

    def test_github_tag_locked_to_project_and_version(self):
        server = ('github.com',443,ssl.create_default_context())
        base = 'https://github.com/donovanm21/a2core/releases/tag/'
        with patch.dict(self.globals, request=MagicMock()) as g:
            request = g['request']
            for tag in ['v0','v2.1','v02','v2?url=x','v1000000000','v2/other']:
                request.return_value = self.redirect(base+tag)
                with self.assertRaises(ValueError):
                    pull['github_version'](server,1)
            request.return_value = self.redirect(base.replace('a2core','other')+'v2')
            with self.assertRaises(ValueError):
                pull['github_version'](server,1)
            request.return_value = self.redirect(base+'v2')
            self.assertEqual(pull['github_version'](server,1),2)
            request.assert_called_with(server, '/donovanm21/a2core/releases/latest',1)

    def test_github_rejects_redirects_outside_asset_host(self):
        allowed = 'release-assets.githubusercontent.com'
        path = '/github-production-release-asset/123/test'
        for location in ('http://'+allowed+path, 'https://'+allowed+'.example.org'+path,
                         'https://'+allowed+'@example.org'+path, 'https://'+allowed+':8443'+path,
                         'https://'+allowed+'/elsewhere', '//'+allowed+path, 'file:///etc/passwd'):
            request = MagicMock(return_value=self.redirect(location))
            with patch.dict(self.globals, request=request), self.assertRaises(ValueError):
                pull['fetch'](('github.com',443,None),self.feed,'manifest.json',8192,1,tag=2)
            self.assertEqual(request.call_count,1)

    def test_github_tag_must_equal_signed_manifest(self):
        # Supply real signed bytes through the loopback fixture under the wrong tag.
        def local(server, folder, name, limit, deadline, *, tag):
            self.assertEqual(tag,3)
            return pull['fetch'](pull['endpoint'](),folder,name,limit,deadline)
        with patch.dict(self.globals, github_version=lambda *args:3, fetch=local), \
                self.assertRaisesRegex(ValueError,'differs'):
            pull['pull']('check',None,'github')
        self.assertFalse(self.commands)
