"""Signed in with a signal, and then it is gone: the app does not ask to sign in.

The first screen after signing in is the answer to the sign-in form, and such an
answer is not kept on the phone. The munshi's phone had his list and not his
Home, took that for nobody being signed in, and showed the sign-in screen to
somebody who cannot sign in without a signal. On his first day he could mark
nobody; a worker could not see his own page. It went away by itself once Home
had been opened a second time.

Checked in a browser with the service worker on, as a munshi, a worker and the
owner, a moment after signing in; and that whoever has signed out, or was never
signed in, is still asked.

Runs on a database of its own, made here and thrown away.
"""
import os
import sys
import tempfile
import threading
import time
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
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, MUNSHI, WORKER, NEXT = '9811106001', '9811106002', '9811106003', '9811106004'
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
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    for n in range(4):
        db.session.add(m.Worker(account_id=ACC, worker_id='CO%03d' % (n + 1), full_name='Aa %02d' % n, phone='98118003%02d' % n, department='Construction', position='Helper',
                                employee_type='Daily Wage', status='active', join_date=T - timedelta(days=60), pay_type='daily', daily_rate=500))
    db.session.commit()
    MEN = [w.id for w in m.Worker.query.filter_by(account_id=ACC).order_by(m.Worker.id)]
    for number, name, role, more in ((MUNSHI, 'Pehla Zz', 'attendance', {}), (NEXT, 'Doosra Zz', 'attendance', {}), (WORKER, 'Aa 00', 'worker', {'worker_id': MEN[0]})):
        u = m.User(username=number, email=number + '@x.test', phone=number, full_name=name, role=role, account_id=ACC, **more)
        u.set_password('malik12345')
        db.session.add(u)
    db.session.commit()

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://localhost:%d' % server.server_port
KEPT = """async () => (await Promise.all((await caches.keys()).map(async (n) => (await (await caches.open(n)).keys()).map((r) => new URL(r.url).pathname))))
    .flat().filter((u) => !u.startsWith('/static') && u !== '/login')"""
LOSE = "async (page) => { for (const n of await caches.keys()) await (await caches.open(n)).delete(page, {ignoreVary: true}); }"
exe = os.environ.get('UX_CHROME')

