"""What the advances of a month come to is asked about, when it is more than the month.

One sum above a month's pay was asked about already (test_big_sums). Five of
9,000, 9,001, 9,002 and so on were not: 45,000 went to somebody who earns
15,000 a month and nothing was asked or said (tried on 30 December 2026).

Now the advance that takes a month past what it is worth is asked about: "with
this, the advances of December come to 16,500. That is more than one month of
pay (15,000). Write it?" And then each that takes it ten days' pay further, not
every one: whoever has a loan would be asked at each two hundred rupees. With no
signal the phone asks, out of what the server had when the screen was drawn and
of what waits on it.

Where no owner could be asked, the owner is told behind the bell and on the
phone: a mukadam wrote it, or it had waited. The mukadam may not find out from
any of this what somebody earns, or is given by the owner.

Runs on a database of its own, made here and thrown away.
"""
import html
import json
import os
import random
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
from timeutil import now_ist, today_ist  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, MUKADAM, MUNSHI, OTHER, PASSWORD = '9811103101', '9811103102', '9811103103', '9811103104', 'malik12345'
TODAY, DAY = today_ist(), timedelta(days=1)
FIRST = TODAY.replace(day=1)
BEFORE = FIRST - DAY                        # the last day of the month before
ALL = {'include_all_tenants': True}
RAMU, SALIM, GEETA, BIRJU, UNKA = range(5)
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
    for account, name, pay in ((A, 'Zz Ramu', {'daily_rate': 500}), (A, 'Zz Salim', {'daily_rate': 400}), (A, 'Zz Geeta', {'pay_type': 'monthly', 'monthly_salary': 24000}),
                               (A, 'Zz Birju', {}), (B, 'Zz Unka', {'daily_rate': 500})):
        w = m.Worker(account_id=account, worker_id='MA%d' % len(W), full_name=name, phone='900000020%d' % len(W), department='Crushing', position='Helper',
                     employee_type='Daily Wage', status='active', join_date=TODAY - 90 * DAY, overtime_enabled=False, **dict({'pay_type': 'daily'}, **pay))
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
    db.session.add_all([m.AttendanceRecord(account_id=A, worker_id=i, date=TODAY, status='present', check_in_time=datetime.combine(TODAY, at(9))) for i in W[:4]])
    db.session.commit()


def money(who=RAMU):
    """The advances of one worker that count, oldest first."""
    with app.app_context():
        return [t.amount for t in m.WorkerTransaction.query.execution_options(**ALL).filter_by(worker_id=W[who], status='active').order_by(m.WorkerTransaction.id)
                if t.txn_type in m.TRANSACTION_DEDUCTION_TYPES]


def forget():
    with app.app_context():
        for table in ('worker_transactions', 'notifications', 'sent_once'):
            db.session.execute(db.text('delete from ' + table))
        db.session.commit()


def put(*sums, who=RAMU, kind='advance', day=FIRST, by=OWNER, **more):
    """Written before, and nobody was asked. The number of the last."""
    with app.app_context():
        for amount in sums:
            t = m.WorkerTransaction(account_id=B if who == UNKA else A, worker_id=W[who], txn_type=kind, amount=amount, date=day, created_by=WHO[by],
                                    created_at=datetime.combine(day, at(10, 5)), **more)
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
QUICK, SAVE, DAY_PANEL, TEAM_LIST = '/api/worker_transaction', '/transactions/save', '/api/attendance/transaction', '/me/team/transaction'


def send(c, amount, path=QUICK, can='same month', who=RAMU, **form):
    """An entry as a phone sends it: (what came back, what is asked)."""
    form = dict({'worker_id': W[who], 'txn_type': 'advance', 'amount': str(amount), 'date': TODAY.isoformat()}, **form)
    r = c.post(path, data=form, headers={'X-Can-Ask': can} if can else {})
    return r, (r.get_json(silent=True) or {}).get('ask')


words = lambda page: re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', re.sub(r'(?s)<script.*?</script>|<style.*?</style>', '', page)))).strip()


def cards(c=None):
    """What is said behind the bell: [(words, the sum it is said of, the entry its answer goes to)]"""
    page = (c or owner).get('/notifications').get_data(as_text=True)
    found = re.search(r'(?s)<section data-over-the-month.*?</section>', page)
    boxes = found.group(0).split('p-3 mt-3">')[1:] if found else []
    return [(words(box), re.search(r'name="shown" value="([\d.]+)"', box).group(1), int(re.search(r'/notifications/over/(\d+)', box).group(1))) for box in boxes]


def right(card, c=None):
    """'That is right', as it was on the screen. What is said to it."""
    page = words((c or owner).post('/notifications/over/%d' % card[2], data={'shown': card[1]}, follow_redirects=True).get_data(as_text=True))
    return next((said for said in ('Noted.', 'answered already', 'changed meanwhile', 'ठीक है। उस महीने में') if said in page), None)


def count(c=None):
    """The number on the bell."""
    found = re.search(r'min-w-4 h-4[^>]*>(\d+)<', (c or owner).get('/dashboard').get_data(as_text=True))
    return int(found.group(1)) if found else 0


