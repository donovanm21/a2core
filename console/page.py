"""Bundle the matching xterm.js client from the signature-verified ttyd APK."""
import sys
import tarfile
import zlib
from pathlib import Path

with tarfile.open(sys.argv[1], 'r:gz', ignore_zeros=True) as apk:
    binary = apk.extractfile('usr/bin/ttyd').read()
offset = binary.index(bytes.fromhex('1f8b08'))
html = zlib.decompress(binary[offset:], 31).decode()
hook = 'this.socket=new WebSocket(this.options.wsUrl,["tty"]);'
if html.count(hook) != 1 or html.count('<body>') != 1 or 'window.term=' not in html:
    sys.exit('Unexpected ttyd client version. Check the toolbar integration.')
toolbar = Path(__file__).with_name('toolbar.html').read_text()
html = html.replace(hook, hook + 'window.consoleSocket(this.socket);')
html = html.replace('<body>', '<body>' + toolbar)
html = html.replace('<title>ttyd - Terminal</title>', '<title>a2core · Terminal</title>')
if 'name="viewport"' not in html:
    html = html.replace('<head>', '<head><meta name="viewport" content="width=device-width,initial-scale=1">')
print(html)
