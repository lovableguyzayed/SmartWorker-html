"""Signed out is signed out, whatever the phone wakes up with.

Signing out was something the phone did by itself: it threw its cookie away.
Android writes that down up to half a minute late, and an app closed sooner woke
up with the cookie from before. The owner had signed out on the munshi's phone,
the munshi opened the app, and it was the owner's business. The same with no
signal: the button led to the browser's error page, the app then showed the
sign-in screen, and with the next signal it was the owner's again.

Now each login has a number and the server ends it (User.ended_logins), and a
sign-out nobody heard is owed until the server has (static/sw.js).

Checked: the old cookies coming back, for each role and each cookie by itself;
that the same person's other phone stays signed in; logins from before there
were numbers; and in a browser with the service worker on, no signal, a line
that carries nothing, an app closed before the answer, a screen kept since
yesterday, a new version of the worker, and the next person signing in.

Runs on a database of its own, made here and thrown away.
"""
import io
import os
import sys
import tempfile
import threading
import time
import zipfile
from datetime import timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import authguard  # noqa: E402
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from flask import Response, request  # noqa: E402
from flask_login import encode_cookie  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, MUNSHI, WORKER = '9811107001', '9811107002', '9811107003'
HOME = {OWNER: '/dashboard', MUNSHI: '/dashboard', WORKER: '/me'}
T = R.today_ist()
R.PHONE_WORKERS = 0
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Malik Zz', OWNER, 'Zz', None, 'malik12345').account_id
    w = m.Worker(account_id=ACC, worker_id='CO001', full_name='Aa 01', phone='9811800401', department='Construction', position='Helper',
                 employee_type='Daily Wage', status='active', join_date=T - timedelta(days=60), pay_type='daily', daily_rate=500)
    db.session.add(w)
    db.session.flush()
    for number, name, role, more in ((MUNSHI, 'Munshi Zz', 'attendance', {}), (WORKER, 'Aa 01', 'worker', {'worker_id': w.id})):
        u = m.User(username=number, email=number + '@x.test', phone=number, full_name=name, role=role, account_id=ACC, **more)
        u.set_password('malik12345')
        db.session.add(u)
    m.db.session.get(m.Account, ACC).last_backup_at = R.now_ist()
    db.session.commit()

HOLD = []                       # what the phone tells of a sign-out is not answered for so many seconds


@app.before_request
def _line():
    if HOLD and request.path == '/api/sign_out':
        time.sleep(HOLD[0])


def ended(who=OWNER):
    with app.app_context():
        return (m.User.query.filter_by(phone=who).one().ended_logins or '').split()


print('== the cookies from before the sign-out come back ==')
app.config['WTF_CSRF_ENABLED'] = False


def sign_in(who):
    authguard.reset_for_tests()
    c = app.test_client()
    c.post('/login', data={'username': who, 'password': 'malik12345'})
    return c


def woken(cookies, only=None):
    """An app that wakes up with these."""
    c = app.test_client()
    for key, cookie in cookies.items():
        if not only or key[2] == only:
            c._cookies[key] = cookie
    return c


def user(c):
    return c.get('/api/session').get_json()['user']


for who, name in ((OWNER, 'the owner'), (MUNSHI, 'a munshi'), (WORKER, 'a worker')):
    phone, second = sign_in(who), sign_in(who)
    disk = dict(phone._cookies)
    inside = phone.get(HOME[who]).status_code
    phone.post('/logout')
    back = woken(disk)
    check('%s: was in, and is out' % name, (inside, back.get(HOME[who]).status_code, user(back), back.get('/').status_code), (200, 302, '', 200))
    check('  by either of the two cookies', [user(woken(disk, only)) for only in ('session', 'remember_token')], ['', ''])
    check('  and is not told that a password was changed', (back.get('/login').headers.get('X-Signed-Out'), 'password was changed' in back.get('/login').get_data(as_text=True)), (None, False))
    check('  the other phone goes on', second.get(HOME[who]).status_code, 200)
    back.post('/login', data={'username': who, 'password': 'malik12345'})
    check('  and this one signs in again', back.get(HOME[who]).status_code, 200)

print('\n== as the phone tells of it ==')
phone = sign_in(OWNER)
check('not without the mark that no other site can send', (phone.post('/api/sign_out').status_code, bool(user(phone))), (400, True))
check('with it', (phone.post('/api/sign_out', headers={'X-Sign-Out': '1'}).get_json(), user(phone)), ({'success': True}, ''))
check('told twice, it is so already', phone.post('/api/sign_out', headers={'X-Sign-Out': '1'}).get_json(), {'success': True})
labour = sign_in(WORKER)
check('a worker too', (labour.post('/api/sign_out', headers={'X-Sign-Out': '1'}).get_json(), user(labour)), ({'success': True}, ''))

