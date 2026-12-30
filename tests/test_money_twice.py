"""The same money for the same worker on the same day is asked about, once.

A mukadam gives a worker 700 and writes it. The owner hears of it and writes it
too, and 1,400 is cut from the wages. Tried on two phones before Step 66: it was
written three times over, on three screens, and nothing was asked or said.

Now whoever writes it second is asked: "the same is already written for today,
by so-and-so at 10:05. Write it again?" Only for the same worker, day, type and
sum. With no signal the phone asks out of what it knows by itself, and what it
cannot know the owner is told behind the bell when it arrives.

The question may not cost anything either: an everyday entry is never asked
about, a no leaves the form as it was filled in, a yes is written once also when
the answer is lost, and money that waited on a phone is written and not refused.
So each way in is pressed here as on a phone, and what counts is what the server
has afterwards.

Runs on a database of its own, made here and thrown away.
"""
import html
import json
import os
import re
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from datetime import time as at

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
import reminders  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from flask_login import login_user  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from timeutil import now_ist, today_ist  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, MUKADAM, MUNSHI, OTHER, PASSWORD = '9811102101', '9811102102', '9811102103', '9811102104', 'malik12345'
TODAY, DAY = today_ist(), timedelta(days=1)
YESTERDAY = TODAY - DAY
ALL = {'include_all_tenants': True}
RAMU, SALIM = 0, 1
fails, W, WHO = [], [], {}


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    malik, paraya = (R.create_owner(name, mobile, name, None, PASSWORD) for name, mobile in (('Zz Malik', OWNER), ('Zz Paraya', OTHER)))
    A, WHO[OWNER], WHO[OTHER], B = malik.account_id, malik.id, paraya.id, paraya.account_id
    for account, name in ((A, 'Zz Ramu'), (A, 'Zz Salim'), (B, 'Zz Unka')):
        w = m.Worker(account_id=account, worker_id='MT%d' % len(W), full_name=name, phone='900000010%d' % len(W), department='Crushing', position='Helper',
                     employee_type='Daily Wage', status='active', join_date=TODAY - 90 * DAY, pay_type='daily', daily_rate=500, overtime_enabled=False)
        db.session.add(w)
        db.session.flush()
        W.append(w.id)
    for mobile, name, more in ((MUKADAM, 'Zz Mukadam', {'role': 'worker', 'worker_id': W[SALIM], 'can_mark_attendance': True, 'can_record_transactions': True,
                                                        'assigned_worker_ids': '%d,%d' % (W[RAMU], W[SALIM])}), (MUNSHI, 'Zz Munshi', {'role': 'attendance'})):
        u = m.User(username='u' + mobile, email=mobile + '@x.test', phone=mobile, full_name=name, account_id=A, **more)
        u.set_password(PASSWORD)
        db.session.add(u)
        db.session.flush()
        WHO[mobile] = u.id
    # Today's marks, so that nothing else is waiting on the screens.
    db.session.add_all([m.AttendanceRecord(account_id=A, worker_id=i, date=TODAY, status='present', check_in_time=datetime.combine(TODAY, at(9)))
                        for i in W[:2]])
    db.session.commit()


def money(every=False):
    """What there is: (who, type, sum, days from today), and with `every` the cancelled too."""
    with app.app_context():
        return [(W.index(t.worker_id), t.txn_type, t.amount, (t.date - TODAY).days) + ((t.status,) if every else ())
                for t in m.WorkerTransaction.query.execution_options(**ALL).order_by(m.WorkerTransaction.id) if every or t.status == 'active']


def forget():
    with app.app_context():
        for table in ('worker_transactions', 'notifications', 'sent_once', 'worker_modifications'):
            db.session.execute(db.text('delete from ' + table))
        db.session.commit()


def put(who=RAMU, kind='advance', amount=700, day=TODAY, by=MUKADAM, when=None, **more):
    """One that is there already. Its number."""
    with app.app_context():
        t = m.WorkerTransaction(account_id=B if who == 2 else A, worker_id=W[who], txn_type=kind, amount=amount, date=day, created_by=by and WHO[by],
                                created_at=when or datetime.combine(day, at(10, 5)), **more)
        db.session.add(t)
        db.session.commit()
        return t.id


def client(mobile):
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': PASSWORD})
    return c


def speak(c, lang):
    with c.session_transaction() as s:
        s['lang'] = lang
    return c


app.config['WTF_CSRF_ENABLED'] = False
owner, mukadam, munshi, other = (client(mobile) for mobile in (OWNER, MUKADAM, MUNSHI, OTHER))
QUICK = '/api/worker_transaction'


def send(c, path=QUICK, can_ask=True, ref=None, **form):
    """An entry as a phone sends it. (what came back, what is asked)"""
    form = dict({'worker_id': W[RAMU], 'txn_type': 'advance', 'amount': '700', 'date': TODAY.isoformat()}, **form)
    r = c.post(path, data=form, headers=dict({'X-Can-Ask': '1'} if can_ask else {}, **({'X-Once': ref} if ref else {})))
    return r, (r.get_json(silent=True) or {}).get('ask')


