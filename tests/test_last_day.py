"""A monthly salary stops on the last day.

A man on ₹15,000 a month who left in September was owed ₹60,000 in December:
marked as left, his salary was still added every month, for ever. There was
nowhere to write the day he went. When he came back, the months away would
have been paid as well.

Nobody already marked as left is touched. His screen, the list and the dues
say that the salary is still being added until the owner writes the day.

Runs on a database of its own, made here and thrown away. TEST_DATABASE_URL
runs it on another, empty one.
"""
import os
import re
import sys
import tempfile
from datetime import date, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = (os.environ.get('TEST_DATABASE_URL')
                              or 'sqlite:///' + os.path.join(tmp, 't.db'))
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
import salary  # noqa: E402
from app import app, db, SCHEMA_PATCHES  # noqa: E402
from timeutil import today_ist  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
OWNER, PASSWORD, TODAY = '9811101301', 'malik12345', today_ist()
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-60s %s' % (label, repr(got)[:30]))
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


def month(back, day=1):
    """`day` of the month `back` months ago."""
    y, mo = TODAY.year, TODAY.month - back
    while mo < 1:
        y, mo = y - 1, mo + 12
    return date(y, mo, day)


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, PASSWORD).account_id
    db.session.add(m.SalaryPolicy(account_id=ACC, basis_days=30, salary_basis='fixed'))
    db.session.commit()

c = app.test_client()
c.post('/login', data={'username': OWNER, 'password': PASSWORD})
c.post('/language/en')


def worker(name, pay='monthly', marks=(), status='active', joined=None):
    with app.app_context():
        w = m.Worker(account_id=ACC, worker_id='ZZ-' + name, full_name='Zz ' + name,
                     phone='9000000000', department='Zz', position='Zz', pay_type=pay,
                     monthly_salary=15000, daily_rate=500, status=status,
                     employee_type='Full Time', overtime_enabled=False,
                     join_date=joined or month(3))
        db.session.add(w)
        db.session.flush()
        for d in marks:
            db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=w.id, date=d, status='present'))
        db.session.commit()
        return w.id


def money_given(wid, kind, amount, day):
    with app.app_context():
        db.session.add(m.WorkerTransaction(account_id=ACC, worker_id=wid, txn_type=kind,
                                           amount=amount, date=day))
        db.session.commit()


def account(wid):
    """(still owed, [what each month earned])"""
    with app.test_request_context():
        R.g.account_id = ACC
        s = R.worker_ledger(db.session.get(m.Worker, wid))
        return s['outstanding'], [r['earned'] for r in s['rows']]


def get(wid):
    with app.app_context():
        w = db.session.get(m.Worker, wid)
        return w.status, w.left_on, w.account_from, w.opening_balance


def post(address, **form):
    return c.post(address, data=form, follow_redirects=True).get_data(as_text=True)


print('== what a part month is worth ==')


class Man:
    monthly_salary, join_date, pay_start, left_on = 15000, date(2026, 1, 1), date(2026, 1, 1), None


def pays(left, policy=None, **more):
    man = Man()
    man.left_on = left
    for k, v in more.items():
        setattr(man, k, v)
    r = salary.compute(man, dict({'salary_basis': 'fixed', 'basis_days': 30}, **(policy or {})), [],
                       date(2026, 10, 1), date(2026, 10, 31))
    return r['net_payable']


check('the 20th: twenty days of thirty', pays(date(2026, 10, 20)), 10000.0)
check('the last of the month: all of it', pays(date(2026, 10, 31)), 15000.0)
check('later: all of it', pays(date(2026, 11, 5)), 15000.0)
check('the month before: nothing', pays(date(2026, 9, 30)), 0.0)
check('came on the 6th and left on the 15th', pays(date(2026, 10, 15), join_date=date(2026, 10, 6),
                                                    pay_start=date(2026, 10, 6)), 5000.0)
check('26 days to a month: never more than the month', pays(date(2026, 10, 30), {'basis_days': 26}), 15000.0)

print('\n== somebody already marked as left ==')
if 'sqlite' in os.environ['DATABASE_URL']:
    check('the column is added to an old database', ('left_on', 'DATE') in SCHEMA_PATCHES['workers'], True)
OLD = worker('Purana', status='inactive', marks=[month(3, d) for d in range(1, 21)])
check('his figures are what they were', account(OLD), (60000.0, [15000.0] * 4))
page = c.get('/worker/%d' % OLD).get_data(as_text=True)
check('his screen asks for the day', ('Which was the last day?' in page,
      'monthly salary goes on being added' in page), (True, True))
check('and offers the last day he was marked', 'value="%s"' % month(3, 20).isoformat() in page, True)
check('so do the dues and the list', ('still being added' in c.get('/dues').get_data(as_text=True),
      'Write last day' in c.get('/workers?left=1').get_data(as_text=True)), (True, True))
