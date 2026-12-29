"""Read-only console telemetry. No listeners, journal content or request input."""
from collections import deque
import hashlib
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess as sp
import time

RUN = Path('/run/a2core-status')
GAUGE = Path('/sys/class/power_supply/s2mu005-fg')
CHARGER = Path('/sys/class/power_supply/a2core-charger')
IFACE = 'wlan0'
UNITS = ('a2core-console', 'a2core-terminal', 'sshd', 'a2core-firewall', 'NetworkManager',
         'a2core-wifi', 'systemd-resolved', 'systemd-timesyncd', 'a2core-battery',
         'a2core-charger', 'a2core-screen', 'a2core-identity', 'a2core-status')


def read(path):
    try:
        return Path(path).read_text().strip()
    except (OSError, UnicodeError):
        return ''


def number(path, low=0, high=2**63-1):
    try:
        n = int(read(path))
        return n if low <= n <= high else None
    except ValueError:
        return None


def cached(path):
    try:
        data = json.loads(read(path))
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def output(*args):
    try:
        return sp.check_output(args, text=True, timeout=5, stderr=sp.DEVNULL).strip()
    except (OSError, UnicodeError, sp.SubprocessError):
        return ''


def memory():
    fields = {line.split(':')[0]: int(line.split()[1])*1024
              for line in read('/proc/meminfo').splitlines()
              if line.startswith(('MemTotal:', 'MemAvailable:'))}
    if fields.get('MemTotal') and 'MemAvailable' in fields:
        return dict(total=fields['MemTotal'], used=fields['MemTotal']-fields['MemAvailable'])


def disk(path):
    try:
        fs = os.statvfs(path)
        return dict(total=fs.f_blocks*fs.f_frsize, used=(fs.f_blocks-fs.f_bfree)*fs.f_frsize,
                    free=fs.f_bavail*fs.f_frsize)
    except OSError:
        return None


def cpu():
    rows = read('/proc/stat').splitlines()
    values = list(map(int, rows[0].split()[1:9])) if rows else []
    if len(values) >= 5:
        return sum(values), values[3]+values[4]


def utilization(prev, now):
    if prev and now and now[0] > prev[0]:
        busy = 100 - 100*(now[1]-prev[1])/(now[0]-prev[0])
        return round(max(0, min(100, busy)), 1)


def cpu_temperature():
    # On the SM-A260F zone 0 is the battery gauge. Leave CPU temperature
    # blank unless the kernel explicitly identifies a CPU thermal zone.
    for zone in Path('/sys/class/thermal').glob('thermal_zone*'):
        if read(zone/'type').lower().startswith('cpu'):
            return number(zone/'temp', -40000, 125000)
    return None


def battery():
    return dict(percent=number(GAUGE/'capacity', 0, 100), temp=number(GAUGE/'temp', -400, 900),
                current=number(GAUGE/'current_now', -5000000, 5000000),
                voltage=number(GAUGE/'voltage_now'), online=number(CHARGER/'online', 0, 1),
                paused='[inhibit-charge]' in read(CHARGER/'charge_behaviour'),
                start=number(CHARGER/'charge_control_start_threshold', 0, 100),
                stop=number(CHARGER/'charge_control_end_threshold', 0, 100),
                alert=read('/run/a2core-battery/status').split(' ')[0] or None)


def services():
    units = [name+'.service' for name in UNITS]
    raw = output('systemctl', 'show', '-p',
                 'Id,ActiveState,SubState,ActiveEnterTimestampMonotonic,NRestarts', *units)
    groups = {}
    for block in raw.split('\n\n'):
        props = dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
        if props.get('Id') in units:
            groups[props['Id']] = props
    result = []
    for unit in units:
        props = groups.get(unit, {})
        since = int(props.get('ActiveEnterTimestampMonotonic') or 0)
        result.append(dict(name=unit[:-8], state=props.get('ActiveState','unknown'),
                           detail=props.get('SubState'), restarts=int(props.get('NRestarts') or 0),
                           age=int(time.monotonic()-since/1e6) if since and props.get('ActiveState') == 'active' else None))
    return result


