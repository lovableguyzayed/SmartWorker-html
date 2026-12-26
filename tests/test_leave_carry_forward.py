"""The payslip printed a leave balance it then refused to honour.

Unused monthly leave accrues from the joining date, and three screens show
the running total: the worker profile, the worker report, and the payslip.
Whether those days can actually be TAKEN is a salary-policy question, and
the answer is no by default — `leave_carry_forward` is off unless an
employer turns it on, and salary.compute honours that and ignores the
carried balance.

calculate_leave_balance did not know about the flag. It accrued the days
and reported them as a balance regardless, and the screens printed them.

Measured, a man on ₹23,000 with 2 paid leaves a month, joined 1 January,
21 days of leave taken in October, carry-forward off (the default):

    the screens said   carried 18 days, chargeable 1 day
    the payslip said   unpaid leave 19 days, deduction ₹16,815

Eighteen days apart, ₹15,930 at his own ₹885 — and the worst of it is that
both numbers were on the same payslip. It printed "Carried 18" in one
column and charged him for 19 days of unpaid leave a few lines down. That
slip is the one piece of paper the worker himself reads.

Nothing here changes pay. The policy was always being applied correctly;
what was wrong was three screens describing a different policy. So:

  * the balance now knows whether carry-forward is on, and reports what is
    actually spendable as well as what has accrued;
  * the payslip's "Carried" column shows what the pay really carried, with
    a line saying the accrued days are a record rather than days that can
    be taken;
  * the profile no longer states flatly that "extra leaves consume this
    balance before any salary deduction", because with carry-forward off
    they do not.

The accrued total is still reported in full. An employer who switches
carry-forward on wants the history to have been kept, and it has been.

Run from the project root:  python3 tests/test_leave_carry_forward.py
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
import salary
import bulk    # noqa: F401

fails = []


def check(label, got, want):
    ok = got == want
    if not ok:
        fails.append((label, got, want))
    print('  %-5s %-56s %r' % ('OK' if ok else 'FAIL', label, got))


app.config['TESTING'] = True
app.config['WTF_CSRF_ENABLED'] = False

MARK = 'ZZCarryFwd'
WID = None
START = datetime.date(2026, 10, 1)
END = datetime.date(2026, 10, 31)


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
        db.session.commit()


scrub()

with app.app_context():
    admin = m.User.query.filter_by(role='admin').first()
    ACCOUNT = admin.account_id
    w = m.Worker(account_id=ACCOUNT, worker_id='ZZCF0',
                 full_name=MARK + ' MAN', phone='9000001699',
                 position='Helper', department='Civil',
                 employee_type='permanent',
                 join_date=datetime.date(2026, 1, 1), pay_type='monthly',
                 monthly_salary=23000, status='active',
                 leave_policy_enabled=True, allowed_leaves_per_month=2,
                 leave_deduction_per_day=885)
    db.session.add(w)
    db.session.commit()
    WID = w.id
    # Nine months of unused quota behind him, then 21 days of leave at once.
    for d in range(1, 32):
        db.session.add(m.AttendanceRecord(
            account_id=ACCOUNT, worker_id=WID,
            date=datetime.date(2026, 10, d),
            status=('leave' if d <= 21 else 'present')))
    db.session.commit()


def balance_and_payslip(carry_forward):
    """The screens' figures and the payslip's, under one policy setting."""
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            worker = db.session.get(m.Worker, WID)
            policy = dict(routes.resolve_salary_policy(worker))
            policy['leave_carry_forward'] = carry_forward
            # calculate_leave_balance reads the policy itself, so it is
            # pointed at the same setting rather than asked to guess.
            real = routes.resolve_salary_policy
            routes.resolve_salary_policy = lambda _w, on=None: policy
            try:
                lb = routes.calculate_leave_balance(worker, START, END)
            finally:
                routes.resolve_salary_policy = real
            records = m.AttendanceRecord.query.filter_by(
                worker_id=WID).all()
            slip = salary.compute(
                worker, policy, records, START, END,
                carried_leave_balance=lb['balance_before'], unmarked_days=0)
            return lb, slip


try:
    print('--- carry-forward OFF, which is the default ---')
    lb, slip = balance_and_payslip(False)
    check('nine months of unused quota did accrue',
          lb['balance_before'], 18.0)
    check('and the accrued total is still reported',
          lb['accrued_total'], 20)
    check('but none of it is spendable', lb['spendable_before'], 0.0)
    check('so this month can cover only its own quota',
          lb['available_this_month'], 2.0)
    check('the payslip charges 19 days of unpaid leave',
          slip['deduction_days'], 19.0)
    check('and the screen now says the same number',
          lb['chargeable_days'], 19.0)
    check('which is the whole point of this fix',
          lb['chargeable_days'], slip['deduction_days'])
    check('and the flag is reported so screens can explain it',
          lb['carry_forward'], False)

    print('\n--- carry-forward ON, when the employer turns it on ---')
    lb_on, slip_on = balance_and_payslip(True)
    check('the accrued days become spendable',
          lb_on['spendable_before'], 18.0)
    check('so this month can cover 20 days',
          lb_on['available_this_month'], 20.0)
    check('the payslip charges only the one day over',
          slip_on['deduction_days'], 1.0)
    check('and the screen agrees here too',
          lb_on['chargeable_days'], slip_on['deduction_days'])
    check('which is Rs 15,930 of difference between the two settings',
          round((slip['deduction_days'] - slip_on['deduction_days']) * 885, 2),
          15930.0)

    print('\n--- what the worker reads on his own payslip ---')
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        slip_page = client.get(
            '/payroll/slip/%d?month=10&year=2026' % WID)
        if slip_page.status_code != 200:
            slip_page = client.get(
                '/worker/%d/payslip?month=10&year=2026' % WID)
        body = slip_page.get_data(as_text=True)
    check('the payslip renders', slip_page.status_code, 200)
    check('it no longer prints 18 as carried',
          '>18.0</div><div class="text-[0.6rem] text-gray-500">Carried'
          in body.replace('\n', ''), False)
    check('and it says why the accrued days are not available',
          'Carry-forward is off' in body, True)

    print('\n--- and the profile no longer promises otherwise ---')
    profile = open(os.path.join(ROOT, 'templates', 'worker_profile.html'),
                   encoding='utf-8').read()
    check('the old flat promise is behind the flag',
          'leave_balance.carry_forward' in profile, True)

    print('\n--- in Hindi ---')
    for sentence in (
        "Carry-forward is off in the salary rule, so only each month's own "
        "quota is paid. The total above is a record of what went unused, "
        "not days that can be taken now.",
        "Carry-forward is off, so only this month's quota of %(quota)s "
        "day(s) is paid. The %(accrued)s day(s) accrued since joining are "
        "a record, not days that can be taken.",
        "Carry-forward is off, so only each month's own quota of %(quota)s "
        "day(s) is paid.",
    ):
        check('translated: %s' % sentence[:30],
              bool(i18n.TRANSLATIONS['hi'].get(sentence)), True)
finally:
    scrub()
    with app.app_context():
        print('\n--- and this test leaves nothing behind ---')
        check('its worker is gone', db.session.execute(text(
            "select count(*) from workers where full_name like :p"),
            {'p': MARK + '%'}).scalar(), 0)
        check('and no orphan rows', db.session.execute(text(
            'select count(*) from attendance_records where worker_id '
            'not in (select id from workers)')).scalar(), 0)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('The leave balance on screen is the one the payslip honours.')
