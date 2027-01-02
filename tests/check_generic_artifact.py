"""Check for existing laptop credentials without echoing their values."""
from pathlib import Path
import json
import runpy
import mmap
import subprocess
import tarfile

base = Path(__file__).resolve().parents[1] / 'artifacts/generic'
private = Path.home() / '.local/share/mobile-linux/private'
profile = 'etc/NetworkManager/system-connections/a2core.nmconnection'
markers = {b'/home/a2admin', b'AllowUsers a2admin', b'a2admin:x:1000:'}
# Check local deployment identifiers without recording them in the repository.
extra = private/'image-markers'
if extra.is_file():
    markers.update(extra.read_bytes().splitlines())
dev_key = Path.home()/'.ssh/a2core-dev.pub'
if dev_key.exists():
    markers.add(dev_key.read_bytes().split()[1])
for file in ('client.pub', 'ssh_host_ed25519_key.pub'):
    if (private / file).exists():
        markers.add((private / file).read_bytes().split()[1])
for file in ('console/password', 'console/server.key', 'ssh_host_ed25519_key'):
    if (private / file).exists():
        markers.add((private / file).read_bytes().strip())
if (private/'wifi-overlay.tar').exists():
    with tarfile.open(private/'wifi-overlay.tar') as archive:
        for line in archive.extractfile(profile).read().splitlines():
            if line.startswith(b'ssid='):
                markers.add(line + b'\n')
            if line.startswith(b'psk='):
                markers.add(line[4:])

img = base/'a2core.ext4'
with img.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as disk:
    for marker in markers:
        if marker and disk.find(marker) != -1:
            raise SystemExit('Unexpected personal data in image')


def read(path):
    return subprocess.check_output(['debugfs', '-R', 'cat /'+path, img], stderr=subprocess.DEVNULL)


for name in [profile, 'home/operator/.ssh/authorized_keys','etc/ssh/ssh_host_ed25519_key',
             'etc/a2core-console/server.key','etc/a2core-console/setup-code',
             'etc/a2core-console/starter', 'etc/machine-id']:
    assert not read(name), name
assert b'operator:x:1000:1000:' in read('etc/passwd')
assert b'AllowUsers operator' in read('etc/ssh/sshd_config.d/00-a2core.conf')
assert b'PasswordAuthentication no' in read('etc/ssh/sshd_config.d/00-a2core.conf')
for script in ['portal.py','wifi.py','network','first-boot','hostname','battery.py','status.py']:
    assert read('usr/local/lib/a2core-console/'+script) == (base.parents[1]/'generic'/script).read_bytes()
assert read('etc/hostname').strip() == b'a2core'
assert b'MulticastDNS=yes' in read('etc/systemd/resolved.conf.d/80-a2core-mdns.conf')
assert b'/hostname' in read('etc/systemd/system/a2core-identity.service')
assert b'/battery.py' in read('etc/systemd/system/a2core-battery.service')
assert read('etc/systemd/system/a2core-charger.service') == (base.parents[1]/'generic/a2core-charger.service').read_bytes()
validate = runpy.run_path(str(base.parents[1]/'scripts/features.py'))['validate']
settings = read('etc/a2core-features.json')
if not settings:
    raise SystemExit('Missing build features. Rebuild the generic image with scripts/build-generic.')
features = validate(json.loads(settings))
containers = features['containers']
assert containers == (b'podman' in read('etc/apk/world').splitlines())
dashboard = (base.parents[1]/'console/dashboard.html').read_bytes()
routes = (base.parents[1]/'generic/console-routes.conf').read_bytes()
if features['container-ui']:
    dashboard = dashboard.replace(b'<body>', b'<body data-apps>')
    marker = b'        root /usr/local/share/a2core-console;\n'
    routes = routes.replace(marker, marker + (base.parents[1]/'containers/routes.conf').read_bytes())
assert read('usr/local/share/a2core-console/dashboard.html') == dashboard
assert read('etc/a2core-console/nginx.conf').endswith(routes)
assert read('etc/systemd/system/a2core-status.service') == (base.parents[1]/'generic/a2core-status.service').read_bytes()
for name in ('a2core-battery.service', 'a2core-charger.service', 'a2core-status.service'):
    link = '/etc/systemd/system/multi-user.target.wants/' + name
    info = subprocess.check_output(['debugfs', '-R', 'stat '+link, img], stderr=subprocess.DEVNULL)
    assert b'Type: symlink' in info and ('"/etc/systemd/system/'+name+'"').encode() in info, link