def planned(mobile, now=None, lang='en', kinds=('over_month',)):
    """What the phone is to say about it: [(title, body, whether at once)]"""
    with app.test_request_context('/api/reminders'):
        from flask import session
        session['lang'] = lang
        u = db.session.get(m.User, WHO[mobile])
        login_user(u)
        R.g.account_id = u.account_id
        reminders._KEPT.clear()
        return [(i['title'], i['body'], i['now']) for i in reminders.plan(now)[1] if i['kind'] in kinds]


MONTH = lambda day=TODAY, lang='en': R.i18n.format_date(day, '%B' if day.year == TODAY.year else '%B %Y', lang)
YEAR = lambda day=TODAY, lang='en': R.i18n.format_date(day, '%B %Y', lang)
OF_RAMU = 'Zz Ramu: with this, the advances of %s come to ₹%s. That is more than one month of pay (₹15,000). Write it?'

print('== when it is asked ==')
check('at the pay of the month nothing, past it, and then at each ten days\' pay further',
      [R.goes_past(before, now, 15000) for before, now in ((0, 15000), (14000, 15500), (15500, 16000), (16000, 20000), (19900, 20200), (20200, 24900), (9000, 18000), (18000, 27000), (18000, 17000))],
      [False, True, False, False, True, False, True, True, False])
put(8000, 6000)
r, asked = send(owner, 1000)
check('14,000 and 1,000 more are just the month: nothing', (r.status_code, asked, sum(money())), (200, None, 15000.0))
r, asked = send(owner, 1500)
check('1,500 more are asked about, and nothing is written', (r.status_code, asked, r.get_json()['so_much'], sum(money())), (409, OF_RAMU % (MONTH(), '16,500'), 16500.0, 15000.0))
check('  in Hindi', send(speak(owner, 'hi'), 1500)[1], 'Zz Ramu: इसे मिलाकर %s की पेशगी ₹16,500 हो जाएगी। यह एक महीने की कमाई (₹15,000) से ज़्यादा है। फिर भी लिखें?' % MONTH(lang='hi'))
speak(owner, 'en')
r, asked = send(owner, 1500, so_much='16500.0')
check('  after the yes it is written, and the owner is not asked once more', (r.status_code, asked, sum(money()), cards()), (200, None, 16500.0, []))
check('two hundred here and there after that go without a word', [send(owner, sum_)[1] for sum_ in (200, 201, 202, 203)], [None] * 4)
check('  until it is ten days\' pay more', (send(owner, 3000)[1], sum(money())), (OF_RAMU % (MONTH(), '20,306'), 17306.0))
forget()
put(14000)
check('a yes is to the sum it was said to: more has come in since', (send(owner, 1500, so_much='15400')[1], len(money())), (OF_RAMU % (MONTH(), '15,500'), 1))
check('  and one that is no sum is no yes', [send(owner, 1500, so_much=nothing)[0].status_code for nothing in ('', 'x', '-1', 'nan')], [409] * 4)

print('\n== which money counts ==')
for label, form in (('a loan', {'txn_type': 'loan'}), ('a cash advance', {'txn_type': 'cash_advance'})):
    check('%s is money in advance too' % label, bool(send(owner, 1500, **form)[1]))
for label, form in (('wages paid', {'txn_type': 'wage_payment'}), ('a bonus', {'txn_type': 'bonus'}), ('a deduction', {'txn_type': 'deduction'}), ('a recovery', {'txn_type': 'recovery'})):
    forget()
    put(14000)
    r, asked = send(owner, 1500, **form)
    check('%s is not given in advance: nothing is asked, or told' % label, (r.status_code, asked, cards()), (200, None, []))
forget()
put(9000)
put(5000, kind='deduction')
check('but what is cut counts, as it does under Advances on Transactions', (send(owner, 1500)[1], '>₹14,000<' in re.sub(r'\s', '', owner.get('/transactions?worker=%d' % W[RAMU]).get_data(as_text=True))),
      (OF_RAMU % (MONTH(), '15,500'), True))
forget()
put(9000, status='cancelled'), put(9000, day=BEFORE), put(9000, who=SALIM), put(9000, who=UNKA, by=OTHER), put(9000, kind='bonus'), put(8999, kind='wage_payment')
check('not what was cancelled, another month\'s, another worker\'s, another business\'s, a bonus, or wages', (send(owner, 9001)[1], sum(money())), (None, 18001.0))
check('money of the month before is of that month', send(owner, 9002, date=BEFORE.isoformat())[1], OF_RAMU % (MONTH(BEFORE), '18,002'))
forget()
r, asked = send(owner, 15500)
check('one sum above a month was asked about where it was typed: not once more', (r.status_code, asked, cards()), (200, None, []))
check('  and an everyday sum after it is not either', send(owner, 300)[1], None)