words = lambda page: re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', re.sub(r'(?s)<script.*?</script>|<style.*?</style>', '', page)))).strip()


def cards(c):
    """What is asked behind the bell: [(words, the entry "Cancel one" cancels, the entry "right" is said of)]"""
    page = c.get('/notifications').get_data(as_text=True)
    found = re.search(r'(?s)<section data-written-twice.*?</section>', page)
    boxes = found.group(0).split('p-3 mt-3">')[1:] if found else []
    return [(words(box), re.search(r'name="shown" value="([\d-]+)"', box).group(1), int(re.search(r'/notifications/twice/(\d+)', box).group(1))) for box in boxes]


def answer(card, what):
    """One of its two buttons, as it was on the screen."""
    return owner.post('/notifications/twice/%d' % card[2], data={'answer': what, 'shown': card[1]}, follow_redirects=True).get_data(as_text=True)


def left():
    """The entries that count, by their numbers."""
    with app.app_context():
        return [t.id for t in m.WorkerTransaction.query.execution_options(**ALL).order_by(m.WorkerTransaction.id) if t.status == 'active']


def count(c):
    """The number on the bell."""
    found = re.search(r'min-w-4 h-4[^>]*>(\d+)<', c.get('/dashboard').get_data(as_text=True))
    return int(found.group(1)) if found else 0


def planned(mobile, now=None, lang='en'):
    """What the phone is to say about it: [(kind, title, body, whether at once)]"""
    with app.test_request_context('/api/reminders'):
        from flask import session
        session['lang'] = lang
        u = db.session.get(m.User, WHO[mobile])
        login_user(u)
        R.g.account_id = u.account_id
        reminders._KEPT.clear()
        return [(i['kind'], i['title'], i['body'], i['now']) for i in reminders.plan(now)[1] if i['kind'] in ('twice', 'stuck_work')]


print('== which money is the same ==')
r, asked = send(owner)
check('the first time nothing is asked', (r.status_code, asked, money()), (200, None, [(RAMU, 'advance', 700.0, 0)]))
r, asked = send(owner)
check('the second time it is, and nothing is written', (r.status_code, bool(asked), len(money())), (409, True, 1))
for label, form in (('one rupee more', {'amount': '701'}), ('another type', {'txn_type': 'wage_payment'}), ('another worker', {'worker_id': W[SALIM]}),
                    ('another day', {'date': YESTERDAY.isoformat()})):
    before = len(money())
    r, asked = send(owner, **form)
    check('%s is other money' % label, (r.status_code, asked, len(money()) - before), (200, None, 1))
check('700.00 is the same money', bool(send(owner, amount='700.00')[1]))
forget()
gone = put(status='cancelled')
check('what was cancelled does not count', (send(owner)[1], money()), (None, [(RAMU, 'advance', 700.0, 0)]))
forget()
put(who=2, by=OTHER)
check('nor another business', (send(owner)[1], len(money())), (None, 2))

print('\n== what is asked ==')


def asked_of(c, lang, day=TODAY, **there):
    forget()
    put(day=day, **there)
    return send(speak(c, lang), date=day.isoformat())[1]


D = lambda day, lang='en', short=False: R.i18n.format_date(day, '%d %b' if short else '%d %B', lang).lstrip('0')
check('of another\'s, today', asked_of(owner, 'en'),
      'Zz Ramu: ₹700, Advance Salary. The same is already written for today (by Zz Mukadam, 10:05 AM). Write it again?')
check('  in Hindi', asked_of(owner, 'hi'), 'Zz Ramu: ₹700, पेशगी तनख़्वाह। यही आज पहले से लिखा है (Zz Mukadam ने, 10:05 AM)। दोबारा लिखें?')
check('of one\'s own', asked_of(owner, 'en', by=OWNER), 'Zz Ramu: ₹700, Advance Salary. The same is already written for today (by you, 10:05 AM). Write it again?')
check('  in Hindi', asked_of(owner, 'hi', by=OWNER), 'Zz Ramu: ₹700, पेशगी तनख़्वाह। यही आज पहले से लिखा है (आपने, 10:05 AM)। दोबारा लिखें?')
check('for the day before', asked_of(owner, 'en', YESTERDAY),
      'Zz Ramu: ₹700, Advance Salary. The same is already written for %s (by Zz Mukadam, 10:05 AM). Write it again?' % D(YESTERDAY))
check('  in Hindi', asked_of(owner, 'hi', YESTERDAY),
      'Zz Ramu: ₹700, पेशगी तनख़्वाह। यही %s को पहले से लिखा है (Zz Mukadam ने, 10:05 AM)। दोबारा लिखें?' % D(YESTERDAY, 'hi'))
check('  and written only today: it says so', asked_of(owner, 'en', YESTERDAY, when=datetime.combine(TODAY, at(0, 1))),
      'Zz Ramu: ₹700, Advance Salary. The same is already written for %s (by Zz Mukadam, %s, 12:01 AM). Write it again?' % (D(YESTERDAY), D(TODAY, short=True)))
