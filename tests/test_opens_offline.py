"""The app opens with no signal, and off the phone before the server answers.

Opened with no signal it showed the sign-in screen to somebody signed in: "/",
the address the app starts at, was never kept. In the Android app it did not
get that far; the launch page saw no network and stopped.

Now that it opens, two things matter that did not. A screen kept since
yesterday must not mark people on yesterday's date. And the newer screen has to
be shown when it arrives, not the next time.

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
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import now_ist, today_ist  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, PASSWORD = '9811101001', 'malik12345'
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-62s %s' % (label, repr(got)[:26]))
    else:
        fails.append(label)
        print('  FAIL %-62s got=%r want=%r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, PASSWORD).account_id
    W = []
    for n in range(3):
        w = m.Worker(account_id=ACC, worker_id='ZZ%d' % n, full_name='Zz M%d' % n,
                     phone='900000000%d' % n, department='Z', position='Z', pay_type='daily',
                     daily_rate=500, status='active', employee_type='Daily Wage',
                     join_date=today_ist() - timedelta(days=30))
        db.session.add(w)
        db.session.flush()
        W.append(w.id)
    db.session.commit()


def mark(n, day, status='present'):
    with app.app_context():
        db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=W[n], date=day, status=status,
                                          check_in_time=now_ist()))
        db.session.commit()


def marks():
    with app.app_context():
        return sorted((W.index(r.worker_id), r.date.isoformat(), r.status)
                      for r in m.AttendanceRecord.query.filter_by(account_id=ACC))


SLOW = {'s': 0.0}


@app.before_request
def _slow():
    from flask import request
    if not request.path.startswith('/static/'):
        time.sleep(SLOW['s'])


server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://127.0.0.1:%d' % server.server_port
EXE = os.environ.get('UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
KEPT = """async () => { const out = [];
    for (const k of await caches.keys()) for (const r of await (await caches.open(k)).keys())
        out.push(new URL(r.url).pathname);
    return out.filter((p) => !p.startsWith('/static')); }"""
KEEP = """() => new Promise((done) => { const q = indexedDB.open('smartworker-keep', 1);
    q.onupgradeneeded = () => q.result.createObjectStore('keep', {keyPath: 'key'});
    q.onsuccess = () => { q.result.transaction('keep').objectStore('keep').count().onsuccess =
        (e) => { q.result.close(); done(e.target.result); }; }; })"""
#: The phone kept every screen a day ago, and its own clock has moved on since.
YESTERDAY = """async (day) => { for (const k of await caches.keys()) {
    const c = await caches.open(k);
    for (const r of await c.keys()) { const res = await c.match(r); const h = new Headers(res.headers);
        if (!h.get('X-Kept-At')) continue;
        h.set('X-Kept-At', String(Date.now() - day));
        let body = await res.text();
        body = body.replace(/data-drawn="(\\d+)"/, (_, n) => `data-drawn="${Number(n) - day}"`);
        for (const [a, b] of window.DAYS) body = body.split(a).join(b);
        await c.put(r, new Response(body, {status: 200, headers: h})); } } }"""
TODAY, BEFORE = today_ist(), today_ist() - timedelta(days=1)

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=EXE, args=['--no-sandbox'])
    ctx = br.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True)
    ctx.set_default_timeout(8000)
    errors = []

    def tab():
        pg = ctx.new_page()
        pg.on('pageerror', lambda e: errors.append(str(e)[:120]))
        pg.on('dialog', lambda d: d.accept())
        return pg

    def where(pg):
        return pg.url.replace(B, ''), 'sign in' if pg.locator('#signin-form').count() else (
            'notice' if 'इस फ़ोन में नहीं' in pg.inner_text('body') else 'app')

    pg = tab()
    pg.goto(B + '/login')
    pg.fill('input[name=username]', OWNER)
    pg.fill('input[name=password]', PASSWORD)
    pg.click('#signin-form button[type=submit]')
    pg.wait_for_url(lambda u: '/login' not in u)
    pg.wait_for_function('() => navigator.serviceWorker.controller')
    end = time.time() + 15
    while time.time() < end and '/dues' not in pg.evaluate(KEPT):
        pg.wait_for_timeout(200)
    pg.goto(B + '/dashboard')

    def after_a_save(yes):
        """For 15 seconds after something is saved, the server is asked first."""
        ctx.service_workers[0].evaluate('(yes) => { lastMutationAt = yes ? Date.now() : 0; }', yes)

    after_a_save(False)
    print('== opened with a slow server ==')
    SLOW['s'] = 3
    pg.close()
    pg = tab()
    began = time.time()
    pg.goto(B + '/')
    pg.wait_for_selector('nav.app-bottom-nav')
    check('Home is up before the server has answered', (where(pg), time.time() - began < 1.5),
          (('/dashboard', 'app'), True))

    after_a_save(True)
    SLOW['s'] = 6
    began = time.time()
    pg.goto(B + '/dashboard')
    check('just after a save it waits for the server, but not for ever',
          3 < time.time() - began < 5.5, True)
    after_a_save(False)

    print('\n== the newer screen replaces the kept one ==')
    SLOW['s'] = 0.4
    pg.goto(B + '/workers')
    pg.wait_for_timeout(900)
    with app.app_context():
        db.session.get(m.Worker, W[0]).full_name = 'Zz Badla'
        db.session.commit()
    pg.goto(B + '/workers')
    first = 'Zz Badla' in pg.inner_text('main')
    pg.wait_for_selector('text=Zz Badla')
    check('the old name first, the new one without touching anything', first, False)
    with app.app_context():
        db.session.get(m.Worker, W[0]).full_name = 'Zz Phir'
        db.session.commit()
    pg.goto(B + '/workers')
    pg.fill('input[name=search]', 'zz')
    pg.wait_for_timeout(1500)
    check('not under somebody who is typing', (pg.input_value('input[name=search]'),
          'Zz Badla' in pg.inner_text('main')), ('zz', True))
    pg.fill('input[name=search]', '')
    pg.evaluate('() => document.activeElement.blur()')
    pg.wait_for_selector('text=Zz Phir')
    check('and when they are done, it comes', True, True)
    pg.wait_for_timeout(1200)
    pg.evaluate("() => { document.body.dataset.same = '1'; window.swaps = 0;"
                " document.addEventListener('page:load', () => { swaps += 1; }); }")
    pg.evaluate("() => fetch(location.href, {headers: {Accept: 'text/html'}})")
    pg.wait_for_timeout(1500)
    check('a screen that says the same is left alone', pg.evaluate('() => swaps'), 0)

    print('\n== what is kept, and where ==')
    pg.goto(B + '/scan')
    pg.evaluate("(code) => fetch('/api/worker_lookup?code=' + code).then((r) => r.json())", 'ZZ0')
    pg.wait_for_timeout(300)
    check('no answers in the service worker, only screens',
          [x for x in pg.evaluate(KEPT) if x.startswith('/api')], [])
    check('the worker looked up is in "keep"', pg.evaluate(KEEP), 1)

    print('\n== no signal ==')
    SLOW['s'] = 0
    ctx.set_offline(True)
    pg.close()
    pg = tab()
    began = time.time()
    pg.goto(B + '/')
    check('the app opens on Home, not on the sign-in screen', (where(pg), time.time() - began < 1.5),
          (('/dashboard', 'app'), True))
    check('every main screen opens', [x for x in (
        '/workers', '/attendance', '/payroll', '/transactions', '/settings', '/scan', '/dues')
        if (pg.goto(B + x), where(pg)[1])[1] != 'app'], [])
    pg.goto(B + '/scan')
    found = pg.evaluate("() => fetch('/api/worker_lookup?code=zz0').then((r) => r.json())")
    check('somebody looked up before is still found', found['worker']['name'], 'Zz Phir')
    check('somebody never looked up is a failure, not a page', pg.evaluate(
        "() => fetch('/api/worker_lookup?code=ZZ2').then((r) => r.text(), () => 'failed')"), 'failed')
    pg.goto(B + '/worker/%d/account' % W[2])
    check('a screen never opened says so', where(pg), ('/worker/%d/account' % W[2], 'notice'))
    pg.click('text=होम / Home')
    pg.wait_for_url('**/dashboard')
    pg.goto(B + '/workers')
    pg.locator('a[href="/worker/%d"]' % W[2]).first.tap()
    pg.wait_for_selector('text=This screen is not on this phone yet')
    check('and reached by a tap, leaves him where he was', where(pg), ('/workers', 'app'))

    print('\n== a screen kept since yesterday ==')
    ctx.set_offline(False)
    mark(0, BEFORE)
    pg.goto(B + '/attendance?date=' + BEFORE.isoformat())
    pg.wait_for_timeout(500)
    # Yesterday's screen, as it was drawn yesterday, kept at today's address.
    with ctx.expect_page() as other:
        pg.evaluate("() => window.open('/attendance')")
    other.value.wait_for_load_state()
    other.value.wait_for_timeout(500)
    other.value.close()
    ctx.set_offline(True)
    pg.goto(B + '/attendance')
    pg.evaluate("([a, b]) => { window.DAYS = [[a, b]]; }", [TODAY.isoformat(), BEFORE.isoformat()])
    pg.evaluate(YESTERDAY, 86400 * 1000)
    pg.goto(B + '/attendance')
    pg.wait_for_function('(d) => window.EP_DATE === d', arg=TODAY.isoformat())
    check('the date on it is today', pg.input_value('.att-day input'), TODAY.isoformat())
    check('nobody is shown as marked', (pg.locator('.ep-pill-on').count(),
          pg.inner_text('#ep-stat-present')), (0, '0'))
    check('nor as working now, or with yesterday\'s pay', pg.locator(
        '.ep-group:visible, .ep-extra:visible, .ep-adjust:visible').count(), 0)
    bar = pg.inner_text('#offline-status-text')
    check('the bar says how old the figures are', 'as of %d' % BEFORE.day in bar, True)
    if os.environ.get('SHOT'):
        pg.screenshot(path=os.environ['SHOT'])
    pg.locator('.ep-row[data-worker="%d"] [data-status=present]' % W[1]).tap()
    pg.wait_for_selector('text=On this phone, waiting to upload')
    pg.goto(B + '/scan')
    pg.wait_for_function('(d) => window.SCAN_TODAY === d', arg=TODAY.isoformat())
    check('the scanner too', True, True)
    pg.goto(B + '/transactions')
    pg.wait_for_function('(d) => document.getElementById("txn-date").value === d', arg=TODAY.isoformat())
    check('and a payment', True, True)
    pg.goto(B + '/attendance?date=' + BEFORE.isoformat())
    pg.wait_for_timeout(400)
    check('a day asked for by name stays that day', pg.evaluate('() => EP_DATE'), BEFORE.isoformat())
    ctx.set_offline(False)
    pg.goto(B + '/dashboard')
    end = time.time() + 8
    while time.time() < end and len(marks()) < 2:
        pg.wait_for_timeout(100)
    check('the mark is on today, and yesterday is as it was', marks(),
          sorted([(0, BEFORE.isoformat(), 'present'), (1, TODAY.isoformat(), 'present')]))
    check('no script failed', errors, [])

    print('\n== signing out ==')
    pg.goto(B + '/profile')
    pg.wait_for_timeout(300)
    pg.evaluate("""() => { const f = document.querySelector('form[action$="/logout"]')
        || Object.assign(document.createElement('form'), {method: 'POST', action: '/logout'});
        if (!f.isConnected) { const i = document.createElement('input'); i.name = 'csrf_token';
            i.value = document.querySelector('meta[name=csrf-token]').content; f.append(i);
            document.body.append(f); }
        HTMLFormElement.prototype.submit.call(f); }""")
    pg.wait_for_url('**/login**')
    check('nothing is left in "keep"', pg.evaluate(KEEP), 0)
    ctx.set_offline(True)
    pg.goto(B + '/')
    check('and with no signal the app opens on the sign-in screen', where(pg)[1], 'sign in')
    ctx.set_offline(False)

    print('\n== the Android launch page ==')
    ctx2 = br.new_context(service_workers='block')
    www = ctx2.new_page()
    went = []
    ctx2.route('**/*', lambda r: (went.append(r.request.url), r.abort())
               if 'app.test' in r.request.url else r.fulfill(
        status=200, content_type='text/html' if 'index.html' in r.request.url else 'text/javascript',
        body=open(os.path.join(ROOT, 'www', 'index.html'), encoding='utf-8').read()
        .replace('https://smartworker.onrender.com', 'https://app.test')
        if 'index.html' in r.request.url else 'window.cordova = {};'
        ' navigator.connection.type; window.Connection = {NONE: "none"};'
        ' setTimeout(() => document.dispatchEvent(new Event("deviceready")), 50);'))
    try:
        www.goto('https://localhost/index.html')
        www.wait_for_timeout(600)
    except Exception:
        pass
    check('it opens the app without asking about the network', len(went) >= 1, True)
    went.clear()
    www2 = ctx2.new_page()
    www2.goto('https://localhost/index.html#failed')
    www2.wait_for_timeout(400)
    check('sent back after a failure, it says so and does not go round again',
          (www2.locator('#err-msg').is_visible(), www2.locator('#retry-btn').is_visible(), went),
          (True, True, []))
    www2.evaluate("() => window.dispatchEvent(new Event('online'))")
    www2.wait_for_timeout(400)
    check('and goes when the internet is back', len(went) >= 1, True)

    # A server Android turns away (a certificate nobody vouches for, or a phone
    # whose date is years off) leaves this page where it is and tells it nothing.
    # 204 does the same to a browser. The spinner turned for ever.
    def turned_away(r):
        r.abort() if '/healthz' in r.request.url else r.fulfill(status=204)

    def slow(r):
        r.fulfill(status=200, body='ok') if '/healthz' in r.request.url else r.fulfill(status=204)

    for label, server_does, words in (('turned away without a word: it says what to look at', turned_away, True),
                                      ('a server that is only slow to wake is waited for', slow, False)):
        page = ctx2.new_page()
        page.route('https://app.test/**', server_does)
        page.clock.install()
        page.goto('https://localhost/index.html')
        page.clock.run_for(4000)
        check('  four seconds on, nothing is said yet', page.locator('#refused-msg').is_visible(), False)
        page.clock.run_for(30000)
        page.wait_for_timeout(200)
        check(label, [page.locator(at).is_visible() for at in ('#refused-msg', '#retry-btn', '#err-msg', '#spinner')],
              [words, words, False, not words])
        if words:
            check('  in letters that can be read', page.locator('#refused-msg').evaluate('(e) => [getComputedStyle(e).opacity, parseInt(getComputedStyle(e).fontSize) >= 14]'), ['1', True])
            page.locator('#retry-btn').click()
            check('  pressed: it tries again', [page.locator(at).is_visible() for at in ('#refused-msg', '#spinner')], [False, True])
        page.close()
    with open(os.path.join(ROOT, 'config.xml'), encoding='utf-8') as fh:
        check('config.xml sends it back there', 'name="ErrorUrl" value="https://localhost/index.html#failed"'
              in fh.read(), True)
    br.close()
server.shutdown()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('ALL PASS')
