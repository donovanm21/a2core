"""Serial, socket-activated catalogue controller. Runs only as a2apps."""
import io
import json
import os
from pathlib import Path
import re
import socket
import socketserver
import subprocess as sp
import tarfile
import tempfile
import time
from http.server import BaseHTTPRequestHandler

HOME = Path('/var/lib/a2apps/home')
UNITS = HOME / '.config/containers/systemd'
IMAGE = HOME / '.catalog-image'
TAG = 'localhost/a2core-tools:1'
APPS = {
    'heartbeat': ('Heartbeat', 'Writes a UTC timestamp to the log every 15 seconds.'),
    'load': ('Load monitor', 'Records 1, 5 and 15 minute system load every 15 seconds.'),
}
WORK = b"""trap 'exit 0' INT TERM
while :; do
    /bin/busybox date -u '+%Y-%m-%d %H:%M:%S UTC' | {
        read -r stamp
        if [ "$1" = load ]; then
            read -r one five fifteen rest </proc/loadavg
            echo "$stamp   Load   $one   $five   $fifteen"
        else
            echo "$stamp   Heartbeat OK"
        fi
    }
    /bin/busybox sleep 15 & wait $!
done
"""
samples = {}


class Conflict(Exception):
    pass


def run(*args):
    return sp.check_output(args, text=True, timeout=135, stdin=sp.DEVNULL).strip()


def unit(*args):
    return run('/usr/bin/systemctl', '--user', *args)


def image_id():
    if not IMAGE.exists():
        return None
    value = IMAGE.read_text().strip()
    if not re.fullmatch('[a-f0-9]{64}', value):
        raise Conflict('Invalid catalogue image record. Check the store in the terminal.')
    return value


def install():
    if image_id():
        raise Conflict('Image already installed.')
    if run('podman', 'images', '-q', TAG):
        raise Conflict('Catalogue tag already exists. Check the image in the terminal.')
    with tempfile.TemporaryDirectory(dir=HOME) as tmp:
        archive = Path(tmp) / 'tools.tar'
        with tarfile.open(archive, 'w', dereference=True) as tar:
            for name in ('bin','lib','etc','tmp'):
                entry = tarfile.TarInfo(name)
                entry.type, entry.mode = tarfile.DIRTYPE, 0o755
                tar.addfile(entry)
            tar.add('/usr/bin/busybox', 'bin/busybox')
            tar.add('/lib/ld-musl-aarch64.so.1', 'lib/ld-musl-aarch64.so.1')
            script = tarfile.TarInfo('bin/worker')
            script.size = len(WORK)
            tar.addfile(script, io.BytesIO(WORK))
        run('podman', 'import', '--arch', 'arm64', '--os', 'linux', str(archive), TAG)
        ident = run('podman', 'image', 'inspect', '--format', '{{.Id}}', TAG)
        if not re.fullmatch('[a-f0-9]{64}', ident):
            raise Conflict('Import did not return a valid image ID.')
        record = Path(tmp) / 'id'
        record.write_text(ident)
        record.replace(IMAGE)


def definition(key):
    return UNITS / ('a2web-' + key + '.container')


def logfile(key):
    return HOME / ('a2web-' + key + '.log')


def configure(key, ident, auto):
    path = definition(key)
    UNITS.mkdir(mode=0o700, parents=True, exist_ok=True)
    content = f"""[Unit]
Description=A2 Core {APPS[key][0]}
[Quadlet]
DefaultDependencies=false
[Container]
Image={ident}
ContainerName={path.stem}
Pull=never
Exec=/bin/busybox sh /bin/worker {key}
Network=none
User=65534:65534
DropCapability=all
NoNewPrivileges=true
ReadOnly=true
ReadOnlyTmpfs=false
LogDriver=k8s-file
PidsLimit=64
PodmanArgs=--memory=128m --memory-swap=128m --log-opt path={logfile(key)} --log-opt max-size=256kb
[Service]
Delegate=yes
MemoryMax=128M
TasksMax=64
CPUWeight=25
TimeoutStartSec=100
TimeoutStopSec=30
"""
    if auto:
        content += '[Install]\nWantedBy=a2core-catalog.target\n'
    tmp = path.with_suffix('.new')
    tmp.write_text(content)
    tmp.replace(path)
    unit('daemon-reload')