check('he cannot be taken back before that', ('last day first' in post('/worker/%d/deactivate' % OLD,
      day=TODAY.isoformat()), get(OLD)[0]), (True, 'inactive'))
said = post('/worker/%d/last_day' % OLD, day=month(3, 20).isoformat())
check('written: it says what changed', 'Still owed: ₹10,000, it was ₹60,000' in said, True)
check('and he is owed for the days he worked', account(OLD), (10000.0, [10000.0]))
check('nothing is said about it any more', ('still being added' in c.get('/dues').get_data(as_text=True),
      'Write last day' in c.get('/workers?left=1').get_data(as_text=True)), (False, False))

print('\n== the settlement comes later ==')
money_given(OLD, 'extra_payment', 500, month(1, 2))
money_given(OLD, 'wage_payment', 10500, month(1, 3))
check('it is on his account, and he is square', account(OLD)[0], 0.0)

print('\n== leaving ==')
RAM = worker('Ram', marks=[month(1, 5)])
page = c.get('/worker/%d' % RAM).get_data(as_text=True)
check('the last day he was marked is filled in', 'value="%s"' % month(1, 5).isoformat() in page, True)
for label, day in (('before he was last here', month(1, 4)), ('tomorrow', TODAY + timedelta(days=1)),
                   ('no day', None)):
    post('/worker/%d/deactivate' % RAM, day=day.isoformat() if day else '')
    check('%s: refused' % label, get(RAM)[:2], ('active', None))
post('/worker/%d/deactivate' % RAM, day=month(1, 10).isoformat())
check('he has left, on that day', get(RAM)[:2], ('inactive', month(1, 10)))
check('and is owed two months and ten days', account(RAM), (35000.0, [15000.0, 15000.0, 5000.0]))
check('it is in his history', 'Last Day' in c.get('/worker/%d' % RAM).get_data(as_text=True), True)
NOBODY = worker('Kabhi')
post('/worker/%d/deactivate' % NOBODY, day=month(1, 10).isoformat())
for back, there in ((1, True), (0, False), (2, True)):
    d = month(back)
    page = c.get('/payroll?month=%d&year=%d' % (d.month, d.year)).get_data(as_text=True)
    check('payroll, %d month(s) ago: a man nobody ever marked' % back, 'Zz Kabhi' in page, there)

print('\n== coming back ==')
back = month(0)
check('not before he left', (post('/worker/%d/deactivate' % RAM, day=month(1, 9).isoformat()) and get(RAM)[0]),
      'inactive')
money_given(RAM, 'advance', 1000, back)
owed = account(RAM)[0]
post('/worker/%d/deactivate' % RAM, day=back.isoformat())
check('he is here, and what was owed is the old balance', get(RAM), ('active', None, back, 35000.0))
check('the weeks away are not paid', account(RAM), (owed + 15000.0, [15000.0]))
SHORT = worker('Galti')
post('/worker/%d/deactivate' % SHORT, day=TODAY.isoformat())
before = account(SHORT)
with app.app_context():
    db.session.get(m.Worker, SHORT).left_on = TODAY - timedelta(days=1)
    db.session.commit()
post('/worker/%d/deactivate' % SHORT, day=TODAY.isoformat())
check('pressed by mistake and undone: nothing is moved', get(SHORT), ('active', None, None, None))

print('\n== by the day, and several at once ==')
DAY = worker('Rozana', pay='daily', marks=[month(2, 3), month(2, 4)])
NEW = worker('Mahina', marks=[month(1, 7)])
check('owed before', account(DAY)[0], 1000.0)
c.post('/api/bulk/workers', data={'action': 'deactivate', 'ids': [DAY, NEW]})
check('each on the last day he was marked', (get(DAY)[:2], get(NEW)[:2]),
      (('inactive', month(2, 4)), ('inactive', month(1, 7))))
check('a daily man is owed the same', account(DAY)[0], 1000.0)
OLD2 = worker('Purana2', status='inactive')
got = c.post('/api/bulk/workers', data={'action': 'activate', 'ids': [DAY, OLD2]}).get_json()
check('taken back, except the one with no last day', (get(DAY)[0], get(OLD2)[0],
      'write their last day first' in got['messages'][-1]['text']), ('active', 'inactive', True))

print('\n== in Hindi ==')
c.post('/language/hi')
said = post('/worker/%d/last_day' % OLD2, day=month(1, 10).isoformat())
check('what changed', bool(re.search('आख़िरी दिन सेव हो गया। अब बाक़ी', said)), True)
d = month(1)
slip = c.get('/payroll/slip/%d?month=%d&year=%d' % (OLD2, d.month, d.year)).get_data(as_text=True)
check('and the payslip says why the month is short', ('को काम छोड़ा, इसलिए' in slip, 'Left on' in slip), (True, False))

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('ALL PASS')
