"""Exercise the real offline NetworkManager parser with a synthetic saved key."""
import configparser
import hashlib
import importlib.machinery
import importlib.util
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

loader = importlib.machinery.SourceFileLoader(
    "wifi", str(Path(__file__).resolve().parents[1] / "scripts/prepare-wifi")
)
spec = importlib.util.spec_from_loader(loader.name, loader)
wifi = importlib.util.module_from_spec(spec)
loader.exec_module(wifi)


class WifiTest(unittest.TestCase):
    def test_private_boot_profile(self):
        ssid = b"Home lab"
        password = b"sample for test only"
        psk = hashlib.pbkdf2_hmac("sha1", password, ssid, 4096, 32).hex()
        with tempfile.TemporaryDirectory() as temp, \
             patch.object(Path, "home", return_value=Path(temp)), \
             patch.object(wifi, "read_field", side_effect=[ssid, b"wpa-psk", password]), \
             patch.object(sys, "argv", ["prepare-wifi", "saved-name"]), \
             patch.object(subprocess, "run", wraps=subprocess.run) as run:
            wifi.main()
            archive = Path(temp) / ".local/share/mobile-linux/private/wifi-overlay.tar"
            self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
            self.assertEqual(archive.parent.stat().st_mode & 0o777, 0o700)
            self.assertNotIn(password, archive.read_bytes())
            for call in run.call_args_list:
                argv = repr(call.args[0])
                self.assertIn("--offline", argv)
                self.assertNotIn(password.decode(), argv)
                self.assertNotIn(psk, argv)
            with tarfile.open(archive) as tar:
                profile = tar.getmember("etc/NetworkManager/system-connections/a2core.nmconnection")
                self.assertEqual((profile.mode, profile.uid, profile.gid), (0o600, 0, 0))
                conf = configparser.ConfigParser(interpolation=None)
                conf.read_string(tar.extractfile(profile).read().decode())
                self.assertEqual(conf["wifi"]["ssid"], ssid.decode())
                self.assertEqual(conf["wifi"]["band"], "bg")
                self.assertEqual(conf["wifi-security"]["psk"], psk)
                self.assertTrue(conf.getboolean("connection", "autoconnect", fallback=True))
                self.assertEqual(conf["connection"]["autoconnect-retries"], "0")
                self.assertEqual(conf["connection"]["mdns"], "2")
                self.assertNotIn("interface-name", conf["connection"])
                self.assertEqual(conf["ipv4"]["method"], "auto")
                for service in ("NetworkManager", "wpa_supplicant"):
                    unit = service + ".service"
                    link = tar.getmember("etc/systemd/system/multi-user.target.wants/" + unit)
                    self.assertTrue(link.issym())
                    self.assertEqual(link.linkname, "../../../../usr/lib/systemd/system/" + unit)

    def test_refuse_unusable_profiles(self):
        for fields in ([b"test", b"sae"], [b"test", b"wpa-psk", b""],
                       [b"test", b"wpa-psk", b"<hidden>"]):
            with patch.object(wifi, "read_field", side_effect=fields), self.assertRaises(SystemExit):
                wifi.build_profile("test")


if __name__ == "__main__":
    unittest.main()
