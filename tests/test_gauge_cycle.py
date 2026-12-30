"""Synthetic phone telemetry for the one-shot USB cycle."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'kernel/gauge'))
from cycle import Cycle, Sample, VOLTAGE_FALLBACK


def row(pct, **changes):
    base = Sample(pct, 4100000, 112000, 257, 1, 'Not charging', True,
                  'normal', 255, (pct * 16384 + 99) // 100, 0, 0, 0)
    return replace(base, **changes)


def active(pct, **changes):
    return replace(row(pct, mode=16, owned=1, initial=15890), **changes)


def charging(pct):
    return row(pct, status='Charging', held=False, uA=-310000, reason=1)


class CycleTest(unittest.TestCase):
    def start(self):
        state = Cycle(0)
        for i, pct in enumerate([96, 98, 98, 97]):
            self.assertIsNone(state.step(row(pct), 2*i))
        self.assertEqual(state.step(row(96), 8), 'start')
        self.assertEqual(state.step(active(96), 9), 'tick')
        return state

    def test_fallback_and_recharge(self):
        state = self.start()
        self.assertEqual(state.step(active(95, uV=4080078), 10), 'tick')

        def restored(pct):
            return row(pct, uV=4079956, reason=VOLTAGE_FALLBACK)

        self.assertIsNone(state.step(restored(95), 11))
        self.assertEqual(state.phase, 'restored')
        # Allow time for the estimate to settle, including a voltage rebound.
        for i in range(1, 91):
            pct = 95 - i // 6
            self.assertIsNone(state.step(replace(restored(pct), uV=4090000), 11+5*i))
        self.assertTrue(state.seen80)
        state.step(restored(79), 472)
        for pct in range(79, 99):
            self.assertIsNone(state.step(replace(charging(pct), reason=VOLTAGE_FALLBACK),
                                         473+pct-79))
        self.assertEqual(state.phase, 'recharge')
        state.step(row(98, reason=VOLTAGE_FALLBACK), 493)
        self.assertEqual(state.phase, 'complete')

    def test_top_up_and_low_voltage_start(self):
        state = Cycle(0)
        self.assertIsNone(state.step(replace(charging(63), reason=0), 1))
        with self.assertRaises(RuntimeError):
            state.step(row(63), 2)
        for i, pct in enumerate((98, 98, 97)):
            state.step(row(pct), 3+2*i)
        with self.assertRaises(RuntimeError):
            state.step(row(96, uV=4080000), 10)

    def test_stuck_hold_and_mode_change(self):
        state = self.start()
        state.step(row(95, reason=9), 10)
        state.step(row(80, reason=9), 12)
        for now in range(15, 135, 5):
            state.step(row(79, reason=9), now)
        with self.assertRaises(RuntimeError):
            state.step(row(79, reason=9), 135)
        state = self.start()
        state.step(row(95, reason=9), 10)
        with self.assertRaises(RuntimeError):
            state.step(active(94), 12)

    def test_soc_return_does_not_prove_voltage_fallback(self):
        state = self.start()
        for pct in range(95, 79, -1):
            self.assertEqual(state.step(active(pct), 105-pct), 'tick')
        self.assertEqual(state.step(active(79), 26), 'tick')
        state.step(row(79, reason=1), 27)
        self.assertEqual(state.phase, 'restored')
        for pct in range(79, 99):
            self.assertIsNone(state.step(charging(pct), 28+pct-79))
        self.assertEqual(state.phase, 'recharge')
        state.step(row(98, reason=1), 48)
        self.assertEqual(state.phase, 'missed')

    def test_no_restart_on_fast_charger_poll(self):
        state = self.start()
        state.step(row(80, reason=9), 10)
        state.step(replace(charging(79), reason=9), 11)
        self.assertEqual(state.phase, 'recharge')
        self.assertIsNone(state.step(replace(charging(96), reason=9), 12))
        self.assertIsNone(state.step(row(98, reason=9), 13))
        self.assertEqual(state.phase, 'complete')

    def test_faults(self):
        for field, value in [('usb', 0), ('watchdog', 'sensor'), ('deciC', 380),
                             ('mode', 255), ('raw', -1), ('reason', 3),
                             ('held', False), ('uA', -20000), ('uV', 3700000)]:
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                self.start().step(active(95, **{field: value}), 10)
        with self.assertRaises(RuntimeError):
            self.start().step(row(90, reason=7), 10)
        with self.assertRaises(RuntimeError):
            self.start().step(active(95), 35)

    def test_early_return_is_observed_but_never_passes(self):
        for reason in (2, 8):
            state = self.start()
            for i, pct in enumerate((90, 80, 79)):
                self.assertIsNone(state.step(row(pct, reason=reason), 10+i))
            self.assertIsNone(state.step(replace(charging(79), reason=reason), 13))
            self.assertIsNone(state.step(row(98, reason=reason), 14))
            self.assertEqual(state.phase, 'missed')

    def test_return_without_verified_current_mode(self):
        state = Cycle(0)
        for i, pct in enumerate((98, 98, 97, 96)):
            state.step(row(pct), 2*i)
        with self.assertRaises(RuntimeError):
            state.step(row(96, reason=VOLTAGE_FALLBACK), 7)

    def test_missed_start(self):
        for pct in (95, 96):
            state = Cycle(0)
            state.step(row(98), 1)
            with self.assertRaises(RuntimeError):
                state.step(row(pct), 2)

    def test_missing_evidence(self):
        state = self.start()
        with self.assertRaises(RuntimeError):
            state.step(replace(charging(79), reason=9), 10)


if __name__ == '__main__':
    unittest.main()
