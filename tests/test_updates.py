import gzip
import json
from pathlib import Path
import runpy
import subprocess as sp
import tempfile
from unittest import TestCase
from unittest.mock import patch

api = runpy.run_path(str(Path(__file__).resolve().parents[1]/'updates/a2core-update'))


class Releases(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.key = self.base/'key'
        self.pub = self.base/'pub'
        self.src = self.base/'src'
        self.src.mkdir()
        self.dest = self.base/'dest'
        self.dest.mkdir()
        sp.run(['openssl','genpkey','-algorithm','ED25519','-out',self.key],check=True)
        sp.run(['openssl','pkey','-in',self.key,'-pubout','-out',self.pub],check=True)
        for name in api['FILES']:
            (self.src/name).write_text(name)
        self.manifest = self.src/'manifest.json'
        self.manifest.write_text(json.dumps(dict(target='sm-a260f',layout=api['LAYOUT'],version=4,
            files={k:api['digest'](self.src/k) for k in api['FILES']})))
        sp.run(['openssl','pkeyutl','-sign','-rawin','-inkey',self.key,'-in',self.manifest,
                '-out',self.src/'manifest.sig'],check=True)

    def verify(self, target='sm-a260f'):
        return api['verified'](self.src,self.dest,self.pub,target)

    def test_signature(self):
        self.assertEqual(self.verify()['version'],4)

    def test_device_requires_signed_feature_match(self):
        settings = self.base/'features.json'
        settings.write_text('{"containers":false,"gauge":true}')
        with patch.dict(api['signed_manifest'].__globals__, PUB=self.pub, FEATURES=settings):
            with self.assertRaisesRegex(ValueError, 'Incompatible build features'):
                api['signed_manifest'](self.src, self.pub, 'sm-a260f')
            data = json.loads(self.manifest.read_text())
            data['features'] = dict(gauge=True, containers=False)
            self.manifest.write_text(json.dumps(data))
            sp.run(['openssl','pkeyutl','-sign','-rawin','-inkey',self.key,'-in',self.manifest,
                    '-out',self.src/'manifest.sig'],check=True)
            self.assertEqual(self.verify()['features'], data['features'])
            settings.write_text('{"containers":true,"gauge":true}')
            with self.assertRaisesRegex(ValueError, 'Incompatible build features'):
                api['signed_manifest'](self.src, self.pub, 'sm-a260f')

    def test_altered_manifest(self):
        self.manifest.write_text(self.manifest.read_text()+' ')
        with self.assertRaises(sp.CalledProcessError):
            self.verify()

    def test_altered_kernel(self):
        (self.src/'linux.efi').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'Checksum failed'):
            self.verify()

    def test_wrong_board(self):
        with self.assertRaisesRegex(ValueError,'Incompatible'):
            self.verify('virt')

    def test_symlink(self):
        (self.src/'board.dtb').unlink()
        (self.src/'board.dtb').symlink_to(self.pub)
        with self.assertRaises(OSError):
            self.verify()

    def test_expansion_limit(self):
        fn = api['root_stream']
        (self.src/'root.gz').write_bytes(gzip.compress(b'12345'))
        with patch.dict(fn.__globals__, ROOT_SIZE=4), self.assertRaisesRegex(ValueError,'Oversize'):
            fn(self.src/'root.gz','')

    def test_wrong_entry(self):
        (self.dest/'a2core-4+1-1.conf').write_text(api['entry']('b',4,'virt'))
        self.assertEqual(api['entries'](self.dest,'virt')['b'][2],1)
        with self.assertRaisesRegex(ValueError,'Ambiguous'):
            api['entries'](self.dest,'sm-a260f')


