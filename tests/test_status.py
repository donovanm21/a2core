import json
from pathlib import Path
import runpy
import tempfile
from unittest import TestCase
from unittest.mock import Mock, patch

status = runpy.run_path(str(Path(__file__).resolve().parents[1]/'generic/status.py'))


class Status(TestCase):
    def test_cpu_samples(self):
        use = status['utilization']
        self.assertIsNone(use(None, (6, 4)))
        self.assertIsNone(use((4, 3), (4, 3)))
        self.assertEqual(use((4, 3), (8, 6)), 25)
        self.assertEqual(use((4, 3), (8, 2)), 100)

    def test_hotspot_and_offline(self):
        fn = status['network']
        for answer in ('a2core-setup\n10.42.0.1/24', '', '--'):
            call = Mock(return_value=answer)
            with patch.dict(fn.__globals__, output=call):
                self.assertEqual(fn(), dict(ip=None, ssid=None))
            call.assert_called_once()

    def test_station_profile(self):
        fn = status['network']
        call = Mock(side_effect=['a2core-wifi\n192.0.2.1/24', '<station>'])
        with patch.dict(fn.__globals__, output=call):
            self.assertEqual(fn(), dict(ip='192.0.2.1', ssid='<station>'))
        self.assertIn('802-11-wireless.ssid', call.call_args.args)

    def test_battery_thermal_zone_is_not_a_cpu(self):
        fn = status['cpu_temperature']
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            zone = base/'thermal_zone0'
            zone.mkdir()
            (zone/'temp').write_text('25700')
            (zone/'type').write_text('s2mu005-fg')
            with patch.dict(fn.__globals__, Path=lambda p:base if p=='/sys/class/thermal' else Path(p)):
                self.assertIsNone(fn())
                (zone/'type').write_text('cpu-thermal')
                self.assertEqual(fn(),25700)

    def test_absent_gauge_and_invalid_values(self):
        fn = status['battery']
        with patch.dict(fn.__globals__, read=lambda p: '999' if Path(p).name == 'capacity' else ''):
            data = fn()
            for key in ('percent','current','online','stop','temp','alert'):
                self.assertIsNone(data[key])

    def test_boot_snapshot_must_match(self):
        fn = status['boot']
        record = dict(running='b', version=5, highest=5, entries={'b':dict(version=5,left=1)})
        files = {'/etc/a2core-release':'5', '/run/a2core-boot.json':json.dumps(record)}
        with patch.dict(fn.__globals__, read=lambda p: files.get(p, '')):
            self.assertIsNone(fn()['slot'])
            files['/proc/cmdline'] = 'rw a2.slot=a'
            self.assertIsNone(fn()['entries'])
            files['/proc/cmdline'] = 'rw a2.slot=b'
            self.assertEqual(fn()['entries'], record['entries'])
            files['/etc/a2core-release'] = '3'
            self.assertIsNone(fn()['entries'])

    def test_publish_atomic(self):
        fn = status['publish']
        with tempfile.TemporaryDirectory() as tmp, patch.dict(fn.__globals__, RUN=Path(tmp)):
            fn({'n':1})
            with self.assertRaises(ValueError):
                fn({'n':float('nan')})
            self.assertEqual(json.loads((Path(tmp)/'status.json').read_text()), {'n':1})
