"""The account said a man was owed more than his own payslip did.

Every deduction that comes off a wage — PF, ESI, a late-policy cut, an
unpaid leave cut, a project delay penalty — was computed, handed to the
ledger, and thrown away. ledger.build() asked for the month's figures and
unpacked them as `gross, _deductions, _net`, then booked the gross as
earned.

Measured on the most ordinary case there is, a monthly man on ₹25,000 with
a full month marked and EPF switched on at 12% capped at ₹15,000:

    PAYROLL SCREEN              HIS ACCOUNT
    gross        ₹25,000        earned       ₹25,000
    deductions   ₹ 1,800        outstanding  ₹25,000
    net payable  ₹23,200
                                difference   ₹1,800 — exactly the EPF

So the payslip said ₹23,200 was payable and the running account said
₹25,000 was owed, for the same man, in the same month. _ledger_month's own
docstring says it reuses the payroll code precisely so that "a statement
that did its own arithmetic could disagree with the payslip it is
summarising, and the worker would be right to trust neither" — and it
disagreed anyway, one layer further on.

This compounds. Every month adds the deduction again, so a year of EPF on
one worker overstates his account by ₹21,600, and the figure the employer
reads at the gate is the overstated one.

What had to be got right while fixing it: an advance must still be counted
once. calculate_pay_summary reports transaction deductions under
'deductions' too, and the ledger separately allocates every advance
against the months it belongs to, as money already handed over. Subtracting
both would take the same ₹5,000 off twice. So _ledger_month now returns
only the deductions that come off the wage itself, and leaves the advances
to the allocation that was already doing them.

Run from the project root:  python3 tests/test_ledger_deductions.py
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
    print('  %-5s %-56s %r' % ('OK' if ok else 'FAIL', label, got))


app.config['TESTING'] = True
app.config['WTF_CSRF_ENABLED'] = False

MARK = 'ZZLedgerDed'
made = {}


def scrub():
    with app.app_context():
        ids = [r[0] for r in db.session.execute(text(
            "select id from workers where full_name like :p"),
            {'p': MARK + '%'}).all()]
        for table in ('attendance_records', 'payroll_records',
                      'worker_transactions', 'project_assignments',
                      'worker_modifications', 'worker_terms', 'leave_adjustments'):
            for wid in ids:
                db.session.execute(
                    text('delete from %s where worker_id = :i' % table),
                    {'i': wid})
        if ids:
            m.Worker.query.filter(m.Worker.id.in_(ids)).delete(
                synchronize_session=False)
        db.session.execute(text(
            "delete from statutory_deductions where name like :p"),
            {'p': MARK + '%'})
        db.session.commit()


scrub()

with app.app_context():
    admin = m.User.query.filter_by(role='admin').first()
    ACCOUNT = admin.account_id
    db.session.add(m.StatutoryDeduction(
        account_id=ACCOUNT, name=MARK + ' EPF', percent=12,
        employer_percent=12, ceiling=15000, ceiling_mode='cap', enabled=True))
    db.session.commit()

    def make(name, phone, advance=0.0, late=None):
        w = m.Worker(account_id=ACCOUNT, worker_id='ZZLD' + name[:4],
                     full_name=MARK + ' ' + name, phone=phone,
                     position='Supervisor', department='Civil',
                     employee_type='permanent',
                     join_date=datetime.date(2026, 10, 1), pay_type='monthly',
                     monthly_salary=25000, status='active',
                     start_time=datetime.time(8, 0),
                     late_policy_enabled=late is not None,
                     late_deduction_per_day=late,
                     late_deduction_type='day', late_grace_minutes=10)
        db.session.add(w)
        db.session.commit()
        for d in range(1, 32):
            rec = m.AttendanceRecord(
                account_id=ACCOUNT, worker_id=w.id,
                date=datetime.date(2026, 10, d), status='present')
            if late is not None and d <= 5:
                rec.status = 'late'
                rec.check_in_time = datetime.datetime(2026, 10, d, 9, 0)
                rec.late_minutes = 60
            db.session.add(rec)
        if advance:
            db.session.add(m.WorkerTransaction(
                account_id=ACCOUNT, worker_id=w.id, txn_type='advance',
                amount=advance, date=datetime.date(2026, 10, 15),
                description='peshgi'))
        db.session.commit()
        made[name] = w.id
        return w.id

    make('PLAIN', '9000000231')
    make('ADV', '9000000232', advance=5000)
    make('LATE', '9000000233', late=200.0)


def both(name):
    """What the payroll screen says, and what his account says."""
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            rows, _totals, _start = routes._build_payroll_rows(10, 2026)
            row = None
            for r in rows:
                if r['worker'].id == made[name]:
                    row = r
            statement = routes.worker_ledger(
                db.session.get(m.Worker, made[name]),
                upto=datetime.date(2026, 10, 31))
            return row, statement


try:
    print('--- the payslip and the account now say the same thing ---')
    row, st = both('PLAIN')
    check('the month is worth Rs 25,000 gross', row['gross_pay'], 25000.0)
    check('EPF takes Rs 1,800 off it', row['deductions'], 1800.0)
    check('so the payslip says Rs 23,200 is payable',
          row['net_pay'], 23200.0)
    check('and his account says the same is owed',
          st['outstanding'], 23200.0)
    check('to the rupee, which is the whole point',
          round(st['outstanding'] - row['net_pay'], 2), 0.0)
    check('and what it calls earned is net of the deduction',
          st['earned'], 23200.0)

    print('\n--- and an advance is still counted exactly once ---')
    row, st = both('ADV')
    check('payroll takes the EPF and the advance off',
          row['deductions'], 6800.0)
    check('leaving Rs 18,200', row['net_pay'], 18200.0)
    check('the account earned the wage less EPF only',
          st['earned'], 23200.0)
    check('and records the advance as drawn, not deducted',
          st['drawn'], 5000.0)
    check('so it agrees: Rs 18,200 owed', st['outstanding'], 18200.0)
    # If the advance were taken off in both places this would read 13,200.
    check('and the Rs 5,000 was not taken twice',
          st['outstanding'] != 13200.0, True)

    print('\n--- a late-policy cut reaches the account too ---')
    row, st = both('LATE')
    check('five late days at Rs 200 is Rs 1,000',
          row['pay_summary']['late_deductions'], 1000.0)
    check('payroll deducts that and the EPF',
          row['deductions'], 2800.0)
    check('and the account agrees to the rupee',
          round(st['outstanding'] - row['net_pay'], 2), 0.0)

    print('\n--- what _ledger_month hands over ---')
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            recs = m.AttendanceRecord.query.filter_by(
                worker_id=made['ADV']).all()
            gross, deductions, _net, *_ = routes._ledger_month(
                db.session.get(m.Worker, made['ADV']), 2026, 10, recs)
    check('the gross is the gross', gross, 25000.0)
    check('and the deductions it reports exclude the advance',
          deductions, 1800.0)
finally:
    scrub()
    with app.app_context():
        print('\n--- and this test leaves nothing behind ---')
        check('its workers are gone', db.session.execute(text(
            "select count(*) from workers where full_name like :p"),
            {'p': MARK + '%'}).scalar(), 0)
        check('and its EPF rule too', db.session.execute(text(
            "select count(*) from statutory_deductions where name like :p"),
            {'p': MARK + '%'}).scalar(), 0)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('The account and the payslip agree about what a man is owed.')
