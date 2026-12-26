"""A paid month said nothing when it stopped being worth what was paid.

Marking a month paid freezes it, and that is right: a closed month must
not be rewritten by a later policy change or a later correction. The row
keeps the figure the money was handed over at.

But attendance does get corrected afterwards. A mukadam misses five days
at the gate, the employer pays the month, then the days are marked. The
worker's account picks the difference up straight away — it is the one
screen that computes what is still owed — while the payroll row goes on
showing the old figure under a green "Paid" tick.

Measured, a daily man at ₹600, October, ten days marked and paid, then
five missed days marked afterwards:

    payroll row   net ₹6,000   (frozen, correct)   status Paid
    fresh figure  ₹9,000       (what it is now worth)
    his account   ₹3,000 owed

All three are right. The problem was that the payroll screen — the one an
employer works from, and the only one with the Paid tick on it — showed
₹6,000 and said nothing about the ₹3,000. `fresh_net` was already on every
row and displayed nowhere but the preview screen.

So the row now says it, in rupees, and no figure changes: the frozen
amount stays frozen and the account stays the account. Both directions are
said, because attendance gets corrected downwards too and an overpayment
is as much worth knowing as a shortfall — two sentences rather than one
with the direction in a slot, since owed-to-him and overpaid are opposite
facts and a Hindi pattern copies a slot across untouched.

Run from the project root:  python3 tests/test_frozen_month_drift.py
"""
import datetime
import os
import re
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

MARK = 'ZZDrift'
PRE_EXISTING = None
WID = None
ACCOUNT = None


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
        # /payroll/save saves the WHOLE month, for every worker on the
        # roster, not just the one this test made. Cleaning up only its own
        # worker left ten October rows behind on the fixture workers and
        # turned October into a saved month for all of them -- which changes
        # the status on their payroll rows and what _payroll_effect_note
        # says. Caught by counting payroll_records in the gate run: 10 before
        # this test, 20 after. So every row this test's save could have
        # created goes too.
        if PRE_EXISTING is not None:
            keep = PRE_EXISTING or [-1]
            db.session.execute(text(
                'delete from payroll_records where month = 10 and year = 2026'
                ' and id not in (%s)' % ','.join(str(int(i)) for i in keep)))
        db.session.commit()


with app.app_context():
    # Every payroll row that already existed for the month this test works
    # in, so scrub() can tell them from the ones it caused.
    PRE_EXISTING = [r[0] for r in db.session.execute(text(
        'select id from payroll_records where month = 10 and year = 2026'
    )).all()]

scrub()

with app.app_context():
    admin = m.User.query.filter_by(role='admin').first()
    ACCOUNT = admin.account_id
    w = m.Worker(account_id=ACCOUNT, worker_id='ZZDR0',
                 full_name=MARK + ' MAN', phone='9000001999',
                 position='Helper', department='Civil',
                 employee_type='permanent',
                 join_date=datetime.date(2026, 10, 1), pay_type='daily',
                 daily_rate=600, status='active')
    db.session.add(w)
    db.session.commit()
    WID = w.id
    for d in range(1, 11):
        db.session.add(m.AttendanceRecord(
            account_id=ACCOUNT, worker_id=WID,
            date=datetime.date(2026, 10, d), status='present'))
    db.session.commit()


def mark(days, status='present'):
    with app.app_context():
        for d in days:
            db.session.add(m.AttendanceRecord(
                account_id=ACCOUNT, worker_id=WID,
                date=datetime.date(2026, 10, d), status=status))
        db.session.commit()


def unmark(days):
    with app.app_context():
        for d in days:
            db.session.execute(text(
                'delete from attendance_records where worker_id = :i '
                'and date = :d'),
                {'i': WID, 'd': datetime.date(2026, 10, d).isoformat()})
        db.session.commit()


def row_and_account():
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            rows, _totals, _start = routes._build_payroll_rows(10, 2026)
            row = None
            for r in rows:
                if r['worker'].id == WID:
                    row = r
            statement = routes.worker_ledger(
                db.session.get(m.Worker, WID),
                upto=datetime.date(2026, 10, 31))
            return row, statement


try:
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        client.post('/payroll/save', data={'month': '10', 'year': '2026'},
                    follow_redirects=True)
        with app.app_context():
            record = m.PayrollRecord.query.filter_by(
                worker_id=WID, month=10, year=2026).first()
            check('the month was saved', bool(record), True)
            rid = record.id
        client.post('/payroll/%d/toggle_paid' % rid, follow_redirects=True)

        print('--- ten days, paid in full ---')
        row, st = row_and_account()
        check('the row is paid at Rs 6,000', row['net_pay'], 6000.0)
        check('and the account is square', st['outstanding'], 0.0)
        check('and nothing is said about drift',
              row['fresh_net'], row['saved_net'])

        print('\n--- then five missed days are marked ---')
        mark(range(11, 16))
        row, st = row_and_account()
        check('the paid row stays frozen, as it should',
              row['net_pay'], 6000.0)
        check('what it is now worth is carried alongside',
              row['fresh_net'], 9000.0)
        check('and the account already knew', st['outstanding'], 3000.0)
        check('the drift is exactly the five days',
              round(row['fresh_net'] - row['saved_net'], 2), 3000.0)

        page = client.get('/payroll?month=10&year=2026').get_data(
            as_text=True)
        found = re.search(r'Worth ([^<]+) more since it was paid', page)
        check('the row now says so, in rupees', bool(found), True)
        check('with the right figure',
              found.group(1) if found else None, '₹3,000')
        check('and not the opposite sentence',
              'less since it was paid' in page, False)

        print('\n--- and the other direction, when days are taken away ---')
        unmark(range(4, 11))
        row, st = row_and_account()
        check('the frozen figure still does not move',
              row['net_pay'], 6000.0)
        check('but it is worth less now', row['fresh_net'], 4800.0)
        page = client.get('/payroll?month=10&year=2026').get_data(
            as_text=True)
        lower = re.search(r'Worth ([^<]+) less since it was paid', page)
        check('the row says that instead', bool(lower), True)
        check('with the right figure',
              lower.group(1) if lower else None, '₹1,200')
        check('and not the first sentence',
              'more since it was paid' in page, False)

        print('\n--- in Hindi ---')
        client.post('/language/hi')
        hindi = client.get('/payroll?month=10&year=2026').get_data(
            as_text=True)
        check('the badge is translated', 'कम बनता है' in hindi, True)
        check('with no English left in it',
              'since it was paid' in hindi, False)
        client.post('/language/en')

    for sentence in ('Worth %(amount)s more since it was paid',
                     'Worth %(amount)s less since it was paid'):
        check('translated: %s' % sentence[:22],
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
        # The one this test got wrong the first time: /payroll/save writes a
        # row for every worker on the roster, so the month must be left with
        # exactly the rows it had before.
        check('and the month has only the payroll rows it started with',
              db.session.execute(text(
                  'select count(*) from payroll_records where month = 10 '
                  'and year = 2026')).scalar(), len(PRE_EXISTING or []))

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('A paid month now says when it stopped being worth what was paid.')