check('nobody knows who wrote it', asked_of(owner, 'en', by=None), 'Zz Ramu: ₹700, Advance Salary. The same is already written for today (10:05 AM). Write it again?')
check('a mukadam is asked the same of the owner\'s', asked_of(mukadam, 'en', by=OWNER) or send(mukadam, '/me/team/transaction')[1],
      'Zz Ramu: ₹700, Advance Salary. The same is already written for today (by Zz Malik, 10:05 AM). Write it again?')
speak(owner, 'en')

print('\n== on every way in ==')
BONUS = {'txn_type': 'bonus', 'mod_type': 'bonus', 'effective_date': TODAY.isoformat()}
for place, c, path in (('the list of workers and the scanner', owner, QUICK), ('the day under Attendance', owner, '/api/attendance/transaction'),
                       ('the whole form', owner, '/transactions/save'), ('a mukadam\'s list', mukadam, '/me/team/transaction'),
                       ('the page of the worker', owner, '/worker/%d/modify' % W[RAMU])):
    forget()
    r, asked = send(c, path, **BONUS)
    check('%s: the first is written' % place, (r.status_code in (200, 302), money()), (True, [(RAMU, 'bonus', 700.0, 0)]))
    r, asked = send(c, path, **BONUS)
    check('  the second is asked about, and is not', (r.status_code, 'already written' in (asked or ''), len(money())), (409, True, 1))
    send(c, path, again='1', **BONUS)
    check('  after a yes it is, and the owner is not asked once more', (len(money()), cards(owner)), (2, []))
    send(c, path, can_ask=False, **BONUS)
    check('  where nobody can be asked it is written, and the owner is', (len(money()), len(cards(owner))), (3, 1))

print('\n== an entry that is put right ==')
forget()
one, two = put(amount=700, by=OWNER), put(amount=500, by=OWNER)
SAVE = '/transactions/save'
r, asked = send(owner, SAVE, id=two, amount='700')
check('changed into the same as another: asked', (r.status_code, bool(asked), money()), (409, True, [(RAMU, 'advance', 700.0, 0), (RAMU, 'advance', 500.0, 0)]))
send(owner, SAVE, id=two, amount='700', again='1')
check('  yes: changed, and no third one', money(), [(RAMU, 'advance', 700.0, 0)] * 2)
r, asked = send(owner, SAVE, id=two, amount='700', description='Zz note')
check('a note on one of the two is not a question', (r.status_code, asked, len(money())), (302, None, 2))
third = put(amount=900, by=OWNER, status='cancelled')
r, asked = send(owner, SAVE, id=third, amount='700')
check('nor is one that was cancelled', (r.status_code, asked, len(money())), (302, None, 2))
r, asked = send(owner, SAVE, id=two, amount='600')
check('nor is making them different', (asked, sorted(row[2] for row in money())), (None, [600.0, 700.0]))

print('\n== two phones in the same moment ==')
# Both would look before either had written. On the live database the second waits
# for the first, for this worker only; SQLite has no such lock and writes one after
# another. So it is seen here that it is asked for, and it was tried on Postgres:
# with it 30 of 30 were asked about, without it one or none.
locks = []


@event.listens_for(Session, 'do_orm_execute')
def _locks(state):
    for_update = getattr(state.statement, '_for_update_arg', None)
    if for_update is not None:
        locks.append((state.statement.get_final_froms()[0].name, for_update.key_share))


forget()
send(owner)
check('one at a time for one worker, and marks need not wait for it', locks, [('workers', True)])

print('\n== the number an entry goes by ==')
forget()
put()
REF = 'zz-one-and-the-same'
r, asked = send(owner, ref=REF)
check('a question leaves no number behind', (r.status_code, len(money())), (409, 1))
r, _ = send(owner, ref=REF, again='1')
check('  so the yes can go under the same', (r.status_code, r.get_json()['success'], len(money())), (200, True, 2))
r, asked = send(owner, ref=REF)
check('  and sent once more it is known, not asked about', (r.get_json().get('duplicate'), asked, len(money())), (True, None, 2))
r, asked = send(owner, again='1')
check('a yes is of those that were there: of two it is another question', (r.status_code, bool(asked), len(money())), (409, True, 2))
r, asked = send(owner, again='1', can_ask=False)
check('  and where nobody can be asked, the owner is told', (len(money()), len(cards(owner))), (3, 1))

print('\n== behind the bell ==')
forget()
first, before = put(), count(owner)
send(owner, can_ask=False)
with app.app_context():
    mine = m.WorkerTransaction.query.execution_options(**ALL).order_by(m.WorkerTransaction.id.desc()).first()
    mine.created_at = datetime.combine(TODAY, at(14, 30))
    db.session.commit()
