#!/usr/bin/env python3
"""Compare a read-only A2 Core gauge snapshot with an extracted stock DTB."""
import argparse
from pathlib import Path
import subprocess

# Samsung's s2mu005_write_and_verify_reg_byte skips these non-writable cells.
SKIP = {0xee, 0xef, 0xf2, 0xf3}
WORDS = (0x08, 0x0a, 0x0c, 0x0e, 0x10, 0x1e, 0x44, 0x48, 0x4a)


def snapshot(text):
    lengths = {k: 2 for k in WORDS} | {0x92: 56, 0xca: 54}
    regs = {}
    for line in text.splitlines():
        key, value = line.split('=')
        addr, raw = int(key, 16), bytes.fromhex(value)
        if lengths.pop(addr, None) != len(raw):
            raise ValueError(f'unexpected or malformed word at {key}')
        regs.update(enumerate(raw, addr))
    if lengths:
        raise ValueError('incomplete snapshot')
    return regs


def differences(regs, profile):
    # 88 + 22 model bytes followed by BATCAP (high byte first) and ACCUM.
    expected = dict(enumerate(bytes(profile[:110]), 0x92))
    expected.update(zip((0x0f, 0x0e, 0x11, 0x10, 0x44, 0x45), bytes(profile[110:116])))
    # Samsung preserves the top nibble of 0x45.
    return {k for k, v in expected.items()
            if (regs[k] ^ v) & (0x0f if k == 0x45 else 0xff)}


def match(regs, cells):
    # Both A260FXXSEAUJ2 DTBs have five 161-cell age records.
    if len(cells) != 5 * 161:
        raise ValueError('unknown SM-A260F battery_data layout')
    return [i for i in range(5)
            if not differences(regs, cells[i*161:(i+1)*161]) - SKIP]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('snapshot', type=Path)
    cli.add_argument('dtb', type=Path)
    args = cli.parse_args()
    regs = snapshot(args.snapshot.read_text())

    def prop(name):
        data = subprocess.check_output(['fdtget', '-t', 'x', args.dtb,
                                        '/battery_params', 'battery,' + name], text=True)
        return [int(x, 16) for x in data.split()]

    cells = prop('battery_data')
    version = (regs[0x48] >> 1) & 7
    mode = {0xff: 'voltage', 0x10: 'current'}.get(regs[0x4a], 'unknown')
    raw = int.from_bytes(bytes([regs[8], regs[9]]), 'little', signed=True)
    print(f'Gauge revision {regs[0x48] >> 4}, data version {version}, '
          f'mode {mode} (0x{regs[0x4a]:02x}), raw SOC {raw * 100 / 16384:.2f}%')
    if prop('data_ver') != [version] or regs[0x1f] & 0x90:
        raise SystemExit('Gauge version mismatch or reset flag set')
    found = match(regs, cells)
    if len(found) != 1:
        raise SystemExit(f'No unique profile match: {found}')
    i = found[0]
    diff = differences(regs, cells[i*161:(i+1)*161])
    print(f'Profile {i} matches. Non-writable differences:',
          ', '.join(hex(x) for x in sorted(diff)) or 'none')


if __name__ == '__main__':
    main()
