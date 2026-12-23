"""One wage counts once: after a cancellation, on old months, in either order.

tests/test_double_settlement.py has the ordinary cases. Here are the ones that
come afterwards: the payment behind a tick is cancelled; a tick comes first and
the payment is for an older month; and the months marked before the app asked,
which nobody but the owner can settle and which must not move until they do.

The figures are worked out by hand. Runs on a database of its own.
"""
import os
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


def generate(month):
    c.post('/payroll/save', data={'month': month, 'year': 2026})


def record(wid, month=12):
    with app.app_context():
        return m.PayrollRecord.query.filter_by(worker_id=wid, month=month, year=2026).first()


def tick(wid, month=12):
    return c.post('/payroll/%d/toggle_paid' % record(wid, month).id,
                  follow_redirects=True).get_data(as_text=True)


def row(wid, month=12):
    with app.test_request_context('/'):
        built = R._build_payroll_rows(month, 2026)[0]
        r = next(x for x in built if x['worker'].id == wid)
        return r['status'], r['settled'], r['still_owed'], r['marked']


def last_payment(wid):
    with app.app_context():
        return m.WorkerTransaction.query.filter_by(worker_id=wid).order_by(
            m.WorkerTransaction.id.desc()).first().id


# 18,000 a month, counted from the first of December, owing nothing.
def man(start='2026-12-01', **more):
    return add(monthly_salary='18000', account_from=start, **more)[0]


print('== part paid, then marked ==')
a = man()
generate(12)
give(a, 10000, '2026-12-10')
check('eight thousand left', owed(a)['outstanding'], 8000.0)
page = tick(a)
check('the mark adds those eight and no more', owed(a)['outstanding'], 0.0)
check('and says so', 'only ₹8,000 was added' in page, True)
check('payroll: paid, nothing owed', row(a), ('paid', 18000.0, 0.0, True))

print('\n== the payment behind it is cancelled ==')
c.post('/transactions/%d/cancel' % last_payment(a))
check('ten thousand is owed again', owed(a)['outstanding'], 10000.0)
check('and payroll no longer says paid', row(a), ('partial', 8000.0, 10000.0, True))
page = c.get('/payroll/slip/%d?month=12&year=2026' % a).get_data(as_text=True)
check('nor does his slip say he has it all', '₹8,000 was handed over' in page, True)

print('\n== a cancelled payment alone is no payment ==')
b = man()
generate(12)
give(b, 18000, '2026-12-10')
check('paid on the account', row(b)[0], 'paid')
c.post('/transactions/%d/cancel' % last_payment(b))
check('cancelled: pending, the whole wage owed', row(b), ('pending', 0.0, 18000.0, False))
tick(b)
check('and marking it counts all of it', owed(b)['outstanding'], 0.0)

print('\n== marked, then a payment entered ==')
for path, data in (
        ('/api/worker_transaction', {'payment_mode': 'cash'}),
        ('/transactions/save', {'payment_mode': 'cash'}),
        ('/api/attendance/transaction', {})):
    c.post(path, data=dict(data, worker_id=b, txn_type='wage_payment', amount=18000,
                           date='2026-12-20'))
    check('stopped at %s' % path, owed(b)['outstanding'], 0.0)
check('an advance is not', give(b, 500, '2026-12-20', 'advance')['success'], True)
check('it is his to work off', owed(b)['outstanding'], -500.0)

print('\n== marked, and an older month paid off ==')
d = man('2026-11-01')
generate(12)
tick(d)
check('November is still owed', owed(d)['outstanding'], 18000.0)
check('paying it in December is let through', give(d, 18000, '2026-12-20')['success'], True)
check('and clears it', owed(d)['outstanding'], 0.0)
check('once more would be too much', give(d, 18000, '2026-12-21')['success'], False)
check('the older month first gives the same', owed(d, 'oldest_first')['outstanding'], 0.0)

print('\n== marked for several at once, and unmarked ==')
e, f = man(), man()
generate(12)
give(e, 18000, '2026-12-10')
c.post('/api/bulk/payroll', data={'action': 'paid', 'ids': '%d,%d' % (e, f),
                                  'month': 12, 'year': 2026})
check('both square', (owed(e)['outstanding'], owed(f)['outstanding']), (0.0, 0.0))
tick(e)
check('unmarked, the payment still stands', (owed(e)['outstanding'], row(e)),
      (0.0, ('paid', 18000.0, 0.0, False)))

print('\n== months marked before the app asked ==')


def before(wid):
    """As the last version left them: marked, and not asked."""
    with app.app_context():
        r = m.PayrollRecord.query.filter_by(worker_id=wid, month=12, year=2026).first()
        r.paid_amount, r.status, r.paid_on_account = 18000.0, 'paid', None
        db.session.commit()


def listed():
    c.get('/payroll/twice')     # the last message, which has a name in it
    page = c.get('/payroll/twice').get_data(as_text=True)
    with app.app_context():
        return sorted(w.id for w in m.Worker.query.all() if w.full_name in page)


g, h, i = man(), man(), man()
generate(12)
give(g, 18000, '2026-12-10')
give(h, 18000, '2026-12-10')
for one in (g, h, i):
    before(one)
check('their figures have not moved', [owed(x)['outstanding'] for x in (g, h, i)],
      [-18000.0, -18000.0, 0.0])
check('the two with a payment beside the mark are listed', listed(), [g, h])
check('payroll points to them', '2 month(s) may have one payment counted twice' in
      c.get('/payroll').get_data(as_text=True), True)
c.post('/payroll/%d/twice' % record(g).id, data={'answer': 'same'})
c.post('/payroll/%d/twice' % record(h).id, data={'answer': 'two'})
check('one payment: counted once', owed(g)['outstanding'], 0.0)
check('two payments: left as it was', owed(h)['outstanding'], -18000.0)
check('and neither is asked about again', listed(), [])
c.post('/payroll/%d/twice' % record(h).id, data={'answer': 'same'})
check('an answer pressed again changes nothing', owed(h)['outstanding'], -18000.0)
check('payroll is quiet', 'counted twice' in c.get('/payroll').get_data(as_text=True), False)

print('\n== another business cannot answer ==')
with app.app_context():
    R.create_owner('Zz Doosra', '9811100102', 'Zz2', None, 'pehla12345')
before(g)
other = app.test_client()
other.post('/login', data={'username': '9811100102', 'password': 'pehla12345'})
check('refused', other.post('/payroll/%d/twice' % record(g).id,
                            data={'answer': 'same'}).status_code, 404)
check('and sees none of it', 'Zz Mazdoor' in other.get('/payroll/twice').get_data(as_text=True),
      False)

print('\n== in Hindi ==')
c.post('/language/hi')
page = c.get('/payroll/twice').get_data(as_text=True)
check('the page', ('एक ही पैसा है' in page, 'Same money' in page), (True, False))
said = give(b, 18000, '2026-12-20')['messages'][0]['text']
check('the refusal', 'अगर यह वही पैसा है' in said and 'December' not in said, True)

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('one wage, one count')