said = cards(owner)
check('one card, with both of them', [c[0] for c in said], ['Zz Ramu ₹700 · Advance Salary · %s 1. by Zz Mukadam, 10:05 AM 2. by you, 2:30 PM Cancel one Both are right' % R.i18n.format_date(TODAY, '%d %b %Y', 'en')])
check('  in Hindi', [c[0] for c in cards(speak(owner, 'hi'))],
      ['Zz Ramu ₹700 · पेशगी तनख़्वाह · %s 1. Zz Mukadam ने, 10:05 AM 2. आपने, 2:30 PM एक रद्द करें दोनों सही हैं' % R.i18n.format_date(TODAY, '%d %b %Y', 'hi')])
page = words(speak(owner, 'en').get('/notifications').get_data(as_text=True))
check('  it is not a line of the list as well', page.count('Zz Ramu'), 1)
check('  the bell counts it as one', count(owner) - before, 1)
check('  the page of the owner does not count it as unread mail', words(owner.get('/profile').get_data(as_text=True)).count('Notifications 1'), 0)
owner.post('/notifications/mark_read')
check('"all read" does not answer it: only the number goes', (len(cards(owner)), count(owner)), (1, 0))
check('nobody else is told', [(c.get('/notifications').status_code, len(cards(c))) for c in (munshi, mukadam, other)][:2] + [len(cards(other))],
      [(302, 0), (302, 0), 0])
check('  nor may they answer', [(c.post('/notifications/twice/%d' % first).status_code, len(cards(owner))) for c in (munshi, mukadam, other)],
      [(302, 1), (302, 1), (404, 1)])
page = answer(said[0], 'one')
check('"Cancel one": one is left, and the card is gone', (money(True), cards(owner), count(owner)),
      ([(RAMU, 'advance', 700.0, 0, 'active'), (RAMU, 'advance', 700.0, 0, 'cancelled')], [], 0))
check('  and it is said, with what is owed', 'Zz Ramu: one entry of ₹700 is cancelled.' in words(page))
check('  the same button on an old screen does not take the other', ('This has been answered already.' in words(answer(said[0], 'one')), len(money())), (True, 1))

forget()
put()
send(owner, can_ask=False)
page = answer(cards(speak(owner, 'hi'))[0], 'right')
check('"Both are right": both stay, and the card is gone', (len(money()), cards(owner)), (2, []))
check('  and it is said, in Hindi', 'जैसा है वैसा ही रहेगा। इसके बारे में फिर नहीं पूछा जाएगा।' in words(page))
speak(owner, 'en')
send(owner, can_ask=False)
check('a third one is asked about again, all three', [(c[0].count(' by '), 'All are right' in c[0]) for c in cards(owner)], [(3, True)])
answer(cards(owner)[0], 'right')
check('  and is right too', (len(money()), cards(owner)), (3, []))

forget()
put()
with app.app_context():
    db.session.add(m.Notification(account_id=A, title='Zz (MT0) — present', body='x', category='attendance'))
    db.session.commit()
send(owner, can_ask=False, amount='900')
check('money that is not the same leaves no card', cards(owner), [])
mukadam.post('/me/team/transaction', data={'worker_id': W[RAMU], 'txn_type': 'advance', 'amount': '900', 'date': TODAY.isoformat()})
with app.app_context():
    for t in m.WorkerTransaction.query.execution_options(**ALL).filter_by(amount=900.0).order_by(m.WorkerTransaction.id):
        theirs = t.id
    db.session.get(m.WorkerTransaction, theirs, execution_options=ALL).acknowledged_at = now_ist()
    db.session.commit()
answer(cards(owner)[0], 'one')
check('the one the worker says they received is not the one to go', [theirs in left(), len(money())], [True, 2])
cash, bank = put(amount=5000, payment_mode='cash'), put(amount=5000, payment_mode='upi', reference_no='441233445566')
with app.app_context():
    db.session.add(m.Notification(account_id=A, title='The same money written twice', body='x', category='twice:%d' % bank))
    db.session.commit()
check('how each was paid is there to be seen', [re.sub('.*? 1[.] ', '1. ', c[0]) for c in cards(owner)],
      ['1. by Zz Mukadam, 10:05 AM, Cash 2. by Zz Mukadam, 10:05 AM, UPI 441233445566 Cancel one Both are right'])
answer(cards(owner)[0], 'one')
check('  and the one that can be found at the bank is not the one to go', [n in left() for n in (cash, bank)], [False, True])
with app.app_context():
    db.session.add(m.Notification(account_id=B, title='Zz their own', body='x', category='attendance'))
    db.session.commit()
owner.post('/notifications/mark_read')
with app.app_context():
    check('"all read" is of one business', sorted((n.account_id == A, n.is_read) for n in m.Notification.query.execution_options(**ALL)
                                                   if not n.category.startswith(('twice:', 'seen:'))), [(False, False), (True, True)])

print('\n== on the phone of the owner ==')
forget()
put()
check('nothing the same: nothing is said', [p for p in planned(OWNER) if p[0] == 'twice' or 'twice' in p[1] + p[2]], [])
send(owner, can_ask=False)
check('at once', [p for p in planned(OWNER) if p[0] == 'twice'],
      [('twice', 'Written twice? Zz Ramu', '₹700, Advance Salary, %s. If it is the same money, cancel one.' % D(TODAY), True)])
