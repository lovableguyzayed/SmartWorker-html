"""A worker's new password stays on the screen until it is closed.

It is made up by the app, told once, and cannot be looked up again. It was told
in the same green line as "saved", and gone after five seconds, before anybody
had found a pen. Now it is a box of its own.

Checked in a browser with the service worker on: that it stays, that a press on
it does not close it and newer figures do not take it away, that the button
does close it, that the password works, and that no copy of it is left on the
phone among the screens kept there.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
import threading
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
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
OWNER, MUKADAM = '9811102901', '9811102902'
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    w = m.Worker(account_id=ACC, worker_id='NP01', full_name='इमरान अली', phone=MUKADAM, department='Crushing', position='Mukadam', employee_type='Daily Wage',
                 status='active', join_date=R.today_ist() - timedelta(days=60), pay_type='daily', daily_rate=700)
    db.session.add(w)
    db.session.commit()
    WHO = w.id


def comes_in(password):
    authguard.reset_for_tests()
    app.config['WTF_CSRF_ENABLED'] = False
    r = app.test_client().post('/login', data={'username': MUKADAM, 'password': password})
    app.config['WTF_CSRF_ENABLED'] = True
    return '/login' not in (r.headers.get('Location') or '/login')


app.config['WTF_CSRF_ENABLED'] = True
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
BOX, TEXT = '#write-down-modal', '#write-down-text'
#: How many of the screens kept on this phone have these figures on them.
KEPT_WITH = '''async (word) => { let n = 0; for (const name of await caches.keys()) { const box = await caches.open(name);
    for (const one of await box.keys()) { if (new URL(one.url).pathname.startsWith('/static/')) continue;
        if ((await (await box.match(one)).text()).includes(word)) n += 1; } } return n; }'''
exe = os.environ.get('UX_CHROME')
with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    c = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, device_scale_factor=2 if SHOTS else 1)
    tab = c.new_page()
    tab.set_default_timeout(10000)
    wrong = []
    tab.on('pageerror', lambda e: wrong.append(str(e)[:200]))
    tab.goto(BASE + '/login')
    tab.evaluate("""() => fetch('/language/hi', {method: 'POST', headers: {
        'X-CSRFToken': document.querySelector('meta[name=csrf-token]').content}}).then(() => navigator.serviceWorker.ready).then(() => 0)""")
    tab.goto(BASE + '/login')
    tab.fill('[name=username]', OWNER)
    tab.fill('[name=password]', 'malik12345')
    tab.keyboard.press('Enter')
    tab.wait_for_url(lambda u: '/login' not in u)
    tab.wait_for_function('() => navigator.serviceWorker.controller')
    tab.goto(BASE + '/worker/%d' % WHO)

    print('== a login is made for him ==')
    tab.locator('button', has_text='लॉगिन बनाएँ').tap()
    tab.wait_for_selector(BOX)
    said = tab.inner_text(TEXT)
    password = (re.search(r'पासवर्ड: (\d{6})\b', said) or [None, ''])[1]
    check('the box says whose it is, the name to type and the password, in Hindi',
          ('इमरान अली' in said, MUKADAM in said, len(password), re.findall('[A-Za-z]{2,}', said)), (True, True, 6, []))
    check('  and nothing of it in the green line that goes', tab.locator('#flash-messages .alert').count(), 0)
    if SHOTS:
        tab.wait_for_timeout(500)
        tab.screenshot(path=os.path.join(SHOTS, 'password.png'))
    tab.wait_for_timeout(6500)
    tab.locator(TEXT).tap()
    tab.evaluate('refreshScreen()')
    tab.wait_for_timeout(3500)
    check('ten seconds later, pressed on, and with newer figures behind it: still there', password in tab.inner_text(TEXT))
    check('it is on none of the screens kept on this phone', tab.evaluate(KEPT_WITH, password), 0)
    tab.locator(BOX + ' button').tap()
    check('its button closes it', tab.locator(BOX).count(), 0)
    tab.goto(BASE + '/workers')
    tab.goto(BASE + '/worker/%d' % WHO)
    tab.wait_for_timeout(500)
    check('and it is not told again', (tab.locator(BOX).count(), password in tab.content()), (0, False))
    check('he comes in with it', comes_in(password))

    ends = [one.bounding_box() for one in tab.locator('a[href$="/login/powers"] > span').all()]
    check('"rights and gang" and "only to look" stand at the two ends of their row, not in one word',
          ends[1]['x'] - ends[0]['x'] - ends[0]['width'] > 20)

    print('\n== and a new one ==')
    tab.locator('button', has_text='पासवर्ड बदलें').tap()
    tab.wait_for_selector(BOX)
    new = (re.search(r'पासवर्ड: (\d{6})\b', tab.inner_text(TEXT)) or [None, ''])[1]
    check('another password, and the old one opens nothing', (new != password, comes_in(new), comes_in(password)), (True, True, False))
    check('no script failed', wrong, [])
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
