#!/usr/bin/python3 -IB
"""One guarded measurement window per fresh, verified USB charge hold."""
from dataclasses import dataclass
from pathlib import Path
import signal
import subprocess
import time

MODULE = 'a2core_fg_cycle'
PARAMS = Path('/sys/module') / MODULE / 'parameters'
CHARGER = Path('/sys/class/power_supply/a2core-charger')
GAUGE = CHARGER.parent / 's2mu005-fg'
WATCHDOG = Path('/run/a2core-battery/status')
FALLBACK = 9  # VOLTAGE_FALLBACK in cycle.h


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def read(path):
    return path.read_text().strip()


@dataclass(frozen=True)
class Power:
    pct: int
    uv: int
    ua: int
    temp: int
    usb: bool
    status: str
    held: bool
    normal: bool

    @property
    def safe(self):
        return (self.usb and self.normal and 100 <= self.temp < 380
                and 3800000 <= self.uv <= 4350000 and 0 <= self.pct <= 100)

    @property
    def charging(self):
        return self.safe and not self.held and self.status == 'Charging' and self.ua < 0

    @property
    def paused(self):
        return self.safe and self.held and self.status == 'Not charging' and 0 < self.ua <= 500000


def power():
    return Power(*(int(read(GAUGE / f)) for f in ('capacity', 'voltage_now', 'current_now', 'temp')),
                 read(CHARGER / 'online') == '1', read(CHARGER / 'status'),
                 '[inhibit-charge]' in read(CHARGER / 'charge_behaviour'),
                 read(WATCHDOG).split()[0] == 'normal')


class Hold:
    """Require a fresh charge before each 98 -> 96 crossing, including at boot."""
    def __init__(self):
        self.last_charge = None
        self.since = None
        self.last = None
        self.count = 0

    def ready(self, s, now):
        if not s.safe or (self.last is not None and now - self.last > 10):
            self.last_charge = self.since = None
        self.last = now
        if s.charging:
            self.since = None
            self.last_charge = now
        elif self.since is None:
            if (s.paused and s.pct == 98 and self.last_charge is not None
                    and now - self.last_charge <= 15):
                self.last_charge = None
                self.since = now
                self.count = 1
        elif not s.paused or not 96 <= s.pct <= 98 or now - self.since > 600:
            self.since = None
        else:
            self.count += 1
            if s.pct == 96:
                elapsed = now - self.since
                self.since = None
                return self.count >= 4 and elapsed >= 6 and 4080000 < s.uv <= 4200000
        return False


def sample():
    return tuple(map(int, read(PARAMS / 'sample').split()))


def command(value):
    (PARAMS / 'control').write_text(value + '\n')


def finish():
    command('stop')
    for _ in range(10):
        mode, _, owned, reason, _ = sample()
        if mode == 255 and owned == 0:
            subprocess.run(['/usr/sbin/rmmod', MODULE], check=True)
            print(f'Voltage mode verified, module unloaded, reason={reason}', flush=True)
            return
        time.sleep(1)
    raise RuntimeError('Restoration unconfirmed, leaving the pinned kernel guard running')


def window():
    require(not PARAMS.exists(), 'Gauge already in use')
    require([read(CHARGER / f'charge_control_{key}_threshold') for key in
             ('start', 'end')] == ['80', '98'], 'Unexpected charger limits')
    subprocess.run(['/usr/sbin/insmod', str(Path(__file__).with_name(MODULE + '.ko'))], check=True)
    try:
        s = power()
        require(s.paused and s.pct == 96 and 4080000 < s.uv <= 4200000, 'Lost entry conditions')
        command('start')
        while True:
            mode, raw, owned, reason, initial = sample()
            if not owned:
                require(mode == 255 and reason == FALLBACK, f'Unexpected gauge exit {reason}')
                return
            require(mode == 16 and reason == 0 and initial * 100 // 16384 == 96
                    and 0 <= raw <= 16384 and power().paused, 'Lost discharge conditions')
            try:
                command('tick')
            except OSError:
                # Restoration can race a heartbeat. Never repeat a rejected command.
                mode, _, owned, reason, _ = sample()
                if mode != 255 or owned or reason != FALLBACK:
                    raise
                continue
            time.sleep(1)
    finally:
        finish()


def stop(*_):
    raise SystemExit(0)


def main():
    signal.signal(signal.SIGTERM, stop)
    require(read(Path('/etc/a2core-target')) == 'sm-a260f', 'Unexpected board')
    for _ in range(30):
        if WATCHDOG.exists():
            break
        time.sleep(1)
    hold = Hold()
    while True:
        s = power()
        if hold.ready(s, time.monotonic()):
            window()
        time.sleep(1 if s.pct >= 95 else 5)


if __name__ == '__main__':
    main()
