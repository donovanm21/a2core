"""Simulate repeated holds and faults without touching the power supplies."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'kernel/gauge'))
import automatic as fg

HOLD = fg.Power(98, 4260000, 110000, 257, True, 'Not charging', True, True)
CHARGE = replace(HOLD, pct=97, status='Charging', ua=-300000, held=False)
ENTRY = replace(HOLD, pct=96, uv=4140000)


class HoldTest(unittest.TestCase):
    def test_three_cycles(self):
        hold = fg.Hold()
        for i in range(3):
            trace = [CHARGE, HOLD, HOLD, replace(HOLD, pct=97), ENTRY, ENTRY, ENTRY,
                     replace(HOLD, pct=95), ENTRY, HOLD, ENTRY]
            starts = [n for n, s in enumerate(trace) if hold.ready(s, i*120 + 4*n)]
            self.assertEqual(starts, [4])

    def test_skip_unsafe_or_interrupted_entry(self):
        for field, value in [('normal', False), ('usb', False), ('temp', 380),
                             ('ua', 0), ('ua', -100), ('ua', 500001), ('uv', 4080000),
                             ('uv', 4200001), ('held', False), ('pct', 95)]:
            with self.subTest(field=field):
                h = fg.Hold()
                for i, s in enumerate((CHARGE, HOLD, HOLD, replace(ENTRY, **{field: value}), ENTRY)):
                    self.assertFalse(h.ready(s, i*5))

    def test_no_inherited_hold_or_stale_observations(self):
        for samples in [[(HOLD, 1), (HOLD, 5), (ENTRY, 10)],
                        [(CHARGE, 0), (HOLD, 1), (HOLD, 2), (ENTRY, 3)],
                        [(CHARGE, 0), (HOLD, 1), (HOLD, 5), (ENTRY, 20)],
                        [(CHARGE, 0), (replace(HOLD, usb=False), 1),
                         (HOLD, 2), (HOLD, 5), (ENTRY, 10)]]:
            h = fg.Hold()
            self.assertFalse(any(h.ready(s, t) for s, t in samples))

    @patch('automatic.time.sleep')
    @patch('automatic.subprocess.run')
    @patch('automatic.read', side_effect=['80', '98'] * 3)
    @patch('automatic.power', return_value=ENTRY)
    @patch('automatic.command')
    @patch('automatic.sample')
    @patch('automatic.PARAMS')
    def test_three_windows(self, params, sample, cmd, power, read, run, sleep):
        params.exists.return_value = False
        active = (16, 15890, 1, 0, 15890)
        done = (255, 15700, 0, 9, 15890)
        sample.side_effect = [active, done, done] * 3
        for _ in range(3):
            fg.window()
        self.assertEqual(cmd.call_args_list, [call('start'), call('tick'), call('stop')] * 3)
        self.assertEqual([x.args[0][0] for x in run.call_args_list],
                         ['/usr/sbin/insmod', '/usr/sbin/rmmod'] * 3)

    @patch('automatic.time.sleep')
    @patch('automatic.subprocess.run')
    @patch('automatic.read', side_effect=['80', '98'])
    @patch('automatic.power', return_value=ENTRY)
    @patch('automatic.command')
    @patch('automatic.sample')
    @patch('automatic.PARAMS')
    def test_fault_exits_and_does_not_unload_unverified(self, params, sample, cmd,
                                                          power, read, run, sleep):
        params.exists.return_value = False
        sample.return_value = (16, 15000, 1, 7, 15890)
        with self.assertRaisesRegex(RuntimeError, 'Restoration unconfirmed'):
            fg.window()
        self.assertEqual(run.call_count, 1)
        self.assertEqual(cmd.call_args_list, [call('start'), call('stop')])


if __name__ == '__main__':
    unittest.main()
