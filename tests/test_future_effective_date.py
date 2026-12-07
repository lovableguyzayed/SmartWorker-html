"""One date box, no cap, and two different ways a date ahead went wrong.

The worker profile's "record a change" form has a single effective-date
input with no max on it, and one dropdown offering Salary change beside
Bonus, Incentive, Refreshment, Extra payment, Promotion and Leave credit.

A date ahead is wrong in two unrelated ways, which is why there are two
sentences rather than one.

MONEY. Bonus, incentive, refreshment and extra payment each write a
transaction dated then. A statement runs from the joining month to the end
of the current month, so a bonus dated past it is reckoned by nothing.
Measured on a monthly man at Rs 23,000 with two open months behind him:

                              account earned    this month's payroll
    nothing done              Rs 46,000         Rs 23,000
    Rs 5,000 bonus TODAY      Rs 51,000         Rs 28,000
    Rs 5,000 bonus 15 Feb     Rs 46,000         Rs 23,000

The today row is the control, and it is what makes the claim: the bonus
works, the date breaks it. All four types went in, Rs 20,000 in total,
counted by nothing. Third route family with this same hole.

A RATE. Here the effective date was written into the log and then ignored,
and the rate was set on the worker at once. The same man, raised to
Rs 26,000 "effective 15 February":

    his salary                Rs 23,000  ->  Rs 26,000, immediately
    THIS month's payroll      Rs 23,000  ->  Rs 26,000
    account earned            Rs 46,000  ->  Rs 52,000

Three open months re-rated, two of them already closed in the employer's
mind, from a raise that had not started. Promotion runs the same setattr
whenever a salary is typed into it.

Honouring the date properly needs a rate history the pay code can ask what
he was on in October. That is a change to how every month is computed, and
it is not made here. Refusing is the honest half.

What must keep working, and has a twin check for each: money dated today
and money dated in the past; a rate change dated today; and a promotion
dated ahead that carries no salary, which is a record of a designation and
moves nothing.

Run from the project root:  python3 tests/test_future_effective_date.py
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

MARK = 'ZZEff'
TODAY = routes.today_ist()
AHEAD = (TODAY.replace(day=1) + datetime.timedelta(days=75)).replace(day=15)
BACK = TODAY - datetime.timedelta(days=3)
ACCOUNT = None
MONEY_MODS = ('bonus', 'incentive', 'refreshment', 'extra_payment')


def scrub():
    with app.app_context():
        ids = [r[0] for r in db.session.execute(text(
            "select id from workers where full_name like :p"),
            {'p': MARK + '%'}).all()]
        for table in ('worker_transactions', 'attendance_records',
                      'payroll_records', 'worker_modifications',
                      'leave_adjustments', 'project_assignments'):
            for wid in ids:
                db.session.execute(
                    text('delete from %s where worker_id = :i' % table),
                    {'i': wid})
        if ids:
            m.Worker.query.filter(m.Worker.id.in_(ids)).delete(
                synchronize_session=False)
        db.session.commit()


scrub()


def make(suffix):
    with app.app_context():
        admin = m.User.query.filter_by(role='admin').first()
        w = m.Worker(account_id=admin.account_id, worker_id='ZZE' + suffix,
                     full_name='%s %s' % (MARK, suffix),
                     phone='90000111' + suffix,
                     position='Operator', department='Civil',
                     employee_type='permanent',
                     join_date=TODAY.replace(day=1)
                     - datetime.timedelta(days=60),
                     pay_type='monthly', monthly_salary=23000,
                     status='active')
        db.session.add(w)
        db.session.commit()
        return w.id


def figures(wid):
    """What the account and this month's payroll say about him."""
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            st = routes.worker_ledger(db.session.get(m.Worker, wid))
            rows, _t, _s = routes._build_payroll_rows(TODAY.month, TODAY.year)
            hit = [x for x in rows if x['worker'].id == wid]
            w = db.session.get(m.Worker, wid)
            return (st['earned'], hit[0]['gross_pay'] if hit else None,
                    w.monthly_salary)


def txns(wid):
    with app.app_context():
        return m.WorkerTransaction.query.filter_by(worker_id=wid).count()


print('today %s, ahead %s, back %s' % (TODAY, AHEAD, BACK))