check('  in Hindi', [p[1:3] for p in planned(OWNER, lang='hi') if p[0] == 'twice'],
      [('दो बार लिखा गया? Zz Ramu', '₹700, पेशगी तनख़्वाह, %s। यह एक ही बार का पैसा है तो एक रद्द करें।' % D(TODAY, 'hi'))])
# On a Wednesday there are two of them: today's, and that of the next one.
check('  and in the list of the week', {('Written twice? Zz Ramu' in p[1] + p[2]) for p in planned(OWNER) if p[0] == 'stuck_work'}, {True})
check('  to nobody else', [[p for p in planned(who) if p[0] == 'twice'] for who in (MUNSHI, MUKADAM, OTHER)], [[], [], []])
put(who=SALIM, amount=300)
send(owner, can_ask=False, worker_id=W[SALIM], amount='300')
check('two of them in one', [p[1:3] for p in planned(OWNER) if p[0] == 'twice'],
      [('Written twice? Zz Ramu, Zz Salim', 'Look at each. Where it is the same money, cancel one.')])
with app.app_context():
    for n in m.Notification.query.execution_options(**ALL):
        n.created_at = now_ist() - 8 * DAY
    db.session.commit()
check('after a week only in the list of the week', {(p[0], 'Written twice? Zz Ramu, Zz Salim' in p[1] + p[2]) for p in planned(OWNER)}, {('stuck_work', True)})
for c in cards(owner):
    answer(c, 'right')
check('answered: nothing any more', [p for p in planned(OWNER) if 'twice' in p[1] + p[2] or p[0] == 'twice'], [])

print('\n== what a phone is told for when it has no signal ==')


def told(c, page):
    found = re.search(r"id=\"money-lately\" hidden data-lately='([^']*)'", c.get(page).get_data(as_text=True))
    return found and sorted(json.loads(html.unescape(found.group(1))))


forget()
put(), put(amount=300, by=OWNER, day=YESTERDAY), put(amount=100, day=TODAY - 3 * DAY), put(amount=55, status='cancelled'), put(who=2, by=OTHER, amount=5)
EVERY = sorted([[W[RAMU], 'advance', 700.0, TODAY.isoformat()], [W[RAMU], 'advance', 300.0, YESTERDAY.isoformat()]])
check('the owner: all of the last three days', [told(owner, page) for page in ('/workers', '/transactions', '/attendance', '/scan')], [EVERY] * 4)
check('a mukadam: what they wrote themselves', told(mukadam, '/me/team'), [EVERY[0] if EVERY[0][2] == 700.0 else EVERY[1]])
check('a munshi: nothing', [told(munshi, page) for page in ('/workers', '/attendance')], [None, None])
app.config['WTF_CSRF_ENABLED'] = True

