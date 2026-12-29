"""Offline S2MU005 snapshot decoder tests."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'kernel/gauge'))
import check_profile as fg
import baseline


class GaugeTest(unittest.TestCase):
    def setUp(self):
        self.data = ''.join(f'{addr:02x}=0000\n' for addr in fg.WORDS)
        self.data += '92=' + '00'*56 + '\nca=' + '00'*54 + '\n'
        self.regs = fg.snapshot(self.data)
        self.cells = [0]*805
        for i in range(5):
            self.cells[161*i+110:161*i+116] = [0x28, 0xa0+i, 10, 40, 0, 8]
        self.regs.update({0x0e: 0xa0, 0x0f: 0x28, 0x10: 40, 0x11: 10, 0x45: 0x48})

    def test_profile_and_ignored_bits(self):
        for addr in fg.SKIP:
            self.regs[addr] = 99
        self.assertEqual(fg.match(self.regs, self.cells), [0])
        self.regs[0x0e] += 3
        self.assertEqual(fg.match(self.regs, self.cells), [3])

    def test_mismatch(self):
        for addr in (0x92, 0xe9, 0xea, 0xff, 0x44, 0x45, 0x11):
            self.assertEqual(fg.match(self.regs | {addr: 123}, self.cells), [])

    def test_invalid_input(self):
        for data in (self.data[:-3], self.data+'08=1111\n', ''):
            with self.assertRaises(ValueError):
                fg.snapshot(data)
        with self.assertRaises(ValueError):
            fg.match(self.regs, self.cells[:-1])


class BaselineTest(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(usb='1', status='Not charging', mode='auto [inhibit-charge]',
                          watchdog='normal', uptime_s=str(i*30), utc=str(i),
                          pct=str(max(90, 98-i)), uA='120000') for i in range(23)]

    def test_integral_from_crossing(self):
        self.assertEqual(list(baseline.windows(self.rows)), [('2', 600, 6, 20.0)])

    def test_incomplete_or_interrupted(self):
        self.assertFalse(list(baseline.windows(self.rows[:-1])))
        for edit in (dict(usb='0'), dict(watchdog='heat'), dict(uA='-5000'),
                     dict(uptime_s='1'), dict(mode='[auto] inhibit-charge')):
            rows = self.rows.copy()
            rows[10] = rows[10] | edit
            self.assertFalse(list(baseline.windows(rows)))


if __name__ == '__main__':
    unittest.main()
