"""A bonus for a man who had left was on no payroll.

He works till the 20th of November and goes. In December the owner writes him a
Diwali bonus of ₹1,000, late. His account says ₹1,000 owed, and so does Wages
Owed. But the money is handed over from Payroll, and in December's list he was
not there: a man who has left was listed only in a month he had attendance in.
On the last day of the month everybody on the list was paid, and he was not.

He is on it now for a month in which something was added to his pay, with that
sum and nothing else. An advance, or a wage handed over late, is nothing to pay
and does not bring him back; nor does a bonus that was cancelled. And nothing
false is said beside him: "paid with no attendance marked" is about days nobody
marked, and he is paid for none.

The sums are worked out by hand. Runs on a database of its own.
"""
import csv
import io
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

import logging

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

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS %s' % label)
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


PAY = {'daily': {'daily_rate': 500}, 'monthly': {'monthly_salary': 15000}, 'hourly': {'hourly_rate': 60}, 'project': {'project_rate': 30000}}
WHO = {}


def man(account, name, pay='daily', joined=date(2026, 9, 1), left=date(2026, 11, 20), days=(date(2026, 11, 10),), money=(), **more):
    w = m.Worker(account_id=account, worker_id='CO%03d' % (len(WHO) + 1), full_name=name, phone='90000000%02d' % len(WHO), department='Crusher',
                 position='Helper', pay_type=pay, employee_type='Regular', overtime_enabled=False, status='inactive' if left else 'active',
                 join_date=joined, left_on=left, **PAY[pay], **more)
    db.session.add(w)
    db.session.flush()
    for d in days:
        db.session.add(m.AttendanceRecord(account_id=account, worker_id=w.id, date=d, status='present'))
    for kind, amount, d, *state in money:
        db.session.add(m.WorkerTransaction(account_id=account, worker_id=w.id, txn_type=kind, amount=amount, date=d, status=(state or ['active'])[0]))
    WHO[name] = w.id


DEC = date(2026, 12, 5)
EXTRA = ('bonus', 'extra_payment', 'incentive', 'refreshment')
TAKEN = ('advance', 'loan', 'cash_advance', 'recovery', 'deduction', 'wage_payment')
with app.app_context():
    A = R.create_owner('Zz Malik', '9811100201', 'Zz Crusher', None, 'pehla12345').account_id
    B = R.create_owner('Doosra Malik', '9811100202', 'Doosra', None, 'pehla12345').account_id
    man(A, 'Bonus Wala', money=[('bonus', 1000, DEC)])
    for kind in EXTRA[1:]:
        man(A, 'Mila ' + kind, money=[(kind, 300, DEC)])
    for kind in TAKEN:
        man(A, 'Liya ' + kind, money=[(kind, 300, DEC)])
    man(A, 'Radd Hua', money=[('bonus', 700, DEC, 'cancelled')])
    man(A, 'Dono', money=[('bonus', 1000, DEC), ('advance', 400, date(2026, 12, 8))])
    for pay in ('monthly', 'hourly', 'project'):
        man(A, 'Gaya ' + pay, pay=pay, money=[('bonus', 900, DEC)])
    man(A, 'Khaata Baad', left=date(2026, 12, 20), days=(), account_from=date(2026, 12, 10), opening_balance=250, money=[('bonus', 600, DEC)])
    man(A, 'Aaya Nahi', joined=date(2026, 12, 10), left=date(2026, 12, 12), days=(), money=[('bonus', 800, date(2026, 11, 28))])
    man(A, 'October Ka', left=date(2026, 9, 20), days=(date(2026, 9, 10),), money=[('bonus', 500, date(2026, 10, 5))])
    man(A, 'Yahin Daily', left=None, days=(), money=[('bonus', 1000, DEC)])
    man(A, 'Yahin Monthly', pay='monthly', left=None, days=())
    man(B, 'Doosre Ka', money=[('bonus', 5000, DEC)])
    db.session.commit()


def signed_in(mobile):
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': 'pehla12345'})
    return c


owner, other = signed_in('9811100201'), signed_in('9811100202')


def inside(client, ask):
    """Asked as that owner, with everything his own request would have."""
    found = {}

    def view():
        found['is'] = ask()
        return ''
    name = '_t%d' % inside.n
    inside.n += 1
    app.view_functions[name] = view
    app.url_map.add(app.url_rule_class('/' + name, endpoint=name))
    client.get('/' + name)
    return found['is']


inside.n = 0
app._got_first_request = False


def rows(month=12, client=owner):
    return inside(client, lambda: {r['worker'].full_name: r for r in R._build_payroll_rows(month, 2026)[0]})


def account(name):
    st = inside(owner, lambda: R.worker_ledger(db.session.get(m.Worker, WHO[name])))
    return {r['label']: r['earned'] for r in st['rows']}, st['outstanding']


def words(html):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', re.sub(r'(?s)<(script|style).*?</\1>|<!--.*?-->', ' ', html)))