assert b'${hostname}.local' in read('etc/a2core-console/nginx.conf')
unit = read('etc/systemd/system/a2core-screen.service')
assert b'modprobe a2core_backlight' in unit and b'Environment=TZ=' not in unit
assert b'SuccessExitStatus=42' in unit and b'ExecStopPost=+/usr/local/bin/a2core-screen --finish' in unit
assert b'HandlePowerKey=ignore' in read('usr/lib/systemd/logind.conf')
assert read('usr/local/bin/a2core-screen') == (base.parent/'screen/a2core-screen').read_bytes()
selected = subprocess.check_output(['bash', base.parents[1]/'kernel/profile.sh'], text=True).split()[0]
kernel = base.parent/selected
assert read('boot/vmlinuz') == (kernel/'Image').read_bytes()
release = (kernel/'kernel.release').read_text().strip()
modules = f'usr/lib/modules/{release}/'
with tarfile.open(kernel/'modules.tar') as bundle:
    for driver in ('backlight', 'charger', 'i2c4'):
        name = 'updates/a2core_'+driver+'.ko.zst'
        assert read(modules+name) == bundle.extractfile(modules+name).read()
        assert (name+':').encode() in read(modules+'modules.dep')
print('Clean image verified against local account, SSH, Wi-Fi and web credentials.')
print('Dashboard, charger, board and backlight modules and modprobe index verified.')
assert b'><Q1' not in read('etc/apk/world')
for name in ('usr/local/bin/a2core-security','usr/local/lib/a2core-console/firewall.py',
             'etc/systemd/system/a2core-security.service','etc/systemd/system/a2core-security.timer',
             'etc/systemd/system/a2core-firewall.service','etc/ssh/sshd_config.d/10-a2core-ssh.conf',
             'etc/systemd/resolved.conf.d/80-a2core-mdns.conf','etc/NetworkManager/dispatcher.d/90-a2core-console'):
    assert read(name) == (base.parents[1]/'generic'/Path(name).name).read_bytes(), name
assert b'LLMNR=no' in read('etc/systemd/resolved.conf.d/80-a2core-mdns.conf')
assert read('usr/sbin/nft').startswith(b'\x7fELF')
for name in ('sshd.service.requires/a2core-firewall.service',
             'NetworkManager.service.requires/a2core-firewall.service',
             'timers.target.wants/a2core-security.timer', 'rtkit-daemon.service',
             'nftables.service','nginx.service','dnsmasq.service','ttyd.service'):
    info = subprocess.check_output(['debugfs','-R','stat /etc/systemd/system/'+name,img],stderr=subprocess.DEVNULL)
    assert b'Type: symlink' in info, name
    assert (b'/dev/null' if '/' not in name else ('/etc/systemd/system/'+Path(name).name).encode()) in info, name
print('Firewall, SSH policy, certificate timer, package tracking and service masks verified.')

ui_files = ('usr/local/lib/a2core-apps/manager.py', 'etc/systemd/user/a2core-catalog.target',
            'etc/systemd/system/a2core-manager.service', 'etc/systemd/system/a2core-manager.socket',
            'etc/systemd/system/a2core-apps-boot.service')
cli_files = ('usr/local/bin/a2core-app', 'usr/local/lib/a2core-apps/prepare-store',
             'etc/systemd/system/var-lib-a2apps.mount', 'etc/systemd/system/a2core-apps-prepare.service',
             'etc/systemd/system/user@1101.service.d/store.conf')
for feature, files in [('containers', cli_files), ('container-ui', ui_files)]:
    for name in files:
        expected = (base.parents[1]/'containers'/Path(name).name).read_bytes() if features[feature] else b''
        assert read(name) == expected, name
if containers:
    assert 'CONFIG_EXT4_FS_SECURITY=y' in (kernel/'config').read_text().splitlines()
    for kind in ('uid', 'gid'):
        assert read('etc/sub'+kind) == b'a2apps:100000:65536\n'
        path = '/usr/bin/new'+kind+'map'
        attrs = subprocess.check_output(['debugfs','-R','ea_list '+path,img],stderr=subprocess.DEVNULL)
        assert b'security.capability' in attrs, path
    assert b'a2apps:x:1101:1101:' in read('etc/passwd')
    assert b'/var/lib/a2apps/home:/sbin/nologin' in read('etc/passwd')
    for manager in ('system','user'):
        for unit in ('podman.socket','podman.service','podman-auto-update.timer'):
            path = '/etc/systemd/'+manager+'/'+unit
            link = subprocess.check_output(['debugfs','-R','stat '+path,img],stderr=subprocess.DEVNULL)
            assert b'Type: symlink' in link and b'/dev/null' in link, path
    print('Podman account, UID/GID helpers, storage units and API masks verified.')
