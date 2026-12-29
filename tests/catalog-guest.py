"""Run over pinned SSH in a clean test store before and after a supervised reboot."""
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time


def call(action, app='load', expected=200):
    payload = {'action':action}
    if app:
        payload['app'] = app
    client = http.client.HTTPConnection('localhost')
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(180)
        sock.connect('/run/a2core-manager.sock')
        client.sock = sock
        client.request('POST','/',json.dumps(payload),{'Content-Type':'application/json'})
        response = client.getresponse()
        body = json.loads(response.read())
        assert response.status == expected, (response.status,body)
        print(action, body, flush=True)
        return body


def load(result):
    return next(a for a in result['apps'] if a['id']=='load')


def verify():
    result = load(call('list', None))
    assert result['state']=='running' and result['auto']
    assert result['memory'] > 0
    time.sleep(3)
    assert load(call('list', None))['cpu'] >= 0
    assert 'Load' in call('logs')['logs']
    assert not Path('/run/user/1101/podman/podman.sock').exists()
    assert not Path('/run/podman/podman.sock').exists()
    pid = subprocess.check_output(['/usr/local/bin/a2core-app','inspect','-f','{{.State.Pid}}','a2web-load'],text=True).strip()
    proc = Path('/proc') / pid
    status = dict(line.split(':',1) for line in (proc/'status').read_text().splitlines())
    assert int(status['CapEff'],16) == 0 and int(status['Seccomp'])==2
    assert set(status['Uid'].split()) == {'165533'} and int(status['NoNewPrivs'])==1
    assert [line.split(':')[0].strip() for line in (proc/'net/dev').read_text().splitlines()[2:]] == ['lo']
    cg = Path('/sys/fs/cgroup') / (proc/'cgroup').read_text().strip().split(':',2)[2].lstrip('/')
    for key, limit in [('memory.max',128*1024*1024),('memory.swap.max',0),('pids.max',64)]:
        assert int((cg/key).read_text())==limit
    print('Verified rootless identity, limits, seccomp, isolation, metrics and logs.',flush=True)


assert os.getuid()==0 and sys.flags.optimize==0
mode, = sys.argv[1:]
if mode == 'before':
    initial = call('list',None)
    assert not initial['image'] and all(a['state']=='available' for a in initial['apps'])
    assert call('install',None)['image']
    assert load(call('create'))['state']=='stopped'
    call('uninstall',None,409)
    assert load(call('start'))['state']=='running'
    call('remove',expected=409)
    assert load(call('restart'))['state']=='running'
    assert load(call('enable'))['auto']
    verify()
elif mode == 'after':
    # Check boot independently before socket activation can start the app user.
    subprocess.run(['systemctl','is-active','--quiet','user@1101.service'],check=True)
    subprocess.run(['/usr/local/bin/a2core-app','unit','is-active','--quiet','a2web-load.service'],check=True)
    verify()
    assert not load(call('disable'))['auto']
    assert load(call('stop'))['state']=='stopped'
    assert load(call('remove'))['state']=='available'
    assert not call('uninstall',None)['image']
    print('Autostart and cleanup verified.')
else:
    raise ValueError('Expected before or after')
