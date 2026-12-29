"""Exercise the first-login prompt using the disposable VM from scripts/test-generic."""
import base64
import hashlib
import json
import http.client
import os
import re
import secrets
import socket
import ssl
import subprocess
import time


import websocket


def vm(cmd):
    return subprocess.check_output(['./vm', cmd], text=True).strip()


if os.environ.get('A2CORE_PULL_ACTION'):
    # Isolated virt has no Internet time source. Its OS epoch can predate
    # the freshly generated laptop certificate by weeks.
    vm(f"doas -n python3 -I -c 'import time; time.clock_settime(time.CLOCK_REALTIME, {int(time.time())})'")

for _ in range(25):
    if subprocess.run(['./vm','systemctl is-active --quiet a2core-console && test -s /etc/a2core-console/fingerprint']).returncode == 0:
        break
    time.sleep(1)
else:
    print(vm('doas -n journalctl -b -u a2core-console -u a2core-identity -n 12 --no-pager'))
    raise SystemExit('HTTPS not available')

code = vm('doas -n cat /etc/a2core-console/setup-code')
assert re.fullmatch('[a-f0-9]{12}', code)
assert vm('id -un') == 'operator'
cert = vm('cat /etc/a2core-console/server.crt')
assert hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert)).hexdigest() == vm('cat /etc/a2core-console/fingerprint').lower()
tls = ssl.create_default_context(cadata=cert)
name = vm('hostname')
assert re.fullmatch('a2core-[a-f0-9]{8}', name)
assert name == vm('cat /etc/hostname')
vm('doas -n /usr/local/lib/a2core-console/hostname')
assert name == vm('hostname')
host = name + '.local'
print('Persistent unique hostname verified:', host, flush=True)
starter = 'operator:a2core-setup'
new = 'labuser:' + secrets.token_hex(12)


def channel():
    return tls.wrap_socket(socket.create_connection(('127.0.0.1', int(os.environ.get('A2CORE_HTTPS_PORT','24341'))),timeout=15),server_hostname=host)


def auth(login):
    return 'Basic '+base64.b64encode(login.encode()).decode()


def request(login, path, **headers):
    client = http.client.HTTPSConnection(host)
    client.sock = channel()
    if login:
        headers['Authorization'] = auth(login)
    client.request('GET', path, headers=headers)
    response = client.getresponse()
    result = response.status, response.read()
    client.close()
    return result


def catalog(login, payload, origin=None, marker=True, path='/api/apps'):
    client = http.client.HTTPSConnection(host)
    client.sock = channel()
    client.sock.settimeout(180)
    headers = {'Content-Type':'application/json'}
    if origin:
        headers['Origin'] = origin
    if marker:
        headers['X-A2Core-Console'] = '1'
    if login:
        headers['Authorization'] = auth(login)
    client.request('POST',path,json.dumps(payload),headers)
    response = client.getresponse()
    result = response.status, response.read()
    client.close()
    return result


def status(login):
    return request(login, '/')[0]


def terminal(login):
    path = '/ws' if login==starter else '/terminal/ws'
    ws = websocket.create_connection('wss://'+host+path,socket=channel(),subprotocols=['tty'],
                                      header={'Authorization':auth(login)},timeout=15)
    ws.send_binary(b'{"AuthToken":"","columns":110,"rows":30}')
    return ws


def expect(ws, needle):
    data = b''
    while needle.encode() not in data:
        frame = ws.recv()
        if not frame:
            raise RuntimeError('Terminal closed before expected prompt: '+needle)
        if frame[:1] == b'0':
            data += frame[1:]


def enter(ws, line):
    ws.send_binary(b'0'+line.encode()+b'\r')


def choose(ws, login):
    name, password = login.split(':')
    expect(ws, 'Web username')
    enter(ws, name)
    expect(ws, 'New password')
    enter(ws, password)
    expect(ws, 'Confirm password')
    enter(ws, password)
    expect(ws, 'Saved.')
    ws.close()
    time.sleep(4)


assert request(None,'/')[0]==401
assert request(None,'/api/status')[0] in (401,404)
assert b'window.consoleSocket' in request(starter,'/')[1]
for path in ('/api/status','/terminal/','/terminal/token','/dashboard.html','/index.html'):
    assert request(starter,path)[0]==404, path
