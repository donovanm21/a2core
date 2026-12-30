#!/usr/bin/env python3
"""Supervise one opt-in release 11 USB hold, followed by a normal recharge."""
import csv
from dataclasses import astuple, dataclass
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

MODULE = 'a2core_fg_cycle'
PARAMS = Path('/sys/module') / MODULE / 'parameters'
GAUGE = Path('/sys/class/power_supply/s2mu005-fg')
CHARGER = GAUGE.parent / 'a2core-charger'
STATE = Path('/state/fg-fallback-r11')
# Exit codes exported by cycle.h. Only the planned voltage return passes.
RESUME_SOC, TIME_LIMIT, OUT_OF_RANGE, VOLTAGE_FALLBACK = 1, 2, 8, 9
OBSERVE = (RESUME_SOC, TIME_LIMIT, OUT_OF_RANGE, VOLTAGE_FALLBACK)


def read(path):
    return path.read_text().strip()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def utc():
    return time.strftime('%FT%TZ', time.gmtime())


def event(message):
    print(utc(), message, flush=True)


@dataclass(frozen=True)
class Sample:
    pct: int
    uV: int
    uA: int
    deciC: int
    usb: int
    status: str
    held: bool
    watchdog: str
    mode: int
    raw: int
    owned: int
    reason: int
    initial: int

    @property
    def paused(self):
        return self.held and self.status == 'Not charging' and self.uA > 0

    @property
    def charging(self):
        return not self.held and self.status == 'Charging' and self.uA < 0


def sample():
    return Sample(*(int(read(GAUGE / f)) for f in
                    ('capacity', 'voltage_now', 'current_now', 'temp')),
                  int(read(CHARGER / 'online')), read(CHARGER / 'status'),
                  '[inhibit-charge]' in read(CHARGER / 'charge_behaviour'),
                  read(Path('/run/a2core-battery/status')).split()[0],
                  *map(int, read(PARAMS / 'sample').split()))


