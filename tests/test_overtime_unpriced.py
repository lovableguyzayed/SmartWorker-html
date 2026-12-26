"""Overtime was recorded, shown, and paid at nothing, in silence.

`overtime_enabled` defaults to True on every new worker and
`overtime_rate` defaults to None. That is the state a worker starts life
in, and in it the gate records his extra hours, the payslip carries the
minutes, and the money is zero. The overtime pay line needs a truthy rate
to compute anything at all.

Measured, a daily man at ₹600 with two hours extra on each of 26 days:

    worker    overtime on   rate    minutes   overtime pay      net
    NO_RATE   yes           none       3,120         ₹0      ₹15,600
    OFF       no            none       3,120         ₹0      ₹15,600
    RATE_SET  yes           ₹75        3,120     ₹3,900      ₹19,500

3,120 minutes is 52 hours. At the modest ₹75 an hour that is ₹3,900 of
that man's month, and the Factories Act puts overtime at twice the
ordinary rate — ₹600 over eight hours is ₹75 ordinary, so ₹150 overtime,
which would be ₹7,800. And there was not one word about it: the policy
notes for NO_RATE were empty.

No rate is invented here. What overtime is worth is the employer's to say,
and guessing it would quietly move real wages in both directions. The
hours are said instead, on the row and totalled in a banner, the way the
minimum-wage floor is said.

The whole signal is the difference between two states that look identical
in the money:

    switched ON with no rate   nobody decided, and hours are going unpaid
    switched OFF               the employer decided; the minutes are kept
                               for the record, not for pay

So a worker with overtime switched off raises nothing. Flagging him would
nag an employer about a choice he already made, and would make the warning
worth ignoring.

Run from the project root:  python3 tests/test_overtime_unpriced.py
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
    print('  %-5s %-56s %r' % ('OK' if ok else 'FAIL', label, got))


app.config['TESTING'] = True
app.config['WTF_CSRF_ENABLED'] = False

MARK = 'ZZOtUnpriced'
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
        db.session.commit()


scrub()

with app.app_context():
    admin = m.User.query.filter_by(role='admin').first()
    ACCOUNT = admin.account_id
    spec = [
        # name, overtime_enabled, rate, overtime minutes a day
        ('NO_RATE', True, None, 120),
        ('OFF', False, None, 120),
        ('RATE_SET', True, 75.0, 120),
        ('NO_OT', True, None, 0),
    ]
    for n, (name, enabled, rate, minutes) in enumerate(spec):
        w = m.Worker(account_id=ACCOUNT, worker_id='ZZOU%d' % n,
                     full_name=MARK + ' ' + name, phone='90000012%02d' % n,
                     position='Helper', department='Civil',
                     employee_type='permanent',
                     join_date=datetime.date(2026, 10, 1), pay_type='daily',
                     daily_rate=600, status='active',
                     overtime_enabled=enabled, overtime_rate=rate,
                     overtime_type='hour', standard_working_hours=8)
        db.session.add(w)
        db.session.commit()
        for d in range(1, 27):
            db.session.add(m.AttendanceRecord(
                account_id=ACCOUNT, worker_id=w.id,
                date=datetime.date(2026, 10, d), status='present',
                overtime_minutes=minutes))
        db.session.commit()
        made[name] = w.id


def october():
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            rows, totals, _start = routes._build_payroll_rows(10, 2026)
            out = {}
            for row in rows:
                name = row['worker'].full_name
                if name.startswith(MARK):
                    out[name.rsplit(' ', 1)[-1]] = row
            return out, totals


try:
    rows, totals = october()

    print('--- the money, which is the reason this matters ---')
    check('52 hours recorded and no rate pays nothing',
          rows['NO_RATE']['pay_summary']['overtime_pay'], 0.0)
    check('the minutes are on the payslip all the same',
          rows['NO_RATE']['pay_summary']['overtime_minutes'], 3120)
    check('with a rate, the same hours are worth Rs 3,900',
          rows['RATE_SET']['pay_summary']['overtime_pay'], 3900.0)
    check('which is the difference in his month',
          round(rows['RATE_SET']['net_pay'] - rows['NO_RATE']['net_pay'], 2),
          3900.0)

    print('\n--- so the row says the hours are going unpaid ---')
    check('the unpriced man is flagged, in hours',
          rows['NO_RATE']['overtime_unpriced_hours'], 52.0)

    print('\n--- and nobody else is ---')
    check('not the man whose overtime is switched off',
          rows['OFF']['overtime_unpriced_hours'], 0)
    check('not the man who has a rate',
          rows['RATE_SET']['overtime_unpriced_hours'], 0)
    check('not a man with no overtime recorded at all',
          rows['NO_OT']['overtime_unpriced_hours'], 0)

    print('\n--- the banner totals it before Generate is pressed ---')
    check('one worker flagged', totals['overtime_unpriced_count'], 1)
    check('and the hours match the row',
          totals['overtime_unpriced_hours'], 52.0)

    print('\n--- and no pay was changed by saying it ---')
    check('the unpriced man still gets his wage and no overtime',
          rows['NO_RATE']['net_pay'], 15600.0)
    check('and the one with no overtime is untouched',
          rows['NO_OT']['net_pay'], 15600.0)

    print('\n--- the employer sees it on the screen, in Hindi too ---')
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        page = client.get('/payroll?month=10&year=2026').get_data(as_text=True)
    check('the banner is rendered',
          'of overtime are recorded this month with no overtime rate'
          in page, True)
    check('and the row carries the hours',
          '52.0 overtime hour(s) unpaid: no rate' in page, True)
    for sentence in (
        '%(hours)s hour(s) of overtime are recorded this month with no '
        'overtime rate set, for %(count)s worker(s).',
        'Nothing is being paid for those hours. Set an overtime rate on '
        'the worker, or switch overtime off if it is not paid here.',
        '%(hours)s overtime hour(s) unpaid: no rate',
    ):
        check('translated: %s' % sentence[:32],
              bool(i18n.TRANSLATIONS['hi'].get(sentence)), True)
finally:
    scrub()
    with app.app_context():
        print('\n--- and this test leaves nothing behind ---')
        check('its workers are gone', db.session.execute(text(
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
print('Overtime nobody priced no longer goes unpaid in silence.')
