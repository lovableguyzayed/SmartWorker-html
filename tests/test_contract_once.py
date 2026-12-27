"""A contract is one price for one job, however many months the job takes.

Rs 50,000 agreed in September was Rs 2,00,000 by December: the price was
added again every month, attendance or none. It is also what the owner is asked
for at the gate -- "how much of my contract is left" -- and the answer was wrong
by a whole contract a month.

The figures are worked out by hand. Runs on a database of its own.
"""
import os
import re
import sys
import tempfile
from datetime import date

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import timeutil
import main  # noqa: F401
import bulk
import ledger
import models as m
import routes as R
from app import app, db

# A fixed day, so the sums below stay true next year.
TODAY = date(2026, 12, 23)
for module in (timeutil, R, ledger, bulk):
    if hasattr(module, 'today_ist'):
        module.today_ist = lambda: TODAY

app.config['WTF_CSRF_ENABLED'] = False
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-60s %s' % (label, repr(got)[:28]))
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


with app.app_context():
    owner = R.create_owner('Zz Malik', '9811100101', 'Zz', None, 'pehla12345')
    ACCOUNT = owner.account_id
c = app.test_client()
c.post('/login', data={'username': '9811100101', 'password': 'pehla12345'})

phone = [9811200000]


def form(**fields):
    phone[0] += 1
    return dict({
        'full_name': 'Zz Mazdoor %d' % phone[0], 'phone': str(phone[0]),
        'position': 'Helper', 'department': 'Other', 'employee_type': 'Full Time',
        'join_date': '2022-01-01', 'pay_type': 'monthly', 'monthly_salary': '15000',
        'monthly_working_days': '30', 'standard_working_hours': '8'}, **fields)


def add(**fields):
    """Through the real form. Returns (id or None, what the screen then says)."""
    data = form(**fields)
    page = c.post('/add_worker', data=data, follow_redirects=True).get_data(as_text=True)
    with app.app_context():
        w = m.Worker.query.filter_by(phone=data['phone']).first()
        return (w.id if w else None), page


def owed(wid, mode='month'):
    with app.test_request_context('/'):
        return R.worker_ledger(db.session.get(m.Worker, wid), allocation=mode)


def payroll(wid, month):
    """(gross, net) on the payroll screen."""
    with app.test_request_context('/'):
        built = R._build_payroll_rows(month, 2026)
        rows = built if isinstance(built, list) else (
            built['rows'] if isinstance(built, dict) else built[0])
        row = next((r for r in rows if r['worker'].id == wid), None)
        return row and (row['gross_pay'], row['net_pay'])


def give(wid, amount, on, kind='wage_payment'):
    r = c.post('/api/worker_transaction', data={
        'worker_id': wid, 'txn_type': kind, 'amount': amount, 'date': on,
        'payment_mode': 'cash'})
    return r.get_json()


JOB = dict(pay_type='project', project_rate='50000', join_date='2026-09-07',
           account_from='')


print('== one contract, four months ==')
a, _ = add(**JOB)
s = owed(a)
check('fifty thousand, not two lakh', s['outstanding'], 50000.0)
check('all of it in the month it began', [r['earned'] for r in s['rows']],
      [50000.0, 0.0, 0.0, 0.0])
check('payroll says the same, month by month',
      [payroll(a, month)[0] for month in (9, 10, 11, 12)],
      [50000.0, 0.0, 0.0, 0.0])
check('in August he was not here yet, so he is not on that payroll', payroll(a, 8), None)

print('\n== instalments come off it ==')
give(a, 10000, '2026-09-20', 'advance')
give(a, 15000, '2026-10-20', 'advance')
give(a, 5000, '2026-12-05')
for mode in ledger.ALLOCATION_MODES:
    check('50,000 - 10,000 - 15,000 - 5,000 (%s)' % mode, owed(a, mode)['outstanding'],
          20000.0)
give(a, 20000, '2026-12-20')
check('and when it is all paid, nothing is left', owed(a)['outstanding'], 0.0)
check('nor is any month open', owed(a, 'oldest_first')['open_months'], 0)

print('\n== a job already going when the app is taken up ==')
b, page = add(**dict(JOB, account_from='2026-12-01', opening_amount='20000',
                     opening_side='worker_owes'))
check('the price less what he has had', owed(b)['outstanding'], 30000.0)
check('said when it is saved', '₹30,000 owed as of today' in page, True)

print('\n== a second job for the same man ==')
with app.app_context():
    w = db.session.get(m.Worker, b)
    data = form(full_name=w.full_name, phone=w.phone, pay_type='project',
                project_rate='60000', join_date='2026-09-07',
                account_from='2026-12-23', opening_amount='30000')
c.post('/edit_worker/%d' % b, data=data)
check('what was left of the first and all of the second', owed(b)['outstanding'], 90000.0)

print('\n== late, with a penalty agreed ==')
d, _ = add(**JOB)
with app.app_context():
    job = m.Project(name='Zz Job', status='active', account_id=ACCOUNT,
                    deadline=date(2026, 10, 10), penalty_type='fixed', penalty_value=100)
    db.session.add(job)
    db.session.flush()
    db.session.add(m.ProjectAssignment(worker_id=d, project_id=job.id, account_id=ACCOUNT,
                                       start_date=date(2026, 9, 7),
                                       end_date=date(2026, 10, 31)))
    db.session.commit()
s = owed(d)
check('21 days late in October, 100 a day', s['rows'][1]['earned'], -2100.0)
check('comes off the contract', s['outstanding'], 47900.0)
page = c.get('/worker/%d/account' % d).get_data(as_text=True)
check('and is not written as "+ -"', '+ −₹' in page, False)

print('\n== what the screens say ==')
notes = {}
for lang in ('en', 'hi'):
    c.post('/language/' + lang)
    for month in (9, 12):
        notes[lang, month] = c.get('/payroll/slip/%d?month=%d&year=2026'
                                   % (d, month)).get_data(as_text=True)
check('the slip says it is counted once', 'counted once, in this month' in notes['en', 9], True)
check('a later slip says where', 'counted once, in September 2026' in notes['en', 12], True)
check('in Hindi', ('एक ही बार, इसी महीने में' in notes['hi', 9],
                   'The contract' in notes['hi', 9] + notes['hi', 12],
                   'September' in notes['hi', 12]), (True, False, False))
check('the form explains it', 'एक ही बार जुड़ेगी' in c.get('/add_worker').get_data(as_text=True),
      True)

print('\n== nobody else is touched ==')
c.post('/language/en')
e, _ = add(join_date='2026-09-01', account_from='')
check('a monthly man is still paid every month', owed(e)['outstanding'], 60000.0)

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('one job, one price')
