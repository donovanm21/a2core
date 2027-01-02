"""Exercise the public build entry points without creating or signing images."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Features(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.env = dict(os.environ, A2CORE_KERNEL='6.18', A2CORE_CONTAINERS='0')

    def select(self, *args, script='build-generic', error=None):
        proc = subprocess.run([ROOT/'scripts'/script, '--print-features', *args],
                              cwd=self.work, env=self.env, capture_output=True, text=True)
        if error:
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertIn(error, proc.stderr)
            return
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_presets_and_legacy(self):
        standard = {'containers': False, 'container-ui': False, 'web-updates': True, 'gauge': True}
        full = dict.fromkeys(standard, True)
        self.assertEqual(self.select(), standard)
        self.assertEqual(self.select('--profile', 'standard'), standard)
        self.assertEqual(self.select('--profile', 'minimal'), dict.fromkeys(standard, False))
        self.assertEqual(self.select('--profile', 'full'), full)
        self.assertEqual(self.select('--containers'), full)
        self.assertEqual(self.select('--containers', '--disable', 'container-ui'),
                         self.select('--enable', 'containers'))
        self.env['A2CORE_CONTAINERS'] = '1'
        self.assertEqual(self.select(), full)
        self.assertEqual(self.select('--profile', 'standard'), standard)

    def test_overrides_and_patch(self):
        for script in ('build-patch', 'build-generic'):
            args = ('--profile', 'full', '--disable', 'container-ui', '--disable', 'web-updates')
            cli = self.select(*args, script=script)
            self.assertEqual(cli, self.select('--profile', ROOT/'profiles/cli.toml', script=script))
            self.assertEqual(cli, self.select('--profile', 'minimal', '--enable', 'containers',
                                              '--enable', 'gauge', script=script))
            self.assertEqual(self.select('--profile', 'full', '--disable', 'containers', script=script),
                             self.select())

    def test_relative_profile_and_strict_types(self):
        path = self.work/'mine.toml'
        path.write_text('[features]\nweb-updates = false\n')
        self.assertEqual(self.select('--profile', path.name), self.select('--disable', 'web-updates'))
        for text, error in (('[features]\ngauge="false"', 'booleans'),
                            ('[features]\ngauge=1', 'booleans'),
                            ('[features]\nunknown=true', 'Unknown features'),
                            ('[unknown]', '[features]'),
                            ('[features]\ngauge=true\ngauge=false', 'error:')):
            path.write_text(text)
            self.select('--profile', path.name, error=error)

    def test_invalid_combinations(self):
        self.select('--enable', 'container-ui', error='requires containers')
        self.select('--enable', 'gauge', '--disable', 'gauge', error='Both enabled')
        self.select('--disable', 'firewall', error='invalid choice')
        self.env['A2CORE_KERNEL'] = '6.15'
        self.assertFalse(self.select()['gauge'])
        self.select('--enable', 'gauge', error='requires A2CORE_KERNEL')

    def test_build_passes_resolved_settings_to_staging(self):
        # Use disposable build steps. The root step runs the real staging parser.
        scripts = self.work/'scripts'
        scripts.mkdir()
        for name in ('features.py', 'build-generic'):
            (scripts/name).write_bytes((ROOT/'scripts'/name).read_bytes())
        for name in ('build-screen', 'build-rootfs', 'build-efi', 'pack-userdata'):
            path = scripts/name
            path.write_text('#!/bin/sh\nset -e\necho "$0 $*" >> steps\n' +
                            ('python3 -B scripts/features.py settings.json > flags\n'
                             if name == 'build-rootfs' else ''))
            path.chmod(0o755)
        args = ['python3', scripts/'build-generic', '--profile', 'minimal']
        bad = subprocess.run([*args, '--enable', 'container-ui'], env=self.env, capture_output=True)
        self.assertEqual(bad.returncode, 2)
        self.assertFalse((self.work/'steps').exists())
        subprocess.run([*args, '--enable', 'containers'], env=self.env, check=True)
        self.assertEqual((self.work/'flags').read_text().strip(), '1 0')
        self.assertEqual(json.loads((self.work/'settings.json').read_text()),
                         self.select('--profile', 'minimal', '--enable', 'containers'))
        self.assertEqual([line.strip() for line in (self.work/'steps').read_text().splitlines()], [
            'scripts/build-screen', 'scripts/build-rootfs --generic',
            'scripts/build-efi --internal', 'scripts/pack-userdata'])
