"""Fake USB tools. Nothing in these tests opens a device."""
import contextlib
import hashlib
import io
from pathlib import Path
import runpy
import struct
import tempfile
import unittest
from unittest.mock import patch

app = runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/install-phone'))
env = app['main'].__globals__
Stop = app['Stop']
PHONE = """ro.product.model=SM-A260F
ro.product.device=a2corelte
ro.bootloader=A260FXXSEAUJ2
ro.boot.flash.locked=0
ro.boot.verifiedbootstate=orange
  level: 87
BOOT=/dev/block/mmcblk0p10
RECOVERY=/dev/block/mmcblk0p11
USERDATA=/dev/block/mmcblk0p26
 259 2 32768 mmcblk0p10
 259 3 38912 mmcblk0p11
 259 18 5677056 mmcblk0p26
"""
WRITES = """Sending sparse 'userdata' 1/2 (16384 KB) OKAY [1.0s]
Writing 'userdata'         OKAY [0.6s]
Sending sparse 'userdata' 2/2 (2416 KB) OKAY [0.2s]
Writing 'userdata'         OKAY [133.320s]
Finished. Total time: 135.12s
"""


class Install(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.port = self.root/'3-1'
        self.port.mkdir()
        (self.port/'devnum').write_text('3')
        self.boot = self.root/'boot'
        self.boot.write_bytes(b'ANDROID!')
        self.image = self.root/'linux'
        self.image.write_bytes(struct.pack('<I4H4I',0xed26ff3a,1,0,28,12,4096,1419264,1,0) +
                               struct.pack('<HHIII',0xcac2,0,1419264,16,0))
        self.pit = struct.pack('<II',0x12349876,31).ljust(4120,b'\0')
        self.calls = []
        self.phone = PHONE
        self.devices = 'REDACTED  fastboot usb:3-1'
        self.variables = dict(app['VARS'])
        self.stage = 'Sending OKAY\nFinished.'
        self.flash = WRITES
        self.output = io.StringIO()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(contextlib.redirect_stdout(self.output))
        stack.enter_context(patch.dict(env, USB=self.root, PIT_HASH=hashlib.sha256(self.pit).hexdigest(),
                                       run=self.fake, CHUNK=app['CHUNK']))
        stack.enter_context(patch('time.sleep'))
        self.answer = stack.enter_context(patch('builtins.input', return_value='ERASE SM-A260F'))

    def fake(self, name, *args, **kwargs):
        self.calls.append((name, *args))
        if name == 'adb':
            self.assertEqual(args[0], '-d')
            if args[1] == 'reboot':
                self.assertEqual(args[2], 'download')
                (self.port/'idVendor').write_text('04e8')
                (self.port/'idProduct').write_text('685d')
                return ''
            return {'get-state':'device','get-devpath':'usb:3-1','shell':self.phone}[args[1]]
        if name == 'heimdall':
            if args[0] == 'download-pit':
                self.assertIn('--no-reboot',args)
                args[2].write_bytes(self.pit+b'SignerVer02')
                return 'PIT file download successful.'
            self.assertEqual(args, ('flash','--resume','--BOOT',self.boot))
            self.assertIsNone(kwargs['timeout'])
            return 'BOOT upload successful\nRebooting device...'
        self.assertEqual(name, 'fastboot')
        if args == ('devices','-l'):
            return self.devices
        self.assertEqual(args[:2], ('-s','usb:3-1'))
        if args[2]=='getvar':
            value=self.variables[args[3]]
            return f'{args[3]}: {hex(value) if isinstance(value,int) else value}\nFinished.'
        if args[2]=='stage':
            return self.stage
        if args[2]=='reboot':
            return 'Rebooting OKAY'
        self.assertEqual(args[2:], ('-S','16M','flash','userdata',self.image))
        self.assertIsNone(kwargs['timeout'])
        return self.flash

    def install(self):
        port=app['android']()
        app['install_boot'](port,self.boot,self.root)
        app['install_linux'](port,self.image,self.root)

    def linux(self):
        app['install_linux'](None,self.image,self.root)

    def writes(self):
        return [call for call in self.calls if 'flash' in call]

    def test_full_install(self):
        self.install()
        self.assertEqual([x[0] for x in self.writes()], ['heimdall','fastboot'])
        self.assertEqual(self.calls[-1][-1], 'reboot')
        self.assertEqual(sum('stage' in call for call in self.calls),3)
        self.assertIn('Reboot acknowledged', (self.root/'status').read_text())
        self.assertNotIn('REDACTED', self.output.getvalue())

    def test_reinstall(self):
        self.linux()
        self.assertEqual(len(self.writes()),1)
        self.assertTrue(all(c[0]=='fastboot' for c in self.calls))
        self.assertEqual(self.calls[-1][-1],'reboot')

    def test_wrapped_fastboot_path(self):
        self.devices = 'REDACTED        Android Fastboot\n usb:3-1\n'
        self.linux()
        self.assertEqual(len(self.writes()), 1)

    def test_two_wrapped_fastboot_devices(self):
        self.devices = 'FIRST Android Fastboot\n usb:3-1\nSECOND Android Fastboot\n usb:3-2\n'
        with self.assertRaisesRegex(Stop, 'just one Fastboot device'):
            self.linux()
        self.assertFalse(self.writes())

    def test_android_rejections(self):
        for original,wrong in [('A260F','A260G'),('a2corelte','other'),('87','21'),
                               ('locked=0','locked=1'),('orange','green'),('5677056','5677055'),
                               ('mmcblk0p10','mmcblk0p20')]:
            with self.subTest(original=original):
                self.phone=PHONE.replace(original,wrong,1)
                with self.assertRaises(Stop):
                    self.install()
        self.assertFalse(any('reboot' in c for c in self.calls))

    def test_no_consent(self):
        self.answer.return_value='yes'
        for action in [self.install,self.linux]:
            with self.assertRaises(Stop):
                action()
        self.assertFalse(self.writes())
        self.assertFalse(any('reboot' in c for c in self.calls))

    def test_wrong_pit(self):
        self.pit=self.pit[:-1]+b'X'
        with self.assertRaisesRegex(Stop,'PIT'):
            self.install()
        self.assertFalse(self.writes())

    def test_disconnected_during_confirmation(self):
        def swap(_):
            (self.port/'devnum').write_text('5')
            return 'ERASE SM-A260F'
        self.answer.side_effect=swap
        with self.assertRaisesRegex(Stop,'changed'):
            self.install()
        self.assertFalse(self.writes())

    def test_ambiguous_devices_and_changed_port(self):
        self.devices+='\nREDACTED2 fastboot usb:3-2'
        with self.assertRaises(Stop):
            self.linux()
        self.devices='REDACTED fastboot usb:3-2'
        with self.assertRaises(Stop):
            app['install_linux']('3-1',self.image,self.root)
        self.assertFalse(self.writes())

    def test_each_fastboot_mismatch(self):
        for key in app['VARS']:
            self.variables=dict(app['VARS'])
            self.variables[key]='different'
            with self.subTest(key=key), self.assertRaises(Stop):
                self.linux()
        self.assertFalse(self.writes())

    def test_bad_ram_transfer(self):
        self.stage='FAILED (Protocol error)'
        with self.assertRaises(Stop):
            self.linux()
        self.assertFalse(self.writes())

    def test_missing_last_response_never_reboots_or_retries(self):
        self.flash=WRITES.replace('OKAY [133.320s]','FAILED')
        with self.assertRaisesRegex(Stop,'acknowledgements'):
            self.linux()
        self.assertEqual(len(self.writes()),1)
        self.assertFalse(any('reboot' in c for c in self.calls))
        self.assertIn('unknown', (self.root/'status').read_text())

    def test_sparse_extent_and_corruption(self):
        app['validate_sparse'](self.image)
        original=self.image.read_bytes()
        for blob in [original[:-1],original+b'X',original.replace(b'\x3a\xff',b'xx'),
                     original[:16]+struct.pack('<I',40)+original[20:]]:
            self.image.write_bytes(blob)
            with self.assertRaises(Stop):
                app['validate_sparse'](self.image)

    def test_bad_digest(self):
        manifest=self.root/'sha'
        manifest.write_text('0'*64+'  linux\n')
        dest=self.root/'stage'
        dest.mkdir()
        with self.assertRaisesRegex(Stop,'SHA-256'):
            app['verified_copy'](self.image,manifest,dest)


if __name__=='__main__':
    unittest.main()