print('\n== the pay of the month ==')
forget()
put(23000, who=GEETA)
check('monthly', send(owner, 1500, who=GEETA)[1], 'Zz Geeta: with this, the advances of %s come to ₹24,500. That is more than one month of pay (₹24,000). Write it?' % MONTH())
put(9000, who=BIRJU)
check('no rate is written: above a round sum, and no word of a pay', send(owner, 1500, who=BIRJU)[1], 'Zz Birju: with this, the advances of %s come to ₹10,500. Is that right?' % MONTH())
check('  in Hindi', send(speak(owner, 'hi'), 1500, who=BIRJU)[1], 'Zz Birju: इसे मिलाकर %s की पेशगी ₹10,500 हो जाएगी। यह सही है?' % MONTH(lang='hi'))
speak(owner, 'en')
owner.post('/worker/%d/modify' % W[GEETA], data={'mod_type': 'salary_change', 'new_salary': '30000', 'effective_date': FIRST.isoformat()})
check('of the days it was earned in: a raise from the first of this month', (send(owner, 1500, who=GEETA)[0].status_code, sum(money(GEETA))), (200, 24500.0))
put(23000, who=GEETA, day=BEFORE)
check('  the month before is still worth what it was', send(owner, 1500, who=GEETA, date=BEFORE.isoformat())[1],
      'Zz Geeta: with this, the advances of %s come to ₹24,500. That is more than one month of pay (₹24,000). Write it?' % MONTH(BEFORE))

print('\n== on every way in ==')
for place, c, path, there, asked_there in (
        ('the list of workers and the scanner', owner, QUICK, (14000,), OF_RAMU % (MONTH(), '15,500')), ('the day under Attendance', owner, DAY_PANEL, (14000,), OF_RAMU % (MONTH(), '15,500')),
        ('the whole form', owner, SAVE, (14000,), OF_RAMU % (MONTH(), '15,500')),
        ('a mukadam\'s list', mukadam, TEAM_LIST, (9000,), 'Zz Ramu: with this, the advances you wrote for %s come to ₹10,500. Is that right?' % MONTH())):
    forget()
    put(*there, by=MUKADAM if c is mukadam else OWNER)
    r, asked = send(c, 1500, path)
    check('%s: asked, and not written' % place, (r.status_code, asked, len(money())), (409, asked_there, 1))
    send(c, 1500, path, so_much=str(sum(there) + 1500))
    check('  after the yes it is', len(money()), 2)
forget()
put(14000)
put(700, day=TODAY)
r, asked = send(owner, 700, SAVE)
said = r.get_json()
check('the same is there already, and it is too much: one question', (r.status_code, asked.split('\n\n')[0].split(' (')[0], asked.split('\n\n')[1:], said['same'], said['so_much']),
      (409, 'Zz Ramu: ₹700, Advance Salary. The same is already written for today', [OF_RAMU % (MONTH(), '15,400')], 1, 15400.0))
check('  a yes to the one only is not a yes to the other', [send(owner, 700, SAVE, **{yes: value})[1] is None for yes, value in (('again', '1'), ('so_much', '15400'))], [False, False])
r, _ = send(owner, 700, SAVE, again='1', so_much='15400')
check('  to both: written', (r.status_code, len(money()), cards()), (302, 3, []))

print('\n== an entry that is put right ==')
forget()
one, two = put(14000), put(500)
check('raised past the month: asked', (send(owner, 1500, SAVE, id=two)[1], money()), (OF_RAMU % (MONTH(), '15,500'), [14000.0, 500.0]))
check('  yes: changed, and no third one', (send(owner, 1500, SAVE, id=two, so_much='15500')[0].status_code, money()), (302, [14000.0, 1500.0]))
check('a note on it is not a question, nor is taking something off', [send(owner, sum_, SAVE, id=two, description='Zz note')[1] for sum_ in (1500, 1400)], [None, None])
gone, wages, elsewhere = put(9000, status='cancelled'), put(9100, kind='wage_payment'), put(9200, day=BEFORE)
check('nor is one that was cancelled', send(owner, 14500, SAVE, id=gone)[1], None)
check('wages called an advance are', send(owner, 9100, SAVE, id=wages)[1], OF_RAMU % (MONTH(), '24,500'))
check('and one brought over from another month', send(owner, 9200, SAVE, id=elsewhere)[1], OF_RAMU % (MONTH(), '24,600'))

print('\n== where nobody can be asked ==')
forget()
put(14000)
r, asked = send(owner, 1500, can=None)
check('it waited on a phone: written, and the owner is told', (r.status_code, asked, len(money()), len(cards())), (200, None, 2, 1))
forget()
put(14000)
r, asked = send(owner, 1500, can='1')
check('a phone with the scripts of before can only be asked about the same: written, and told', (r.status_code, asked, len(money()), len(cards())), (200, None, 2, 1))
check('  and that it is asked, as ever', send(owner, 1500, can='1')[1].split(' (')[0], 'Zz Ramu: ₹1,500, Advance Salary. The same is already written for today')
forget()
put(14000)
send(owner, 1500, can=None, so_much='15500')
check('said yes to on the phone, with no signal: nothing is told', (len(money()), cards()), (2, []))
forget()
put(14000, 600)
send(owner, 1500, can=None, so_much='15500')
check('  but the phone did not know of all of it: told', (len(money()), [c[1] for c in cards()]), (3, ['16100.00']))

