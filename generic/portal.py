"""Serve only the hotspot setup form. Drop privileges before accepting requests."""
from html import escape
import http.server
import json
import os
from pathlib import Path
import pwd
import socket
import ssl

from urllib.parse import parse_qs
from wifi import current_zone, zones

ADDRESS = '10.42.0.1'
ZONES = zones()


def options(current):
    items = []
    for name in ['UTC'] + sorted(ZONES - {'UTC'}):
        selected = ' selected' if name == current else ''
        label = name.replace('_', ' ').replace('/', ' / ')
        items.append(f'<option value="{escape(name)}"{selected}>{escape(label)}</option>')
    return ''.join(items).encode()



class Form(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, status=200):
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'")
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get('Host') != ADDRESS or self.path != '/':
            return self.send_error(404)
        self.reply(PAGE)

    def do_POST(self):
        if (self.headers.get('Host') != ADDRESS or self.path != '/'
                or self.headers.get('Origin') != 'https://' + ADDRESS
                or self.headers.get_content_type() != 'application/x-www-form-urlencoded'):
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 1024:
                raise ValueError
            form = parse_qs(self.rfile.read(size).decode(), max_num_fields=3, errors='strict')
            name, key, zone = form['ssid'][0], form['password'][0], form['timezone'][0]
            if zone not in ZONES:
                raise ValueError
            if (not 1 <= len(name.encode()) <= 32 or not 8 <= len(key.encode()) <= 63
                    or not name.isprintable() or not key.isprintable()):
                raise ValueError
        except (ValueError, KeyError):
            return self.reply(PAGE.replace(b'<!--error-->', b'<p>Check the network name, password and time zone.</p>'), 400)
        self.server.credentials = (name, key, zone)
        self.reply(PAGE.split(b'<main>')[0]+b'<main><small>A2 CORE</small><h1>Connecting...</h1><p>The hotspot will close. Watch the phone for the next address. If the connection fails, rejoin this hotspot and try again.</p></main>')


class Portal(http.server.HTTPServer):
    def get_request(self):
        conn, addr = self.socket.accept()
        conn.settimeout(6)
        return context.wrap_socket(conn, server_side=True), addr


if __name__ == '__main__':
    PAGE = Path('/usr/local/share/a2core-console/wifi.html').read_bytes().replace(
        b'<!--zones-->', options(current_zone()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain('/run/a2core-wifi/setup.crt', '/etc/a2core-console/server.key')
    with Portal((ADDRESS, 443), Form) as server:
        server.socket.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, b'wlan0\0')
        user = pwd.getpwnam('nobody')
        os.setgroups([])
        os.setgid(user.pw_gid)
        os.setuid(user.pw_uid)
        server.credentials = None
        while not server.credentials:
            server.handle_request()
        print(json.dumps(server.credentials), flush=True)
