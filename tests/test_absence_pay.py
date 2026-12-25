"""What a day away costs a monthly worker is asked, not guessed.

Absent all thirty days, a man on Rs 15,000 was owed Rs 15,000, and the form he
was added on said "Rs 500 per extra leave day". Now the owner is asked. Until
the answer nothing moves; after it, only from the month it is for.

Runs on a database of its own, that starts without the new columns, made here
and thrown away.
"""
import html as _html
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from datetime import date, datetime

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
DB = os.path.join(tempfile.mkdtemp(), 't.db')
os.environ['DATABASE_URL'] = 'sqlite:///' + DB
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

# A database from before this change.
subprocess.run([sys.executable, '-c', 'import main'], cwd=ROOT, check=True, capture_output=True)
with sqlite3.connect(DB) as old:
    for column in ('absence_rule', 'absence_from', 'absence_free_days'):
        old.execute('alter table company_settings drop column ' + column)
old.close()

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import reminders  # noqa: E402
import routes as R  # noqa: E402
import timeutil  # noqa: E402
from app import app, db  # noqa: E402

logging.disable(logging.ERROR)
app.config['WTF_CSRF_ENABLED'] = False
fails = []


class Clock(datetime):
    """The 20th of December: October and November are over and not paid."""
    @staticmethod
    def now(tz=None):
        return datetime(2026, 12, 20, 12, 0, tzinfo=tz)


timeutil.datetime = Clock


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


def login(who):
    c = app.test_client()
    c.post('/login', data={'username': who, 'password': 'malik12345'})
    return c


def worker(account, code, name, **k):
    w = m.Worker(account_id=account, worker_id=code, full_name=name, phone='9800000000', department='Crushing',
                 position='Helper', employee_type='Full Time', status='active',
                 overtime_enabled=False, **dict(dict(join_date=date(2026, 10, 1), pay_type='monthly', monthly_salary=15000,
                                                     allowed_leaves_per_month=2, leave_deduction_per_day=500), **k))
    db.session.add(w)
    db.session.flush()
    return w.id


def away(who, month, days, half=()):
    for d in days:
        db.session.add(m.AttendanceRecord(account_id=A, worker_id=who, date=date(2026, month, d), status='absent'))
    for d in half:
        db.session.add(m.AttendanceRecord(account_id=A, worker_id=who, date=date(2026, month, d), status='present',
                                          leave_type=m.AttendanceRecord.HALF))


with app.app_context():
    A = R.create_owner('Malik', '9811100801', 'Ek', None, 'malik12345').account_id
    B = R.create_owner('Doosra', '9811100802', 'Do', None, 'malik12345').account_id
    ALL = worker(A, 'A1', 'Zz Poora Gayab')
    TEN = worker(A, 'A2', 'Zz Das Din')
    NONE = worker(A, 'A3', 'Zz Roz Aaya')
    OWN = worker(A, 'A4', 'Zz Apna Niyam')
    DAILY = worker(A, 'A5', 'Zz Dihadi', pay_type='daily', monthly_salary=None, daily_rate=500)
    PAID = worker(A, 'A6', 'Zz De Diya')
    THEIRS = worker(B, 'B1', 'Zz Doosre Ka')
    away(ALL, 11, range(1, 31))
    away(ALL, 12, range(1, 21))
    away(TEN, 12, range(1, 11), half=(12,))
    away(OWN, 12, range(1, 11))
    away(DAILY, 12, range(1, 11))
    away(PAID, 11, range(1, 11))
    db.session.add(m.SalaryPolicy(account_id=A, worker_id=OWN, absence_deduction_enabled=True,
                                  monthly_leave_allowance=0))
    db.session.add(m.PayrollRecord(account_id=A, worker_id=PAID, month=11, year=2026, total_days=30, present_days=20, gross_pay=15000, deductions=0,
                                   net_pay=15000, paid_amount=15000, status='paid'))
    db.session.commit()

owner = login('9811100801')


def pay(month, account=A):
    with app.test_request_context('/'):
        R.g.account_id = account
        return {r['worker'].id: r['net_pay'] for r in R._build_payroll_rows(month, 2026)[0]}


def owed(who, account=A):
    with app.test_request_context('/'):
        R.g.account_id = account
        return R.worker_ledger(db.session.get(m.Worker, who))['outstanding']


def ledger_of(who, account=A):
    with app.test_request_context('/'):
        R.g.account_id = account
        return R.worker_ledger(db.session.get(m.Worker, who))['rows']


def say(sure=True, **data):
    page = owner.post('/settings/absence', data=dict(data, **({'sure': '1'} if sure else {})), follow_redirects=True)
    return page.get_data(as_text=True)


def words(html):
    return re.sub(r'\s+', ' ', _html.unescape(re.sub(r'<[^>]+>', ' ', html)))


