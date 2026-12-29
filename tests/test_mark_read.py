"""The button behind the bell says what it does: it marks as read.

The owner pressed it, the phone said "Saving…", and then nothing at all; and the
red number on Home was still there, for the cards over the list were counted with
the notices (Step 68).

It has words of its own now, while one waits and after it, and the number goes.
The cards stay until they are done. The bell counts one again when there is
something new in it, and after a week. Checked here: the number to the last one,
that nobody else's changes, that a phone is told its kept Home is an old one, and
the button under a finger on a slow line, in both languages.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
from datetime import timedelta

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
from timeutil import now_ist, today_ist  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
OWNER, OTHER, MUNSHI, PASSWORD = '9811106901', '9811106902', '9811106903', 'malik12345'
ALL = {'include_all_tenants': True}
READ = '/notifications/mark_read'
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    malik, paraya = (R.create_owner(name, mobile, name, None, PASSWORD) for name, mobile in (('Zz Malik', OWNER), ('Zz Paraya', OTHER)))
    A, B = malik.account_id, paraya.account_id
    W = {}
    for account, name in ((A, 'Zz Ramu'), (A, 'Zz Salim'), (B, 'Zz Unka')):
        w = m.Worker(account_id=account, worker_id='MR%d' % len(W), full_name=name, phone='900000030%d' % len(W), department='Crushing', position='Helper',
                     employee_type='Daily Wage', status='active', join_date=today_ist() - timedelta(days=40), pay_type='monthly', monthly_salary=15000)
        db.session.add(w)
        db.session.flush()
        W[name] = w.id
    munshi = m.User(username='mr3', email='mr3@x.test', phone=MUNSHI, full_name='Zz Munshi', role='attendance', account_id=A)
    munshi.set_password(PASSWORD)
    db.session.add(munshi)
    db.session.commit()


def client(mobile, lang='en'):
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': PASSWORD})
    with c.session_transaction() as s:
        s['lang'] = lang
    return c


owner, other, munshi = (client(mobile) for mobile in (OWNER, OTHER, MUNSHI))


def news(account=A, how_many=2):
    with app.app_context():
        for n in range(how_many):
            db.session.add(m.Notification(account_id=account, title='Zz news %d' % n, body='Zz Ramu', category='attendance'))
        db.session.commit()


def number(c=None):
    """What is written on the bell on Home, or None when nothing is."""
    found = re.search(r'min-w-4 h-4[^>]*>(\d+)<', (c or owner).get('/dashboard').get_data(as_text=True))
    return found and int(found.group(1))


def behind(c=None):
    """(the headings of the cards, the lines of the list, the blue dots)"""
    page = (c or owner).get('/notifications').get_data(as_text=True)
    return (re.findall(r'<section[^>]*>\s*<h2[^>]*>([^<]+)</h2>', page), len(re.findall('data-ms-item=', page)), page.count('w-2.5 h-2.5 bg-accent rounded-full'))


def marks(account=A):
    with app.app_context():
        return sorted((n.category, n.body) for n in m.Notification.query.execution_options(**ALL).filter_by(account_id=account) if n.category.startswith(R.SEEN))


def later(days):
    """As if it had been marked so many days ago."""
    with app.app_context():
        for note in m.Notification.query.execution_options(**ALL).all():
            if note.category.startswith(R.SEEN):
                note.created_at = now_ist() - timedelta(days=days)
        db.session.commit()


print('\n== the number ==')
news()
news(B)
cards, lines, dots = behind()
check('two notices and what is to be done some day', (len(cards), lines, dots, number()), (3, 2, 2, 5))
theirs = number(other)
page = owner.post(READ, follow_redirects=True).get_data(as_text=True)
check('marked as read: it says so', re.findall(r'(?s)id="flash-messages".*?<span[^>]*>([^<]+)</span>', page), ['Marked as read.'])
check('  no number on Home any more', number(), None)
check('  the cards are there as before, and the notices without their dots', behind(), (cards, 2, 0))
check('  that they were read is in no list', ('Zz news' in page, page.count('Marked as read')), (True, 1))
check('nobody else\'s are read', (number(other), behind(other)[2], marks(B)), (theirs, 2, []))
owner.post(READ)
check('pressed again: the same', (number(), len(marks())), (None, 3))

print('\n== something new ==')
news(how_many=1)
check('a notice: one', number(), 1)
owner.post(READ)


def pay(name, amount, when):
    with app.app_context():
        for _ in (1, 2):
            db.session.add(m.WorkerTransaction(account_id=A, worker_id=W[name], txn_type='advance', amount=amount, date=when, created_at=R.ASKS_SINCE - timedelta(days=9)))
        db.session.commit()


day = (R.ASKS_SINCE - timedelta(days=9)).date()
pay('Zz Ramu', 300, day)
check('a card that was not there: one', (number(), len(behind()[0])), (1, 4))
owner.post(READ)
check('  read', number(), None)
pay('Zz Salim', 400, day)
check('  and there is more in it: counted again', number(), 1)
owner.post(READ)
with app.app_context():
    first = m.WorkerTransaction.query.execution_options(**ALL).filter_by(worker_id=W['Zz Ramu']).first().id
owner.post('/notifications/twice/%d' % first, data={'answer': 'right'})
check('  less in it, one was answered: not counted', (number(), len(behind()[0])), (None, 4))
with app.app_context():
    from flask_login import login_user
    with app.test_request_context('/'):
        login_user(m.User.query.execution_options(**ALL).filter_by(phone=OWNER).one())
        R.g.account_id = A
        man, twice = m.Worker(id=41), R.Twice([m.WorkerTransaction(id=n) for n in (7, 19)], m.WorkerTransaction(id=19), None)
        check('the newest in a card is what is looked at', [R._newest(due) for due in ([man, m.Worker(id=3)], [twice], 12, True, {'days': 30}, (1, 2))], [41, 19, 12, 1, 1, 1])

print('\n== a week later ==')
later(6)
check('six days: quiet', number(), None)
later(8)
check('eight days, and nothing was done: all of them again', number(), 4)


def stamp():
    """By which a phone knows that the screens it keeps are old."""
    return owner.get('/api/phone/pages').get_json()['stamp']


before = stamp()
check('the same as long as nothing changes', stamp(), before)
owner.post(READ)
check('read once more: no number, one mark for each', (number(), len(marks())), (None, 4))
check('  and a phone hears that the Home it keeps is an old one', stamp() != before)
now = stamp()
news(B)
check('  but not of another business', stamp(), now)

print('\n== who may ==')
news()
munshi.post(READ)
app.test_client().post(READ)
check('a munshi marks nothing, nor does a stranger', number(), 2)
owner.post(READ)

print('\n== with a finger, on a slow line ==')
app.config['WTF_CSRF_ENABLED'] = True
import threading  # noqa: E402
import time  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

SLOW = [0.0]
as_it_is = app.wsgi_app


def slow_line(environ, start):
    if environ['REQUEST_METHOD'] == 'POST':
        time.sleep(SLOW[0])
    return as_it_is(environ, start)


app.wsgi_app = slow_line
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('UX_CHROME') or None, args=['--no-sandbox'])
    for lang, wait, told, saving in (('en', 'Marking as read…', 'Marked as read.', 'Saving…'), ('hi', 'पढ़ा हुआ मान रहे हैं…', 'सब पढ़ा हुआ मान लिया।', 'सेव हो रहा है…')):
        SLOW[0] = 0.0
        news()
        ctx = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True)    # with its own worker: Home is kept on the phone
        ctx.set_default_timeout(8000)
        tab = ctx.new_page()
        broken = []
        tab.on('pageerror', lambda e: broken.append(str(e)[:200]))
        tab.goto(BASE + '/login')
        tab.wait_for_function('() => navigator.serviceWorker.controller')
        tab.request.post(BASE + '/language/' + lang, form={'csrf_token': tab.evaluate("document.querySelector('meta[name=csrf-token]').content")})
        tab.goto(BASE + '/login')
        tab.fill('#signin-form [name=username]', OWNER)
        tab.fill('#signin-form [name=password]', PASSWORD)
        tab.tap('#signin-form button[type=submit]')
        tab.wait_for_url(lambda u: '/login' not in u)
        # Every pill there ever was, and every line at the top.
        tab.evaluate("""() => { window.said = []; const note = () => { for (const e of document.querySelectorAll('.wait-pill, #flash-messages .alert')) {
            const t = e.textContent.replace(/\\s+/g, ' ').trim(); if (t && !window.said.includes(t)) window.said.push(t); } };
            new MutationObserver(note).observe(document.documentElement, {childList: true, subtree: true}); }""")
        bell = tab.locator('a[href="/notifications"]').first
        check('%s: Home shows two' % lang, bell.inner_text().strip(), '2')
        bell.tap()
        tab.wait_for_url('**/notifications')
        tab.locator('form[action="/notifications/mark_read"] button').wait_for()
        SLOW[0] = 1.9
        tab.locator('form[action="/notifications/mark_read"] button').tap()
        tab.wait_for_function("(told) => window.said.some((t) => t.includes(told))", arg=told)
        said = tab.evaluate('window.said')
        check('  pressed: while one waits, and after it', ([t for t in said if t in (wait, saving)], any(told in t for t in said), tab.locator('.wait-pill').count()), ([wait], True, 0))
        check('  the dots are gone, the cards are not', (tab.locator('span.bg-accent.rounded-full').count(), tab.locator('main section h2').count()), (0, 4))
        tab.locator('.app-bottom-nav a[href="/dashboard"]').tap()
        tab.wait_for_url('**/dashboard')
        tab.wait_for_timeout(700)
        check('  and Home has no number', tab.locator('a[href="/notifications"]').first.inner_text().strip(), '')
        # Anything else that is sent still says that it is being saved.
        tab.goto(BASE + '/notifications')
        tab.evaluate("window.said = []; new MutationObserver(() => { for (const e of document.querySelectorAll('.wait-pill')) if (!window.said.includes(e.textContent)) window.said.push(e.textContent); }).observe(document.documentElement, {childList: true, subtree: true})")
        tab.evaluate("document.querySelector('form[action=\"/notifications/mark_read\"] button').removeAttribute('data-wait')")
        tab.locator('form[action="/notifications/mark_read"] button').tap()
        tab.wait_for_timeout(1600)
        check('  a button with no words of its own says "%s" as before' % saving, tab.evaluate('window.said'), [saving])
        tab.wait_for_timeout(700)
        check('  no script broke', broken, [])
        ctx.close()
    browser.close()

print()
print('ALL GOOD' if not fails else 'FAILED: ' + '; '.join(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
