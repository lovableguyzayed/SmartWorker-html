"""The man who left mid-month vanished from the screen that pays him.

A labourer works the 10th to the 20th of October and stops coming. The
employer does the right thing and marks him inactive — the app's own
button for it says "keeps all records". Then at month end he opens
Payroll for October, and the man is not there.

Measured before this fix, same worker, same month:

    status active     payroll screen: Rs 9,735
    status inactive   payroll screen: NOT THERE AT ALL
    his running account, either way: Rs 9,735 owed

So the two screens disagreed about the same man. The account said he was
owed his final eleven days; the payroll screen — the only place a month
is generated and marked paid — had no row to do it with. His last wage
could not be paid through the normal flow at all.

This is the same shape as the bug fixed earlier on the dues screen, where
a departed worker's debt disappeared because the screen listed active
workers only. That fix went to one screen and not to the other, which is
the whole lesson here: the roster query defaults to status='active', and
every screen built on it inherits the same hole.

The rule now: a departed worker appears in the months that were actually
his, and in no others.

  * he has attendance in the period, or a payroll row was already saved
    for it — then the month is his and he is listed, marked as having
    left so the row does not read like an ordinary man on the roster;
  * otherwise he is not listed. A man who left in April has no business
    cluttering December, which is what made listing every leaver in every
    month the wrong fix.

Run from the project root:  python3 tests/test_leaver_payroll.py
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

MARK = 'ZZLeaverPay'
made = {}

with app.app_context():
    m.Worker.query.filter(m.Worker.full_name.like(MARK + '%')).delete(
        synchronize_session=False)
    db.session.commit()
    admin = m.User.query.filter_by(role='admin').first()
    account = admin.account_id

    def make(suffix, phone, status, days):
        w = m.Worker(account_id=account, worker_id='ZZLP' + suffix,
                     full_name=MARK + ' ' + suffix, phone=phone,
                     position='Helper', department='Civil',
                     employee_type='permanent',
                     join_date=datetime.date(2026, 10, 10),
                     pay_type='monthly', monthly_salary=23000,
                     status=status)
        db.session.add(w)
        db.session.commit()
        for day in days:
            db.session.add(m.AttendanceRecord(
                account_id=account, worker_id=w.id,
                date=datetime.date(2026, 10, day), status='present'))
        db.session.commit()
        made[suffix] = w.id
        return w.id

    # Worked the 10th to the 20th, then left.
    make('LEFT', '9000000981', 'inactive', range(10, 21))
    # Still on the roster, same month, as the control.
    make('STAYS', '9000000982', 'active', range(10, 21))
    # Left long ago and never worked October at all.
    make('GONE', '9000000983', 'inactive', [])


def rows_for(month, year=2026):
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            rows, totals, _start = routes._build_payroll_rows(month, year)
            out = {}
            for row in rows:
                name = row['worker'].full_name
                if name.startswith(MARK):
                    out[name.rsplit(' ', 1)[-1]] = row
            return out, totals


def owed(worker_id, upto):
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            statement = routes.worker_ledger(
                db.session.get(m.Worker, worker_id), upto=upto)
            return round(statement['rows'][-1]['closing'], 2)


try:
    print('--- the month he worked and left in ---')
    rows, _totals = rows_for(10)
    check('he is on the payroll screen', 'LEFT' in rows, True)
    check('for the eleven days he worked',
          rows['LEFT']['net_pay'] if 'LEFT' in rows else None, 9735.0)
    check('and the row says he has left',
          rows['LEFT']['has_left'] if 'LEFT' in rows else None, True)

    print('\n--- which is what his own account always said ---')
    check('the account agrees to the rupee',
          owed(made['LEFT'], datetime.date(2026, 10, 31)), 9735.0)

    print('\n--- a man still on the roster is unchanged ---')
    check('he is listed', 'STAYS' in rows, True)
    check('for the same amount',
          rows['STAYS']['net_pay'] if 'STAYS' in rows else None, 9735.0)
    check('and is NOT marked as having left',
          rows['STAYS']['has_left'] if 'STAYS' in rows else None, False)

    print('\n--- but a leaver does not haunt months that were not his ---')
    check('he never worked October, so October does not list him',
          'GONE' in rows, False)
    later, _t = rows_for(12)
    check('and December lists neither leaver',
          sorted(k for k in later if k in ('LEFT', 'GONE')), [])
    check('while the man still on the roster is there in December',
          'STAYS' in later, True)

    print('\n--- and his month can actually be paid now ---')
    with app.app_context():
        admin = m.User.query.filter_by(role='admin').first()
        saved = m.PayrollRecord(
            account_id=admin.account_id, worker_id=made['LEFT'],
            year=2026, month=10, total_days=31, present_days=11,
            overtime_hours=0, gross_pay=9735, deductions=0, net_pay=9735,
            status='pending')
        db.session.add(saved)
        db.session.commit()
        made['pr'] = saved.id
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        client.post('/payroll/%d/toggle_paid' % made['pr'],
                    follow_redirects=True)
    with app.app_context():
        saved = db.session.get(m.PayrollRecord, made['pr'])
        check('marking it paid records the money', saved.paid_amount, 9735.0)
        check('and it reads as paid', saved.payment_state, 'paid')
    check('so his account comes back to nothing owed',
          owed(made['LEFT'], datetime.date(2026, 10, 31)), 0.0)

    print('\n--- and a saved month keeps him listed even with no attendance ---')
    with app.app_context():
        # The payroll row exists but the attendance was corrected away.
        db.session.execute(text(
            'delete from attendance_records where worker_id = :i'),
            {'i': made['LEFT']})
        db.session.commit()
    rows, _t = rows_for(10)
    check('the saved month still lists him', 'LEFT' in rows, True)
finally:
    with app.app_context():
        ids = [v for k, v in made.items() if k != 'pr']
        for table in ('payroll_records', 'worker_transactions',
                      'attendance_records'):
            for wid in ids:
                db.session.execute(
                    text('delete from %s where worker_id = :i' % table),
                    {'i': wid})
        if ids:
            m.Worker.query.filter(m.Worker.id.in_(ids)).delete(
                synchronize_session=False)
        db.session.commit()
        print('\n--- and this test leaves nothing behind ---')
        check('its workers are gone', db.session.execute(text(
            "select count(*) from workers where full_name like 'ZZLeaverPay%'"
        )).scalar(), 0)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('The man who left can still be paid for the month he worked.')
