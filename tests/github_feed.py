"""GitHub-style HTTPS redirects for the isolated --pull guest only."""
from pathlib import Path
import runpy
import ssl
import subprocess
import sys

feed = runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/serve-updates'))
releases = '/donovanm21/a2core/releases'
cdn = 'release-assets.githubusercontent.com'
prefix = '/github-production-release-asset/test/'


class GitHub(feed['Feed']):
    def redirect(self, url):
        self.send_response(302)
        self.send_header('Location', url)
        self.end_headers()

    def do_GET(self):
        if self.headers['Host'] == 'github.com':
            if self.path == releases+'/latest':
                return self.redirect('https://github.com'+releases+'/tag/v2')
            name = self.path.removeprefix(releases+'/download/v2/')
            if name in feed['files']:
                return self.redirect('https://'+cdn+prefix+name+'?test=signed')
        elif self.headers['Host'] == cdn and self.path.startswith(prefix) and self.path.endswith('?test=signed'):
            self.path = '/'+self.path[len(prefix):].removesuffix('?test=signed')
            return super().do_GET()
        self.send_error(404)


if __name__ == '__main__':
    subprocess.run(['openssl','req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256',
                    '-nodes','-days','1','-subj','/CN=Disposable VM fixture','-addext',
                    'subjectAltName=DNS:github.com,DNS:'+cdn,'-keyout','fixture.key',
                    '-out','fixture.crt'],check=True)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain('fixture.crt','fixture.key')
    with feed['Server'](('127.0.0.1',int(sys.argv[1])),GitHub) as server:
        server.allowed, server.bundle, server.context = '127.0.0.1', Path('release-2'), ctx
        server.serve_forever()