print('\n== signed in before there were numbers ==')
with app.app_context():
    MINE = m.User.query.filter_by(phone=MUNSHI).one()
    MINE.ended_logins = None
    MINE = str(MINE.id)
    db.session.commit()


def of_before():
    c = sign_in(MUNSHI)
    with c.session_transaction() as s:
        s['_user_id'] = MINE
    c.set_cookie('remember_token', encode_cookie(MINE, key=app.secret_key))
    return c


phone, second, asleep = of_before(), of_before(), of_before()
disk = dict(phone._cookies)
check('nobody has to sign in again for this', (phone.get('/dashboard').status_code, second.get('/dashboard').status_code), (200, 200))
with phone.session_transaction() as s:
    check('and the login has a number from now on', s['_user_id'].startswith(MINE + '..u'))
check('  the same one with the next thing that is asked', (phone.get('/attendance').status_code, len({user(phone), user(phone)})), (200, 1))
phone.post('/logout')
check('signed out, and the cookie without a number is no good either', user(woken(disk)), '')
check('the other phone, which was used since, goes on', second.get('/dashboard').status_code, 200)
check('one that was not is asked to sign in, once', (asleep.get('/dashboard').status_code, sign_in(MUNSHI).get('/dashboard').status_code), (302, 200))

print('\n== what is kept of it ==')
for _ in range(64):
    phone = sign_in(MUNSHI)
    last = dict(phone._cookies)
    phone.post('/logout')
check('sixty and no more, with the newest in it', (len(ended(MUNSHI)), user(woken(last)), ended(MUNSHI)[-1]), (61, '', '-'))
box = zipfile.ZipFile(io.BytesIO(sign_in(OWNER).get('/settings/backup').data))
check('none of it in a backup', any(b'ended_logins' in box.read(n) for n in box.namelist()), False)
app.config['WTF_CSRF_ENABLED'] = True

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://localhost:%d' % server.server_port
KEPT = """async () => { const out = {}; for (const n of await caches.keys()) out[n] = (await (await caches.open(n)).keys())
    .map((r) => new URL(r.url).pathname).filter((u) => !u.startsWith('/static')); return out; }"""
OWES = "async () => (await caches.keys()).includes('smartworker-owed')"
exe = os.environ.get('UX_CHROME')