with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    wrong = []

    def new_phone():
        c = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True)
        return opened(c)

    def opened(c, path='/login'):
        """The app, started."""
        tab = c.new_page()
        tab.set_default_timeout(9000)
        tab.on('dialog', lambda d: d.accept())
        tab.on('pageerror', lambda e: wrong.append(str(e)[:200]))
        tab.goto(B + path)
        return tab

    def sign_in(tab, who):
        authguard.reset_for_tests()
        tab.wait_for_function('() => navigator.serviceWorker.controller')
        tab.fill('[name=username]', who)
        tab.fill('[name=password]', 'malik12345')
        tab.keyboard.press('Enter')
        tab.wait_for_url(lambda u: '/login' not in u)

    def until(found, seconds=6):
        end = time.time() + seconds
        while time.time() < end:
            if found():
                return True
            tab.wait_for_timeout(50)
        return False

    def again():
        """Closed, and opened with no signal: where it opens, and whether it asks to sign in."""
        c = tab.context
        tab.close()
        new = opened(c, '/')
        new.wait_for_timeout(500)
        return new, seen(new)

    def seen(tab):
        return tab.evaluate("[location.pathname, !!document.querySelector('[name=password]')]")

    def marks():
        with app.app_context():
            return m.AttendanceRecord.query.execution_options(include_all_tenants=True).count()

    print('== nobody has signed in ==')
    tab = new_phone()
    tab.evaluate('() => navigator.serviceWorker.ready.then(() => 0)')
    tab.wait_for_timeout(700)
    tab.context.set_offline(True)
    tab, at = again()
    check('the sign-in screen, as before', at[1])
    tab.context.set_offline(False)

    print('\n== a munshi signs in, and the signal goes ==')
    tab.goto(B + '/login')
    sign_in(tab, MUNSHI)
    check('his first screen is on the phone at once', until(lambda: '/dashboard' in tab.evaluate(KEPT), 3))
    until(lambda: '/attendance' in tab.evaluate(KEPT))
    tab.locator('.app-bottom-nav a[href="/attendance"]').tap()
    tab.wait_for_url('**/attendance')
    tab.context.set_offline(True)
    tab.wait_for_timeout(200)
    tab.locator('.app-bottom-nav a[href="/dashboard"]').tap()
    tab.wait_for_timeout(500)
    check('Home is Home', (seen(tab), 'Pehla' in tab.inner_text('body')), (['/dashboard', False], True))
    check('with nothing said twice on it', tab.locator('.alert').count(), 0)
    tab, at = again()
    check('and the app opens there', at, ['/dashboard', False])
    tab.locator('.app-bottom-nav a[href="/attendance"]').tap()
    tab.wait_for_url('**/attendance')
    tab.locator('.ep-row [data-status=present]').first.tap()
    until(lambda: '1' in tab.inner_text('#offline-status-text'))
    tab.context.set_offline(False)
    check('whom he marks that morning is marked', until(lambda: marks() == 1))

    print('\n== when Home is not there after all ==')
    tab.wait_for_timeout(1500)              # it is asked for again when an entry has been sent
    tab.evaluate(LOSE, '/dashboard')
    c = tab.context
    tab.close()
    tab = opened(c, '/')
    tab.wait_for_timeout(400)
    check('with a signal the server is asked, and it is Home', seen(tab), ['/dashboard', False])
    tab.evaluate(LOSE, '/dashboard')
    c.set_offline(True)
    tab, at = again()
    check('without one, the list he works on', at, ['/attendance', False])
    tab.goto(B + '/worker/%d' % MEN[2])
    tab.wait_for_timeout(300)
    check('and a screen that is not here says so, and does not ask who he is', (seen(tab)[1], 'इस फ़ोन में नहीं है' in tab.inner_text('body')), (False, True))
    c.set_offline(False)

    print('\n== he signs out, and somebody else signs in ==')
    tab.goto(B + '/profile')
    tab.wait_for_timeout(300)
    tab.evaluate("document.querySelector('form[action$=\"/logout\"]').requestSubmit()")
    tab.wait_for_url('**/login')
    until(lambda: not tab.evaluate(KEPT))
    check('nothing of his is left', tab.evaluate(KEPT), [])
    tab.context.set_offline(True)
    tab, at = again()
    check('and the app asks to sign in', at[1])
    tab.context.set_offline(False)
    tab.goto(B + '/login')
    sign_in(tab, NEXT)
    until(lambda: '/dashboard' in tab.evaluate(KEPT), 3)
    tab.context.set_offline(True)
    tab, at = again()
    check('the next one gets their own Home', (at, [n for n in ('Pehla', 'Doosra') if n in tab.inner_text('body')]), (['/dashboard', False], ['Doosra']))
    tab.context.close()

    print('\n== a worker, on his own phone ==')
    tab = new_phone()
    sign_in(tab, WORKER)
    check('his page is on the phone at once', until(lambda: '/me' in tab.evaluate(KEPT), 3))
    check('and nothing that is not his', [u for u in tab.evaluate(KEPT) if u != '/me'], [])
    tab.context.set_offline(True)
    tab, at = again()
    check('the app opens there', (at, 'Aa 00' in tab.inner_text('body')), (['/me', False], True))
    tab.context.close()

    print('\n== the owner ==')
    tab = new_phone()
    sign_in(tab, OWNER)
    check('as quickly', until(lambda: '/dashboard' in tab.evaluate(KEPT), 3))
    tab.context.set_offline(True)
    tab, at = again()
    check('and the app opens at Home', at, ['/dashboard', False])
    check('nothing went wrong in the page', wrong, [])
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