print('== before the answer ==')
before = {month: pay(month) for month in (10, 11, 12)}
check('nothing has moved: absent all of November, full salary', before[11][ALL], 15000.0)
check('his own rule is kept', before[12][OWN], 10000.0)
PAYROLL = 'is that day cut?'
check('the payroll screen asks', PAYROLL in words(owner.get('/payroll').get_data(as_text=True)))
check('so does the bell', PAYROLL in words(owner.get('/notifications').get_data(as_text=True)))
check('Home does not', PAYROLL in words(owner.get('/dashboard').get_data(as_text=True)), False)
check('the worker form says it is not cut', 'Absent days are not cut until' in owner.get('/add_worker').get_data(as_text=True))


def reminded():
    with app.test_request_context('/'):
        R.g.account_id = A
        from flask_login import login_user
        login_user(m.User.query.filter_by(phone='9811100801').one())
        return any('absent day cut or paid' in i['title'] + i['body'] for i in reminders.plan()[1]
                   if i['kind'] == 'stuck_work')


check('and the phone reminds', reminded())

print('\n== shown before it is saved ==')
page = words(say(sure=False, rule='cut', free_days='2', start='this'))
check('whose balance changes, from what to what', 'Zz Das Din ₹45,000 → ₹40,750' in page)
check('not those it does not touch', [n for n in ('Zz Roz Aaya', 'Zz Apna Niyam', 'Zz Dihadi', 'Zz De Diya') if n in page], [])
check('and nothing is saved', (pay(12), owed(TEN)), (before[12], 45000.0))
check('no answer chosen is refused', 'Choose one' in say(rule=''))

print('\n== cut, two free days, from this month ==')
say(rule='cut', free_days='2', start='this')
now = pay(12)
check('10 days and a half away, 2 free: 8.5 days of ₹500 off', now[TEN], 10750.0)
check('20 days away: 18 off', now[ALL], 6000.0)
check('came every day: full', now[NONE], 15000.0)
check('his own rule stays', now[OWN], before[12][OWN])
check('a daily worker is untouched', now[DAILY], before[12][DAILY])
check('October and November are as they were', (pay(10), pay(11)), (before[10], before[11]))
check('the balance is what was shown', owed(TEN), 40750.0)
check('the other business is untouched', (pay(12, B)[THEIRS], owed(THEIRS, B)), (15000.0, 45000.0))
html = owner.get('/payroll').get_data(as_text=True)
check('nobody is asked again', (PAYROLL in words(html), PAYROLL in words(owner.get('/notifications').get_data(as_text=True)),
                                reminded()), (False, False, False))
form = owner.get('/add_worker').get_data(as_text=True)
check('the worker form says what happens', 'Absent days: 2 free in a month, then the day is cut.' in form)
check('the slip says why', 'Deduction: 8.5 day(s)' in owner.get('/payroll/slip/%d?month=12&year=2026' % TEN,
                                                                follow_redirects=True).get_data(as_text=True)
      or 'Deduction: 8.5 day(s)' in owner.get('/worker/%d/report' % TEN).get_data(as_text=True))
settings = owner.get('/settings?tab=salary').get_data(as_text=True)
check('Settings says it once, and not in two places', ('Cut after 2 free days a month' in settings,
                                                       'type="checkbox" name="absence_deduction_enabled"' in settings), (True, False))
check('and in words in the change log', 'Yes, cut the day' in settings)

print('\n== from all months not yet paid ==')
say(rule='cut', free_days='0', start='all')
check('November too: nothing for a month never worked', pay(11)[ALL], 0.0)
check('a month marked paid stays', owed(PAID), 30000.0)
page = words(owner.get('/settings/absence').get_data(as_text=True))
check('the screen shows the answer given', 'checked' in owner.get('/settings/absence').get_data(as_text=True))

print('\n== full salary ==')
say(rule='full', start='all')
check('everything is as it was at first', {month: pay(month) for month in (10, 11, 12)}, before)
check('and nobody is asked', PAYROLL in words(owner.get('/payroll').get_data(as_text=True)), False)
say(rule='cut', free_days='2', start='next')
check('from next month: this one does not move', pay(12), before[12])
with app.test_request_context('/'):
    R.g.account_id = A
    check('January will', R.resolve_salary_policy(db.session.get(m.Worker, TEN), date(2027, 1, 1))[
        'absence_deduction_enabled'])

print('\n== who may, and the backup ==')
with app.app_context():
    u = m.User(username='munshi8', email='m8@x.test', phone='9811100803', full_name='Munshi', role='attendance', account_id=A)
    u.set_password('malik12345')
    db.session.add(u)
    db.session.commit()
