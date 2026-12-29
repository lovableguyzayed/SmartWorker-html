"""The bar at the foot stays where it is while a screen comes in.

A screen comes in from the side. For those 0.2 s the page was 14 px wider than
the phone, and a phone makes room for a page like that: the bar it holds at the
foot of the glass sank by 29 px, and came back. Whoever pressed the picture on
Attendance just then pressed above it, and nothing happened. Of 130 presses made
the way a person makes them, somewhere on the button and less than 0.2 s after a
screen had come, 10 were lost. test_search_no_internet stopped at that once.

The page now tells the phone that it is never to be shown smaller than the glass
(minimum-scale, templates/base.html). Nothing is cut off at the side to get
there: a screen that really is too wide has to be found by the tests that look
for one, and those that measured it against innerWidth could not, since that
grew with the page.

A finger is put where the link always is, as a person does it, and not where the
page says that it is at the moment.

Runs on a database of its own, made here and thrown away.
"""
import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..'), HERE]
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import full_business  # noqa: E402
import models as m  # noqa: E402
import routes as R  # noqa: E402
import timeutil  # noqa: E402
from app import app, db  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER = '9811106401'
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    full_business.make(m, R, db, timeutil.today_ist(), (OWNER, '9811106402', '9811106403', '9811106404'))
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port

TABS = ('/dashboard', '/workers', '/attendance', '/payroll')
#: In every frame: how low the bar is, and how wide the phone takes the page to be.
WATCH = """() => { window.seen = []; const look = () => { const bar = document.querySelector('.app-bottom-nav');
    if (bar) seen.push([Math.round(bar.getBoundingClientRect().bottom), innerWidth, document.getAnimations().some((a) => /^screen(Push|Pop)$/.test(a.animationName))]); requestAnimationFrame(look); }; look(); }"""
#: The next screen is stopped on its way in, just as it begins.
HOLD = """() => { window.held = new Promise((done) => { const look = () => { const a = document.getAnimations().find((x) => x.animationName === 'screenPush');
    if (!a) return requestAnimationFrame(look); a.pause(); a.currentTime = 5; requestAnimationFrame(() => requestAnimationFrame(() => done(true))); }; look(); setTimeout(() => done(false), 4000); }); }"""
WHERE = "(paths) => paths.map((p) => { const q = document.querySelector('.app-bottom-nav a[href=\"' + p + '\"]').getBoundingClientRect(); return [q.left + q.width / 2, q.top, q.height]; })"

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('UX_CHROME') or None)
    for width, height in ((360, 740), (393, 780)):
        print('== a phone of %d by %d ==' % (width, height))
        tab = browser.new_context(viewport={'width': width, 'height': height}, is_mobile=True, has_touch=True, service_workers='block').new_page()
        tab.goto(BASE + '/login')
        tab.fill('[name=username]', OWNER)
        tab.fill('[name=password]', full_business.PASSWORD)
        tab.keyboard.press('Enter')
        tab.wait_for_url(lambda u: '/login' not in u)
        tab.wait_for_timeout(500)
        at = dict(zip(TABS, tab.evaluate(WHERE, list(TABS))))

        def finger(path, part=.5):
            """On the link, so far down it: the picture is above, the word below."""
            left, top, high = at[path]
            tab.touchscreen.tap(left, top + high * part)

        def there(path, wait=3000):
            try:
                tab.wait_for_function('(p) => location.pathname === p', arg=path, timeout=wait)
                return True
            except Exception:
                return False

        def comes(do, path):
            """How far the bar leaves its place while a screen comes, how wide the page gets, and whether it was seen moving."""
            tab.evaluate('() => { seen.length = 0; }')
            do()
            tab.wait_for_function('(p) => location.pathname.startsWith(p)', arg=path)
            tab.wait_for_timeout(450)
            frames = tab.evaluate('() => seen')
            return [max(abs(low - height) for low, _, _ in frames), max(wide for _, wide, _ in frames), any(moving for _, _, moving in frames)]

        tab.evaluate(WATCH)
        still = [0, width, True]
        ways = {path: comes(lambda: finger(path), path) for path in ('/workers', '/attendance', '/payroll', '/dashboard')}
        finger('/workers')
        there('/workers')
        tab.wait_for_timeout(400)
        ways['one worker'] = comes(lambda: tab.locator('[data-ms-item] a[href^="/worker/"]').first.tap(), '/worker/')
        ways['and back'] = comes(tab.go_back, '/workers')
        check('the bar is in its place in every frame, and the page as wide as the phone', ways, dict.fromkeys(ways, still))

        pressed = {}
        for path, part in ((path, part) for part in (.2, .5, .85) for path in TABS):
            tab.goto(BASE + '/transactions')
            tab.wait_for_timeout(200)
            tab.evaluate(HOLD)
            first = '/dashboard' if path != '/dashboard' else '/payroll'
            finger(first)
            pressed[path, part] = [there(first), tab.evaluate('() => held')]
            finger(path, part)
            pressed[path, part].append(there(path, 1500))
        check('a press while a screen is coming in opens what was pressed, on the picture, the middle and the word',
              [press for press, went in pressed.items() if went != [True, True, True]], [])
        check('  each of the four at three heights', len(pressed), 12)

        tab.goto(BASE + '/workers')
        tab.wait_for_timeout(300)
        lost = []
        for wait in (0, 20, 40, 60, 80, 100, 120, 140, 160, 180, 50, 90):
            finger('/dashboard')
            there('/dashboard')
            tab.wait_for_timeout(wait)
            finger('/attendance', .15)
            if not there('/attendance', 1500):
                lost.append(wait)
                finger('/attendance')
                there('/attendance')
            tab.wait_for_timeout(300)
        check('twelve times Home and then the picture on Attendance, at once or a moment later: none is lost', lost, [])

        cdp = tab.context.new_cdp_session(tab)
        cdp.send('Input.synthesizePinchGesture', {'x': width / 2, 'y': 300, 'scaleFactor': 2})
        tab.wait_for_timeout(200)
        check('it can still be made bigger with two fingers', tab.evaluate('visualViewport.scale') > 1.5, True)
        tab.goto(BASE + '/workers')
        tab.evaluate("() => document.querySelector('main').insertAdjacentHTML('beforeend', '<div style=\"width:500px;height:9px\"></div>')")
        tab.wait_for_timeout(100)
        check('and a screen that is too wide is still found out', tab.evaluate('() => document.documentElement.scrollWidth > innerWidth'), True)
        tab.context.close()
    browser.close()

print('\n%d failed' % len(fails) if fails else '\nAll good')
sys.exit(1 if fails else 0)
