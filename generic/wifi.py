"""Manage a single-radio fallback AP without sharing or routing the upstream LAN."""
import grp
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import subprocess as sp
import time

RUN = Path('/run/a2core-wifi')
SYSTEM = Path('/etc/NetworkManager/system-connections')
VOLATILE = Path('/run/NetworkManager/system-connections')
DISPLAY = RUN / 'display'
PROFILE = 'a2core-wifi'
AP = 'a2core-setup'
GRACE = 180
IFACE = 'wlan0'


ZONEINFO = Path('/usr/share/zoneinfo')
LOCALTIME = Path('/etc/localtime')


def zones():
    # The system tzdata package supplies IANA names and daylight-saving rules.
    return {'UTC'} | {row.split('\t')[2] for row in (ZONEINFO/'zone.tab').read_text().splitlines()
                      if row and not row.startswith('#')}


def current_zone():
    if LOCALTIME.is_symlink():
        try:
            name = str(LOCALTIME.resolve().relative_to(ZONEINFO))
            if name in zones():
                return name
        except ValueError:
            pass
    return 'UTC'


def apply_zone(zone):
    # Validate again in the privileged process. Never accept a filesystem path.
    if zone not in zones() or not (ZONEINFO/zone).is_file():
        raise ValueError('Unknown time zone')
    pending = LOCALTIME.with_name('.a2core-localtime')
    pending.unlink(missing_ok=True)
    pending.symlink_to(ZONEINFO/zone)
    pending.replace(LOCALTIME)
    time.tzset()
    sp.run(['systemctl','try-restart','a2core-screen.service'],check=False)


def nm(*args, data=None, strict=True):
    r = sp.run(['nmcli', '-w', '35', *args], input=data, stdout=sp.PIPE, stderr=sp.DEVNULL, timeout=40)
    if strict and r.returncode:
        raise RuntimeError('NetworkManager operation failed: ' + args[0])
    return r.stdout if r.returncode == 0 else b''


def store(path, data, screen=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name('.' + path.name + '.new')
    temp.write_bytes(data)
    if screen:
        os.chown(temp, 0, grp.getgrnam('video').gr_gid)
        temp.chmod(0o640)
    temp.replace(path)


def show(state, name='', password='', fingerprint=''):
    store(DISPLAY, f'{state}\n{name}\n{password}\n{fingerprint}\n'.encode(), True)


def connection():
    data = nm('-g', 'GENERAL.CONNECTION,IP4.ADDRESS', 'device', 'show', IFACE, strict=False)
    fields = data.decode().splitlines()
    if len(fields) >= 2 and '/' in fields[1]:
        return fields[0], fields[1].split('/', 1)[0]
    return '', ''


def active():
    return connection()[0]


def announce(profile_name, address):
    # Some Wi-Fi links deliver announcements but lose incoming queries.
    # Refresh our own IPv4 record halfway through resolved's 120 s lease.
    if profile_name != PROFILE:
        return
    name = socket.gethostname()
    if not re.fullmatch(r'a2core-[0-9a-f]{8}', name):
        return
    try:
        ip = socket.inet_pton(socket.AF_INET, address)
        label = name.encode('ascii')
        owner = bytes([len(label)]) + label + b'\x05local\x00'
        header = struct.pack('!6H', 0, 0x8400, 0, 1, 0, 0)
        record = owner + struct.pack('!HHIH', 1, 0x8001, 120, len(ip)) + ip
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            sender.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sender.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, IFACE.encode()+b'\0')
            sender.bind((address, 5353))
            sender.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, ip)
            sender.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
            sender.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 0)
            sender.sendto(header + record, ('224.0.0.251', 5353))
    except OSError as exc:
        # Link changes and discovery errors must never interrupt onboarding.
        print(f'Could not refresh local address: {exc}', flush=True)


def profile(name, password, hotspot=False):
    if (not 1 <= len(name.encode()) <= 32 or not 8 <= len(password.encode()) <= 63
            or not name.isprintable() or not password.isprintable()):
        raise ValueError('Invalid network details')
    args = ['connection.mdns', 'no', 'wifi.mode', 'ap', 'wifi.channel', '6', 'ipv4.method', 'manual',
            'ipv4.addresses', '10.42.0.1/24', 'ipv6.method', 'disabled'] if hotspot else [
            'connection.mdns', 'yes', 'wifi.mode', 'infrastructure', 'wifi.hidden', 'yes', 'ipv4.method', 'auto',
            'ipv4.may-fail', 'no', 'ipv6.method', 'auto']
    # NetworkManager escapes the SSID. Pass only a placeholder on the command line.
    psk = hashlib.pbkdf2_hmac('sha1', password.encode(), name.encode(), 4096, 32).hex().encode()
    placeholder = '0'*64
    raw = nm('--offline','con','add','type','wifi','ifname',IFACE,'con-name',
             AP if hotspot else 'a2core-trial','ssid',name,'wifi.band','bg',
             'connection.autoconnect','no','wifi-sec.key-mgmt','wpa-psk',
             'wifi-sec.proto','rsn','wifi-sec.psk',placeholder,*args)
    needle = b'\npsk=' + placeholder.encode() + b'\n'
    if raw.count(needle) != 1:
        raise ValueError('Invalid keyfile')
    return raw.replace(needle, b'\npsk='+psk+b'\n')