def status(key):
    name, description = APPS[key]
    path = definition(key)
    result = dict(id=key, name=name, description=description, state='available', auto=False)
    if not path.exists():
        return result
    result['auto'] = 'WantedBy=a2core-catalog.target' in path.read_text()
    fields = unit('show', path.stem+'.service', '-p', 'ActiveState,MemoryCurrent,CPUUsageNSec,InvocationID')
    data = dict(line.split('=', 1) for line in fields.splitlines())
    state = data['ActiveState']
    result['state'] = {'active':'running','inactive':'stopped'}.get(state, state)
    if state == 'active':
        if data.get('MemoryCurrent','').isdigit():
            result['memory'] = int(data['MemoryCurrent'])
        if data.get('CPUUsageNSec','').isdigit():
            current = (time.monotonic_ns(), int(data['CPUUsageNSec']), data.get('InvocationID'))
            previous = samples.get(key)
            if previous and previous[2] == current[2] and current[0]-previous[0] >= 500_000_000:
                result['cpu'] = round(100*max(0,current[1]-previous[1])/(current[0]-previous[0]), 2)
            if not previous or current[0]-previous[0] >= 500_000_000:
                samples[key] = current
    return result


def logs(key):
    try:
        with logfile(key).open('rb') as stream:
            stream.seek(max(0, os.fstat(stream.fileno()).st_size - 8192))
            lines = stream.read(8192).decode(errors='replace').splitlines()[-50:]
        return '\n'.join(line.split(' ',3)[-1] for line in lines)
    except FileNotFoundError:
        return ''


def change(action, key):
    if action == 'install':
        install()
        return
    if action == 'uninstall':
        if any(definition(k).exists() for k in APPS):
            raise Conflict('Remove catalogue containers before deleting their image.')
        ident = image_id()
        if not ident or run('podman','image','inspect','--format','{{.Id}}',TAG) != ident:
            raise Conflict('Image changed. Check the store in the terminal.')
        run('podman', 'rmi', TAG)
        IMAGE.unlink()
        return
    path = definition(key)
    service = path.stem + '.service'
    state = status(key)['state']
    if action == 'create':
        if state != 'available' or run('podman','ps','-aq','--filter','name=^'+path.stem+'$'):
            raise Conflict('Container name already in use.')
        if not image_id():
            install()
        configure(key, image_id(), False)
    elif state == 'available':
        raise Conflict('Create the container first.')
    elif action in ('enable','disable'):
        ident = image_id()
        if not ident:
            raise Conflict('Install the catalogue image first.')
        configure(key, ident, action == 'enable')
    elif action == 'remove':
        if state not in ('stopped','failed'):
            raise Conflict('Stop the container first.')
        path.unlink()
        unit('daemon-reload')
        logfile(key).unlink(missing_ok=True)
        samples.pop(key, None)
    else:
        unit(action, service)


def dispatch(payload):
    if not isinstance(payload, dict):
        raise ValueError
    action, key = payload.get('action'), payload.get('app')
    if action in ('list','install','uninstall'):
        if set(payload) != {'action'}:
            raise ValueError
        if action != 'list':
            change(action, None)
    elif (action in ('create','start','stop','restart','enable','disable','remove','logs')
          and isinstance(key, str) and key in APPS and set(payload) == {'action','app'}):
        if action == 'logs':
            return {'logs': logs(key)}
        change(action, key)
    else:
        raise ValueError
    fs = os.statvfs(HOME)
    return dict(apps=[status(k) for k in APPS], image=image_id(),
                total=fs.f_blocks*fs.f_frsize, free=fs.f_bavail*fs.f_frsize)


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if self.path != '/' or not 0 < size <= 256 or self.headers.get('Content-Type') != 'application/json':
                raise ValueError
            result = dispatch(json.loads(self.rfile.read(size)))
            code = 200
        except ValueError:
            code, result = 400, {'error':'Invalid catalogue request.'}
        except Conflict as exc:
            code, result = 409, {'error':str(exc)}
        except (OSError, sp.SubprocessError) as exc:
            print(exc, flush=True)
            code, result = 503, {'error':'Operation failed. Check the app service journal in the terminal.'}
        body = json.dumps(result).encode()
        self.send_response(code)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    if os.getuid() != 1101 or not os.path.ismount(HOME.parent) or os.getenv('LISTEN_FDS') != '1':
        raise SystemExit('Requires the mounted store and manager socket')
    with socketserver.UnixStreamServer('', Handler, bind_and_activate=False) as server:
        server.socket.close()
        server.socket = socket.socket(fileno=3)
        server.serve_forever()
