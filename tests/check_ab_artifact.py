"""Verify the exact A/B installer against a signed release and the built loader."""
from pathlib import Path
import hashlib
import json
import os
import runpy
import subprocess as sp
import tempfile

root = Path(__file__).resolve().parents[1]
api = runpy.run_path(str(root/'updates/a2core-update'))
out = root/'artifacts/ab'
os.chdir(out)
sp.run(['sha256sum','-c','a2core-userdata.sha256'],check=True)
sp.run(['sha256sum','-c','a2core-userdata.simg.sha256'],check=True)
with tempfile.TemporaryDirectory(dir=out) as work:
    raw = Path(work)/'disk'
    sp.run(['simg2img','a2core-userdata.simg',raw],check=True)
    sp.run(['cmp',raw,'a2core-userdata.img'],check=True)
    esp = f'{raw}@@1048576'
    def get(name):
        return sp.check_output(['mtype','-i',esp,'::/'+name])
    assert get('layout').strip() == b'a2core-ab-v1'
    assert get('EFI/BOOT/BOOTAA64.EFI') == (out.parent/'boot-a2corelte/BOOTAA64.EFI').read_bytes()
    assert get('loader/loader.conf') == b'default a2core-*\ntimeout 0\neditor no\n'
    entries = sp.check_output(['mdir','-b','-i',esp,'::/loader/entries'],text=True).splitlines()
    assert len(entries) == 1
    name = Path(entries[0]).name
    match = api['PATTERN'].fullmatch(name)
    assert match and match[2] is None
    version = int(match[1])
    assert get('loader/entries/'+name).decode() == api['entry']('a',version,'sm-a260f')
    data = api['verified'](Path('release-'+str(version)),Path(work),Path('release.pub'),'sm-a260f')
    assert version == data['version']
    for name in api['ESP_FILES']:
        assert hashlib.sha256(get('a/'+name)).hexdigest() == data['files'][name]
    api['root_stream'](Path(work)/'root.gz',data['root'])
    image = Path(work)/'root'
    sp.run(['dd','if='+str(raw),'of='+str(image),'bs=1M','skip=129','count=1024','conv=sparse','status=none'],check=True)
    assert api['digest'](image) == data['root']
    def read(name):
        return sp.check_output(['debugfs','-R','cat /'+name,image],stderr=sp.DEVNULL)
    features = runpy.run_path(str(root/'scripts/features.py'))['validate'](data['features'])
    assert features == json.loads(read('etc/a2core-features.json'))
    generic = out.parent/'generic/a2core.ext4'
    assert features == json.loads(sp.check_output(
        ['debugfs', '-R', 'cat /etc/a2core-features.json', generic], stderr=sp.DEVNULL))
    assert features['containers'] == (b'podman' in read('etc/apk/world').splitlines())
    if features['gauge'] and version >= 12:
        gauge = root/'kernel/gauge'
        assert read('usr/local/lib/a2core-gauge/automatic.py') == (gauge/'automatic.py').read_bytes()
        assert read('usr/local/lib/a2core-gauge/a2core_fg_cycle.ko').startswith(b'\x7fELF')
        assert read('etc/systemd/system/a2core-gauge.service') == (gauge/'a2core-gauge.service').read_bytes()
        link = '/etc/systemd/system/multi-user.target.wants/a2core-gauge.service'
        info = sp.check_output(['debugfs', '-R', 'stat '+link, image], stderr=sp.DEVNULL)
        assert b'Type: symlink' in info and b'"/etc/systemd/system/a2core-gauge.service"' in info
    else:
        assert not read('usr/local/lib/a2core-gauge/automatic.py')
        assert not read('usr/local/lib/a2core-gauge/a2core_fg_cycle.ko')
        assert not read('etc/systemd/system/a2core-gauge.service')
    routes = (root/'generic/console-routes.conf').read_bytes()
    dashboard = (root/'console/dashboard.html').read_bytes()
    if features['container-ui']:
        dashboard = dashboard.replace(b'<body>', b'<body data-apps>')
        assert read('usr/local/lib/a2core-apps/manager.py') == (root/'containers/manager.py').read_bytes()
        marker = b'        root /usr/local/share/a2core-console;\n'
        routes = routes.replace(marker, marker + (root/'containers/routes.conf').read_bytes())
    else:
        assert not read('usr/local/lib/a2core-apps/manager.py')
    if not features['web-updates']:
        dashboard = dashboard.replace(b'<body', b'<body data-no-updates')
    assert read('usr/local/share/a2core-console/dashboard.html') == dashboard
    assert read('usr/local/lib/a2core-console/status.py') == (root/'generic/status.py').read_bytes()
    if features['web-updates']:
        marker = b'        location = /api/status {'
        routes = routes.replace(marker, (root/'updates/routes.conf').read_bytes()+marker)
    for name in ('etc/systemd/system/a2core-pull.socket', 'etc/systemd/system/a2core-pull.service',
                 'usr/local/bin/a2core-pull'):
        expected = (root/'updates'/Path(name).name).read_bytes() if features['web-updates'] else b''
        assert read(name) == expected, name
    assert read('etc/a2core-console/nginx.conf').endswith(routes)
    assert read('etc/a2core-release.pub') == Path('release.pub').read_bytes()
    assert read('etc/a2core-target') == b'sm-a260f\n'
    assert read('usr/local/bin/a2core-update') == (root/'updates/a2core-update').read_bytes()
    assert read('etc/a2core-packages.json') == Path(f'release-{version}-packages.json').read_bytes()
    assert b'/state/identity/ssh_host_ed25519_key' in read('etc/ssh/sshd_config.d/00-a2core.conf')
    for name in ('home/operator/.ssh/authorized_keys','etc/NetworkManager/system-connections/a2core.nmconnection',
                 'etc/ssh/ssh_host_ed25519_key','etc/a2core-console/server.key'):
        assert not read(name)
    print('A/B transport, boot files, public key, signed root and device defaults verified.')