origin = 'https://' + host
listing = {'action':'list'}
assert catalog(starter,listing,origin)[0] == 404
if os.environ.get('A2CORE_PULL_ACTION'):
    assert catalog(starter,{'action':'check'},origin,path='/api/updates')[0] == 404
print('Starter account cannot read dashboards, snapshots or enrolled terminal routes.', flush=True)
ws = terminal(starter)
expect(ws, 'Phone code:')
enter(ws, 'incorrect')
expect(ws, 'Incorrect code')
ws.close()
print('Starter login leads only to setup. Incorrect code rejected.',flush=True)
ws = terminal(starter)
expect(ws, 'Phone code:')
enter(ws, code)
choose(ws, new)
assert status(starter) == 401
assert b'System overview' in request(new,'/')[1]
if os.environ.get('A2CORE_PULL_ACTION'):
    path = '/api/updates'
    assert catalog(None,{'action':'check'},origin,path=path)[0] == 401
    assert catalog(new,{'action':'stage'},'https://invalid.example',path=path)[0] == 403
    assert catalog(new,{'action':'check'},origin,False,path)[0] == 403
    assert catalog(new,{'action':'check','url':'https://invalid.example'},origin,path=path)[0] == 400
    assert request(new,path)[0] == 405
    with open('before','w') as out:
        subprocess.run(['bash','-c','source ./identity.sh; identity'],stdout=out,check=True)
    from dashboard_browser import check
    check(host,new,cert)
    raise SystemExit(0)
assert request(None,'/api/status')[0]==401
assert request(None,'/terminal/')[0]==401
assert request(starter,'/api/status')[0]==401
assert b'window.consoleSocket' in request(new,'/terminal/')[1]
assert request(new,'/terminal/token')[0]==200
assert request(new,'/terminal/ws',Origin='https://invalid.example')[0]==403
rc, raw = request(new,'/api/status')
assert rc == 200, rc
snapshot = json.loads(raw)
assert snapshot['hostname']==name and snapshot['memory']['total']>0
assert any(unit['name']=='a2core-status' and unit['state']=='active' for unit in snapshot['services'])
assert snapshot['network']['ip'] and snapshot['cert'] and snapshot['security']
assert snapshot['cpuTemp'] is None and snapshot['battery']['percent'] is None
if snapshot['boot']['slot']:
    slot = snapshot['boot']['slot']
    assert snapshot['boot']['entries'][slot]['version'] == snapshot['boot']['release']
    assert snapshot['state']['total'] > 0
else:
    assert snapshot['state'] is None and snapshot['boot']['entries'] is None
assert code.encode() not in raw and b'BEGIN PRIVATE' not in raw and b'authorized_keys' not in raw
print('Authenticated overview, protected JSON and cross-origin WebSocket check passed.',flush=True)
assert vm('test ! -e /etc/a2core-console/setup-code && echo erased') == 'erased'
ws = terminal(new)
expect(ws, 'Change your web username and password')
enter(ws, 'printf "verified-%s-server" "$(id -un)"')
expect(ws, 'verified-operator-server')
print('New web username authenticated, banner and operator shell verified.',flush=True)
enter(ws, 'console-login')
final = 'operator:' + secrets.token_hex(14)
choose(ws, final)
assert status(new) == 401 and status(final) == 200
assert request(new,'/api/status')[0]==401 and request(final,'/api/status')[0]==200
assert not vm('systemctl --failed --no-legend')
print('Rotation via console-login passed. Both old credentials rejected.')

if b'<body data-apps>' in request(final,'/')[1]:
    assert catalog(None,listing,origin)[0] == 401
    assert catalog(starter,listing,origin)[0] == 401
    assert catalog(final,listing)[0] == 403
    assert catalog(final,listing,'https://invalid.example')[0] == 403
    assert catalog(final,listing,origin,False)[0] == 403
    assert request(final,'/api/apps')[0] == 405
    assert catalog(final,{'action':'start','app':'other'},origin)[0] == 400
    code, body = catalog(final,listing,origin)
    assert code == 200 and len(json.loads(body)['apps']) == 2
    print('Enrolled-only catalogue, origin, method and allowlist checks passed.',flush=True)
else:
    assert catalog(final,listing,origin)[0] == 404
if os.environ.get('A2CORE_TEST_BROWSER'):
    from dashboard_browser import check
    check(host,final,cert)