from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
untimed = lambda text: re.sub(r'\d+:\d\d [AP]M', 'TIME', text)

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('UX_CHROME') or None, args=['--no-sandbox'])

    def phone(mobile, lang='en', keeps=False):
        """`keeps`: with the app's own service worker, so that screens are there with no signal."""
        ctx = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, service_workers='allow' if keeps else 'block')
        ctx.set_default_timeout(8000)
        tab = ctx.new_page()
        tab.asked, tab.answer, tab.broken = [], True, []
        tab.on('dialog', lambda d: (tab.asked.append(untimed(d.message)), d.accept() if tab.answer else d.dismiss()))
        tab.on('pageerror', lambda e: tab.broken.append(str(e)[:200]))
        tab.goto(BASE + '/login')
        if keeps:
            tab.wait_for_function('() => navigator.serviceWorker.controller')
        tab.request.post(BASE + '/language/' + lang, form={'csrf_token': tab.evaluate("document.querySelector('meta[name=csrf-token]').content")})
        tab.goto(BASE + '/login')
        tab.fill('#signin-form [name=username]', mobile)
        tab.fill('#signin-form [name=password]', PASSWORD)
        tab.tap('#signin-form button[type=submit]')
        tab.wait_for_url(lambda u: '/login' not in u)
        return tab

    def until(tab, found, seconds=8):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if found():
                    return True
            except Exception:
                pass                # between two screens
            tab.wait_for_timeout(50)
        return False

    waiting = lambda tab: tab.evaluate('() => getQueuedItems().then((all) => all.length)')
    typed = lambda tab, field: tab.evaluate('(sel) => { const box = document.querySelector(sel); return box && box.value; }', field)

    def signal(tab, on):
        tab.context.set_offline(not on)
        if on:
            tab.evaluate("() => window.dispatchEvent(new Event('online'))")

    own, head = phone(OWNER), phone(MUKADAM)
    QUICK_BOX, WHOLE, TEAM = '#quick-money', '#txn-modal form[data-ask-sum]', 'section[data-worker-name="Zz Ramu"] form[data-ask-sum]'
    #: The screens money is written on: how to get there and type a sum, the button, where the sum is typed, and what is there when it is open.
    PLACES = {}

    def place(name, tab, kind, button, field, still):
        def with_it(fill):
            PLACES[name] = (tab, kind, fill, button, field, still)
            return fill
        return with_it

    @place('the list of workers', own, 'advance', QUICK_BOX + ' [type=submit]', QUICK_BOX + ' [name=amount]', '#quick-money-modal')
    def fill(tab, sum_):
        tab.goto(BASE + '/workers')
        tab.locator('[data-ms-item="%d"] [data-act=quickMoney]' % W[RAMU]).tap()
        tab.fill(QUICK_BOX + ' [name=amount]', sum_)

    @place('the whole form', own, 'advance', WHOLE + ' button[type=submit]', '#txn-amount', '#txn-modal')
    def fill(tab, sum_):
        tab.goto(BASE + '/transactions')
        tab.locator('[data-act=openTxnModal]').first.tap()
        tab.select_option('#txn-worker', str(W[RAMU]))
        tab.select_option('#txn-type', 'advance')
        tab.fill('#txn-amount', sum_)

    @place('the day under Attendance', own, 'advance', '[data-act=dvSaveTxn]', '#dv-txn-amount', '#dv-txn')
    def fill(tab, sum_):
        tab.goto(BASE + '/attendance')
        tab.evaluate("dvLoad('%s')" % TODAY)
        until(tab, lambda: tab.evaluate('() => dvDay && dvDay.rows.length > 0'))
        tab.evaluate('dvAddTxn()')
        tab.select_option('#dv-txn-worker', str(W[RAMU]))
        tab.select_option('#dv-txn-type', 'advance')
        tab.fill('#dv-txn-amount', sum_)

    @place('the scanner', own, 'advance', '#btn-pay', '#pay-amount', '#result-pay')
    def fill(tab, sum_):
        tab.goto(BASE + '/scan')
        # No camera here. When it gives up the app goes to the box for the ID, and
        # on a busy machine that was once in the middle of the sum.
        until(tab, lambda: tab.evaluate("document.activeElement.id === 'manual-id'"))
        tab.evaluate("fetch('/api/worker_lookup?code=MT0').then((r) => r.json()).then((d) => { document.getElementById('result-card').classList.remove('hidden'); renderResult(d); })")
        until(tab, lambda: tab.locator('#pay-amount').is_visible())
        tab.select_option('#pay-type', 'advance')
        tab.fill('#pay-amount', sum_)

    @place('the page of the worker', own, 'bonus', 'form[data-ask-sum] button[type=submit]', 'form[data-ask-sum] [name=amount]', 'form[data-ask-sum]')
    def fill(tab, sum_):
        tab.goto(BASE + '/worker/%d' % W[RAMU])
        tab.evaluate('showModifyModal()')
        tab.select_option('#mod-type', 'bonus')
        tab.evaluate('toggleModFields()')
        tab.fill('form[data-ask-sum] [name=amount]', sum_)

    @place('a mukadam\'s list', head, 'advance', TEAM + ' button[type=submit]', TEAM + ' [name=amount]', TEAM)
    def fill(tab, sum_):
        tab.goto(BASE + '/me/team')
        tab.locator('section[data-worker-name="Zz Ramu"] details summary').tap()
        tab.fill(TEAM + ' [name=amount]', sum_)

    KIND = {'advance': 'Advance Salary', 'bonus': 'Bonus'}
    print('\n== pressed, on every screen ==')
    for name, (tab, kind, fill, button, field, still) in PLACES.items():
        forget()
        # Whoever writes it now, somebody else has.
        writer, by = ('Zz Malik', OWNER) if tab is head else ('Zz Mukadam', MUKADAM)
        put(kind=kind, by=by)
        tab.asked.clear()
        tab.answer = False
        fill(tab, '700')
        was, notes = tab.url, tab.locator('.sync-toast, .ep-toast, .scan-toast, #flash-messages .alert')
        said = notes.all_inner_texts()
        tab.locator(button).tap()
        check('%s: it is asked' % name, (until(tab, lambda: tab.asked), tab.asked),
              (True, ['Zz Ramu: ₹700, %s. The same is already written for today (by %s, TIME). Write it again?' % (KIND[kind], writer)]))
        tab.wait_for_timeout(400)
        # Nor is anything said, where somebody has just said no.
        check('  no: nothing is written, and what was typed is there', (len(money()), typed(tab, field), tab.locator(still).is_visible(), tab.url, waiting(tab),
              [note for note in notes.all_inner_texts() if note not in said]), (1, '700', True, was, 0, []))
        tab.answer = True
        tab.locator(button).tap()
        check('  pressed again, yes: it is, once', (until(tab, lambda: len(money()) == 2), len(tab.asked)), (True, 2))
        tab.wait_for_timeout(500)
        check('  and the owner is not asked once more', (len(money()), cards(owner)), (2, []))
        tab.asked.clear()
        fill(tab, '650')
        tab.locator(button).tap()
        check('  another sum goes without a word', (until(tab, lambda: len(money()) == 3), tab.asked), (True, []))

    print('\n== the answer to the yes is lost ==')
    fill_quick, save_quick = PLACES['the list of workers'][2], QUICK_BOX + ' [type=submit]'
    own.answer = True
    for name, path, status in (('the list of workers', QUICK, 200), ('the whole form', SAVE, 302)):
        forget()
        put()
        own.asked.clear()
        lost = []

        def lose(route):
            """The question comes through. After the yes the server has it, and the phone does not hear so."""
            if lost or 'again' not in (route.request.post_data or ''):
                return route.continue_()
            lost.append(route.fetch(max_redirects=0).status)
            route.abort()
        own.context.route('**' + path, lose)
        PLACES[name][2](own, '700')
        own.locator(PLACES[name][3]).tap()
        until(own, lambda: lost)
        own.wait_for_timeout(500)
        check('%s: it goes by way of the phone, under the number it had' % name, (until(own, lambda: waiting(own) == 0), lost), (True, [status]))
        own.wait_for_timeout(800)
        check('  so it is written once, and asked about once', (len(money()), len(own.asked), cards(owner)), (2, 1, []))
        own.context.unroute('**' + path)

    print('\n== somebody thinks it over ==')
    # Twelve seconds without an answer and an entry goes on the phone. Those of the
    # question are not among them. Here they are one and a half, and the thinking three.
    forget()
    put()
    slow = own.context.new_page()
    slow.add_init_script('const wait = window.setTimeout; window.setTimeout = (what, ms, ...more) => wait(what, ms === 12000 ? 1500 : ms, ...more);')
    open_ = []
    slow.on('dialog', lambda d: open_.append(d))
    fill_quick(slow, '700')
    slow.locator(save_quick).tap(no_wait_after=True)
    until(own, lambda: open_)
    own.wait_for_timeout(3000)
    open_[0].accept()
    check('the yes goes at once, and not by way of the phone', (until(slow, lambda: len(money()) == 2), slow.locator('.sync-toast').inner_text().strip(), waiting(slow)),
          (True, 'Advance Salary ₹700 recorded for Zz Ramu.', 0))
    slow.close()

    print('\n== far too much, and twice ==')
    forget()
    put(amount=50000)
    own.asked.clear()
    fill_quick(own, '50000')
    own.locator(save_quick).tap()
    until(own, lambda: len(money()) == 2)
    check('first whether it is so much, then whether again', [('one month of pay' in a, 'already written' in a) for a in own.asked], [(True, False), (False, True)])

    print('\n== no signal, one phone ==')
    forget()
    own.goto(BASE + '/workers')
    own.asked.clear()
    signal(own, False)

    def quick_again(sum_, who=RAMU):
        own.locator('[data-ms-item="%d"] [data-act=quickMoney]' % W[who]).tap()
        own.fill(QUICK_BOX + ' [name=amount]', sum_)
        own.locator(save_quick).tap()
        own.wait_for_timeout(500)
        return waiting(own), own.locator('#quick-money-modal').is_visible()
    check('the first is kept, and nothing asked', (quick_again('700'), own.asked), ((1, False), []))
    own.answer = False
    check('the same again: asked by the phone itself', (quick_again('700'), own.asked), ((1, True), ['Zz Ramu: ₹700, Advance Salary. The same is already written for today. Write it again?']))
    own.locator('[data-act=quickClose]').first.tap()
    own.answer = True
    check('  yes: it is kept as well, and so is a third', (quick_again('700'), quick_again('700'), len(own.asked)), ((2, False), (3, False), 3))
    check('  for another worker, or another sum, nothing is asked', (quick_again('700', SALIM), quick_again('701'), len(own.asked)), ((4, False), (5, False), 3))
    signal(own, True)
    check('with a signal all of it goes', (until(own, lambda: len(money()) == 5), sorted(money())), (True, sorted([(RAMU, 'advance', 700.0, 0)] * 3 + [(SALIM, 'advance', 700.0, 0), (RAMU, 'advance', 701.0, 0)])))
    check('  and what was said yes to is not asked behind the bell', cards(owner), [])

    forget()
    own.asked.clear()
    PLACES['the whole form'][2](own, '320.50')
    signal(own, False)
    for n in (1, 2):
        own.evaluate('() => openTxnModal()')
        own.select_option('#txn-worker', str(W[RAMU]))
        own.select_option('#txn-type', 'advance')
        own.fill('#txn-amount', '320.50')
        own.fill('#txn-date', YESTERDAY.isoformat())
        own.locator(WHOLE + ' button[type=submit]').tap()
        until(own, lambda: waiting(own) == n and not own.locator('#txn-modal').is_visible())
    check('for the day before it says which day', own.asked, ['Zz Ramu: ₹320.50, Advance Salary. The same is already written for %s. Write it again?' % D(YESTERDAY)])
    signal(own, True)
    check('  and both go to that day', (until(own, lambda: len(money()) == 2), money()), (True, [(RAMU, 'advance', 320.5, -1)] * 2))

    print('\n== no signal, and written before ==')
    forget()
    put()
    for name in ('the list of workers', 'the whole form', 'the day under Attendance', 'a mukadam\'s list'):
        tab, kind, fill, button, field, still = PLACES[name]
        with app.app_context():
            only = m.WorkerTransaction.query.execution_options(**ALL).one()
            only.created_by = WHO[MUKADAM]
            db.session.commit()
        tab.asked.clear()
        tab.answer = False
        fill(tab, '700')
        signal(tab, False)
        # On a long list the worker may be on another page of it.
        tab.evaluate("() => document.querySelectorAll('.ep-row').forEach((row) => row.remove())")
        tab.locator(button).tap()
        until(tab, lambda: tab.asked)
        tab.wait_for_timeout(300)
        check('%s: the screen knows of it' % name, (tab.asked, waiting(tab), tab.input_value(field), tab.locator(still).is_visible()),
              (['Zz Ramu: ₹700, Advance Salary. The same is already written for today. Write it again?'], 0, '700', True))
        signal(tab, True)
    kept = phone(OWNER, 'hi', keeps=True)
    kept.goto(BASE + '/workers')
    kept.wait_for_timeout(800)
    signal(kept, False)
    kept.goto(BASE + '/dashboard')
    kept.goto(BASE + '/workers')
    kept.locator('[data-ms-item="%d"] [data-act=quickMoney]' % W[RAMU]).tap()
    kept.fill(QUICK_BOX + ' [name=amount]', '700')
    kept.locator(save_quick).tap()
    until(kept, lambda: kept.asked)
    check('the app opened with no signal knows too, in Hindi', kept.asked, ['Zz Ramu: ₹700, पेशगी तनख़्वाह। यही आज पहले से लिखा है। दोबारा लिखें?'])
    until(kept, lambda: waiting(kept) == 1)
    signal(kept, True)
    check('  after the yes it is written, and that is all', (until(kept, lambda: len(money()) == 2), cards(owner)), (True, []))

    forget()
    put()
    fill_quick(own, '700')
    signal(own, False)
    own.answer = True
    own.locator(save_quick).tap()
    until(own, lambda: waiting(own) == 1)
    put(by=OWNER)
    signal(own, True)
    check('a yes with no signal is of what was known here, not of what came since', (until(own, lambda: len(money()) == 3), [c[0].count(' by ') for c in cards(owner)]), (True, [3]))

    print('\n== no signal, two phones ==')
    forget()
    before = count(owner)
    head.goto(BASE + '/me/team')
    head.locator('section[data-worker-name="Zz Ramu"] details summary').tap()
    head.asked.clear()
    head.answer = True
    signal(head, False)
    head.fill(TEAM + ' [name=amount]', '700')
    head.locator(TEAM + ' button[type=submit]').tap()
    until(head, lambda: waiting(head) == 1)
    own.asked.clear()
    fill_quick(own, '700')
    own.locator(save_quick).tap()
    until(own, lambda: len(money()) == 1)
    check('neither can know of the other, and nothing is asked', (head.asked, own.asked, cards(owner)), ([], [], []))
    signal(head, True)
    check('it arrives, and is written', (until(head, lambda: len(money()) == 2), until(head, lambda: waiting(head) == 0), head.asked), (True, True, []))
    check('  and the owner is told: the bell, and the phone', (count(owner) - before, [p[1] for p in planned(OWNER) if p[0] == 'twice']), (1, ['Written twice? Zz Ramu']))
    own.goto(BASE + '/notifications')
    card = own.locator('[data-written-twice]')
    check('  with who wrote which', re.findall(r'\d\. (by [\w ]+), TIME', untimed(card.inner_text())), ['by you', 'by Zz Mukadam'])
    card.get_by_role('button', name='Cancel one').tap()
    check('"Cancel one", pressed: one is left', (until(own, lambda: not own.locator('[data-written-twice]').count()), len(money()), own.url), (True, 1, BASE + '/notifications'))

    head.goto(BASE + '/me/team')
    head.locator('section[data-worker-name="Zz Ramu"] details summary').tap()
    signal(head, False)
    head.fill(TEAM + ' [name=amount]', '450')
    head.locator(TEAM + ' button[type=submit]').tap()
    until(head, lambda: waiting(head) == 1)
    put(amount=450, by=OWNER)
    signal(head, True)
    until(head, lambda: waiting(head) == 0)
    own.goto(BASE + '/notifications')
    own.locator('[data-written-twice]').get_by_role('button', name='Both are right').tap()
    check('"Both are right", pressed: both stay and it is not asked again', (until(own, lambda: not own.locator('[data-written-twice]').count()),
          [row[2] for row in money()], cards(owner)), (True, [700.0, 450.0, 450.0], []))

    check('no script broke on any phone', own.broken + head.broken + kept.broken, [])
    browser.close()

print()
print('ALL GOOD' if not fails else 'FAILED: ' + '; '.join(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
