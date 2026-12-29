"""Drive the real loop with fake gauge files, clock and poweroff command."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'generic'))
import battery


class BatteryTest(unittest.TestCase):
    def setUp(self):
        self.monitor = battery.Monitor(battery.Limits())

    def sample(self, now, cap=50, temp=260, current=80000):
        return self.monitor.update(now, cap, temp, current)

    def test_warning_boundaries(self):
        self.assertEqual(self.sample(0, 16, 399), ('normal', None))
        self.assertEqual(self.sample(5, 15), ('low', None))
        self.assertEqual(self.sample(10, 15, 400), ('warm', None))
        self.assertEqual(self.sample(15, 5), ('empty', 75))
        self.assertEqual(self.sample(20, 5, current=-80000), ('charging', None))
        self.assertEqual(self.sample(25, 5, current=0), ('empty', 85))
        self.assertEqual(self.sample(30, 6), ('low', None))

    def test_missing_data_never_counts_as_low_or_hot(self):
        for now in range(0, 100, 5):
            self.assertEqual(self.sample(now, None, None, None), ('sensor', None))
        self.assertEqual(self.sample(100, 0, 250, None), ('sensor', None))
        self.assertEqual(self.sample(105, None, 450, None), ('heat', 135))
        self.assertEqual(self.sample(110, 90, 390), ('normal', None))
        self.assertEqual(self.sample(115, 90, 460, -30000), ('heat', 145))
        self.assertEqual(self.sample(150, 90, 460), ('heat', 180))

    def test_concurrent_alarms(self):
        for now in range(0, 40, 5):
            self.sample(now, 4)
        self.assertEqual(self.sample(40, 4, 500), ('empty', 60))
        self.assertEqual(self.sample(45, 7, 500), ('heat', 70))

    def test_configuration(self):
        with patch.dict(os.environ, {'LOW':'20','CRITICAL':'7','WARM':'38','HOT':'43'}):
            self.assertEqual(battery.Limits.configured(), battery.Limits(20,7,38,43))
        with patch.dict(os.environ, {'LOW':'1','CRITICAL':'100'}):
            self.assertEqual(battery.Limits.configured(), battery.Limits())

    def test_real_loop(self):
        for cap, temp, current, shutdown in [(5,260,100000,60),(98,450,-70000,30),
                                             (4,300,-70000,None),(101,9999,0,None)]:
            with self.subTest(cap=cap), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                for f,v in [('capacity',cap),('temp',temp),('current_now',current)]:
                    (root/f).write_text(str(v))
                calls=[]
                samples=iter(range(0,81,5))
                def read_clock():
                    self.ts = next(samples)
                    return self.ts

                with patch.object(battery,'GAUGE',root), patch.object(battery,'STATUS',root/'status'), \
                     patch.object(battery.time,'monotonic',side_effect=read_clock), \
                     patch.object(battery.time,'sleep'), patch.object(battery.subprocess,'run') as run:
                    run.side_effect=lambda cmd,**kwargs: calls.append((self.ts,cmd))
                    with self.assertRaises(StopIteration):
                        battery.main()
                # A still-running system retries after 30 seconds.
                expected = [] if shutdown is None else list(range(shutdown,81,30))
                self.assertEqual(calls, [(t,['/usr/bin/systemctl','--no-block','poweroff'])
                                         for t in expected])


if __name__ == '__main__':
    unittest.main()