with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    wrong = []

    def opened(c, path='/'):
        """The app, started."""
        tab = c.new_page()
        tab.set_default_timeout(12000)
        tab.on('dialog', lambda d: d.accept())
        tab.on('pageerror', lambda e: wrong.append(str(e)[:200]))
        tab.goto(B + path)
        return tab

    def enter(tab, who):
        authguard.reset_for_tests()
        tab.wait_for_function('() => navigator.serviceWorker.controller')
        tab.fill('[name=username]', who)
        tab.fill('[name=password]', 'malik12345')
        tab.keyboard.press('Enter')
        tab.wait_for_url(lambda u: '/login' not in u)

    def new_phone(who):
        tab = opened(browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True), '/login')
        enter(tab, who)
        tab.goto(B + '/profile')
        tab.wait_for_timeout(600)
        return tab

    def leave(tab):
        tab.locator('[data-act=confirmLogout]').first.tap()

    def until(found, seconds=8):
        end = time.time() + seconds
        while time.time() < end:
            if found():
                return True
            time.sleep(0.05)
            tab.wait_for_timeout(20)
        return False

    def again(tab):
        """Closed, and opened."""
        c = tab.context
        tab.close()
        new = opened(c)
        new.wait_for_timeout(400)
        return new

    def asks(tab):
        return tab.evaluate("!!document.querySelector('[name=password]')")

    def signed_in(tab):
        return tab.evaluate("fetch('/api/session', {cache: 'no-store'}).then((r) => r.json()).then((j) => j.user)")

    print('\n== signed out with no signal ==')
    tab = new_phone(OWNER)
    second = new_phone(OWNER)
    many = len(ended())
    tab.context.set_offline(True)
    leave(tab)
    tab.wait_for_url('**/login')
    check('the sign-in screen, and no error', asks(tab))
    tab.evaluate("window.dispatchEvent(new Event('offline')) && 0")         # Android says so once more to a new screen
    until(lambda: tab.locator('.sync-toast').count())
    check('and it says what is needed there, not that attendance will be kept', tab.locator('.sync-toast').first.inner_text().strip(), 'No internet. It is needed to sign in.')
    check('nothing of his is on the phone', {n: v for n, v in tab.evaluate(KEPT).items() if v and n != 'smartworker-owed'}, {'smartworker-v55': ['/login']})
    tab = again(tab)
    check('opened again: the same', asks(tab))
    tab.wait_for_timeout(3000)
    tab.context.set_offline(False)
    tab = again(tab)
    check('with a signal the server hears of it before anything is opened', (tab.evaluate('location.pathname'), signed_in(tab), len(ended()) - many, tab.evaluate(OWES)), ('/', '', 1, False))
    check('his other phone goes on', bool(signed_in(second)))
    second.context.close()

    print('\n== the signal comes back while the sign-in screen is open ==')
    tab.goto(B + '/login')
    enter(tab, OWNER)
    tab.goto(B + '/profile')
    tab.wait_for_timeout(500)
    tab.context.set_offline(True)
    leave(tab)
    tab.wait_for_url('**/login')
    tab.context.set_offline(False)
    many = len(ended())
    enter(tab, MUNSHI)
    tab.wait_for_timeout(500)
    check('the munshi is in at the first try, and the owner out', ('Munshi' in tab.inner_text('body'), len(ended()) - many, tab.evaluate(OWES)), (True, 1, False))
    check('and he stays in', bool(signed_in(again(tab))))

    print('\n== a line that carries nothing, and says it is there ==')
    tab = new_phone(OWNER)
    HOLD.append(9)
    began = time.time()
    leave(tab)
    tab.wait_for_url('**/login', timeout=20000)
    took = time.time() - began
    check('the sign-in screen after a few seconds, not after a minute', (asks(tab), 4 < took < 9.5, tab.evaluate(OWES)), (True, True, True))
    HOLD.clear()
    tab.wait_for_timeout(3500)
    enter(tab, MUNSHI)
    tab.wait_for_timeout(3500)          # what was held is let go by now
    check('the next one signs in, and is not signed out by what was on its way', 'Munshi' in tab.inner_text('body') and bool(signed_in(tab)))
    tab.context.close()

    print('\n== closed before there was an answer ==')
    tab = new_phone(OWNER)
    HOLD.append(4)
    beside = opened(tab.context, '/privacy')            # to look at the phone while that page is on its way
    tab.evaluate("setTimeout(() => document.getElementById('logout-form').submit(), 50) && 0")
    end = time.time() + 2
    while not beside.evaluate(OWES) and time.time() < end:
        beside.wait_for_timeout(50)
    check('it is written down at once', beside.evaluate(OWES))
    tab.close()
    HOLD.clear()
    tab = again(beside)
    check('opened again: nobody is in', signed_in(tab), '')
    tab.context.close()

    print('\n== a screen kept since yesterday ==')
    tab = new_phone(OWNER)
    tab.evaluate("document.querySelector('#logout-form [name=csrf_token]').value = 'of yesterday'")
    leave(tab)
    tab.wait_for_url('**/login')
    check('its form is no good, and it signs out all the same', (asks(tab), signed_in(tab)), (True, ''))
    tab.context.close()

    print('\n== a new version of the app meanwhile ==')
    tab = new_phone(OWNER)
    tab.context.set_offline(True)
    leave(tab)
    tab.wait_for_url('**/login')
    real = app.view_functions['service_worker']

    def newer():
        res = real()
        res.direct_passthrough = False
        return Response(res.get_data(as_text=True).replace("'smartworker-v55'", "'smartworker-v999'"), headers={
            k: v for k, v in res.headers.items() if k.lower() not in ('content-length', 'etag', 'last-modified')})

    app.view_functions['service_worker'] = newer
    tab.context.set_offline(False)
    tab.evaluate("navigator.serviceWorker.getRegistration().then((r) => r.update()).then(() => 0)")
    check('it empties the older stores', until(lambda: 'smartworker-v55' not in tab.evaluate('caches.keys()'), 10))
    check('and still knows what is owed', tab.evaluate(OWES))
    tab = again(tab)
    check('so nobody is in', (signed_in(tab), tab.evaluate(OWES)), ('', False))
    app.view_functions['service_worker'] = real
    tab.context.close()

    print('\n== an ordinary sign-out ==')
    tab = new_phone(MUNSHI)
    leave(tab)
    tab.wait_for_url('**/login')
    check('nothing is owed after it', (asks(tab), tab.evaluate(OWES), signed_in(tab)), (True, False, ''))
    check('nothing went wrong in the page', wrong, [])
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