print('\n== a mukadam ==')
forget()
put(14000)
mukadam.get('/me/team')         # what was said on it before is read
r, asked = send(mukadam, 900, TEAM_LIST)
quiet = (r.status_code, r.headers.get('Location'), words(mukadam.get('/me/team').get_data(as_text=True)))
check('nothing is asked of what the owner gave, or of the pay', (asked, len(money()), cards()), (None, 2, []))
r, asked = send(mukadam, 901, TEAM_LIST)
loud = (r.status_code, r.headers.get('Location'), words(mukadam.get('/me/team').get_data(as_text=True)))
check('past the month\'s pay the owner is told', [c[1] for c in cards()], ['15801.00'])
check('  and the mukadam gets the same answer and the same screen as before', loud, tuple(x.replace('₹900', '₹901') if isinstance(x, str) else x for x in quiet))
page = mukadam.get('/me/team').get_data(as_text=True)
check('  with no word of it there', [word in page for word in ('15000', '15,000', '15801', '14000')], [False] * 4)
forget()
put(6000, 3500, by=MUKADAM), put(3000)
check('of what they wrote themselves they are asked, by a round sum', send(mukadam, 600, TEAM_LIST)[1], 'Zz Ramu: with this, the advances you wrote for %s come to ₹10,100. Is that right?' % MONTH())
check('  in Hindi', send(speak(mukadam, 'hi'), 600, TEAM_LIST)[1], 'Zz Ramu: इसे मिलाकर %s की आपकी लिखी पेशगी ₹10,100 हो जाएगी। यह सही है?' % MONTH(lang='hi'))
speak(mukadam, 'en')
put(2000)
send(mukadam, 600, TEAM_LIST, so_much='10100')
check('  their yes is not the owner\'s: the owner is told', (len(money()), [c[1] for c in cards()]), (5, ['15100.00']))
check('nothing is written for themselves', (send(mukadam, 100, TEAM_LIST, who=SALIM)[0].status_code, money(SALIM)), (302, []))

print('\n== behind the bell ==')
forget()
before = count()
put(14000)
send(mukadam, 1500, TEAM_LIST)
said = cards()
SHORT = lambda day, lang='en': R.i18n.format_date(day, '%d %b', lang)
check('one card, with the sum and the pay', [c[0] for c in said], ['Zz Ramu %s: ₹15,500 in advances. A month of pay: ₹15,000. ₹1,500, %s · by Zz Mukadam Look That is right' % (YEAR(), SHORT(TODAY))])
check('  in Hindi', [c[0] for c in cards(speak(owner, 'hi'))],
      ['Zz Ramu %s: पेशगी ₹15,500। महीने की कमाई: ₹15,000। ₹1,500, %s · Zz Mukadam ने देखें यह सही है' % (YEAR(lang='hi'), SHORT(TODAY, 'hi'))])
page = speak(owner, 'en').get('/notifications').get_data(as_text=True)
check('  it is not a line of the list as well', words(page).count('Zz Ramu'), 1)
check('  the bell counts it as one', count() - before, 1)
look = html.unescape(re.search(r'href="(/transactions\?[^"]+)"', page).group(1))
check('  "Look": that worker, that month, and the same sum', (look, '₹15,500' in owner.get(look).get_data(as_text=True)), ('/transactions?month=%d&year=%d&worker=%d' % (TODAY.month, TODAY.year, W[RAMU]), True))
check('nobody else is told', [(c.get('/notifications').status_code, len(cards(c))) for c in (munshi, mukadam, other)], [(302, 0), (302, 0), (200, 0)])
check('  nor may they answer', [(c.post('/notifications/over/%d' % said[0][2], data={'shown': said[0][1]}).status_code, len(cards())) for c in (munshi, mukadam, other)], [(302, 1), (302, 1), (404, 1)])
r = app.test_client().post('/notifications/over/%d' % said[0][2], data={'shown': said[0][1]})
check('  and whoever is not signed in is asked to', (r.status_code, '/login' in r.headers['Location'], len(cards())), (302, True, 1))
owner.post('/notifications/mark_read')
check('"all read" does not answer it: only the number goes', (len(cards()), count()), (1, 0))
send(mukadam, 300, TEAM_LIST)
check('a little more: the card says what it comes to now', [c[1] for c in cards()], ['15800.00'])
check('  and "right" on a screen from before it is not said of that', (right(said[0]), len(cards())), ('changed meanwhile', 1))
check('"That is right": the money stays, and the card is gone', (right(cards()[0]), sum(money()), cards(), count()), ('Noted.', 15800.0, [], 0))
check('  the same button on an old screen does nothing more', right(said[0]), 'answered already')
send(mukadam, 200, TEAM_LIST)
check('two hundred more: nothing is told', cards(), [])
send(mukadam, 4500, TEAM_LIST)
check('ten days\' pay more and it is told again, of that entry', [(c[1], c[0].count('₹4,500'), c[0].count('₹200'), c[0].count('₹1,500')) for c in cards()], [('20500.00', 1, 0, 0)])
check('  the answer in Hindi', right(cards(speak(owner, 'hi'))[0]), 'ठीक है। उस महीने में')
speak(owner, 'en')

forget()
put(14000)
send(mukadam, 1500, TEAM_LIST)
with app.app_context():
    latest = m.WorkerTransaction.query.execution_options(**ALL).order_by(m.WorkerTransaction.id.desc()).first().id