def load(name, data):
    path = VOLATILE / (name+'.nmconnection')
    store(path, data)
    nm('connection','load',str(path))
    nm('connection','up','id',name,'ifname',IFACE,strict=False)
    return active() == name


def join(name, password):
    candidate = profile(name, password)
    try:
        if not load('a2core-trial', candidate):
            return False
        committed = nm('--offline','connection','modify','connection.id',PROFILE,
                       'connection.autoconnect','yes','connection.autoconnect-retries','0',data=candidate)
        store(SYSTEM/'a2core.nmconnection', committed)
    finally:
        (VOLATILE/'a2core-trial.nmconnection').unlink(missing_ok=True)
        nm('connection','reload')
    if active() != PROFILE:
        nm('connection','up','id',PROFILE,'ifname',IFACE,strict=False)
    return active() == PROFILE


def sync_firewall():
    sp.run(['/usr/bin/python3', '-B', Path(__file__).with_name('firewall.py'), 'sync'], check=True)


def portal():
    crt = RUN/'setup.crt'
    sp.run(['openssl','req','-new','-x509','-key','/etc/a2core-console/server.key',
            '-subj','/CN=A2 Core Setup','-days','180','-addext','subjectAltName=IP:10.42.0.1',
            '-out',crt],check=True)
    der = sp.check_output(['openssl','x509','-in',crt,'-outform','DER'])
    fingerprint = hashlib.sha256(der).hexdigest().upper()
    name = 'A2-Core-' + secrets.token_hex(2).upper()
    password = secrets.token_hex(8)
    ap = profile(name,password,True)
    state = 'setup'
    sp.run(['systemctl','stop','a2core-console.service','sshd.service'],check=True)
    while True:
        if active() != AP and not load(AP,ap):
            show('retry')
            time.sleep(8)
            continue
        sync_firewall()
        with sp.Popen(['/usr/sbin/dnsmasq','-k','--conf-file=/dev/null','--port=0',
                       '--interface='+IFACE,'--bind-interfaces','--except-interface=lo',
                       '--dhcp-range=10.42.0.10,10.42.0.32,255.255.255.0,10m',
                       '--dhcp-option=3','--dhcp-option=6','--leasefile-ro',
                       '--pid-file=/run/a2core-wifi/dnsmasq.pid','--user=dnsmasq']) as dhcp, \
             sp.Popen(['/usr/bin/python3','-B',Path(__file__).with_name('portal.py')], stdout=sp.PIPE) as web:
            try:
                show(state, name, password, fingerprint)
                while web.poll() is None:
                    time.sleep(2)
                    if dhcp.poll() is not None or active() != AP:
                        raise RuntimeError('Hotspot went offline')
                request = json.loads(web.stdout.read(2048))
            finally:
                web.terminate()
                dhcp.terminate()
        show('joining')
        nm('connection','down','id',AP,strict=False)
        name_in, key_in, zone = request
        if zone in zones() and join(name_in, key_in):
            apply_zone(zone)
            nm('connection','delete','id',AP,strict=False)
            return
        state = 'failed'


def main():
    os.umask(0o077)
    os.environ['LC_ALL']='C'
    while not nm('-g','GENERAL.DEVICE','device','show',IFACE,strict=False):
        time.sleep(3)
    deadline = time.monotonic() + (GRACE if (SYSTEM/'a2core.nmconnection').exists() else 0)
    up = False
    next_announcement = 0
    while True:
        profile_name, address = connection()
        if profile_name == PROFILE:
            if not up:
                # A trial profile can be renamed by reload without another up event.
                sync_firewall()
                sp.run(['systemctl','start','sshd.service','a2core-console.service'],check=True)
                DISPLAY.unlink(missing_ok=True)
                up = True
                # Allow resolved to finish probing the name on a new link.
                next_announcement = time.monotonic() + 5
            if time.monotonic() >= next_announcement:
                announce(profile_name, address)
                next_announcement = time.monotonic() + 60
            deadline = time.monotonic() + GRACE
        elif time.monotonic() >= deadline:
            up = False
            portal()
            continue
        else:
            up = False
        time.sleep(5)


if __name__ == '__main__':
    main()