try:
    with app.test_client() as c:
        c.post('/login', data={'username': 'demo@acme.test',
                               'password': 'demo12345'})

        print('\n--- money dated ahead is refused, all four kinds ---')
        wid = make('01')
        base = figures(wid)
        check('he starts at earned 46,000 / gross 23,000',
              base, (46000.0, 23000.0, 23000.0))
        for kind in MONEY_MODS:
            c.post('/worker/%d/modify' % wid,
                   data={'mod_type': kind, 'amount': '5000',
                         'effective_date': AHEAD.isoformat(),
                         'description': 'diwali'},
                   follow_redirects=True)
        check('not one of the four was written', txns(wid), 0)
        check('and nothing about him moved', figures(wid), base)

        print('\n--- but money today and money last week still go in ---')
        wid = make('02')
        r = c.post('/worker/%d/modify' % wid,
                   data={'mod_type': 'bonus', 'amount': '5000',
                         'effective_date': TODAY.isoformat(),
                         'description': 'diwali'},
                   follow_redirects=True)
        check('a bonus dated today is written', txns(wid), 1)
        earned, gross, _sal = figures(wid)
        check('and the account picks it up', earned, 51000.0)
        check('and so does this month', gross, 28000.0)
        c.post('/worker/%d/modify' % wid,
               data={'mod_type': 'incentive', 'amount': '1000',
                     'effective_date': BACK.isoformat(),
                     'description': 'last week'},
               follow_redirects=True)
        check('one dated last week is written too', txns(wid), 2)
        earned, gross, _sal = figures(wid)
        check('and counted', (earned, gross), (52000.0, 29000.0))

        print('\n--- a rate dated ahead is refused ---')
        wid = make('03')
        base = figures(wid)
        r = c.post('/worker/%d/modify' % wid,
                   data={'mod_type': 'salary_change', 'new_salary': '26000',
                         'effective_date': AHEAD.isoformat(),
                         'description': 'increment'},
                   follow_redirects=True)
        said = r.get_data(as_text=True)
        check('his rate is untouched', figures(wid), base)
        with app.app_context():
            check('and nothing was logged',
                  m.WorkerModification.query.filter_by(worker_id=wid).count(),
                  0)
        check('and it says why a rate cannot be dated ahead',
              'A new rate starts the moment it is saved' in said
              or 'नई दर सेव करते ही' in said, True)

        print('\n--- promotion carrying a salary is the same setattr ---')
        wid = make('04')
        base = figures(wid)
        c.post('/worker/%d/modify' % wid,
               data={'mod_type': 'promotion', 'new_position': 'Foreman',
                     'new_salary': '26000',
                     'effective_date': AHEAD.isoformat()},
               follow_redirects=True)
        check('so it is refused as well', figures(wid), base)
        with app.app_context():
            check('and his designation is unchanged too',
                  db.session.get(m.Worker, wid).position, 'Operator')

        print('\n--- a promotion dated ahead with NO salary is a record ---')
        wid = make('05')
        base = figures(wid)
        c.post('/worker/%d/modify' % wid,
               data={'mod_type': 'promotion', 'new_position': 'Foreman',
                     'effective_date': AHEAD.isoformat()},
               follow_redirects=True)
        with app.app_context():
            check('it still goes through',
                  db.session.get(m.Worker, wid).position, 'Foreman')
        check('and it moves no money', figures(wid), base)

        print('\n--- a rate change dated today still works ---')
        wid = make('06')
        c.post('/worker/%d/modify' % wid,
               data={'mod_type': 'salary_change', 'new_salary': '26000',
                     'effective_date': TODAY.isoformat()},
               follow_redirects=True)
        _e, _g, sal = figures(wid)
        check('his rate is the new one', sal, 26000.0)

    print('\n--- the two sentences in Hindi ---')
    reused = ('That date is in the future. Record the money on the day it '
              'actually changed hands.')
    fresh = ('A new rate starts the moment it is saved, and it changes every '
             'month still open. Save it on the day the new rate actually '
             'starts, not before.')
    check('the money sentence is the one already written',
          i18n.translate_flash(reused, 'hi') != reused, True)
    check('the rate sentence is translated too',
          i18n.translate_flash(fresh, 'hi') != fresh, True)
    check('and carries no English',
          any(c.isascii() and c.isalpha()
              for c in i18n.translate_flash(fresh, 'hi')), False)
finally:
    scrub()
    with app.app_context():
        left = db.session.execute(text(
            "select count(*) from workers where full_name like :p"),
            {'p': MARK + '%'}).scalar()
        orph = db.session.execute(text(
            'select count(*) from worker_transactions t where not exists '
            '(select 1 from workers w where w.id = t.worker_id)')).scalar()
        omod = db.session.execute(text(
            'select count(*) from worker_modifications x where not exists '
            '(select 1 from workers w where w.id = x.worker_id)')).scalar()
    print('\ncleanup: %s workers, %s orphan txns, %s orphan mods'
          % (left, orph, omod))
    if left or orph or omod:
        fails.append(('left debris behind', (left, orph, omod), (0, 0, 0)))

print('\n%d check(s) failed' % len(fails))
for f in fails:
    print('  %s: got %r want %r' % f)
sys.exit(1 if fails else 0)
