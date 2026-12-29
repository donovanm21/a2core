"""A2 Core fuel gauge watchdog. No writes to the charger or the fuel gauge."""
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import time

GAUGE = Path('/sys/class/power_supply/s2mu005-fg')
STATUS = Path('/run/a2core-battery/status')
INTERVAL = 5


@dataclass(frozen=True)
class Limits:
    low: int = 15
    critical: int = 5
    warm: int = 40
    hot: int = 45

    @classmethod
    def configured(cls):
        defaults = cls()
        try:
            limits = cls(*(int(os.environ.get(k.upper(), v)) for k, v in vars(defaults).items()))
            if (1 <= limits.critical < limits.low <= 50 and
                    25 <= limits.warm < limits.hot <= 55):
                return limits
        except ValueError:
            pass
        print('Invalid battery policy. Using built-in thresholds.', flush=True)
        return defaults


def reading(name, lo, hi):
    try:
        value = int((GAUGE/name).read_text())
        if lo <= value <= hi:
            return value
    except (OSError, ValueError):
        pass
    return None


class Monitor:
    def __init__(self, limits):
        self.limits = limits
        self.since = {}
        self.last = None

    def update(self, now, capacity, temp, current):
        # A suspend or delayed sample is not evidence of continuous exposure.
        if self.last is not None and now - self.last > 2 * INTERVAL:
            self.since.clear()
        self.last = now
        cfg = self.limits
        # Raw sign on the pinned 6.15 S2MU005 driver. Negative means net charge.
        charging = current is not None and current < -20000
        conditions = {
            'heat': temp is not None and temp >= 10 * cfg.hot,
            'empty': capacity is not None and capacity <= cfg.critical and
                     current is not None and not charging,
        }
        for key, active in conditions.items():
            if active:
                self.since.setdefault(key, now)
            else:
                self.since.pop(key, None)
        if self.since:
            # A second alarm must never postpone an earlier shutdown.
            due, reason = min((start + (30 if k == 'heat' else 60), k)
                              for k, start in self.since.items())
            return reason, due
        if temp is not None and temp >= cfg.warm * 10:
            return 'warm', None
        if None in (capacity, temp, current):
            return 'sensor', None
        if capacity <= cfg.low:
            return 'charging' if charging else 'low', None
        return 'normal', None


def main():
    monitor = Monitor(Limits.configured())
    previous = None
    retry = 0
    while True:
        cap = reading('capacity', 0, 100)
        temp = reading('temp', -400, 1000)
        current = reading('current_now', -8000000, 8000000)
        now = time.monotonic()
        state, due = monitor.update(now, cap, temp, current)
        if state != previous:
            print(f'Battery {state}: capacity={cap}% temp={temp} deci-C current={current} uA',
                  flush=True)
            previous = state
        # This public runtime file contains only the state and monotonic deadline.
        tmp = STATUS.with_suffix('.new')
        try:
            tmp.write_text(f'{state} {int(due or 0)}\n')
            tmp.replace(STATUS)
        except OSError as exc:
            print(f'Cannot update dashboard: {exc}', flush=True)
        if due is not None and now >= due and now >= retry:
            print(f'Requesting orderly poweroff for battery condition: {state}', flush=True)
            retry = now + 30
            subprocess.run(['/usr/bin/systemctl', '--no-block', 'poweroff'], check=False)
        time.sleep(INTERVAL)


if __name__ == '__main__':
    main()
