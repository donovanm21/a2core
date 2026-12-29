"""Test only a temporary localtime link. No system clock or network changes."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'generic'))
import wifi
import portal


class ZoneTest(unittest.TestCase):
    def test_picker_and_validation(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(wifi, 'LOCALTIME', Path(temp)/'localtime'), \
                patch.object(wifi.sp, 'run') as command:
            self.assertEqual(wifi.current_zone(), 'UTC')
            for name in ['Asia/Tokyo','America/New_York','Europe/London','UTC']:
                wifi.apply_zone(name)
                self.assertEqual(wifi.current_zone(), name)
                html = portal.options(wifi.current_zone())
                self.assertEqual(html.count(b' selected>'), 1)
                self.assertIn(f'value="{name}" selected'.encode(),html)
            command.assert_called_with(['systemctl','try-restart','a2core-screen.service'],check=False)
            for name in ['/etc/passwd','../../UTC','Unknown/City','']:
                with self.assertRaises(ValueError):
                    wifi.apply_zone(name)
            self.assertEqual(wifi.current_zone(), 'UTC')

    def test_daylight_saving(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(wifi,'LOCALTIME',Path(temp)/'localtime'), \
                patch.object(wifi.sp,'run'):
            wifi.apply_zone('America/New_York')
            with wifi.LOCALTIME.open('rb') as stream:
                zone = ZoneInfo.from_file(stream)
            self.assertEqual([datetime(2027,m,1,tzinfo=timezone.utc).astimezone(zone).strftime('%z')
                              for m in (1,7)], ['-0500','-0400'])


if __name__ == '__main__':
    unittest.main()