def network():
    # Only the saved station profile. Never query the hotspot name or passwords.
    fields = output('nmcli','-e','no','-g','GENERAL.CONNECTION,IP4.ADDRESS',
                    'dev','show',IFACE).splitlines()
    if len(fields) < 2 or fields[0] != 'a2core-wifi':
        return dict(ssid=None, ip=None)
    ssid = output('nmcli','-e','no','-g','802-11-wireless.ssid','con','show','a2core-wifi')
    return dict(ssid=ssid or None, ip=fields[1].split('/')[0])


def certificate():
    path = '/etc/a2core-console/server.crt'
    try:
        der = ssl.PEM_cert_to_DER_cert(read(path))
        end = output('openssl','x509','-noout','-enddate','-in',path).split('=',1)[1]
        return dict(expires=int(ssl.cert_time_to_seconds(end)), sha256=hashlib.sha256(der).hexdigest().upper())
    except (ValueError, IndexError, OSError):
        return None


def boot():
    release = number('/etc/a2core-release', 1)
    slot = next((s[8:] for s in read('/proc/cmdline').split() if s in ('a2.slot=a','a2.slot=b')),None)
    record = cached('/run/a2core-boot.json') or {}
    if not slot or record.get('running') != slot or record.get('version') != release:
        record = {}
    return dict(slot=slot, release=release, highest=record.get('highest'), entries=record.get('entries'))


def publish(data):
    tmp = RUN/'status.tmp'
    tmp.write_text(json.dumps(data, separators=(',',':'), allow_nan=False))
    tmp.replace(RUN/'status.json')


def main():
    history, changes = deque(maxlen=61), deque(maxlen=24)
    previous = cpu()
    last, last_boot = {}, None
    slow = {}
    time.sleep(1)
    while True:
        start = time.monotonic()
        now = cpu()
        usage = utilization(previous, now)
        previous = now
        mem = memory()
        battery_info = battery()
        units = services()
        for unit in units:
            name, state = unit['name'], unit['state']
            if name in last and state != last[name] and state != 'unknown':
                changes.appendleft(dict(name=name, state=state, time=int(time.time())))
            if state != 'unknown':
                last[name] = state
        layout = boot()
        # Recheck certificates and filesystems every minute and after a release change.
        fingerprint = read('/etc/a2core-console/fingerprint')
        if last_boot != layout or start >= slow.get('next', 0) or slow.get('fingerprint') != fingerprint:
            slow = dict(next=start+60, cert=certificate(), fingerprint=fingerprint, root=disk('/'),
                        state=disk('/state') if layout['slot'] and os.path.ismount('/state') else None)
            last_boot = layout
        zone = str(Path('/etc/localtime').resolve()).removeprefix('/usr/share/zoneinfo/')
        wifi = network()
        stamp = int(time.time())
        history.append([stamp, usage, mem['used'] if mem else None, battery_info['percent']])
        publish(dict(sample=stamp, hostname=socket.gethostname(), kernel=os.uname().release,
                     zone=zone if not zone.startswith('/') else None,
                     synced=Path('/run/systemd/timesync/synchronized').exists(),
                     uptime=int(float(read('/proc/uptime').split()[0])), cores=os.cpu_count(),
                     cpu=usage, load=os.getloadavg()[0], cpuTemp=cpu_temperature(),
                     memory=mem, root=slow['root'], state=slow['state'], network=wifi, battery=battery_info,
                     history=list(history), services=units, changes=list(changes),
                     security=cached('/run/a2core-checks.json'), cert=slow['cert'], boot=layout))
        time.sleep(max(1, 10-(time.monotonic()-start)))


if __name__ == '__main__':
    main()
