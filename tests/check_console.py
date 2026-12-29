"""Read-only HTTPS checks for the live phone. Does not open a shell."""
import base64
import http.client
import ipaddress
import ssl
import sys
from pathlib import Path

host = str(ipaddress.IPv4Address(sys.argv[1]))
private = Path.home() / ".local/share/mobile-linux/private/console"
context = ssl.create_default_context(cafile=private / "issuer.crt")
secret = (private / "password").read_bytes().strip()
login = "Basic " + base64.b64encode(b"a2admin:" + secret).decode()
origin = "https://" + host


def check(path, expected, auth=False, source=None):
    client = http.client.HTTPSConnection(host, context=context, timeout=10)
    headers = {}
    if auth:
        headers["Authorization"] = login
    if source:
        headers["Origin"] = source
    try:
        client.request("GET", path, headers=headers)
        response = client.getresponse()
        data = response.read()
        if response.status != expected:
            raise SystemExit(f"{path} expected {expected}, got {response.status}")
        if path == "/" and auth and b"window.consoleSocket" not in data:
            raise SystemExit("Terminal client missing")
        print(path, "authenticated" if auth else "anonymous", response.status)
    finally:
        client.close()


check("/", 401)
check("/token", 401)
check("/ws", 401, source=origin)
check("/ws", 403, auth=True, source="https://unrelated.invalid")
check("/", 200, auth=True)
check("/token", 200, auth=True)
