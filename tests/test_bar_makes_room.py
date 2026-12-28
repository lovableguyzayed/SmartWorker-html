"""The red bar that says there is no signal does not lie over the screen.

It covered more than half of the name of every screen and a third of the
buttons beside it. Now the screen goes down by the height of the bar, and up
again when it goes. (makeRoom in static/js/offline-sync.js)

What must not come of that: the screen moving under a thumb. Whoever is marking
one name after another would press the wrong man's button. So it moves when they
pause; the names stay where they are on a list that is scrolled; and a press in
the very moment it moves does nothing.

Checked in a browser with the service worker on, at the size of a small phone.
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
from flask import request  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, WORKER = '9811105021', '9811105022'
T = R.today_ist()
R.PHONE_WORKERS = 1
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    for n in range(24):
        w = m.Worker(account_id=ACC, worker_id='CO%03d' % (n + 1), full_name='Aa %02d' % n, phone='98118002%02d' % n, department='Construction', position='Helper',
                     employee_type='Daily Wage', status='active', join_date=T - timedelta(days=60), pay_type='daily', daily_rate=500)
        db.session.add(w)
        db.session.flush()
        if n < 9:
            at = R.now_ist().replace(hour=8, minute=0, second=0, microsecond=0)
            db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=w.id, date=T, status='present', check_in_time=at))
    FIRST = m.Worker.query.filter_by(account_id=ACC).order_by(m.Worker.id).first().id
    me = m.User(username=WORKER, email='w5@x.test', phone=WORKER, full_name='Aa 00', role='worker', account_id=ACC, worker_id=FIRST)
    me.set_password('malik12345')
    db.session.add(me)
    for account in m.Account.query.all():
        account.last_backup_at = R.now_ist()
    db.session.commit()

BUSY = []                       # nobody answers what is sent


@app.before_request
def _line():
    return ('busy', 503) if BUSY and request.method == 'POST' else None


server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://localhost:%d' % server.server_port
SCREENS = ['/dashboard', '/attendance', '/workers', '/payroll', '/transactions', '/dues', '/assignments', '/settings', '/notifications', '/scan', '/profile',
           '/closures', '/add_worker', '/reminders', '/worker/%d' % FIRST]
KEEP = "(all) => all.reduce((before, u) => before.then(() => fetch(u, {headers: {Accept: 'text/html', 'X-For-Phone': '1'}})).then((r) => r.text()), Promise.resolve()).then(() => 0)"
# How much of the name of the screen, and of what can be pressed beside it, is under the bar.
UNDER = """() => { const bar = document.getElementById('offline-indicator').getBoundingClientRect();
    return [document.querySelector('header h1, h1'), ...document.querySelectorAll('header a, header button')].filter((e) => e && e.offsetParent)
        .map((e) => Math.max(0, Math.round(bar.bottom - e.getBoundingClientRect().top))).filter(Boolean).length; }"""
ROOM = "() => [document.getElementById('offline-indicator').offsetHeight, document.querySelector('.bar-room').offsetHeight]"
# Where the top of the screen is, in every frame from the first. Its place, and
# not where the opening of a screen has it slide in from.
WATCH = """window.TOPS = []; (function look() { const s = document.getElementById('mobile-app');
    if (s && s.firstElementChild) TOPS.push(s.offsetTop); requestAnimationFrame(look); })();"""
exe = os.environ.get('UX_CHROME')

with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    wrong = []

    def phone(who, home):
        authguard.reset_for_tests()
        c = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True)
        tab = c.new_page()
        tab.set_default_timeout(9000)
        tab.on('dialog', lambda d: d.accept())
        tab.on('pageerror', lambda e: wrong.append(str(e)[:200]))
        tab.goto(B + '/login')
        tab.evaluate("""() => fetch('/language/hi', {method: 'POST', headers: {'X-CSRFToken': document.querySelector('meta[name=csrf-token]').content}})
            .then(() => navigator.serviceWorker.ready).then(() => 0)""")
        tab.goto(B + '/login')
        tab.fill('[name=username]', who)
        tab.fill('[name=password]', 'malik12345')
        tab.keyboard.press('Enter')
        tab.wait_for_url('**' + home)
        tab.wait_for_function('() => navigator.serviceWorker.controller')
        return tab

    def until(found, seconds=8):
        end = time.time() + seconds
        while time.time() < end:
            if found():
                return True
            tab.wait_for_timeout(40)
        return False

    def go(path):
        tab.locator('.app-bottom-nav a[href="%s"]' % path).tap()
        tab.wait_for_url('**' + path)
        tab.wait_for_timeout(450)

    def signal(there):
        tab.context.set_offline(not there)

    def top(where):
        return round(tab.locator(where).first.bounding_box()['y'])

    tab = phone(OWNER, '/dashboard')
    tab.evaluate(KEEP, SCREENS)
    print('== with a signal nothing is different ==')
    check('no bar, and no room for one', tab.evaluate(ROOM), [0, 0])
    check('the screen begins at the top', top('header'), 0)

    print('\n== the signal goes, and comes ==')
    tab.wait_for_timeout(1300)
    signal(False)
    check('the screen makes as much room as the bar is high', until(lambda: tab.evaluate(ROOM)[0] == tab.evaluate(ROOM)[1] > 0))
    HIGH = tab.evaluate(ROOM)[0]
    check('and begins under it', top('header'), HIGH)
    signal(True)
    check('then goes back', until(lambda: tab.evaluate(ROOM) == [0, 0]) and top('header'), 0)

    print('\n== every screen with no signal ==')
    signal(False)
    covered = {}
    for path in SCREENS:
        tab.goto(B + path, wait_until='domcontentloaded')
        tab.wait_for_timeout(250)
        if tab.evaluate(UNDER) or not tab.evaluate(ROOM)[1]:
            covered[path] = tab.evaluate(UNDER)
    check('nothing at the top of %d screens is under the bar' % len(SCREENS), covered, {})
    tab.context.add_init_script(WATCH)
    tab.goto(B + '/attendance')
    tab.wait_for_timeout(600)
    check('opened with no signal, the screen is in its place from the first moment', sorted(set(tab.evaluate('TOPS'))), [HIGH])
    tab.evaluate('TOPS.length = 0')
    go('/payroll')
    go('/attendance')
    check('and does not jump from one screen to the next', sorted(set(tab.evaluate('TOPS'))), [HIGH])
    tab.evaluate("() => { const h = document.querySelector('.ep-group'); scrollTo(0, h.getBoundingClientRect().top + scrollY + 200); }")
    tab.wait_for_timeout(200)
    check('a heading that stays at the top of the list stays under the bar', top('.ep-group'), HIGH)
    tab.evaluate("() => { document.documentElement.style.fontSize = '30px'; return updateOfflineUI(); }")
    check('with large letters the bar is higher, and so is the room', until(lambda: tab.evaluate(ROOM)[0] == tab.evaluate(ROOM)[1] > HIGH))
    tab.emulate_media(media='print')
    check('on paper there is neither', tab.evaluate(ROOM), [0, 0])
    tab.emulate_media(media='screen')

    print('\n== a signal, and something still to be sent ==')
    tab.goto(B + '/attendance')
    tab.locator('.ep-row[data-left] [data-status=present]').first.tap()
    BUSY.append(1)
    signal(True)
    check('the bar says so', until(lambda: '1' in tab.inner_text('#offline-status-text') and 'bg-yellow-500' in tab.get_attribute('#offline-indicator', 'class')))
    tab.wait_for_timeout(1400)
    tab.evaluate('TOPS.length = 0')
    go('/payroll')
    go('/dashboard')
    check('and does not jump either from one screen to the next', sorted(set(tab.evaluate('TOPS'))), [HIGH])
    BUSY.clear()
    tab.evaluate('syncPendingItems()')
    check('when it is sent the room goes', until(lambda: tab.evaluate(ROOM) == [0, 0]))

    print('\n== somebody is marking ==')
    tab.goto(B + '/attendance')
    tab.wait_for_timeout(1500)
    row = '.ep-row[data-left]'
    before = top(row)
    tab.touchscreen.tap(180, tab.locator(row).first.bounding_box()['y'] + 8)       # beside the name
    signal(False)
    seen = []
    began = time.time()
    while time.time() - began < 0.9:
        seen.append((top(row), tab.evaluate(ROOM)[0]))
        tab.wait_for_timeout(50)
    check('the bar is there at once', until(lambda: seen[-1][1] == HIGH))
    check('and the names do not move while they press', sorted({y for y, _ in seen}), [before])
    tab.evaluate("""() => { window.AT = []; new MutationObserver((_, me) => { if (document.documentElement.matches('.bar-moves')) { me.disconnect();
        const pill = document.querySelector('.ep-row[data-left] .ep-pill').getBoundingClientRect(); const hit = document.elementFromPoint(pill.x + 9, pill.y + 9);
        AT.push(!!(hit && hit.closest('#mobile-app'))); } }).observe(document.documentElement, {attributes: true}); }""")
    check('they do when there was a pause', until(lambda: top(row) == before + HIGH, 3))
    check('and in that moment nothing can be pressed', tab.evaluate('AT')[:1], [False])
    check('a moment later it can', until(lambda: not tab.evaluate("document.documentElement.matches('.bar-moves')"), 2))
    signal(True)
    until(lambda: tab.evaluate(ROOM) == [0, 0])
    tab.evaluate("document.addEventListener('page:load', () => { TOPS.length = 0; }, {once: true})")
    BUSY.append(1)
    tab.locator('.ep-row[data-left] [data-status=present]').first.tap()
    until(lambda: tab.evaluate(ROOM)[0] == HIGH)
    go('/payroll')
    check('if they go to another screen instead, that one has the room at once', sorted(set(tab.evaluate('TOPS'))), [HIGH])
    BUSY.clear()
    go('/attendance')
    tab.evaluate('syncPendingItems()')
    until(lambda: tab.evaluate(ROOM) == [0, 0])

    print('\n== further down the list ==')
    tab.evaluate('scrollTo(0, 700)')
    tab.wait_for_timeout(300)
    third = """() => { const r = [...document.querySelectorAll('.ep-row')].find((e) => e.getBoundingClientRect().top > 200); window.MAN = window.MAN || r;
        return Math.round(MAN.getBoundingClientRect().top); }"""
    was = tab.evaluate(third)
    signal(False)
    check('the screen has made room', until(lambda: tab.evaluate(ROOM)[1] == HIGH))
    tab.wait_for_timeout(200)
    check('and whoever is under the thumb has stayed there', tab.evaluate(third), was)
    signal(True)
    until(lambda: tab.evaluate(ROOM) == [0, 0])
    tab.wait_for_timeout(200)
    check('also when it goes', tab.evaluate(third), was)

    print('\n== what the server says is not under it either ==')
    tab.goto(B + '/workers')
    tab.evaluate("""() => { document.body.insertAdjacentHTML('beforeend', '<div id="ms-toasts"><div class="ms-toast">x</div></div>'); }""")
    signal(False)
    until(lambda: tab.evaluate(ROOM)[1] == HIGH)
    check('the answer to something done for several at once', top('.ms-toast') >= HIGH)
    signal(True)
    tab.context.close()

    print('\n== a worker\'s own screen ==')
    tab = phone(WORKER, '/me')
    tab.goto(B + '/me')
    tab.wait_for_timeout(500)
    signal(False)
    tab.goto(B + '/me')
    tab.wait_for_timeout(300)
    check('nothing is under the bar', (tab.evaluate(UNDER), tab.evaluate(ROOM)[1] > 0), (0, True))
    check('nothing went wrong in the page', wrong, [])
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
