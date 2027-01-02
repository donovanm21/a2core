"""Resolve optional components before running any image build steps."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
STANDARD = {'containers': False, 'container-ui': False, 'web-updates': True, 'gauge': True}
PROFILES = {'standard': STANDARD, 'full': dict.fromkeys(STANDARD, True),
            'minimal': dict.fromkeys(STANDARD, False)}


def validate(values):
    if isinstance(values, dict) and (unknown := values.keys() - STANDARD.keys()):
        raise ValueError('Unknown features: ' + ', '.join(sorted(unknown)))
    if not isinstance(values, dict) or set(values) != set(STANDARD):
        raise ValueError('Expected exactly these features: ' + ', '.join(STANDARD))
    if any(type(v) is not bool for v in values.values()):
        raise ValueError('Feature values must be booleans')
    if values['container-ui'] and not values['containers']:
        raise ValueError('container-ui requires containers')
    return values


def resolve(profile, enable, disable, legacy, kernel):
    if kernel not in ('6.15', '6.18'):
        raise ValueError('A2CORE_KERNEL must be 6.15 or 6.18')
    default = dict(STANDARD, gauge=kernel == '6.18')
    if profile in (None, 'standard'):
        values = default
    elif profile in PROFILES:
        values = PROFILES[profile].copy()
    else:
        with Path(profile).open('rb') as stream:
            config = tomllib.load(stream)
        if set(config) != {'features'} or not isinstance(config['features'], dict):
            raise ValueError('Expected a single [features] table')
        values = default | config['features']
        validate(values)
    on, off = set(enable), set(disable)
    if legacy:
        values.update({'containers': True, 'container-ui': True})
    if on & off:
        raise ValueError('Both enabled and disabled: ' + ', '.join(sorted(on & off)))
    if 'containers' in off and 'container-ui' not in on:
        off.add('container-ui')
    values.update(dict.fromkeys(on, True))
    values.update(dict.fromkeys(off, False))
    if values['gauge'] and kernel != '6.18':
        raise ValueError('gauge requires A2CORE_KERNEL=6.18')
    return validate(values)


def selection():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--profile', help='standard (default), minimal, full, or a TOML file')
    for option in ('--enable', '--disable'):
        parser.add_argument(option, action='append', choices=STANDARD, default=[], help='repeatable')
    parser.add_argument('--containers', action='store_true', help='enable containers and container-ui')
    parser.add_argument('--print-features', action='store_true', help='print resolved JSON and exit')
    args = parser.parse_args()
    try:
        if args.containers and 'containers' in args.disable:
            parser.error('Both enabled and disabled: containers')
        legacy = args.containers or (args.profile is None and os.getenv('A2CORE_CONTAINERS') == '1')
        values = resolve(args.profile, args.enable, args.disable, legacy, os.getenv('A2CORE_KERNEL') or '6.18')
    except (ValueError, OSError) as error:
        parser.error(str(error))
    if args.print_features:
        print(json.dumps(values, sort_keys=True))
        parser.exit()
    return values


def build(values):
    env = dict(os.environ, A2CORE_IMAGE_DIR=str(ROOT/'artifacts/generic'),
               A2CORE_BUILD_FEATURES=json.dumps(values, sort_keys=True))
    for cmd in (['scripts/build-screen'], ['scripts/build-rootfs', '--generic'],
                ['scripts/build-efi', '--internal'], ['scripts/pack-userdata']):
        result = subprocess.run(cmd, cwd=ROOT, env=env)
        if result.returncode:
            sys.exit(result.returncode)


if __name__ == '__main__':
    # Direct build-rootfs --generic invocations still support the legacy toggle.
    if len(sys.argv) != 2:
        sys.exit('Use scripts/build-generic --help for build options.')
    encoded = os.getenv('A2CORE_BUILD_FEATURES')
    if encoded is None:
        values = resolve(None, [], [], os.getenv('A2CORE_CONTAINERS') == '1', os.getenv('A2CORE_KERNEL') or '6.18')
    else:
        values = validate(json.loads(encoded))
    Path(sys.argv[1]).write_text(json.dumps(values, sort_keys=True)+'\n')
    print(int(values['containers']), int(values['container-ui']))