owner.post('/transactions/%d/cancel' % latest)
check('the entry is cancelled: the card goes by itself', (cards(), count() - before), ([], 0))
owner.post('/transactions/%d/cancel' % latest)
check('  and is back with it', len(cards()), 1)
send(owner, 1200, SAVE, id=latest)
check('  made smaller, and still past: it says so', [c[1] for c in cards()], ['15200.00'])
send(owner, 900, SAVE, id=latest)
check('  and not past any more: gone', cards(), [])
forget()
put(14000)
send(owner, 1500, so_much='15500')
send(mukadam, 4600, TEAM_LIST)
check('the owner said yes to 15,500, and a mukadam wrote 4,600 more', [(c[1], c[0].count('₹4,600'), c[0].count('₹1,500')) for c in cards()], [('20100.00', 1, 0)])
with app.app_context():
    latest = m.WorkerTransaction.query.execution_options(**ALL).order_by(m.WorkerTransaction.id.desc()).first().id
owner.post('/transactions/%d/cancel' % latest)
check('  that one is cancelled: nothing is left to tell', (sum(money()), cards()), (15500.0, []))
owner.post('/transactions/%d/cancel' % latest)
forget()
put(23000, who=GEETA, day=BEFORE)
send(owner, 1500, who=GEETA, can=None, date=BEFORE.isoformat())
put(9000, who=BIRJU)
send(owner, 1500, who=BIRJU, can=None)
check('of the month before, and of somebody without a rate', [c[0].split(' ₹1,500')[0] for c in cards()],
      ['Zz Geeta %s: ₹24,500 in advances. A month of pay: ₹24,000.' % YEAR(BEFORE), 'Zz Birju %s: ₹10,500 in advances. No pay rate is written.' % YEAR()])

print('\n== on the phone of the owner ==')
forget()
put(14000)
check('nothing past the month: nothing is said', planned(OWNER), [])
send(mukadam, 1500, TEAM_LIST)
check('at once', planned(OWNER), [('Advances above a month of pay: Zz Ramu', '%s: ₹15,500 in advances. A month of pay: ₹15,000.' % YEAR(), True)])
check('  in Hindi', planned(OWNER, lang='hi'), [('पेशगी महीने की कमाई से ज़्यादा: Zz Ramu', '%s: पेशगी ₹15,500। महीने की कमाई: ₹15,000।' % YEAR(lang='hi'), True)])
check('  and in the list of the week', {('Advances above a month of pay: Zz Ramu' in p[0] + p[1]) for p in planned(OWNER, kinds=('stuck_work',))}, {True})
check('  to nobody else', [planned(who) for who in (MUNSHI, MUKADAM, OTHER)], [[], [], []])


def looked_up_as(mobile):
    with app.test_request_context('/'):
        u = db.session.get(m.User, WHO[mobile])
        login_user(u)
        R.g.account_id = u.account_id
        return len(R.over_the_month())


check('  whichever way it is looked up', [looked_up_as(who) for who in (OWNER, MUNSHI, MUKADAM, OTHER)], [1, 0, 0, 0])
put(9000, who=BIRJU)
send(owner, 1500, who=BIRJU, can=None)
check('two of them in one', [p[:2] for p in planned(OWNER)], [('Advances above a month of pay: Zz Ramu, Zz Birju', 'Look at each, and say whether it is right.')])
with app.app_context():
    for n in m.Notification.query.execution_options(**ALL):
        n.created_at = now_ist() - 8 * DAY
    db.session.commit()
check('after a week only in the list of the week', (planned(OWNER), {('Zz Ramu, Zz Birju' in p[0] + p[1]) for p in planned(OWNER, kinds=('stuck_work',))}), ([], {True}))
for card in cards():
    right(card)
check('answered: nothing any more', [p for p in planned(OWNER, kinds=('over_month', 'stuck_work')) if 'above a month' in p[0] + p[1]], [])

print('\n== what a phone is told for when it has no signal ==')


def told(c, page):
    found = re.search(r"id=\"money-lately\" hidden data-lately='[^']*' data-month='([^']*)'", c.get(page).get_data(as_text=True))
    return found and json.loads(html.unescape(found.group(1)))


forget()
put(6000), put(2000, by=MUKADAM), put(500, kind='deduction'), put(800, day=BEFORE), put(700, status='cancelled'), put(9000, who=SALIM), put(5, who=UNKA, by=OTHER)
EVERY = {'month': TODAY.strftime('%Y-%m'), 'of': {str(W[RAMU]): [8500, 15000, 0], str(W[SALIM]): [9000, 12000, 0], str(W[GEETA]): [0, 30000, 0], str(W[BIRJU]): [0, 10000, 1]}}
check('the owner: this month of everybody, and what it is worth', [told(owner, page) for page in ('/workers', '/transactions', '/attendance', '/scan')], [EVERY] * 4)
check('a mukadam: what they wrote themselves, and a round sum', told(mukadam, '/me/team'), {'month': EVERY['month'], 'of': {str(W[RAMU]): [2000, 10000, 2]}})
check('a munshi: nothing', [told(munshi, page) for page in ('/workers', '/attendance')], [None, None])
app.config['WTF_CSRF_ENABLED'] = True

