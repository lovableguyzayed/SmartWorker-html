"""Home, Attendance and the scanner say the same of the same morning.

Before anybody was marked, Attendance said fourteen absent and Home none. Whom
nobody has marked is now counted apart, on all three, also for what is still
waiting on the phone.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
import threading
from datetime import datetime, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import today_ist  # noqa: E402

logging.disable(logging.ERROR)
TODAY, fails, ids = today_ist(), [], []
OWNER = '9811101001'


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    A = R.create_owner('Malik', OWNER, 'Namuna', None, 'malik12345').account_id
    here, shut = m.Site(account_id=A, name='Khuli', status='active'), m.Site(account_id=A, name='Band', status='active')
    db.session.add_all([here, shut])
    db.session.flush()
    for n in range(8):
        w = m.Worker(account_id=A, worker_id='SC%d' % n, full_name='Zz %d' % n, phone='980000000%d' % n, department='Crushing',
                     position='Helper', employee_type='Daily Wage', pay_type='daily', daily_rate=500, status='active',
                     join_date=TODAY - timedelta(days=30), overtime_enabled=False)
        db.session.add(w)
        db.session.flush()
        ids.append(w.id)
    # The eighth works where it is shut today: neither absent nor waiting.
    db.session.add(m.ProjectAssignment(account_id=A, worker_id=ids[7], site_id=shut.id, status='active',
                                       start_date=TODAY - timedelta(days=30)))
    db.session.add(m.ClosureDay(account_id=A, date=TODAY, reason='Band', type='holiday', scope='site', site_id=shut.id,
                                allow_attendance=False))
    db.session.commit()

from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://127.0.0.1:%d' % server.server_port
exe = os.environ.get('UX_CHROME')
READ = """() => Object.fromEntries([...document.querySelectorAll('[data-count]')].map((e) =>
    [e.dataset.count, Number((e.textContent.match(/\\d+/) || [0])[0]) * (e.closest('.hidden') ? 0 : 1)]))"""


def counts(tab, path):
    if path:
        tab.goto(BASE + path)
        tab.wait_for_timeout(400)
    return tab.evaluate(READ)


def three(label, want, tab):
    home, day, scan = (counts(tab, p) for p in ('/dashboard', '/attendance', '/scan'))
    say = lambda c: tuple(c[k] for k in ('present', 'late', 'absent', 'leave', 'unmarked', 'open'))
    check(label + ': Attendance', say(day), want)
    check(label + ': the scanner', say(scan), want)
    check(label + ': Home', (home['came'], home['away'], home['leave'], home['unmarked']),
          (want[0] + want[1], want[2], want[3], want[4]))


with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    phone = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, service_workers='block')
    tab = phone.new_page()
    broken = []
    tab.on('pageerror', lambda e: broken.append(str(e)))
    tab.goto(BASE + '/login')
    tab.evaluate("fetch('/language/hi', {method: 'POST', body: new URLSearchParams({csrf_token: document.querySelector('meta[name=csrf-token]').content})})")
    tab.wait_for_timeout(500)
    tab.goto(BASE + '/login')
    tab.fill('#signin-form [name=username]', OWNER)
    tab.fill('#signin-form [name=password]', 'malik12345')
    tab.evaluate("document.getElementById('signin-form').requestSubmit()")
    tab.wait_for_url(lambda u: '/login' not in u)

    print('== before anybody is marked ==')
    three('seven to mark, nobody absent', (0, 0, 0, 0, 7, 0), tab)
    tab.goto(BASE + '/attendance')
    check('the word is the one Home uses', 'बाक़ी' in tab.evaluate("document.getElementById('ep-box-unmarked').textContent"))
    check('no box for leave yet', tab.evaluate("document.getElementById('ep-box-leave').classList.contains('hidden')"))

    print('\n== as they are marked, without opening the screen again ==')

    def press(n, status):
        tab.evaluate("([id, s]) => document.querySelector(`.ep-row[data-worker='${id}'] [data-status=${s}]`).click()", [ids[n], status])
        tab.wait_for_timeout(700)

    press(0, 'present')
    press(1, 'absent')
    press(2, 'leave')
    now = counts(tab, None)
    check('one present, one absent, one on leave, four left', [now[k] for k in ('present', 'absent', 'leave', 'unmarked', 'open')],
          [1, 1, 1, 4, 1])
    for where in ('/attendance', '/scan'):
        tab.goto(BASE + where)
        box = '.ep-stat' if where == '/attendance' else '.scan-stat'
        check('six boxes fit on a small phone: ' + where, tab.evaluate(
            "(s) => [document.documentElement.scrollWidth <= innerWidth, [...document.querySelectorAll(s)].filter((e) => "
            "e.offsetParent && [...e.children].some((c) => c.scrollWidth > e.clientWidth + 1)).length]", box), [True, 0])
    three('the same everywhere', (1, 0, 1, 1, 4, 1), tab)

    print('\n== with no internet ==')
    tab.goto(BASE + '/attendance')
    phone.set_offline(True)
    press(3, 'absent')
    press(4, 'leave')
    press(0, 'leave')
    now = counts(tab, None)
    check('what waits on the phone is counted too', [now[k] for k in ('present', 'absent', 'leave', 'unmarked', 'open')], [0, 2, 3, 2, 0])
    phone.set_offline(False)
    tab.evaluate("window.dispatchEvent(new Event('online'))")
    for _ in range(40):
        tab.wait_for_timeout(500)
        if tab.evaluate("entriesHere().then((h) => h.waiting.length)") == 0:
            break
    three('and after it is sent', (0, 0, 2, 3, 2, 0), tab)

    print('\n== everybody at once ==')
    tab.goto(BASE + '/attendance')
    tab.on('dialog', lambda d: d.accept())
    tab.evaluate("document.querySelector('[data-act=bulkAction][data-act-args*=absent]').click()")
    tab.wait_for_timeout(1500)
    now = counts(tab, None)
    # The button is for whoever nobody has marked. It used to turn the three
    # who are on leave into absent as well, and anybody who had come, his
    # times with it.
    check('the rest absent: nobody is left unmarked, and the three on leave stay', (now['absent'], now['unmarked']), (4, 0))
    three('the same everywhere', (0, 0, 4, 3, 0, 0), tab)
    check('nothing broke', broken, [])
    browser.close()
server.shutdown()

print('\n' + ('ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)))
sys.exit(1 if fails else 0)
