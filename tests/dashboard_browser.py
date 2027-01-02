"""Use only the disposable VM's enrolled login. Map its TLS name to the loopback forward."""
import base64
import hashlib
import os
import ssl
import subprocess as sp

from playwright.sync_api import sync_playwright


def check(host, login, cert):
    username, password = login.split(':')
    port = int(os.environ.get('A2CORE_HTTPS_PORT','24341'))
    pub = sp.check_output(['openssl','x509','-pubkey','-noout'],input=cert.encode())
    der = sp.check_output(['openssl','pkey','-pubin','-outform','DER'],input=pub)
    pin = base64.b64encode(hashlib.sha256(der).digest()).decode()
    origin = 'https://'+host
    with sync_playwright() as api:
        browser = api.chromium.launch(executable_path=os.environ['A2CORE_TEST_BROWSER'],headless=True,
            args=['--disable-extensions','--no-proxy-server','--ignore-certificate-errors-spki-list='+pin,
                  f'--host-resolver-rules=MAP {host}:443 127.0.0.1:{port}'])
        ctx = browser.new_context(http_credentials={'username':username,'password':password,'origin':origin})
        page = ctx.new_page()
        errors = []
        update_requests = []
        page.on('request', lambda req: update_requests.append(req.url) if req.url.endswith('/api/updates') else None)
        page.on('pageerror',lambda exc: errors.append(str(exc)[:160]))
        page.set_default_timeout(45000)
        page.goto(origin+'/')
        page.wait_for_function("v=>document.querySelector('#hostname')?.textContent===v", arg=host.removesuffix('.local'))
        if os.environ.get('A2CORE_PULL_ACTION'):
            check_pull(page, os.environ['A2CORE_PULL_ACTION'])
            assert not errors, errors
            browser.close()
            return
        for w in (1280,390,320):
            page.set_viewport_size({'width':w,'height':850})
            for view in ('Overview','Services','Maintenance'):
                page.get_by_role('link',name=view,exact=True).click()
                page.locator('#'+view.lower()).wait_for()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (view,w)
        if page.locator('body[data-no-updates]').count():
            assert page.locator('#updates').is_hidden() and not update_requests
        page.get_by_role('link',name='Services').click()
        page.locator('#query').fill('sshd')
        assert page.locator('#units h3').all_text_contents()==['SSH server']
        page.locator('#filter').select_option('other')
        assert page.locator('#units .message').is_visible()
        page.get_by_role('link',name='Maintenance').click()
        page.locator('summary').click()
        assert page.locator('#fingerprint').inner_text().replace(':','').lower()==hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert)).hexdigest()
        page.get_by_role('link',name='Open terminal').click()
        page.wait_for_function("document.querySelector('#state')?.textContent==='Connected' && window.term")
        page.evaluate("window.term.input('echo web-$(id -un)\\r', true)")
        page.wait_for_function("""() => {
            const buf = window.term.buffer.active;
            return Array.from({length:buf.length}, (_,i)=>buf.getLine(i).translateToString(true))
                .some(line=>line.includes('web-operator'));
        }""")
        page.get_by_role('button',name='Back to overview').click()
        page.wait_for_function("v=>document.querySelector('#hostname')?.textContent===v", arg=host.removesuffix('.local'))
        if page.locator('body[data-apps]').count():
            check_catalog(page)
        assert not errors, errors
        browser.close()
    print('Desktop and mobile views, service filtering, certificate and terminal navigation passed.',flush=True)


def check_catalog(page):
    from playwright.sync_api import expect
    page.set_default_timeout(180000)
    page.get_by_role('link',name='Containers').click()
    card = page.locator('#card-heartbeat')
    card.wait_for()
    for width in (1280,390,320):
        page.set_viewport_size({'width':width,'height':850})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
    page.set_viewport_size({'width':390,'height':850})
    def click(name):
        card.get_by_role('button',name=name,exact=True).click()
    def state(label):
        expect(card.locator('.tag')).to_have_text(label,timeout=180000)
    page.on('dialog', lambda dialog: dialog.accept())
    click('Create container')
    state('Stopped')
    click('Start')
    state('Running')
    click('Logs')
    expect(page.locator('#logLines')).to_contain_text('Heartbeat OK', timeout=60000)
    expect(card.locator('.appmetrics b').nth(1)).to_contain_text('MiB',timeout=45000)
    expect(card.locator('.appmetrics b').first).to_contain_text('%',timeout=45000)
    page.locator('#logClose').click()
    click('Restart')
    expect(card.get_by_role('button',name='Stop')).to_be_enabled(timeout=180000)
    start = card.get_by_role('checkbox')
    start.click()
    expect(start).to_be_checked(timeout=90000)
    start.click()
    expect(start).not_to_be_checked(timeout=90000)
    click('Stop')
    state('Stopped')
    click('Remove')
    state('Available')
    page.get_by_role('button',name='Delete image').click()
    page.get_by_role('button',name='Install image').wait_for()
    print('Catalogue lifecycle, image, logs, metrics and autostart controls passed.',flush=True)


def check_pull(page, action):
    page.set_default_timeout(190000)
    page.get_by_role('link',name='Maintenance').click()
    page.wait_for_function("document.getElementById('updateTitle').textContent.includes('Release 2 available')")
    if page.locator('#updateSource').count():  # Older bootstrap consoles only support the private feed.
        source = page.locator('#updateSource')
        assert source.input_value() == 'github'
        assert page.locator('#releaseLink').get_attribute('href') == 'https://github.com/donovanm21/a2core/releases/tag/v2'
        for choice in ('private', 'github'):
            source.select_option(choice)
            page.wait_for_function("""s => document.getElementById('updateSource').value === s &&
                !document.getElementById('checkFeed').disabled &&
                document.getElementById('updateTitle').textContent.includes('Release 2 available')""",arg=choice)
            assert page.locator('#releaseLink').is_visible() == (choice == 'github')
    for width in (1280,390,320):
        page.set_viewport_size({'width':width,'height':850})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.once('dialog',lambda dialog: dialog.dismiss())
    page.locator('#upgradeRelease').click()
    page.once('dialog',lambda dialog: dialog.accept())
    page.locator('#'+action+'Release').click()
    page.wait_for_function("document.getElementById('updateTitle').textContent.includes('Downloading release')")
    if action == 'stage':
        page.wait_for_function("document.getElementById('updateTitle').textContent.includes('staged in slot B')",timeout=360000)
    print('Browser requested '+action+' from the isolated release server.', flush=True)
