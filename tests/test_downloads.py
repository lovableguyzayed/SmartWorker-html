"""A download ends with a file, where its owner will look for it.

Three ways it did not:

  * "Download a backup" was a link, and a link is a screen to app.js. The zip
    was drawn on the page as text, in the app and in a browser alike. An owner
    who pressed it before every update had no backup at all.
  * In the Android app a PDF or an ID card was written to Android/data, which
    file managers have hidden since Android 11.
  * In an older app nothing could be written, and the screen said "Downloaded".

Every such button is pressed here: in a browser, in the app, in an app from
before Downloads were possible, and in one from before the bridge.
"""
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
DB = os.path.join(tmp, 't.db')
os.environ['DATABASE_URL'] = 'sqlite:///' + DB
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

from playwright.sync_api import sync_playwright

EXE = os.environ.get('UX_CHROME',
                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
PORT = 5217
B = 'http://127.0.0.1:%d' % PORT
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-58s %s' % (label, repr(got)[:30]))
    else:
        fails.append(label)
        print('  FAIL %-58s got=%r want=%r' % (label, got, want))


SEED = '''
import sys
sys.path.insert(0, %r)
from app import app, db
import routes, bulk, models as m
from timeutil import today_ist
from datetime import timedelta
with app.app_context():
    a = routes.create_owner('Zztest Malik', '9811100101', 'Zztest', None, 'pehla12345')
    for n in range(1, 9):
        db.session.add(m.Worker(
            id=100 + n, full_name='Zztest Mazdoor %%d' %% n, worker_id='ZZ00%%d' %% n,
            phone='981110019%%d' %% n, position='Helper', department='Site',
            employee_type='Daily Wage', pay_type='daily', daily_rate=500,
            join_date=today_ist() - timedelta(days=30), status='active',
            account_id=a.account_id))
    db.session.flush()
    u = m.User(username='zzmukadam', email='zz@x.test', phone='9811100191',
               full_name='Zztest Mukadam', role='worker', account_id=a.account_id,
               worker_id=101, can_mark_attendance=True, can_record_transactions=True,
               assigned_worker_ids='107,108')
    u.set_password('pehla12345')
    db.session.add(u); db.session.commit()
''' % ROOT
log = open(os.path.join(tmp, 'server.log'), 'w')
server = subprocess.Popen(
    [sys.executable, '-c',
     SEED + "app.run(host='127.0.0.1', port=%d, threaded=True)" % PORT],
    cwd=ROOT, stdout=log, stderr=log)


def until(pg, script, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if pg.evaluate(script):
                return True
        except Exception:
            pass
        pg.wait_for_timeout(50)
    return False


def sign_in(pg, who):
    pg.goto(B + '/login')
    pg.fill('input[name=username]', who)
    pg.fill('input[name=password]', 'pehla12345')
    pg.click('#signin-form button[type=submit]')
    pg.wait_for_url(lambda u: '/login' not in u, timeout=20000)


PHONE = 'Mozilla/5.0 (Linux; Android 14; %s) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36'
CHROME = PHONE % 'Pixel'
OLD_APP = PHONE % 'Pixel; wv'
APP = OLD_APP + ' SmartWorkerApp/1'

# The app as its page sees it: the file plugin, the opener and the bridge. Only
# the far side of the bridge is pretended; test_native_bridge.py and the APK
# build look after that.
SHELL = """(knows) => {
    const dir = 'file:///storage/emulated/0/Android/data/com.smartworker.app/files/';
    window.said = [];
    window.cordova = {
        file: {externalDataDirectory: dir},
        plugins: {fileOpener2: {open: (path, mime, cb) => {
            said.push(['open', path, mime]); cb.success(); }}},
        exec: (ok, no, service, action, args) => {
            if (action === 'saveToDownloads' && !knows) { no('Invalid action'); return; }
            said.push([action].concat(args)); ok(); }};
    window.resolveLocalFileSystemURL = (where, ok) => ok({getFile: (name, how, found) =>
        found({nativeURL: where + name, createWriter: (go) => {
            const w = {write: (blob) => { said.push(['write', name, blob.size]);
                                          setTimeout(() => w.onwriteend(), 5); }};
            go(w); }})});
}"""
TOLD = "() => [...document.querySelectorAll('#ms-toasts .ms-toast')].map((e) => e.textContent).join(' | ')"


try:
    for _ in range(60):
        try:
            urllib.request.urlopen(B + '/login', timeout=1)
            break
        except Exception:
            time.sleep(0.5)
    else:
        print(open(log.name).read()[-2000:])
        sys.exit('could not start a server on %s' % B)

    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=EXE, args=['--no-sandbox'])
        def phone(ua, bridge=None):
            ctx = br.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True,
                                 has_touch=True, service_workers='block', user_agent=ua)
            pg = ctx.new_page()
            pg.on('dialog', lambda d: d.accept())
            sign_in(pg, '9811100101')

            def go(path):
                pg.goto(B + path)
                pg.wait_for_timeout(250)
                if bridge is not None:
                    pg.evaluate(SHELL, bridge)
            return ctx, pg, go

        BUTTONS = (
            ('/settings', "document.querySelector('[data-export-url*=backup]').click()", '.zip'),
            ('/dues', "document.querySelector('a[href*=xlsx]').click()", '.xlsx'),
            ('/profile', "document.querySelector('[data-export-url]').click()", '.xlsx'),
            ('/payroll', "document.querySelector('[data-export-url*=csv]').click()", '.csv'),
            ('/id_card/101', 'downloadPNG()', '.png'),
            ('/id_card/101', 'downloadPDF()', '.pdf'),
            ('/payroll/slip/101', 'downloadPDF()', '.pdf'),
            ('/worker/101/report', 'downloadPDF()', '.pdf'))

        print('== in a browser ==')
        ctx, pg, go = phone(CHROME)
        for path, press, ending in BUTTONS:
            go(path)
            with pg.expect_download(timeout=15000) as waiting:
                pg.evaluate('() => { %s }' % press)
            got = waiting.value
            check('%s gives a %s' % (path, ending), got.suggested_filename.endswith(ending),
                  True)
            if ending == '.zip':
                with zipfile.ZipFile(got.path()) as z:
                    check('   it opens, with the workers in it',
                          (z.testzip(), any('workers.csv' in n for n in z.namelist()),
                           b'Zztest Mazdoor 1' in b''.join(z.read(n) for n in z.namelist())),
                          (None, True, True))
                check('   and the screen is still the screen', pg.url.endswith('/settings'),
                      True)

        print('\n== the ID card makes a new QR code ==')
        go('/id_card/101')
        pg.evaluate('() => { generateNewQR(); }')
        pg.wait_for_timeout(1200)
        check('it is made', 'New QR code generated successfully' in pg.inner_text('body'), True)

        print('\n== signed out ==')
        go('/settings')
        ctx.clear_cookies()
        files = []
        pg.on('download', lambda d: files.append(d.suggested_filename))
        pg.evaluate('() => { %s }' % BUTTONS[0][1])
        pg.wait_for_timeout(1000)
        check('the sign-in screen is not saved as a backup',
              (files, 'Could not save' in pg.evaluate(TOLD)), ([], True))
        ctx.close()

        print('\n== in the app ==')
        ctx, pg, go = phone(APP, True)
        for path, press, ending in BUTTONS:
            go(path)
            pg.evaluate('() => { %s }' % press)
            until(pg, "() => said.some((s) => s[0] === 'open')", 15)
            said = pg.evaluate('() => said')
            steps = [s[0] for s in said]
            to = next((s for s in said if s[0] == 'saveToDownloads'), ['', '', '', ''])
            check('%s %s is written, put in Downloads, opened' % (path, ending),
                  (steps, to[3].endswith(ending), ';' in to[2]),
                  (['write', 'saveToDownloads', 'open'], True, False))
        check('and it says where', 'Saved in Downloads: ' in pg.evaluate(TOLD), True)
        ctx.close()

        print('\n== in an app from before Downloads were possible ==')
        ctx, pg, go = phone(APP, False)
        go('/id_card/101')
        pg.evaluate('() => { downloadPNG(); }')
        until(pg, "() => said.some((s) => s[0] === 'open')", 15)
        pg.wait_for_timeout(200)
        told = pg.evaluate(TOLD)
        check('it opens, and does not claim Downloads',
              ('is not in Downloads' in told, 'Saved in Downloads' in told), (True, False))
        ctx.close()

        print('\n== in one from before the bridge ==')
        ctx, pg, go = phone(OLD_APP)
        pg.evaluate("""() => fetch('/language/hi', {method: 'POST',
            body: new URLSearchParams({csrf_token: document.querySelector(
                'meta[name=csrf-token]').content})}).then(() => 0)""")
        go('/id_card/101')
        pg.evaluate('() => { downloadPNG(); }')
        until(pg, "() => document.querySelector('#ms-toasts .ms-toast')", 15)
        check('it says the app is old, in Hindi', 'यह ऐप पुरानी है' in pg.evaluate(TOLD), True)
        ctx.close()

        print('\n== a file is not kept as a page ==')
        ctx = br.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True,
                             has_touch=True)
        pg = ctx.new_page()
        sign_in(pg, '9811100101')
        pg.wait_for_function('() => navigator.serviceWorker.controller')
        pg.goto(B + '/settings')
        with pg.expect_download():
            pg.evaluate('() => { %s }' % BUTTONS[0][1])
        pg.wait_for_timeout(500)
        check('last month\'s backup is not handed out again', pg.evaluate("""async () => {
            for (const k of await caches.keys())
                if (await (await caches.open(k)).match('/settings/backup', {ignoreVary: true}))
                    return true;
            return false; }"""), False)
        br.close()
finally:
    server.terminate()
    log.close()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    print(open(log.name).read()[-1200:])
    sys.exit(1)
print('every download ends with a file')