class Cycle:
    def __init__(self, now):
        self.phase = 'waiting'
        self.until = now + 4 * 3600
        self.stable = 0
        self.last = now
        self.seen80 = False
        self.seen79 = False
        self.seen_current = False
        self.restored_reason = None

    def step(self, s, now):
        require(now < self.until and 0 <= now - self.last < 25, 'timeout or sampling gap')
        self.last = now
        # A partly charged phone may log the initial top-up. Keep the tighter
        # range throughout the actual discharge and subsequent recharge.
        minimum = 50 if self.phase == 'waiting' and s.charging else 76
        require(s.usb == 1 and s.watchdog == 'normal' and 100 <= s.deciC < 380
                and 3800000 <= s.uV <= 4350000 and -750000 <= s.uA <= 500000
                and minimum <= s.pct <= 100 and 0 <= s.raw <= 16384
                and abs(s.raw * 100 // 16384 - s.pct) <= 1, 'unsafe telemetry')
        if self.phase in ('waiting', 'settle'):
            require((s.mode, s.owned, s.reason) == (255, 0, 0), 'unexpected initial mode')
            if self.phase == 'waiting':
                if s.pct != 98 or not s.paused:
                    return
                self.phase = 'settle'
                self.until = now + 600
                self.since = now
            require(s.paused and 96 <= s.pct <= 98, 'hold interrupted')
            self.stable += 1
            if s.pct == 96:
                require(self.stable >= 4 and now - self.since >= 6
                        and 4080000 < s.uV <= 4200000, 'unstable start')
                self.phase = 'current'
                self.until = now + 3600 + 10
                return 'start'
        elif self.phase == 'current':
            if s.pct == 80 and s.paused:
                self.seen80 = True
            self.seen79 |= s.pct == 79 or s.raw * 100 // 16384 == 79
            if s.owned:
                require(s.mode == 16 and s.reason == 0 and s.initial * 100 // 16384 == 96
                        and 79 <= s.pct <= 97 and (s.paused or s.pct == 79),
                        'lost current mode or charger hold')
                self.seen_current = True
                return 'tick'
            require(self.seen_current and s.mode == 255 and s.owned == 0
                    and s.reason in OBSERVE, 'unexpected restoration')
            self.restored_reason = s.reason
            self.phase = 'restored'
            self.until = now + 3 * 3600
        if self.phase in ('restored', 'recharge'):
            require((s.mode, s.owned, s.reason) == (255, 0, self.restored_reason),
                    'restoration lost')
            if self.phase == 'restored':
                self.seen79 |= s.pct == 79 or s.raw * 100 // 16384 == 79
                self.seen80 |= s.pct == 80 and s.paused
                if self.seen79 or s.pct < 80:
                    self.until = min(self.until, now + 120)
                if s.charging:
                    require(self.seen80 and self.seen79, 'missing 80/79 transition')
                    self.phase = 'recharge'
                    self.until = now + 3 * 3600
                    self.resume_pct = s.pct
                else:
                    require(s.paused or s.pct <= 79, 'lost hold before resume')
            elif s.paused:
                require(s.pct == 98 and self.resume_pct < 98, 'incomplete recharge')
                self.phase = 'complete' if s.reason == VOLTAGE_FALLBACK else 'missed'


def verify():
    require(read(Path('/etc/a2core-release')) == '11'
            and read(Path('/etc/a2core-target')) == 'sm-a260f'
            and os.uname().release == '6.18.71-a2core-server', 'wrong build')
    require(os.path.ismount('/state'), 'missing state partition')
    require([read(CHARGER / f'charge_control_{key}_threshold') for key in
             ('start', 'end')] == ['80', '98'], 'unexpected charge limits')
    require(not Path('/sys/module/a2core_fg_trial').exists(), 'another test is loaded')


def control(command):
    (PARAMS / 'control').write_text(command + '\n')


def cleanup():
    if not Path('loaded').exists() or not PARAMS.exists():
        return
    control('stop')
    for _ in range(10):
        result = read(PARAMS / 'sample')
        mode, _, owned, _, _ = map(int, result.split())
        if mode == 255 and not owned:
            event('Verified voltage mode before unload ' + result)
            subprocess.run(['/usr/sbin/rmmod', MODULE], check=True)
            require(not PARAMS.exists(), 'module still present')
            event('Module unloaded')
            return
        time.sleep(1)
    raise RuntimeError('URGENT restoration unconfirmed. Kernel guard retained.')


def run(out):
    verify()
    require(not PARAMS.exists() and not Path('loaded').exists(), 'already attempted')
    subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], check=True)
    subprocess.run(['/usr/sbin/insmod', MODULE + '.ko'], check=True)
    Path('loaded').touch(exist_ok=False)
    writer = csv.writer(out)
    writer.writerow(['utc', 'seconds', 'phase', *Sample.__annotations__])
    state = Cycle(time.monotonic())
    synced = 0
    event('Waiting for natural 98% USB hold')
    while True:
        now = time.monotonic()
        s = sample()
        previous = state.phase
        writer.writerow([utc(), round(now, 3), previous, *astuple(s)])
        action = state.step(s, now)
        if previous != state.phase or now - synced >= 30:
            out.flush()
            os.fsync(out.fileno())
            synced = now
            verify()
        if previous != state.phase:
            event(f'{previous} -> {state.phase} at {s.pct}% mode={s.mode} reason={s.reason}')
        require(state.phase != 'missed',
                f'recharge observed without voltage fallback, reason {state.restored_reason}')
        if state.phase == 'complete':
            return
        if action == 'start':
            control(action)
            continue
        if action == 'tick':
            try:
                control(action)
            except OSError:
                # The guard may restore between sampling and the heartbeat.
                mode, _, owned, reason, _ = map(int, read(PARAMS / 'sample').split())
                if mode != 255 or owned or reason not in OBSERVE:
                    raise
                continue
        time.sleep(1 if s.pct in (79, 80) or s.pct >= 96 or state.phase == 'current' else 5)


def stop(*_):
    raise SystemExit('Stopping cycle')


if __name__ == '__main__':
    if sys.argv[1:] == ['cleanup']:
        cleanup()
    elif sys.argv[1:] == ['run']:
        signal.signal(signal.SIGTERM, stop)
        with (STATE / 'data.csv').open('x', buffering=1) as output:
            try:
                run(output)
            finally:
                try:
                    cleanup()
                finally:
                    output.flush()
                    os.fsync(output.fileno())
    else:
        raise SystemExit('Specify run or cleanup')