print('\n== he has left, and a bonus was written for him after ==')
dec = rows()
row = dec.get('Bonus Wala')
check('he is on the payroll of that month', row is not None)
row = row or {'net_pay': None, 'gross_pay': None, 'has_left': None, 'never_marked': None, 'unmarked_paid_days': None, 'left_unmarked_days': None}
check('with the bonus and nothing else', (row['gross_pay'], row['net_pay']), (1000.0, 1000.0))
check('which is what his account says of December, and he is owed it beside November', account('Bonus Wala'), (
    {'September 2026': 0.0, 'October 2026': 0.0, 'November 2026': 500.0, 'December 2026': 1000.0}, 1500.0))
check('marked as left, and nothing false beside him', [row[k] for k in ('has_left', 'never_marked', 'unmarked_paid_days', 'left_unmarked_days')], [True, False, 0, 0])
check('any other money added to his pay does the same', {k: dec.get('Mila ' + k, {}).get('net_pay') for k in EXTRA[1:]}, {k: 300.0 for k in EXTRA[1:]})
check('a salary that ended is not in it, nor an hour, nor the job', {p: dec.get('Gaya ' + p, {}).get('net_pay') for p in ('monthly', 'hourly', 'project')},
      {'monthly': 900.0, 'hourly': 900.0, 'project': 900.0})
check('  and no unmarked days of a month he was not here', [dec.get('Gaya monthly', {}).get(k) for k in ('unmarked_paid_days', 'left_unmarked_days', 'never_marked')], [0, 0, False])
check('a bonus and an advance: what is left of it', dec.get('Dono', {}).get('net_pay'), 600.0)

print('\n== who does not come back ==')
check('money he took, or a wage handed over, is nothing to pay', [k for k in TAKEN if 'Liya ' + k in dec], [])
check('a bonus that was cancelled', 'Radd Hua' in dec, False)
check('a bonus from before his account starts is in the old balance already', 'Khaata Baad' in dec, False)
check('a bonus of October in October, not before it and not after', ['October Ka' in rows(n) for n in (10, 11, 12)] + [rows(10)['October Ka']['net_pay']], [True, False, False, 500.0])
check('nobody else in a month nothing happened in, but for the salary that ran to November', sorted(n for n in rows(10) if not n.startswith('Yahin')), ['Gaya monthly', 'October Ka'])
check('November is as it was: who worked in it, and the salary to the 20th', sorted(rows(11)), sorted(
    n for n in WHO if n not in ('Khaata Baad', 'Aaya Nahi', 'October Ka', 'Doosre Ka')))
check('given before he joined, and he never came: in the month he was to start, not the one before', (
    dec.get('Aaya Nahi', {}).get('net_pay'), 'Aaya Nahi' in rows(11)), (800.0, False))
check('another owner sees his own man, and only him', (sorted(rows(client=other)), 'Doosre Ka' in dec), (['Doosre Ka'], False))

print('\n== who is still here ==')
check('a daily man with a bonus and no day marked is not said to be paid for unmarked days', (dec['Yahin Daily']['net_pay'], dec['Yahin Daily']['never_marked']), (1000.0, False))
check('a monthly man nobody marked still is', (dec['Yahin Monthly']['net_pay'], dec['Yahin Monthly']['never_marked']), (15000.0, True))
page = words(owner.get('/payroll?month=12&year=2026').get_data(as_text=True))
check('and the top of the screen counts him alone', re.findall(r'(\d+) workers? (?:is|are) being paid with no attendance', page), ['1'])
check('the screen has the man who left, and says that he left', bool(re.search(r'Bonus Wala CO001 · Daily Has left Not Saved', page)))

print('\n== the same list everywhere, and he is paid from it ==')
paper = list(csv.reader(io.StringIO(owner.get('/payroll/export.csv?month=12&year=2026').get_data(as_text=True))))
check('the file for Excel', [r[11] for r in paper if len(r) > 11 and r[1] == 'Bonus Wala'], ['1000.0'])
check('the preview before Generate', 'Bonus Wala' in words(owner.get('/payroll/preview?month=12&year=2026').get_data(as_text=True)))
total = inside(owner, lambda: R._build_payroll_rows(12, 2026)[1])
check('the month\'s total has him in it', total['total_net'], round(sum(r['net_pay'] for r in dec.values()), 2))
owner.post('/payroll/save', data={'month': '12', 'year': '2026'})
saved = rows()['Bonus Wala']
check('Generate keeps his month', (saved['status'], saved['net_pay'], bool(saved['record_id'])), ('pending', 1000.0, True))
owner.post('/payroll/%d/toggle_paid' % saved['record_id'])
paid = rows()['Bonus Wala']
check('Mark Paid pays it', (paid['status'], paid['settled'], paid['still_owed']), ('paid', 1000.0, 0.0))
check('and takes it off what he is owed: November is left', account('Bonus Wala')[1], 500.0)
check('his payslip of December says paid', bool(re.search(r'Net Payable ₹1,000(\.00)? Paid', words(
    owner.get('/payroll/slip/%d?month=12&year=2026' % WHO['Bonus Wala']).get_data(as_text=True)))))

print('\n%s' % ('%d FAILED: %s' % (len(fails), fails) if fails else 'ALL PASS'))
sys.exit(1 if fails else 0)
