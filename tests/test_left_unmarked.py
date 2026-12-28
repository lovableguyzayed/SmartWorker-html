"""A man who left draws a full month for days nobody marked.

Monthly pay here is the salary minus the absences that were marked, not
the rate times the days worked. That is the right way round for a salaried
man, and the employer's own setting decides what to do with a day nobody
marked at all: 'paid' is the default, because a monthly man is paid unless
somebody marks him absent.

For a man still on the roster that premise holds — somebody will mark him.
For a man who has LEFT it can never hold again. Nobody is going to mark
him absent for the rest of the month, so every remaining day pays itself.

Measured, monthly worker on ₹23,000, basis 26 days, rate ₹885, October:

    present 10 days, still on the roster   net ₹23,000
    present 10 days, marked inactive       net ₹23,000
    present 20 days, marked inactive       net ₹23,000
    present 10 days, DAILY paid            net ₹6,000   (10 x 600)

So the daily man is right — he is paid per marked day. The monthly man who
worked ten days and left takes the same ₹23,000 as if he had worked the
month, and the row looks exactly like an ordinary full month, because that
is what it is.

What this does NOT do is change anybody's pay. Only the employer knows the
day a man actually stopped coming, and this app has no field for it: the
roster carries join_date and a status flag, and nothing else. Guessing the
leaving date from the last marked day would as readily underpay a man as
overpay one, and underpaying a labourer his last wage is the worse of the
two mistakes. So the screen says the number and leaves the arithmetic
alone, the same way the minimum-wage floor warns and never refuses.

Days, and no rupee figure, also deliberately. days x the month's own daily
rate does not reconcile to the salary — the basis is 26 days while October
has 31, so ten days present scores ₹8,850 worked plus ₹17,700 unmarked
against a salary of ₹23,000, and the parts come to more than the whole. A
money figure that cannot be added up is worse than none. The day count is
exact.

Run from the project root:  python3 tests/test_left_unmarked.py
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

MARK = 'ZZLeftUnmarked'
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
        # name, days present, status, pay type
        ('LEFT10', 10, 'inactive', 'monthly'),
        ('LEFT20', 20, 'inactive', 'monthly'),
        ('STAY10', 10, 'active', 'monthly'),
        ('DAILY', 10, 'inactive', 'daily'),
        ('LEFTFULL', 31, 'inactive', 'monthly'),
    ]
    for n, (name, days, status, pay_type) in enumerate(spec):
        w = m.Worker(account_id=ACCOUNT, worker_id='ZZLU%d' % n,
                     full_name=MARK + ' ' + name, phone='90000005%02d' % n,
                     position='Helper', department='Civil',
                     employee_type='permanent',
                     join_date=datetime.date(2026, 10, 1), pay_type=pay_type,
                     monthly_salary=23000 if pay_type == 'monthly' else None,
                     daily_rate=600 if pay_type == 'daily' else None,
                     status=status)
        db.session.add(w)
        db.session.commit()
        for d in range(1, days + 1):
            db.session.add(m.AttendanceRecord(
                account_id=ACCOUNT, worker_id=w.id,
                date=datetime.date(2026, 10, d), status='present'))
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

    print('--- what the month actually pays ---')
    check('ten days worked, still on the roster',
          rows['STAY10']['net_pay'], 23000.0)
    check('ten days worked, and he has left',
          rows['LEFT10']['net_pay'], 23000.0)
    check('a daily man, ten days, is paid for ten days',
          rows['DAILY']['net_pay'], 6000.0)

    print('\n--- so the row says how many days nobody marked ---')
    check('the man who left is flagged',
          rows['LEFT10']['left_unmarked_days'], 20)
    check('and so is the one who left later, for fewer days',
          rows['LEFT20']['left_unmarked_days'] > 0, True)
    check('fewer than the man who worked less',
          rows['LEFT20']['left_unmarked_days']
          < rows['LEFT10']['left_unmarked_days'], True)

    print('\n--- and nobody else is ---')
    check('not a man still on the roster, whose setting this is',
          rows['STAY10']['left_unmarked_days'], 0)
    check('not a daily man, who is paid per marked day',
          rows['DAILY']['left_unmarked_days'], 0)
    check('not a leaver whose month was marked in full',
          rows['LEFTFULL']['left_unmarked_days'], 0)

    print('\n--- the banner totals it before Generate is pressed ---')
    check('two workers flagged', totals['left_unmarked_count'], 2)
    check('and the days add up to the rows',
          totals['left_unmarked_days'],
          rows['LEFT10']['left_unmarked_days']
          + rows['LEFT20']['left_unmarked_days'])

    print('\n--- and no pay was changed by any of this ---')
    check('the leaver still gets exactly what he got before',
          rows['LEFT10']['net_pay'], 23000.0)
    check('and the account agrees with the screen',
          rows['LEFT10']['net_pay'], rows['STAY10']['net_pay'])

    print('\n--- in Hindi too ---')
    for sentence in (
        '%(count)s worker(s) have left, but %(days)s unmarked day(s) are '
        'still being paid.',
        '%(days)s unmarked day(s) being paid',
        'Nobody will mark them absent now, so those days pay themselves. '
        'Mark the days they did not work, or pay a part amount when you '
        'hand the money over.',
    ):
        check('translated: %s' % sentence[:34],
              bool(i18n.TRANSLATIONS['hi'].get(sentence)), True)

    print('\n--- and the employer can see it on the screen ---')
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        page = client.get('/payroll?month=10&year=2026').get_data(as_text=True)
    check('the banner is rendered',
          ' have left, but ' in page or ' has left, but ' in page, True)
    check('and the row carries the count',
          '20 unmarked days being paid' in page, True)
finally:
    scrub()
    with app.app_context():
        print('\n--- and this test leaves nothing behind ---')
        check('its workers are gone', db.session.execute(text(
            "select count(*) from workers where full_name like :p"),
            {'p': MARK + '%'}).scalar(), 0)
        check('and no orphan rows either', db.session.execute(text(
            'select count(*) from attendance_records where worker_id '
            'not in (select id from workers)')).scalar(), 0)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('A month that pays itself after a man leaves now says so.')
