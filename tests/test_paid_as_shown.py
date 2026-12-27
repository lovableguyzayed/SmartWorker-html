"""What the payroll card says is what "Mark Paid" writes down.

The card shows today's figure. The button wrote the one saved the day
"Generate" was pressed: Rs 10,000 was on the card and was handed over, Rs 5,000
was recorded, and the account went on saying that Rs 5,000 was owed. The box
for part of a month refused the 10,000, and choosing several did the same.

And a month is written once: Generate pressed on two phones at the same moment
wrote it as often as it was pressed, one row was marked paid and the account
read another.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
from datetime import date, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import app as A_  # noqa: E402
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import restore  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
fails = []
TODAY = date(2026, 12, 16)
R.today_ist = lambda: TODAY
NOV = date(2026, 11, 1)
MONTH = dict(month=11, year=2026)


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', '9811102101', 'Zz', None, 'malik12345').account_id
owner = app.test_client()
owner.post('/login', data={'username': '9811102101', 'password': 'malik12345'})
with owner.session_transaction() as s:
    s['lang'] = 'en'
N = [0]


def days(who, first, last):
    with app.app_context():
        for d in range(first, last + 1):
            db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=who, date=NOV + timedelta(days=d - 1), status='present'))
        db.session.commit()


def worker(first=1, last=10):
    """Rs 500 a day, no shift written, present on those days of November."""
    N[0] += 1
    with app.app_context():
        w = m.Worker(account_id=ACC, worker_id='PS%d' % N[0], full_name='Zz %d' % N[0], phone='9811200%03d' % N[0], department='Crushing',
                     position='Helper', employee_type='Daily Wage', status='active', join_date=NOV, pay_type='daily', daily_rate=500)
        db.session.add(w)
        db.session.commit()
        who = w.id
    days(who, first, last)
    return who


def row(who):
    with app.app_context():
        r = m.PayrollRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=who, **MONTH).one()
        return r.id, r.net_pay, r.paid_amount or 0, r.payment_state


def owed(who):
    with app.test_request_context('/'):
        R.g.account_id = ACC
        return R.worker_ledger(db.session.get(m.Worker, who), upto=date(2026, 11, 30))['outstanding']


def generate():
    owner.post('/payroll/save', data=MONTH)


def press(who, **kw):
    return owner.post('/payroll/%d/toggle_paid' % row(who)[0], data=kw, follow_redirects=True).get_data(as_text=True)


def box(who, sum_):
    return owner.post('/payroll/%d/settle' % row(who)[0], data={'paid_amount': str(sum_)}, follow_redirects=True).get_data(as_text=True)


print('== generated on the 10th, ten more days marked ==')
who = worker()
generate()
days(who, 11, 20)
check('saved then: 5,000', row(who)[1], 5000.0)
card = owner.get('/payroll', query_string=MONTH).get_data(as_text=True)
check('the card says 10,000', '₹10,000' in card)
press(who, to='paid')
check('Mark Paid writes 10,000', row(who)[1:], (10000.0, 10000.0, 'paid'))
check('and nothing is owed', owed(who), 0.0)

who = worker()
generate()
box(who, 2000)
days(who, 11, 20)
check('part paid, then more days: the box takes the 10,000', 'more than the month is worth' in box(who, 10000), False)
check('  and it is paid', (row(who)[2:], owed(who)), ((10000.0, 'paid'), 0.0))
check('  but not more than that', 'more than the month is worth (₹10,000)' in box(who, 10001))

who = worker()
generate()
box(who, 2000)
days(who, 11, 20)
owner.post('/api/bulk/payroll', data=dict(MONTH, action='paid', ids=str(who)))
check('several at once: the same', (row(who)[1:], owed(who)), ((10000.0, 10000.0, 'paid'), 0.0))

print('\n== the button says what it is for ==')
who = worker()
generate()
press(who, to='paid')
said = press(who, to='paid')
check('pressed twice it stays paid', (row(who)[3], 'already marked paid' in said), ('paid', True))
press(who, to='pending')
press(who, to='pending')
check('and taking the mark off twice leaves it off', row(who)[2:], (0, 'pending'))
press(who)
check('a screen drawn before says nothing: turned over, as it was', row(who)[3], 'paid')
press(who)
check('  and back', row(who)[3], 'pending')

print('\n== more days after it was paid ==')
who = worker()
generate()
press(who, to='paid')
days(who, 11, 14)
check('a closed month stays as it was', (row(who)[1:], owed(who)), ((5000.0, 5000.0, 'paid'), 2000.0))
card = owner.get('/payroll', query_string=MONTH).get_data(as_text=True)
check('the card offers the rest', 'The other ₹2,000 is paid too' in card)
said = press(who, to='paid')
check('pressed: the rest is added, not the whole again', (row(who)[1:], owed(who)), ((7000.0, 7000.0, 'paid'), 0.0))
check('  and it says so', '₹5,000 had been given before, so ₹2,000 was added now' in said)

print('\n== never less than was handed over ==')
who = worker()
generate()
box(who, 4000)
with app.app_context():
    m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter(
        m.AttendanceRecord.worker_id == who, m.AttendanceRecord.date > NOV + timedelta(days=5)).delete()
    db.session.commit()
press(who, to='paid')
check('six days are worth 3,000, but he has had 4,000', (row(who)[1:3], owed(who)), ((3000.0, 4000.0), -1000.0))

print('\n== one row for a month ==')
who = worker()
generate()


def twice(**kw):
    with app.app_context():
        db.session.add(m.PayrollRecord(account_id=ACC, worker_id=who, total_days=1, present_days=1, gross_pay=500, net_pay=500, **dict(MONTH, **kw)))
        db.session.commit()


try:
    twice()
    refused = False
except IntegrityError:
    refused = True
check('the database itself refuses a second one', refused)
with app.app_context():            # as a table made before the rule has it
    table = db.session.execute(text("select sql from sqlite_master where name = 'payroll_records'")).scalar()
    db.session.execute(text('alter table payroll_records rename to old_pr'))
    db.session.execute(text(re.sub(r',\s*CONSTRAINT uq_payroll_worker_month UNIQUE \([^)]*\)', '', table)))
    db.session.execute(text('insert into payroll_records select * from old_pr'))
    db.session.execute(text('drop table old_pr'))
    db.session.commit()
twice(paid_amount=500, status='paid')
twice()
with app.app_context():
    A_._one_row_for_a_day_and_a_month()
check('written three times before: the one with the money in it is kept', row(who)[1:], (500.0, 500.0, 'paid'))
try:
    twice()
    refused = False
except IntegrityError:
    refused = True
check('and from now on it is refused there too', refused)

print('\n== a backup from before, with a month in it twice ==')
said = restore._once([dict(id=1, worker_id=5, year=2026, month=11, net_pay=900, status='pending', paid_amount=0),
                      dict(id=2, worker_id=5, year=2026, month=11, net_pay=500, status='paid', paid_amount=None),
                      dict(id=3, worker_id=5, year=2026, month=11, net_pay=900, status='pending', paid_amount=0),
                      dict(id=4, worker_id=6, year=2026, month=11, net_pay=100, status='pending', paid_amount=0)], 'worker_id', 'year', 'month')
check('the paid one of the three, and the other man', [r['id'] for r in said], [2, 4])

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
