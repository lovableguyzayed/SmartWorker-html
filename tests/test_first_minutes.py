"""The first minutes: the language, an account, the first worker.

The first screen was a page and a half of English about features. After signing
up, Home was four noughts and nothing said what to do. Now the first screen asks
for the language and nothing else, and Home has one button until somebody is
added. A Home with workers in it is as it was.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
import threading

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import today_ist  # noqa: E402

logging.disable(logging.ERROR)
SHOTS, fails = sys.argv[1] if len(sys.argv) > 1 else None, []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    A = R.create_owner('Purana Malik', '9811101301', 'Purana', None, 'malik12345').account_id
    db.session.add(m.Worker(account_id=A, worker_id='FM1', full_name='Zz Ram', phone='9800000000', department='Crushing',
                            position='Helper', employee_type='Daily Wage', pay_type='daily', daily_rate=500, status='active',
                            join_date=today_ist()))
    B = R.create_owner('Sab Gaye', '9811101302', 'Sab Gaye', None, 'malik12345').account_id
    db.session.add(m.Worker(account_id=B, worker_id='FM2', full_name='Zz Gaya', phone='9800000001', department='Crushing',
                            position='Helper', employee_type='Daily Wage', pay_type='daily', daily_rate=500, status='inactive',
                            join_date=today_ist()))
    C = R.create_owner('Khali', '9811101303', 'Khali', None, 'malik12345').account_id
    u = m.User(username='mk', email='mk@x.test', phone='9811101304', full_name='Zz Munshi', role='attendance', account_id=C)
    u.set_password('malik12345')
    db.session.add(u)
    db.session.commit()

from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
exe = os.environ.get('UX_CHROME')
# What must be pressed is on the screen without moving it.
SEEN = "[...document.querySelectorAll('.sw-sheet a, .sw-sheet button')].every((e) => e.getBoundingClientRect().bottom <= innerHeight)"


def shot(tab, name):
    if SHOTS:
        tab.wait_for_timeout(700)
        tab.screenshot(path=os.path.join(SHOTS, name + '.png'))


with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))

    def phone(height=640):
        return browser.new_context(viewport={'width': 360, 'height': height}, is_mobile=True, has_touch=True).new_page()

    print('== the first screen, on a small phone ==')
    tab = phone()
    broken = []
    tab.on('pageerror', lambda e: broken.append(str(e)))
    tab.goto(BASE + '/')
    tab.wait_for_timeout(500)
    text = tab.inner_text('.sw-auth')
    check('asks for the language, in both, and nothing else', re.sub(r'\s+', ' ', text).strip(),
          'SmartWorker अपनी भाषा चुनें Choose your language हिन्दी English')
    check('both can be pressed without moving the screen', tab.evaluate(SEEN))
    shot(tab, 'first-1')
    tab.locator('.sw-sheet button[lang=hi]').tap()
    tab.wait_for_selector('.sw-btn.primary')
    text = tab.inner_text('.sw-auth')
    check('then it is in Hindi', re.findall('[A-Za-z]{3,}', text.replace('SmartWorker', '').replace('English', '')), [])
    check('with a new account first, and the way in', [a.get_attribute('href') for a in tab.locator('.sw-sheet a').all()],
          ['/register', '/login'])
    check('on one screen too', tab.evaluate(SEEN))
    shot(tab, 'first-2')
    tab.locator('.sw-lang button[lang=en]').tap()
    tab.wait_for_timeout(700)
    check('the language can be changed', 'Make a new account' in tab.inner_text('.sw-auth'))
    tab.locator('.sw-lang button[lang=hi]').tap()
    tab.wait_for_timeout(700)
    tab.goto(BASE + '/')
    check('and is not asked again', 'अपनी भाषा चुनें' in tab.inner_text('.sw-auth'), False)

    print('\n== an account, and Home ==')
    tab.locator('.sw-btn.primary').tap()
    tab.wait_for_url('**/register')
    tab.fill('[name=full_name]', 'Naya Malik')
    tab.fill('[name=mobile]', '9811101399')
    tab.fill('[name=password]', 'naya12345')
    tab.locator('#register-btn').tap()
    tab.wait_for_url('**/settings/departments/first')
    shot(tab, 'first-departments')
    check('one question, on one screen, and Later is Home', tab.evaluate(
        "[...document.querySelectorAll('main button, main a')].every((e) => e.getBoundingClientRect().bottom <= innerHeight)"))
    tab.locator('#first-departments a').tap()
    tab.wait_for_url('**/dashboard')
    tab.wait_for_timeout(600)
    first = tab.locator('#first-worker')
    check('one button says what to do', first.inner_text().strip(), 'पहला मज़दूर जोड़ें')
    check('  above the figures, on the screen', first.bounding_box()['y'] + first.bounding_box()['height'] < 400)
    check('the phone does not offer reminders of nobody', tab.locator('#remind-card').count(), 0)
    shot(tab, 'first-3')
    first.tap()
    tab.wait_for_url('**/add_worker')
    tab.fill('[name=full_name]', 'Ramu')
    tab.fill('[name=phone]', '9812345678')
    tab.fill('[name=position]', 'Helper')
    tab.select_option('[name=department]', index=1)
    tab.select_option('[name=pay_type]', 'daily')
    tab.evaluate("[...document.querySelectorAll('[name=daily_rate]')].filter((e) => e.offsetParent)[0].value = '500'")
    tab.locator('button[type=submit]:visible').first.tap()
    tab.wait_for_url('**/workers')
    tab.goto(BASE + '/dashboard')
    for _ in range(20):
        tab.wait_for_timeout(250)
        if not tab.locator('#first-worker').count():
            break
    check('with the first worker the button goes', tab.locator('#first-worker').count(), 0)
    check('nothing broke', broken, [])
    shot(tab, 'first-4')

    print('\n== who does not see it ==')
    for who, name, there in (('9811101301', 'an owner with workers', 0), ('9811101302', 'one whose workers have all left', 0),
                             ('9811101304', 'a munshi, who may not add any', 0), ('9811101303', 'his owner', 1)):
        tab = phone()
        tab.goto(BASE + '/login')
        tab.fill('#signin-form [name=username]', who)
        tab.fill('#signin-form [name=password]', 'malik12345')
        tab.evaluate("document.getElementById('signin-form').requestSubmit()")
        tab.wait_for_url(lambda u: '/login' not in u)
        tab.wait_for_selector('main')
        check(name, tab.locator('#first-worker').count(), there)
        if who == '9811101301':
            check('  his Home begins with the coloured figures, as ever',
                  tab.evaluate("document.querySelector('main').firstElementChild.className.includes('grid-cols-2')"))
            check('  and still has the reminder card for the app', tab.locator('#remind-card').count(), 1)
        tab.context.close()
    browser.close()
server.shutdown()

print('\n' + ('ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)))
sys.exit(1 if fails else 0)