class TrialPolicy(TestCase):
    def setUp(self):
        from contextlib import nullcontext
        from unittest.mock import Mock
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        state = Path(temp.name)
        self.folder = state/'entries'
        self.folder.mkdir()
        self.good = self.folder/'a2core-1.conf'
        self.trial = self.folder/'a2core-2+1-1.conf'
        self.good.write_text(api['entry']('a',1,'virt'))
        self.trial.write_text(api['entry']('b',2,'virt'))
        (state/'highest').write_text('2')
        self.meta = state/'release'
        self.meta.write_text('2')
        self.layout = Mock(return_value='b')
        self.sp = Mock()
        self.sp.SubprocessError = sp.SubprocessError
        self.time = Mock()
        self.healthy = Mock(return_value=False)
        self.snapshot = state/'boot.json'
        changes = patch.dict(api['act'].__globals__, BOOT_SNAPSHOT=self.snapshot, META=self.meta, STATE=state, layout=self.layout,
                             esp=lambda: nullcontext(self.folder), sp=self.sp, time=self.time,
                             healthy=self.healthy, os=Mock(),
                             read=lambda p: 'virt' if p == '/etc/a2core-target' else api['read'](p))
        changes.start()
        self.addCleanup(changes.stop)

    @staticmethod
    def call(action):
        from argparse import Namespace
        return api['act'](Namespace(action=action))

    def test_unhealthy_trial_requests_reboot_without_acceptance(self):
        self.time.monotonic.side_effect = [0,10,310]
        self.call('assess')
        self.sp.run.assert_called_once_with(['systemctl','--no-block','reboot'],check=True)
        self.assertTrue(self.trial.exists() and self.good.exists())
        info = json.loads(self.snapshot.read_text())
        self.assertEqual(info['entries'], {'a':dict(version=1, left=None), 'b':dict(version=2, left=1)})
        self.assertEqual(info['running'], 'b')

    def test_cancel_trial(self):
        self.meta.write_text('1')
        self.layout.return_value = 'a'
        self.call('rollback')
        self.assertFalse(self.trial.exists())
        self.assertNotIn('b', json.loads(self.snapshot.read_text())['entries'])
        self.assertTrue(self.good.exists())
        with self.assertRaisesRegex(ValueError,'No accepted fallback'):
            self.call('rollback')

    def test_reject_another_install_while_trialling(self):
        with self.assertRaisesRegex(ValueError,'Trial already pending'):
            self.call('install')

    def test_mismatched_boot_entry_refuses_changes(self):
        self.meta.write_text('3')
        with self.assertRaisesRegex(ValueError,'Running release differs'):
            self.call('rollback')
        self.assertTrue(self.trial.exists() and self.good.exists())


class HealthChecks(TestCase):
    def test_restricted_path_and_lan(self):
        healthy = api['healthy']
        def invoke(command, **kwargs):
            if command[0] == 'systemctl':
                return sp.CompletedProcess(command, 0)
            self.assertEqual(command, ['/usr/local/bin/a2core-security'])
            return sp.CompletedProcess(command, 0, 'Network mode: lan\n')
        with patch.object(sp,'run',side_effect=invoke):
            self.assertTrue(healthy('virt'))

    def test_closed_or_failed_lan_never_confirms(self):
        for report, rc in [('Network mode: closed\n', 0), ('Network mode: lan\n', 1)]:
            def invoke(command, **kwargs):
                return sp.CompletedProcess(command, 0 if command[0]=='systemctl' else rc, report)
            with patch.object(sp,'run',side_effect=invoke):
                self.assertFalse(api['healthy']('virt'))

    def test_phone_requires_both_charger_thresholds(self):
        healthy = api['healthy']
        for start, stop, expected in [('80', '98', True), ('75', '80', False),
                                      ('79', '98', False), ('80', '99', False)]:
            files = {
                '/run/a2core-battery/status': 'normal 0',
                '/sys/class/power_supply/a2core-charger/charge_control_start_threshold': start,
                '/sys/class/power_supply/a2core-charger/charge_control_end_threshold': stop,
            }
            with self.subTest(start=start, stop=stop), \
                    patch.dict(healthy.__globals__, read=files.__getitem__), \
                    patch.object(sp, 'run', return_value=sp.CompletedProcess([], 0, 'Network mode: lan\n')):
                self.assertEqual(healthy('sm-a260f'), expected)