from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('UX_CHROME') or None, args=['--no-sandbox'])

    def phone(mobile, lang='en', keeps=False):
        """`keeps`: with the app's own service worker, so that screens are there with no signal."""
        ctx = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, service_workers='allow' if keeps else 'block')
        ctx.set_default_timeout(8000)
        tab = ctx.new_page()
        tab.asked, tab.answer, tab.broken = [], True, []
        tab.on('dialog', lambda d: (tab.asked.append(d.message), d.accept() if tab.answer else d.dismiss()))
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

    def signal(tab, on):
        tab.context.set_offline(not on)
        if on:
            tab.evaluate("() => window.dispatchEvent(new Event('online'))")

    own, head = phone(OWNER), phone(MUKADAM)
    QUICK_BOX, WHOLE, TEAM = '#quick-money', '#txn-modal form[data-ask-sum]', 'section[data-worker-name="Zz Ramu"] form[data-ask-sum]'
    PLACES = {}

    def place(name, tab, button, field, still):
        def with_it(fill):
            PLACES[name] = (tab, fill, button, field, still)
            return fill
        return with_it

    @place('the list of workers', own, QUICK_BOX + ' [type=submit]', QUICK_BOX + ' [name=amount]', '#quick-money-modal')
    def fill(tab, sum_, who=RAMU):
        tab.goto(BASE + '/workers')
        tab.locator('[data-ms-item="%d"] [data-act=quickMoney]' % W[who]).tap()
        tab.fill(QUICK_BOX + ' [name=amount]', sum_)

    @place('the whole form', own, WHOLE + ' button[type=submit]', '#txn-amount', '#txn-modal')
    def fill(tab, sum_):
        tab.goto(BASE + '/transactions')
        tab.locator('[data-act=openTxnModal]').first.tap()
        tab.select_option('#txn-worker', str(W[RAMU]))
        tab.select_option('#txn-type', 'advance')
        tab.fill('#txn-amount', sum_)

    @place('the day under Attendance', own, '[data-act=dvSaveTxn]', '#dv-txn-amount', '#dv-txn')
    def fill(tab, sum_):
        tab.goto(BASE + '/attendance')
        tab.evaluate("dvLoad('%s')" % TODAY)
        until(tab, lambda: tab.evaluate('() => dvDay && dvDay.rows.length > 0'))
        tab.evaluate('dvAddTxn()')
        tab.select_option('#dv-txn-worker', str(W[RAMU]))
        tab.select_option('#dv-txn-type', 'advance')
        tab.fill('#dv-txn-amount', sum_)

    @place('the scanner', own, '#btn-pay', '#pay-amount', '#result-pay')
    def fill(tab, sum_):
        tab.goto(BASE + '/scan')
        # No camera here: when it gives up the app goes to the box for the ID.
        until(tab, lambda: tab.evaluate("document.activeElement.id === 'manual-id'"))
        tab.evaluate("fetch('/api/worker_lookup?code=MA0').then((r) => r.json()).then((d) => { document.getElementById('result-card').classList.remove('hidden'); renderResult(d); })")
        until(tab, lambda: tab.locator('#pay-amount').is_visible())
        tab.select_option('#pay-type', 'advance')
        tab.fill('#pay-amount', sum_)

    @place('a mukadam\'s list', head, TEAM + ' button[type=submit]', TEAM + ' [name=amount]', TEAM)
    def fill(tab, sum_):
        tab.goto(BASE + '/me/team')
        tab.locator('section[data-worker-name="Zz Ramu"] details summary').tap()
        tab.fill(TEAM + ' [name=amount]', sum_)

    OF_WHOM = {head: ((9000,), MUKADAM, 'Zz Ramu: with this, the advances you wrote for %s come to ₹10,500. Is that right?' % MONTH(), '10500')}
    print('\n== pressed, on every screen: with a signal, and without ==')
    for name, (tab, fill, button, field, still) in PLACES.items():
        there, by, question, _ = OF_WHOM.get(tab, ((14000,), OWNER, OF_RAMU % (MONTH(), '15,500'), '15500'))
        forget()
        put(*there, by=by)
        tab.asked.clear()
        tab.answer = False
        fill(tab, '1500')
        was = tab.url
        tab.locator(button).tap()
        check('%s: it is asked' % name, (until(tab, lambda: tab.asked), tab.asked), (True, [question]))
        tab.wait_for_timeout(300)
        check('  no: nothing is written, and what was typed is there', (len(money()), tab.input_value(field), tab.locator(still).is_visible(), tab.url, waiting(tab)), (1, '1500', True, was, 0))
        tab.answer = True
        tab.locator(button).tap()
        check('  pressed again, yes: it is, once, and asked once', (until(tab, lambda: len(money()) == 2), len(tab.asked)), (True, 2))
        tab.wait_for_timeout(400)
        check('  and the owner hears of it no more', (len(money()), cards()), (2, []))
        # And the same by the phone itself.
        forget()
        put(*there, by=by)
        tab.asked.clear()
        tab.answer = False
        fill(tab, '1500')
        signal(tab, False)
        tab.locator(button).tap()
        until(tab, lambda: tab.asked)
        tab.wait_for_timeout(300)
        check('  with no signal the phone asks the same, and keeps nothing after a no', (tab.asked, waiting(tab), tab.input_value(field)), ([question], 0, '1500'))
        tab.answer = True
        tab.locator(button).tap()
        check('  after a yes it waits', until(tab, lambda: waiting(tab) == 1))
        signal(tab, True)
        check('  and goes, once, and the owner hears nothing', (until(tab, lambda: len(money()) == 2), until(tab, lambda: waiting(tab) == 0), len(money()), cards()), (True, True, 2, []))

    print('\n== the answer to the yes is lost ==')
    fill_quick, save_quick = PLACES['the list of workers'][1], QUICK_BOX + ' [type=submit]'
    for name, path, status in (('the list of workers', QUICK, 200), ('the whole form', SAVE, 302)):
        forget()
        put(14000)
        own.asked.clear()
        lost = []

        def lose(route):
            """The question comes through. After the yes the server has it, and the phone does not hear so."""
            if lost or 'so_much' not in (route.request.post_data or ''):
                return route.continue_()
            lost.append(route.fetch(max_redirects=0).status)
            route.abort()
        own.context.route('**' + path, lose)
        PLACES[name][1](own, '1500')
        own.locator(PLACES[name][2]).tap()
        check('%s: it goes by way of the phone, under the number it had' % name, (until(own, lambda: lost and waiting(own) == 0), lost), (True, [status]))
        own.wait_for_timeout(800)
        check('  so it is written once, and asked about once', (len(money()), len(own.asked), cards()), (2, 1, []))
        own.context.unroute('**' + path)

    print('\n== what is on the phone counts ==')
    forget()
    own.goto(BASE + '/workers')
    own.asked.clear()
    signal(own, False)

    def quick_again(sum_, who=RAMU):
        own.locator('[data-ms-item="%d"] [data-act=quickMoney]' % W[who]).tap()
        own.fill(QUICK_BOX + ' [name=amount]', sum_)
        own.locator(save_quick).tap()
        own.wait_for_timeout(400)
        return waiting(own)
    check('6,000 and 6,001 with no signal: nothing', (quick_again('6000'), quick_again('6001'), own.asked), (1, 2, []))
    check('  6,002 more: the phone counts what waits on it', (quick_again('6002'), own.asked), (3, [OF_RAMU % (MONTH(), '18,003')]))
    check('  two hundred after that: nothing', (quick_again('200'), len(own.asked)), (4, 1))
    check('  and nothing for another worker', (quick_again('6003', SALIM), len(own.asked)), (5, 1))
    signal(own, True)
    check('with a signal all of it goes, and the owner is told nothing they have said yes to', (until(own, lambda: len(money()) == 4 and len(money(SALIM)) == 1), cards()), (True, []))

    forget()
    own.goto(BASE + '/transactions')
    own.asked.clear()
    signal(own, False)

    def whole_form(sum_, kind='advance', day=TODAY, who=None):
        own.evaluate('() => openTxnModal()')
        own.select_option('#txn-worker', who or str(W[RAMU]))
        own.select_option('#txn-type', kind)
        own.fill('#txn-amount', sum_)
        own.fill('#txn-date', day.isoformat())
        own.locator(WHOLE + ' button[type=submit]').tap()
        own.wait_for_timeout(500)
        return waiting(own)
    check('of what waits, not another month\'s, a bonus, or wages', (whole_form('9000', day=BEFORE), whole_form('9001', 'bonus'), whole_form('9002', 'wage_payment'), whole_form('9003'), own.asked), (1, 2, 3, 4, []))
    check('  a loan of 16,000: asked about as one big sum, and only that', (whole_form('16000', 'loan'), own.asked), (5, ['Zz Ramu: ₹16,000. This is more than one month of pay (₹15,000). Is the sum right?']))
    signal(own, True)
    until(own, lambda: waiting(own) == 0)
    check('  and the owner, who said yes to that, is told nothing', (sum(money()), cards()), (34003.0, []))

    forget()
    put(14000)
    fill_quick(own, '700')
    own.asked.clear()
    signal(own, False)
    own.locator(save_quick).tap()
    until(own, lambda: waiting(own) == 1)
    put(600, by=MUKADAM)
    signal(own, True)
    check('what another phone wrote meanwhile this one cannot know: the owner is told', (until(own, lambda: len(money()) == 3), own.asked, [c[1] for c in cards()]), (True, [], ['15300.00']))

    forget()
    put(14000), put(700, day=TODAY)
    own.asked.clear()
    fill_quick(own, '700')
    signal(own, False)
    own.locator(save_quick).tap()
    until(own, lambda: waiting(own) == 1)
    check('the same, and too much: one question here too', [a.split('\n\n') for a in own.asked],
          [['Zz Ramu: ₹700, Advance Salary. The same is already written for today. Write it again?', OF_RAMU % (MONTH(), '15,400')]])
    signal(own, True)
    check('  and the yes is to both', (until(own, lambda: len(money()) == 3), cards()), (True, []))

    forget()
    put(14000)
    own.asked.clear()
    PLACES['the whole form'][1](own, '1500')
    own.fill('#txn-date', BEFORE.isoformat())
    signal(own, False)
    own.locator(WHOLE + ' button[type=submit]').tap()
    check('for another month the phone asks nothing: it does not know that one', (until(own, lambda: waiting(own) == 1), own.asked), (True, []))
    signal(own, True)
    until(own, lambda: len(money()) == 2)

    # Right after an update the phone still has screens of before, without the figures.
    forget()
    put(14000)
    own.asked.clear()
    fill_quick(own, '1500')
    own.evaluate("() => document.getElementById('money-lately').removeAttribute('data-month')")
    signal(own, False)
    own.locator(save_quick).tap()
    check('on a screen kept since before this was there: not asked, and not lost', (until(own, lambda: waiting(own) == 1), own.asked), (True, []))
    signal(own, True)
    check('  it goes, and the owner is told', (until(own, lambda: len(money()) == 2), len(cards())), (True, 1))

    print('\n== a worker added on the phone ==')
    forget()
    own.goto(BASE + '/transactions')
    own.asked.clear()
    signal(own, False)
    own.evaluate("""async () => {
        await keepOnPhone('/add_worker', new URLSearchParams({full_name: 'Zz Naya', pay_type: 'daily', daily_rate: '500', department: 'Crushing', position: 'Helper', join_date: '%s'}), newRef(), Date.now());
        await paintWaiting();
    }""" % TODAY)
    new_man = own.evaluate("() => [...document.querySelectorAll('#txn-worker option')].find((one) => one.value.startsWith('new-')).value")

    def to_the_new(sum_):
        whole_form(sum_, who=new_man)
        return [re.sub(r'^.*?: with', 'with', a) for a in own.asked]
    check('9,000 and 8,000 to somebody the server does not know yet', (to_the_new('9000'), to_the_new('8000')),
          ([], [(OF_RAMU % (MONTH(), '17,000')).replace('Zz Ramu: ', '')]))
    own.evaluate('() => openSyncDB().then((base) => base.transaction(SW_STORE, "readwrite").objectStore(SW_STORE).clear())')
    signal(own, True)

    print('\n== the app opened with no signal, in Hindi ==')
    forget()
    put(14000)
    kept = phone(OWNER, 'hi', keeps=True)
    kept.goto(BASE + '/workers')
    kept.wait_for_timeout(800)
    signal(kept, False)
    kept.goto(BASE + '/dashboard')
    kept.goto(BASE + '/workers')
    kept.locator('[data-ms-item="%d"] [data-act=quickMoney]' % W[RAMU]).tap()
    kept.fill(QUICK_BOX + ' [name=amount]', '1500.50')
    kept.locator(save_quick).tap()
    until(kept, lambda: kept.asked)
    check('it knows too', kept.asked, ['Zz Ramu: इसे मिलाकर %s की पेशगी ₹15,500.50 हो जाएगी। यह एक महीने की कमाई (₹15,000) से ज़्यादा है। फिर भी लिखें?' % MONTH(lang='hi')])
    until(kept, lambda: waiting(kept) == 1)
    signal(kept, True)
    check('  and after the yes it is written, and that is all', (until(kept, lambda: len(money()) == 2), cards()), (True, []))

    print('\n== the card, pressed ==')
    forget()
    put(14000)
    head.goto(BASE + '/me/team')
    head.asked.clear()
    PLACES['a mukadam\'s list'][1](head, '1500')
    head.locator(TEAM + ' button[type=submit]').tap()
    until(head, lambda: len(money()) == 2)
    check('a mukadam writes it, and is asked nothing', head.asked, [])
    own.goto(BASE + '/notifications')
    card = own.locator('[data-over-the-month]')
    card.get_by_role('link', name='Look').tap()
    own.wait_for_url('**/transactions?*')
    check('"Look": what was given that month', own.locator('[data-wait-sum=deduction]').inner_text(), '₹15,500')
    own.goto(BASE + '/notifications')
    own.locator('[data-over-the-month]').get_by_role('button', name='That is right').tap()
    check('"That is right": the card goes, the money stays', (until(own, lambda: not own.locator('[data-over-the-month]').count()), sum(money())), (True, 15500.0))

    print('\n== the phone and the server count alike ==')
    check('the same kinds of money', own.evaluate('() => IN_ADVANCE'), list(R.IN_ADVANCE))
    dice, cases = random.Random(72), []
    for _ in range(3000):
        month = dice.choice([15000, 10000, 24000, 9999, 14321, 31000])
        had = round(dice.choice([0, month, month * 4 / 3, dice.uniform(0, 3 * month)]), 2)
        sums = [round(dice.choice([200, 0.01, month / 3, dice.uniform(1, month)]), 2) for _ in range(dice.randint(1, 4))]
        cases.append([had, sums, month])
    phones = own.evaluate("""(cases) => cases.map(([had, sums, month]) => {
        const one = (amount) => new URLSearchParams({worker_id: '7', txn_type: 'advance', amount, date: '2026-12-30'});
        const drawn = {dataset: {month: JSON.stringify({month: '2026-12', of: {7: [had, month, 0]}})}};
        const here = monthWith(one(sums[0]), '2026-12-30', sums.slice(1).map(one), drawn, {advance: ['deduction', '']});
        return here ? here.sum : 0;
    })""", cases)
    servers = []
    for had, (new, *wait), month in cases:
        there, now = round(had + sum(wait), 2), round(had + sum(wait) + new, 2)
        servers.append(now if R.goes_past(there, now, month) and new <= month else 0)
    check('3,000 months at random', [(c, a, b) for c, a, b in zip(cases, phones, servers) if abs(a - b) > 0.006][:3], [])
    check('  some of them asked about, and some not', 300 < sum(1 for one in servers if one) < 2700)

    check('no script broke on any phone', own.broken + head.broken + kept.broken, [])
    browser.close()

print()
print('ALL GOOD' if not fails else 'FAILED: ' + '; '.join(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
