"""One phone, two people: the second must not see the first one's workers.

The service worker keeps every screen so it opens at once and works without
signal. It used to keep them through a sign-out as well. Signed out, /payroll
still opened with the figures on it; and a new business registered on the same
phone opened /workers and was shown the old one's men by name.

The server was never at fault -- it answers each business with its own rows --
so no server test could see this. It is walked here in a real browser with the
service worker on, for each way the person can change:

    sign out                    -> nothing of theirs is left on the phone
    sign out, press Back        -> the old screen does not return
    register / sign in          -> the newcomer sees only their own workers
    session ends by itself      -> the pages go as soon as the server says so
    sign out with no signal     -> the pages go anyway
    a reply that arrives late   -> is not written back after the sign-out

It runs on a database of its own, made here and thrown away.
"""
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)

fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-58s %s' % (label, repr(got)[:30]))
    else:
        fails.append(label)
        print('  FAIL %-58s got=%r want=%r' % (label, got, want))


def read(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as fh:
        return fh.read()


print('== every address that signs somebody in or out is on the list ==')
sw = read('static/sw.js')
listed = re.findall(r"'([^']+)'",
                    re.search(r'SESSION_PATHS = \[(.*?)\]', sw, re.S).group(1))
route, found = None, set()
for line in read('routes.py').splitlines():
    hit = re.match(r"@app\.route\('([^']+)'(.*)", line)
    if hit:
        route = (hit.group(1), 'POST' in hit.group(2))
    # The same person, who has just changed the password: nobody new to hide
    # the kept screens from. They would all go with every new password. And the
    # two that the routes call to do it, which are not under any address.
    if line.startswith(('def stay_signed_in(', 'def sign_in(', 'def sign_out(')):
        route = None
    # A GET that signs somebody out (/me, for an unlinked login) ends at
    # /login, which the worker notices by itself; that is walked below.
    if route and re.match(r'\s+(login_user|logout_user|sign_in|sign_out)\(', line) and route[1]:
        found.add(route[0].split('/<')[0])
check('sign-in routes were found', len(found) >= 5, True)
check('none is missing from sw.js', sorted(found - set(listed)), [])

# A database of its own: this test registers a business.
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

from playwright.sync_api import sync_playwright

EXE = os.environ.get('UX_CHROME',
                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
PORT = 5187
B = 'http://127.0.0.1:%d' % PORT
OLD_MAN = 'Zztest Purana Mazdoor'

# /slow stands in for a page still on its way when the person signs out.
SERVER = '''
import sys, time
sys.path.insert(0, %r)
from app import app, db
import routes, bulk, models as m
from flask_login import login_required
from datetime import date
@app.route('/slow-page')
@login_required
def slow_page():
    time.sleep(3)
    return '<html>SLOW SECRET</html>'
with app.app_context():
    a = routes.create_owner('Zztest Pehla Malik', '9811100011', 'Zztest Pehla',
                            None, 'pehla12345')
    w = m.Worker(full_name=%r, worker_id='ZZ001', phone='9811100099',
                 position='Helper', department='Site', join_date=date(2026, 1, 1),
                 employee_type='Daily Wage', pay_type='daily',
                 daily_rate=500, status='active', account_id=a.account_id)
    db.session.add(w); db.session.commit()
app.run(host='127.0.0.1', port=%d, threaded=True)
''' % (ROOT, OLD_MAN, PORT)
log = open(os.path.join(tmp, 'server.log'), 'w')
server = subprocess.Popen([sys.executable, '-c', SERVER], cwd=ROOT,
                          stdout=log, stderr=log)

PAGES = """async () => {
    const out = [];
    for (const k of await caches.keys())
        for (const r of await (await caches.open(k)).keys()) {
            const u = new URL(r.url);
            if (!u.pathname.startsWith('/static/') && u.pathname !== '/login')
                out.push(u.pathname);
        }
    return out.sort();
}"""
LOGOUT = """() => {
    const f = document.createElement('form');
    f.method = 'POST'; f.action = '/logout';
    const i = document.createElement('input');
    i.name = 'csrf_token';
    i.value = document.querySelector('meta[name=csrf-token]').content;
    f.append(i); document.body.append(f);
    HTMLFormElement.prototype.submit.call(f);
}"""


def to_sign_in(pg):
    """The screen may be going there by itself at that very moment: a quarter of a
    minute after it opened it asks for the daily copy, and learns that nobody is
    signed in (onphone.js)."""
    for _ in range(4):
        try:
            pg.goto(B + '/login')
            return
        except Exception:
            pg.wait_for_timeout(500)


def sign_in(pg, mobile, password):
    to_sign_in(pg)
    pg.fill('input[name=username]', mobile)
    pg.fill('input[name=password]', password)
    pg.click('#signin-form button[type=submit]')
    pg.wait_for_selector('nav.app-bottom-nav', timeout=20000)


def fill_cache(pg):
    """Signed in as the first owner, with their screens on the phone."""
    sign_in(pg, '9811100011', 'pehla12345')
    pg.wait_for_function('navigator.serviceWorker.controller')
    pg.goto(B + '/dashboard')
    pg.goto(B + '/payroll')
    pg.goto(B + '/workers')
    pg.wait_for_timeout(500)
    return pg.evaluate(PAGES)


try:
    for _ in range(60):
        try:
            urllib.request.urlopen(B + '/login', timeout=1)
            break
        except Exception:
            time.sleep(0.5)
    else:
        log.flush()
        print(open(log.name).read()[-2000:])
        sys.exit('could not start a server on %s' % B)

    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=EXE, args=['--no-sandbox'])

        def phone():
            ctx = br.new_context(viewport={'width': 360, 'height': 740},
                                 is_mobile=True, has_touch=True)
            return ctx, ctx.new_page()

        print('\n== signing out ==')
        ctx, pg = phone()
        held = fill_cache(pg)
        # Without this every check below would pass on an empty cache.
        check('the screens were on the phone first', '/workers' in held, True)
        check('with the worker named on them', OLD_MAN in pg.content(), True)
        pg.evaluate('fetch("/slow-page", {headers: {Accept: "text/html"}})'
                    '.catch(() => {}) && 0')
        pg.wait_for_timeout(300)
        pg.evaluate(LOGOUT)
        pg.wait_for_url('**/login*')
        check('no page is left', pg.evaluate(PAGES), [])
        pg.wait_for_timeout(3500)
        ctx.set_offline(True)
        pg3 = ctx.new_page()
        try:
            pg3.goto(B + '/workers')
        except Exception:
            pass
        check('with no signal the sign-in screen opens instead',
              'id="signin-form"' in pg3.content(), True)
        pg3.close()
        ctx.set_offline(False)
        check('a late reply is not written back', pg.evaluate(PAGES), [])
        pg.go_back()
        pg.wait_for_timeout(1200)
        check('Back does not bring the workers back', OLD_MAN in pg.content(), False)
        # Past the 15 seconds in which every page is fetched fresh anyway.
        # The leak only showed after them.
        pg.goto(B + '/login')
        pg.wait_for_timeout(15500)
        pg.goto(B + '/workers')
        check('16s later /workers asks for a sign-in', '/login' in pg.url, True)

        print('\n== a second business on the same phone ==')
        pg.goto(B + '/register')
        pg.fill('[name=full_name]', 'Zztest Doosra Malik')
        pg.fill('[name=mobile]', '9811100022')
        pg.fill('[name=password]', 'doosra12345')
        pg.press('[name=password]', 'Enter')
        pg.locator('#first-departments a').click(timeout=20000)      # which departments: later
        pg.wait_for_selector('nav.app-bottom-nav', timeout=20000)
        pg.wait_for_timeout(15500)
        pg.goto(B + '/workers')
        check('the newcomer is on their own list', '/workers' in pg.url, True)
        check('and does not see the old worker', OLD_MAN in pg.content(), False)
        ctx.close()

        print('\n== signing in over somebody else ==')
        ctx, pg = phone()
        fill_cache(pg)
        ctx.clear_cookies()   # gone without a sign-out
        pg.wait_for_timeout(15500)
        sign_in(pg, '9811100022', 'doosra12345')
        pg.wait_for_timeout(15500)
        pg.goto(B + '/workers')
        check('the second owner sees only their own', OLD_MAN in pg.content(), False)
        ctx.close()

        print('\n== the session ends by itself ==')
        ctx, pg = phone()
        fill_cache(pg)
        ctx.clear_cookies()
        pg.evaluate('fetch("/payroll", {headers: {Accept: "text/html"}}).then(() => 0)')
        pg.wait_for_url('**/login')
        check('the first refusal empties the phone, and it goes to the sign-in screen by itself', pg.evaluate(PAGES), [])
        ctx.close()

        print('\n== signing out with no signal ==')
        ctx, pg = phone()
        fill_cache(pg)
        ctx.set_offline(True)
        pg.evaluate(LOGOUT)
        pg.wait_for_timeout(1500)
        pg2 = ctx.new_page()
        try:
            pg2.goto(B + '/workers')
        except Exception:
            pass
        check('the workers do not open', OLD_MAN in pg2.content(), False)
        ctx.close()

        print('\n== the same person still gets speed and offline ==')
        ctx, pg = phone()
        fill_cache(pg)
        ctx.set_offline(True)
        pg.goto(B + '/workers')
        check('their own screen opens with no signal', OLD_MAN in pg.content(), True)
        ctx.close()
        br.close()
finally:
    server.terminate()
    log.close()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('the next person on the phone starts with nothing of the last one')
