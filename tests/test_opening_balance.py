"""A man who was here before the app was owes, or is owed, one figure.

Add a monthly man on Rs 15,000 who joined in January 2022 and the app said he
was owed Rs 9,00,000 on the spot: it counted every month since, and there was
nowhere to say "up to here we are settled, bar Rs 2,000". The first screen a
new business saw was a debt it did not have.

The figures below are worked out by hand and not by the code under test. They
have to hold on every screen that shows money, because a payroll screen and an
account that disagree are both useless.

Runs on a database of its own, made here and thrown away.
"""
import json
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
        row = next(r for r in rows if r['worker'].id == wid)
        return row['gross_pay'], row['net_pay']


def give(wid, amount, on, kind='wage_payment'):
    r = c.post('/api/worker_transaction', data={
        'worker_id': wid, 'txn_type': kind, 'amount': amount, 'date': on,
        'payment_mode': 'cash'})
    return r.get_json()


print('== as it was, when nothing is said about it ==')
old, _ = add()
check('five years of salary, unchanged', owed(old)['outstanding'], 15000.0 * 60)

print('\n== counted from the first of this month ==')
page = c.get('/add_worker').get_data(as_text=True)
check('the form offers it',
      re.search(r'name="account_from"\s+value="([^"]*)"', page).group(1), '2026-12-01')
a, page = add(account_from='2026-12-01', opening_amount='2000', opening_side='we_owe')
s = owed(a)
check('one month and what was left over', s['outstanding'], 17000.0)
check('said on the screen at once', '₹17,000 owed as of today' in page, True)
check('earned is this month only', s['earned'], 15000.0)
check('one month on the statement', len(s['rows']), 1)
check('which opens with the old balance', s['rows'][0]['opening'], 2000.0)
check('payroll says the same of the month', payroll(a, 12), (15000.0, 15000.0))
check('and nothing of the month before', payroll(a, 11), (0.0, 0.0))

print('\n== he had taken more than he had earned ==')
b, _ = add(account_from='2026-12-01', opening_amount='4000', opening_side='worker_owes')
check('it comes off what he is owed', owed(b)['outstanding'], 11000.0)

print('\n== from the middle of a month ==')
# 15,000 / 30 = 500 a day; the 11th to the 31st is 21 days.
d, _ = add(account_from='2026-12-11', opening_amount='1000')
check('21 days and the old balance', owed(d)['outstanding'], 21 * 500 + 1000.0)
check('payroll agrees', payroll(d, 12), (10500.0, 10500.0))
with app.test_request_context('/'):
    w = db.session.get(m.Worker, d)
    notes = R.calculate_pay_summary(
        w, [], date(2026, 12, 1), date(2026, 12, 31))['salary_breakdown']['explanation']
hindi = ' '.join(R.i18n.translate_note(n, 'hi') for n in notes)
notes = ' '.join(notes)
check('the slip does not say he joined then', 'Joined 11' in notes, False)
check('it says the account starts then', 'The account starts on 11 Dec 2026' in notes, True)
check('in Hindi as well', 'The account' in hindi, False)

print('\n== daily, hourly and theka ==')
daily, _ = add(pay_type='daily', daily_rate='600', account_from='2026-12-10',
               opening_amount='500')
theka, _ = add(pay_type='project', project_rate='50000', join_date='2026-09-01',
               account_from='2026-12-01')
with app.app_context():
    for day in (8, 9, 10, 11):
        db.session.add(m.AttendanceRecord(worker_id=daily, date=date(2026, 12, day),
                                          status='present', account_id=ACCOUNT))
    db.session.commit()
check('two days before the start are not paid, two after are',
      owed(daily)['outstanding'], 1700.0)
check('payroll agrees', payroll(daily, 12), (1200.0, 1200.0))
check('the months before are not charged on a theka', payroll(theka, 11), (0.0, 0.0))

print('\n== money, before and after that day ==')
answer = give(daily, 300, '2026-12-09', 'advance')
check('an advance from before is refused, with the reason',
      (answer['success'], 'starts on 10 December 2026' in answer['messages'][0]['text']),
      (False, True))
for path, data in (
        ('/transactions/save', {'worker_id': daily, 'txn_type': 'advance',
                                'amount': 300, 'date': '2026-12-09',
                                'payment_mode': 'cash'}),
        ('/api/attendance/transaction', {'worker_id': daily, 'txn_type': 'advance',
                                         'amount': 300, 'date': '2026-12-09'}),
        ('/worker/%d/modify' % daily, {'mod_type': 'bonus', 'amount': 300,
                                       'effective_date': '2026-12-09'})):
    c.post(path, data=data)