login('9811100803').post('/settings/absence', data={'rule': 'full', 'start': 'all', 'sure': '1'})
with app.app_context():
    check('not the munshi', m.CompanySetting.query.filter_by(account_id=A).one().absence_rule, 'cut')
say(rule='cut', free_days='2', start='this')
want = pay(12)
zipped = owner.get('/settings/backup').data
with app.app_context():
    C = R.create_owner('Naya', '9811100804', 'Teen', None, 'malik12345').account_id
new = login('9811100804')
new.post('/settings/restore', data={'backup': (io.BytesIO(zipped), 'b.zip')})
new.post('/settings/restore', data={'action': 'load'})
with app.app_context():
    names = {w.id: w.full_name for w in m.Worker.query.execution_options(include_all_tenants=True).all()}
    row = db.session.execute(db.text('select absence_rule, absence_free_days, absence_from from company_settings '
                                     'where account_id=%d' % C)).fetchone()
check('it goes into a backup and comes back', (row[0], row[1], str(row[2])[:10]), ('cut', 2, '2026-12-01'))
check('with the same figures', sorted(pay(12, C).values()), sorted(want.values()))

print('\n== a month already paid, and the rules changed after it ==')
# Came on the 2nd, 26 days to the month, paid the ₹16,733 that made then.
with app.app_context():
    D = R.create_owner('Chhabbis', '9811100805', 'Char', None, 'malik12345').account_id
    db.session.add(m.SalaryPolicy(account_id=D, salary_basis='fixed', basis_days=26))
    part = [worker(D, 'D%d' % n, 'Zz Part %d' % n, join_date=date(2026, 11, 2)) for n in range(4)]
    at = dict(account_id=D, month=11, year=2026, total_days=29, present_days=29, deductions=0)
    old = json.dumps({'salary_basis': 'fixed', 'basis_days': 26})
    db.session.add(m.PayrollRecord(worker_id=part[0], gross_pay=16733, net_pay=16733, paid_amount=16733, status='paid',
                                   policy_json=old, breakdown_json='{"explanation": ["29 x ₹577 = ₹16,733."]}', **at))
    db.session.add(m.PayrollRecord(worker_id=part[1], gross_pay=16733, net_pay=16733, status='paid', **at))
    db.session.add(m.PayrollRecord(worker_id=part[2], gross_pay=14500, net_pay=14500, paid_amount=14500, status='paid',
                                   policy_json=old, breakdown_json=json.dumps(
                                       {'explanation': ['₹15,000 x 29 / 30 = ₹14,500.']}), **at))
    db.session.commit()
check('paid by the old count, it stays square', [owed(w, D) for w in part[:2]], [15000.0, 15000.0])
check('paid by the new count, that one does', owed(part[2], D), 15000.0)
check('not paid yet: the new count', owed(part[3], D), 29500.0)
# Paid through the app now, then the answer about absence changes for all months.
rupee = login('9811100801')
rupee.post('/settings/absence', data={'rule': 'cut', 'free_days': '2', 'start': 'all', 'sure': '1'})
rupee.post('/payroll/save', data={'month': '10', 'year': '2026'})
with app.app_context():
    for r in m.PayrollRecord.query.filter_by(account_id=A, month=10).all():
        r.paid_amount, r.status = r.net_pay, 'paid'
    db.session.commit()
mine = owed(TEN)
rupee.post('/settings/absence', data={'rule': 'cut', 'free_days': '0', 'start': 'all', 'sure': '1'})
check('October is square whatever is answered later', [r['closing'] for r in ledger_of(TEN)[:1]], [0.0])
with app.app_context():
    for d in (5, 6):
        db.session.add(m.AttendanceRecord(account_id=A, worker_id=TEN, date=date(2026, 10, d), status='absent'))
    db.session.add(m.AttendanceRecord(account_id=A, worker_id=TEN, date=date(2026, 10, 7), status='absent'))
    db.session.commit()
check('a day corrected after it was paid does count, by the rule of then: 3 away, 2 free', ledger_of(TEN)[0]['closing'], -500.0)

print('\n== in Hindi ==')
owner.post('/language/hi')
page = owner.get('/settings/absence').get_data(as_text=True)
body = words(page[page.index('<main'):page.index('</main')])
check('no English is left on it', re.findall(r'[A-Za-z]{3,}', body), [])
say_hi = owner.post('/settings/absence', data={'rule': 'full', 'start': 'all'}).get_data(as_text=True)
body = words(say_hi[say_hi.index('<main'):say_hi.index('</main')])
check('nor on what will change', [w for w in re.findall(r'[A-Za-z]{3,}', body) if w not in 'Poora Gayab Das Din Roz Aaya'.split()], [])

print('\n' + ('ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)))
sys.exit(1 if fails else 0)
