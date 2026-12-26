"""ESI was charged to a man it does not cover, because he joined late.

A wage ceiling asks a question about the WAGE. ESI stops above ₹21,000 a
month: a supervisor on ₹25,000 is not an ESI employee, in any month of the
year. But the test was being applied to what the month happened to pay
him, and his joining month pays him a part month.

Measured, same man, same ₹25,000 contract, ceiling ₹21,000, October:

    joined the 1st,  earned ₹25,000    no ESI                   right
    joined the 25th, earned ₹6,734     ESI ₹51 + employer ₹219   wrong

So he was inside ESI for his joining month and outside it the next. The
₹51 came off a wage that should not have carried it, and the ₹219 was a
liability the employer never owed — and the same thing happens in the
month a man leaves, and in any month he was away long enough.

The fix asks the ceiling about his wage: what he is engaged at for a
month, not what this month paid. A daily or hourly rate is converted with
the same basis the month is priced at, so the answer matches the payslip's
own arithmetic. A piece rate has no monthly wage, so it falls back to what
was earned, which is what this app always did.

Two things deliberately unchanged:

What the percentage is taken OF is still the month's own gross. EPF is
charged on wages actually paid, capped at ₹15,000, and ₹808 on a part
month of ₹6,734 is correct — that figure must not move.

Overtime stays out of the cover question. It is wages for the
contribution but not for deciding cover, and counting it could push a man
who IS covered out of ESI, which is the worse mistake of the two.

Run from the project root:  python3 tests/test_statutory_cover.py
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

MARK = 'ZZCover'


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

# The real Indian figures, so the arithmetic below is the arithmetic an
# accountant would check: ESI 0.75 + 3.25 up to ₹21,000, EPF 12 + 12 on the
# first ₹15,000.
with app.app_context():
    admin = m.User.query.filter_by(role='admin').first()
    ACCOUNT = admin.account_id
    db.session.add(m.StatutoryDeduction(
        account_id=ACCOUNT, name=MARK + ' ESI', percent=0.75,
        employer_percent=3.25, ceiling=21000, ceiling_mode='eligibility',
        enabled=True))
    db.session.add(m.StatutoryDeduction(
        account_id=ACCOUNT, name=MARK + ' EPF', percent=12,
        employer_percent=12, ceiling=15000, ceiling_mode='cap', enabled=True))
    db.session.commit()

    spec = [
        # name, join, days present, pay type, rate
        ('HIGH_LATE', datetime.date(2026, 10, 25), range(25, 32),
         'monthly', 25000),
        ('HIGH_FULL', datetime.date(2026, 10, 1), range(1, 32),
         'monthly', 25000),
        ('LOW_LATE', datetime.date(2026, 10, 25), range(25, 32),
         'monthly', 12000),
        ('LOW_FULL', datetime.date(2026, 10, 1), range(1, 32),
         'monthly', 12000),
        # 600 x 26 = Rs 15,600 a month: covered, and a part month must not
        # change that either way.
        ('DAILY_LATE', datetime.date(2026, 10, 25), range(25, 32),
         'daily', 600),
        # 1200 x 26 = Rs 31,200 a month: above the ceiling even though a
        # week of it is not.
        ('DAILY_HIGH', datetime.date(2026, 10, 25), range(25, 32),
         'daily', 1200),
    ]
    for n, (name, join, days, pay_type, rate) in enumerate(spec):
        w = m.Worker(account_id=ACCOUNT, worker_id='ZZCV%d' % n,
                     full_name=MARK + ' ' + name, phone='90000003%02d' % n,
                     position='Supervisor', department='Civil',
                     employee_type='permanent', join_date=join,
                     pay_type=pay_type,
                     monthly_salary=rate if pay_type == 'monthly' else None,
                     daily_rate=rate if pay_type == 'daily' else None,
                     status='active')
        db.session.add(w)
        db.session.commit()
        for d in days:
            db.session.add(m.AttendanceRecord(
                account_id=ACCOUNT, worker_id=w.id,
                date=datetime.date(2026, 10, d), status='present'))
        db.session.commit()


def october():
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            rows, _totals, _start = routes._build_payroll_rows(10, 2026)
            out = {}
            for row in rows:
                name = row['worker'].full_name
                if not name.startswith(MARK):
                    continue
                parts = {b['name'].rsplit(' ', 1)[-1]: b
                         for b in (row['pay_summary'] or {})
                         .get('statutory_breakdown') or []}
                out[name.rsplit(' ', 1)[-1]] = (row, parts)
            return out


try:
    rows = october()

    def esi(name):
        return name in rows and 'ESI' in rows[name][1]

    def epf(name):
        return rows[name][1].get('EPF', {}).get('amount')

    print('--- a man above the ceiling is never in ESI ---')
    check('not in his joining month, part paid', esi('HIGH_LATE'), False)
    check('nor in a full month', esi('HIGH_FULL'), False)
    check('and a daily rate above the ceiling is read the same way',
          esi('DAILY_HIGH'), False)

    print('\n--- a man under it still is, which is the point ---')
    check('in a full month', esi('LOW_FULL'), True)
    check('and in his joining month too', esi('LOW_LATE'), True)
    check('and a daily man whose month comes to Rs 15,600',
          esi('DAILY_LATE'), True)

    print('\n--- EPF is charged on what was paid, and has not moved ---')
    check('the full month is capped at Rs 15,000', epf('HIGH_FULL'), 1800.0)
    check('the part month is charged on the part',
          epf('HIGH_LATE'), 808.0)
    check('and the low earner on all of his', epf('LOW_FULL'), 1440.0)

    print('\n--- the wage the ceiling is asked about ---')
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            start = datetime.date(2026, 10, 1)
            end = datetime.date(2026, 10, 31)
            by_name = {w.full_name.rsplit(' ', 1)[-1]: w
                       for w in m.Worker.query.filter(
                           m.Worker.full_name.like(MARK + '%')).all()}
            check('a monthly man is his salary',
                  routes.contracted_monthly_wage(
                      by_name['HIGH_LATE'], start, end), 25000.0)
            check('a daily man is his rate times the basis',
                  routes.contracted_monthly_wage(
                      by_name['DAILY_LATE'], start, end), 15600.0)
            # A piece rate has no monthly wage to compare, so the caller
            # falls back to what the month earned, unchanged from before.
            project = m.Worker(
                account_id=admin.account_id, worker_id='ZZCVP',
                full_name=MARK + ' PROJECT', phone='9000000399',
                position='Mason', department='Civil',
                employee_type='contract', join_date=start,
                pay_type='project', project_rate=50000, status='active')
            check('a piece rate has none to give',
                  routes.contracted_monthly_wage(project, start, end), None)

    print('\n--- and his wage is the better off for it ---')
    check('the late joiner keeps the Rs 51',
          round(rows['HIGH_LATE'][0]['net_pay'], 2), 5926.0)
finally:
    scrub()
    with app.app_context():
        print('\n--- and this test leaves nothing behind ---')
        check('its workers are gone', db.session.execute(text(
            "select count(*) from workers where full_name like :p"),
            {'p': MARK + '%'}).scalar(), 0)
        check('and its statutory rules too', db.session.execute(text(
            "select count(*) from statutory_deductions where name like :p"),
            {'p': MARK + '%'}).scalar(), 0)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('A wage ceiling now asks about the wage, not about one month of it.')
