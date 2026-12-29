"""Exercise the private console's network gate with a simulated Wi-Fi profile."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ConsoleNetworkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.conf = base/'listen.conf'
        profile = base/'profile'
        profile.write_text('saved-uuid\nMaple Lab\n192.168.50\n')
        self.script = (ROOT/'console/network').read_text().replace(
            '/etc/a2core-console/profile', str(profile)).replace(
            '/run/a2core-console/listen.conf', str(self.conf))
        nm = base/'nmcli'
        nm.write_text('''#!/bin/sh
case "$*" in
    *GENERAL.CON-UUID*) echo "$UUID" ;;
    *IN-USE,SSID*) echo "*:$SSID" ;;
    *IP4.ADDRESS*) echo "$IP" ;;
    *) exit 1 ;;
esac
''')
        nm.chmod(0o755)
        self.env = dict(PATH=f"{base}:{os.defpath}", UUID='saved-uuid',
                        SSID='Maple Lab', IP='192.168.50.24/24')

    def run_gate(self, **changes):
        return subprocess.run(['sh', '-ec', self.script], env=self.env | changes).returncode

    def test_saved_network_only(self):
        self.assertEqual(self.run_gate(), 0)
        self.assertEqual(self.conf.read_text(), 'listen 192.168.50.24:443 ssl;\n'
                         'server_name 192.168.50.24 a2core a2core.local;\n'
                         'allow 192.168.50.0/24;\n')

    def test_refuse_wrong_network(self):
        for change in (dict(UUID='other'), dict(SSID='elsewhere'),
                       dict(IP='192.168.51.24/24'), dict(IP='192.168.50.24/16'),
                       dict(IP=''), dict(IP='192.168.50.1;bad/24')):
            with self.subTest(change=change):
                self.assertNotEqual(self.run_gate(**change), 0)
                self.assertFalse(self.conf.exists())
