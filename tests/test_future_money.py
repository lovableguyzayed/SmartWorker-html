"""Money dated in the future falls through every screen that recovers it.

An advance is ₹5,000 in cash handed over at the gate. The employer opens
the money form, types the amount, and gets the year wrong — 2027 for
2026, which is the commonest typo there is in January, and a phone
keyboard will take it. The app said:

    Advance of ₹5,000.00 saved for <name>. Payroll updates automatically.

It does not. Measured before this fix, with the advance dated a year
ahead:

    his account, closing balance   unchanged — the advance is not in it
    this month's payroll, net pay  unchanged — nothing deducted

Both, for the same reason: the ledger's span runs from the month the
worker joined to the end of the *current* month, and a row dated past
that end is filtered out before any of the arithmetic starts. So it is
in no month payroll can deduct it from, and in no month the account can
show it in. ₹5,000 of the employer's cash is out of the gate and off
every screen until that future month actually arrives.

Attendance has refused a future date for a long time — the form even
carries max=today. Money had not, and money is the half nobody notices,
because an attendance mistake shows up as a man missing from a day and a
money mistake shows up as nothing at all.

The guard is now on both money routes — the administrator's form and the
mukadam's team screen — and the date box will not offer tomorrow.

What is deliberately NOT refused: a date in the past. Back-dating is how
an advance paid on Tuesday gets recorded on Thursday, which is normal on
a site, and it lands in a month the ledger covers.

Run from the project root:  python3 tests/test_future_money.py
"""
import datetime
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)

import flask
from flask_login import login_user
from sqlalchemy import text

from app import app, db
import i18n
import models as m
import routes  # noqa: F401
import bulk    # noqa: F401

fails = []


def check(label, got, want):
    ok = got == want
    if not ok:
        fails.append((label, got, want))
    print('  %-5s %-58s %r' % ('OK' if ok else 'FAIL', label, got))


app.config['TESTING'] = True
app.config['WTF_CSRF_ENABLED'] = False

MARK = 'ZZFutureMoney'
TODAY = routes.today_ist()
TOMORROW = TODAY + datetime.timedelta(days=1)
NEXT_YEAR = TODAY.replace(year=TODAY.year + 1)
YESTERDAY = TODAY - datetime.timedelta(days=1)
WID = None

with app.app_context():
    m.Worker.query.filter(m.Worker.full_name.like(MARK + '%')).delete(
        synchronize_session=False)
    db.session.commit()
    admin = m.User.query.filter_by(role='admin').first()
    ACCOUNT = admin.account_id
    # Joined at the start of last month, so the current month is his and
    # the ledger has somewhere to put an advance.
    join = (TODAY.replace(day=1) - datetime.timedelta(days=1)).replace(day=1)
    w = m.Worker(account_id=ACCOUNT, worker_id='ZZFM1',
                 full_name=MARK + ' Ramesh', phone='9000000991',
                 position='Helper', department='Civil',
                 employee_type='permanent', join_date=join,
                 pay_type='daily', daily_rate=600, status='active')
    db.session.add(w)
    db.session.commit()
    WID = w.id
    # Eight days worked this month, so there is a wage to deduct from.
    day = TODAY.replace(day=1)
    for n in range(8):
        d = day + datetime.timedelta(days=n)
        if d <= TODAY:
            db.session.add(m.AttendanceRecord(
                account_id=ACCOUNT, worker_id=WID, date=d, status='present'))
    db.session.commit()


def owed(upto=None):
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            statement = routes.worker_ledger(
                db.session.get(m.Worker, WID), upto=upto or TODAY)
            return round(statement['rows'][-1]['closing'], 2)


def net_now():
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            rows, _totals, _start = routes._build_payroll_rows(
                TODAY.month, TODAY.year)
            for row in rows:
                if row['worker'].id == WID:
                    return round(row['net_pay'], 2)
            return None


def advances():
    with app.app_context():
        return [(t.date.isoformat(), t.amount) for t in
                m.WorkerTransaction.query.filter_by(worker_id=WID)
                .order_by(m.WorkerTransaction.id).all()]


def post_money(on_date, amount='5000'):
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        page = client.post('/transactions/save', data={
            'worker_id': str(WID), 'txn_type': 'advance', 'amount': amount,
            'date': on_date.isoformat(),
        }, follow_redirects=True)
        return page.get_data(as_text=True)


try:
    print('--- what a year typed wrong used to do, measured ---')
    clean_owed, clean_net = owed(), net_now()
    print('      account says owed: %r   this month net pay: %r'
          % (clean_owed, clean_net))
    with app.app_context():
        # Straight into the table, which is what the old route did and what
        # any row already in a live database looks like today.
        db.session.add(m.WorkerTransaction(
            account_id=ACCOUNT, worker_id=WID, txn_type='advance',
            amount=5000, date=NEXT_YEAR, description='typo'))
        db.session.commit()
    check('the row is really there', len(advances()), 1)
    check('yet the account does not know about it', owed(), clean_owed)
    check('and payroll deducts nothing from the month', net_now(), clean_net)
    with app.app_context():
        db.session.execute(text(
            'delete from worker_transactions where worker_id = :i'), {'i': WID})
        db.session.commit()

    print('\n--- so the route refuses it now ---')
    html = post_money(TOMORROW)
    check('nothing is saved for tomorrow', advances(), [])
    check('and it says why', 'date is in the future' in html, True)

    html = post_money(NEXT_YEAR)
    check('nor for next year', advances(), [])

    print('\n--- without refusing the dates a site actually uses ---')
    post_money(TODAY, '1500')
    check("today's cash is saved", advances(), [(TODAY.isoformat(), 1500.0)])
    check('and the account picks it straight up', owed(), clean_owed - 1500.0)
    check('and the month deducts it', net_now(), clean_net - 1500.0)

    post_money(YESTERDAY, '700')
    check('back-dating yesterday still works too', len(advances()), 2)
    check('and both are in the account', owed(), clean_owed - 2200.0)

    print('\n--- the box will not offer tomorrow either ---')
    form = open(os.path.join(ROOT, 'templates', 'transactions.html')).read()
    check('the date input carries a max',
          'max="{{ today.isoformat() }}"' in form, True)

    print('\n--- and Javed can read the refusal in Hindi ---')
    sentence = ('That date is in the future. Record the money on the day '
                'it actually changed hands.')
    check('the refusal is translated',
          bool(i18n.FLASH_MESSAGES['hi'].get(sentence)), True)
    check('both money routes use that one sentence',
          open(os.path.join(ROOT, 'routes.py')).read().count(
              'That date is in the future. Record the money on the day it '), 2)
finally:
    with app.app_context():
        for table in ('payroll_records', 'worker_transactions',
                      'attendance_records'):
            db.session.execute(
                text('delete from %s where worker_id = :i' % table), {'i': WID})
        m.Worker.query.filter(m.Worker.id == WID).delete(
            synchronize_session=False)
        db.session.commit()
        print('\n--- and this test leaves nothing behind ---')
        check('its worker is gone', db.session.execute(text(
            "select count(*) from workers where full_name like 'ZZFutureMoney%'"
        )).scalar(), 0)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('Money cannot be dated into a month no screen looks at.')
