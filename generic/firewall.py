#!/usr/bin/python3 -B
"""Single-radio firewall. Replace only our own table in one nft transaction."""
import fcntl
import hashlib
import ipaddress
import os
from pathlib import Path
import subprocess as sp
import sys

IFACE = 'wlan0'
NFT = '/usr/sbin/nft'
STAMP = Path('/run/a2core-firewall.sha256')


def nm(*args):
    return sp.check_output(['nmcli', '-w', '5', '-g', *args],
                           text=True, timeout=8, stderr=sp.DEVNULL).strip()


def profile():
    try:
        fields = nm('GENERAL.CONNECTION,GENERAL.CON-UUID,IP4.ADDRESS',
                    'device', 'show', IFACE).splitlines()
        if len(fields) < 3:
            return 'closed', None
        name, uuid, cidr = fields[:3]
        if name == 'a2core-setup' and cidr == '10.42.0.1/24':
            return 'setup', None
        if name == 'a2core-wifi' and uuid and uuid == nm('connection.uuid', 'con', 'show', name):
            addr = ipaddress.IPv4Interface(cidr)
            if addr.network.prefixlen and not (addr.ip.is_loopback or addr.ip.is_multicast
                                                or addr.ip.is_unspecified):
                return 'lan', addr
    except (OSError, sp.SubprocessError, ValueError):
        pass
    return 'closed', None


def rules(mode, addr):
    # No incoming management connections until the saved profile has an IP.
    link = f'iifname "{IFACE}"'
    allow = ''
    if mode == 'lan':
        allow = f"""
        {link} ip saddr {addr.network} ip daddr {addr.ip} tcp dport {{ 22, 443 }} accept
        {link} ip saddr {addr.network} udp dport 5353 accept
        {link} ip6 saddr fe80::/10 udp dport 5353 accept"""
    elif mode == 'setup':
        allow = f"""
        {link} udp sport 68 udp dport 67 accept
        {link} ip saddr 10.42.0.0/24 ip daddr 10.42.0.1 tcp dport 443 accept"""
    return f"""destroy table inet a2core
table inet a2core {{
    chain input {{
        type filter hook input priority filter; policy drop;
        iifname "lo" accept
        ct state established,related accept
        {link} udp sport 67 udp dport 68 accept
        {link} udp sport 547 udp dport 546 accept
        {link} meta l4proto ipv6-icmp accept
        {link} ip protocol icmp accept
        ct state invalid drop
        {allow}
        counter drop
    }}
    chain forward {{
        type filter hook forward priority filter; policy drop;
    }}
}}
"""


def digest(policy):
    live = sp.check_output([NFT, '-s', '-n', 'list', 'table', 'inet', 'a2core'])
    return hashlib.sha256(policy.encode() + b'\0' + live).hexdigest()


def main(action):
    os.umask(0o077)
    with open('/run/a2core-firewall.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        mode, addr = ('closed', None) if action == 'closed' else profile()
        policy = rules(mode, addr)
        if action == 'verify':
            if STAMP.read_text().strip() != digest(policy):
                raise SystemExit('Firewall or network profile differs from the last applied policy')
        else:
            cmd = [NFT, '-f', '-']
            if action == 'check':
                cmd.insert(1, '-c')
            sp.run(cmd, input=policy, text=True, check=True)
            if action != 'check':
                STAMP.write_text(digest(policy) + '\n')
        print(f'Firewall {action}: {mode}')


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in ('closed', 'sync', 'check', 'verify'):
        raise SystemExit('Expected closed, sync, check or verify')
    main(sys.argv[1])