with app.app_context():
    check('on every way in', m.WorkerTransaction.query.filter_by(worker_id=daily).count(), 0)
    # Recorded before the start was set, so it is already there.
    db.session.add(m.WorkerTransaction(worker_id=daily, txn_type='advance', amount=250,
                                       date=date(2026, 12, 9), account_id=ACCOUNT))
    db.session.add(m.WorkerTransaction(worker_id=daily, txn_type='wage_payment', amount=100,
                                       date=date(2026, 12, 9), account_id=ACCOUNT))
    db.session.commit()
check('one already there is not taken off twice', owed(daily)['outstanding'], 1700.0)
check('nor by payroll', payroll(daily, 12), (1200.0, 1200.0))
with app.test_request_context('/'):
    check('nor counted as wages paid', R.wage_paid_by_transactions(daily, 12, 2026), 0.0)
check('one from that day on is taken', give(daily, 200, '2026-12-10', 'advance')['success'],
      True)
check('off the account', owed(daily)['outstanding'], 1500.0)
check('and off the month', payroll(daily, 12), (1200.0, 1000.0))

print('\n== oldest debt first ==')
e, _ = add(account_from='2026-11-01', opening_amount='5000')
give(e, 6000, '2026-12-15')
s = owed(e, 'oldest_first')
check('5,000 + 15,000 + 15,000 - 6,000', s['outstanding'], 29000.0)
check('it went to the old balance and the first month',
      [r['closing'] for r in s['rows']], [14000.0, 29000.0])
give(e, 29000, '2026-12-20')
s = owed(e, 'oldest_first')
check('paid off, nothing is open', (s['outstanding'], s['open_months']), (0.0, 0))
check('either rule ends at the same sum', owed(e, 'month')['outstanding'], 0.0)

print('\n== what the form will not take ==')
for label, fields in (
        ('an old balance with no day', {'account_from': '', 'opening_amount': '2000'}),
        ('a day that has not come', {'account_from': '2027-01-01'}),
        ('a day that is not one', {'account_from': '2026-13-45'}),
        ('words for a number', {'account_from': '2026-12-01', 'opening_amount': 'do hazaar'}),
        ('nan', {'account_from': '2026-12-01', 'opening_amount': 'nan'}),
        ('a minus', {'account_from': '2026-12-01', 'opening_amount': '-5'})):
    check(label, add(**fields)[0], None)

print('\n== changing it on somebody already here ==')


def edit(wid, **fields):
    with app.app_context():
        w = db.session.get(m.Worker, wid)
        data = form(full_name=w.full_name, phone=w.phone, **fields)
    return c.post('/edit_worker/%d' % wid, data=data,
                  follow_redirects=True).get_data(as_text=True)


page = edit(old, account_from='2026-12-01', opening_amount='3000')
check('nine lakh becomes the truth', owed(old)['outstanding'], 18000.0)
check('and is said', '₹18,000 owed as of today' in page, True)
with app.app_context():
    log = {h.field_name: h.new_value for h in m.WorkerModification.query.filter_by(
        worker_id=old).all()}
check('the change is on his record', (log.get('Account Starts'), log.get('Old Balance')),
      ('2026-12-01', '3000.0'))
edit(old)       # a form drawn before the update: it does not send the fields
check('an old form does not wipe it', owed(old)['outstanding'], 18000.0)
page = c.get('/edit_worker/%d' % old).get_data(as_text=True)
check('the form shows what is there',
      (re.search(r'name="account_from"\s+value="([^"]*)"', page).group(1),
       re.search(r'name="opening_amount".*?value="([^"]*)"', page, re.S).group(1)),
      ('2026-12-01', '3000'))
edit(old, account_from='', opening_amount='')
check('and it can be taken off again', owed(old)['outstanding'], 900000.0)

print('\n== the other screens ==')
page = c.get('/worker/%d/account' % a).get_data(as_text=True)
check('the account shows it', ('Old balance' in page, '₹2,000' in page, '₹17,000' in page),
      (True, True, True))
page = c.get('/dues').get_data(as_text=True)
check('so does the list of dues', 'Old balance' in page and '₹17,000' in page, True)
with app.test_request_context('/'):
    from flask import g
    g.account_id = ACCOUNT
    total = R._company_dues()
    check('whose totals add up',
          round(total['total_opening'] + total['total_earned'] - total['total_drawn']
                - total['total_settled'], 2), total['total_outstanding'])
check('the Excel opens', c.get('/dues/export.xlsx').status_code, 200)
c.post('/language/hi')
page = c.get('/worker/%d/account' % a).get_data(as_text=True)
check('in Hindi', 'पुराना बाक़ी' in page and 'Old balance' not in page, True)
said = give(daily, 300, '2026-12-09', 'advance')['messages'][0]['text']
check('the refusal too', 'पुराने बाक़ी में जोड़ें' in said, True)
page = c.get('/payroll?month=12&year=2026').get_data(as_text=True)
check('and payroll does not explain itself in English', 'The account starts' in page, False)

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('one figure for the past, and the app counts from there')
