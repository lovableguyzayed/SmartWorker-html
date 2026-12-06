"""Deleting a settled worker destroys a wage register the law asks you to keep.

An earlier round stopped a delete while the account still has money in it,
either direction, and that is the part that loses somebody rupees. This is
the other half of the same button, and it is not about rupees.

A man who has been paid in full is deletable, and the delete takes his
whole record with him. Measured, a daily man at ₹600 with three months
worked and all three paid:

    before delete   92 attendance rows, 3 payroll months
    after  delete    0,                 0, and the worker row gone

Nothing is kept anywhere. Rule 26(5) of the Minimum Wages (Central) Rules
asks for registers to be preserved for three years after the last entry,
and the Payment of Wages Rules say the same for the wage register. So one
tap on a settled worker can put an employer out of compliance, and the
dialog said only how many rows would go.

What this does NOT do is change the behaviour. A real archive means a
soft-delete flag and every query in the app learning about it, which is a
schema decision and the owner's call, not something to slip in behind a
test. What it does is put the rule in front of the person pressing the
button, in his own language, which is the same stance the minimum-wage
floor takes: say the thing, do not silently decide it.

The measurement is pinned here too, so that if somebody ever does build
the archive, the number this was worth is on the record.

Run from the project root:  python3 tests/test_wage_register.py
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
    print('  %-5s %-52s %r' % ('OK' if ok else 'FAIL', label, got))


app.config['TESTING'] = True
app.config['WTF_CSRF_ENABLED'] = False

MARK = 'ZZWageReg'
WID = None
ACCOUNT = None
SENTENCE = ('Indian rules require wage and attendance registers to be kept '
            'for three years after the last entry.')


def scrub():
    with app.app_context():
        ids = [r[0] for r in db.session.execute(text(
            "select id from workers where full_name like :p"),
            {'p': MARK + '%'}).all()]
        for table in ('attendance_records', 'payroll_records',
                      'worker_transactions', 'project_assignments',
                      'worker_modifications', 'leave_adjustments'):
            for wid in ids:
                db.session.execute(
                    text('delete from %s where worker_id = :i' % table),
                    {'i': wid})
        if ids:
            m.Worker.query.filter(m.Worker.id.in_(ids)).delete(
                synchronize_session=False)
        db.session.commit()


def build():
    """Three months worked and all three paid, so he is square."""
    global WID, ACCOUNT
    with app.app_context():
        admin = m.User.query.filter_by(role='admin').first()
        ACCOUNT = admin.account_id
        w = m.Worker(account_id=ACCOUNT, worker_id='ZZWR0',
                     full_name=MARK + ' MAN', phone='9000003899',
                     position='Helper', department='Civil',
                     employee_type='permanent',
                     join_date=datetime.date(2026, 8, 1), pay_type='daily',
                     daily_rate=600, status='active')
        db.session.add(w)
        db.session.commit()
        WID = w.id
        days = 0
        for month, length in ((8, 31), (9, 30), (10, 31)):
            for d in range(1, length + 1):
                db.session.add(m.AttendanceRecord(
                    account_id=ACCOUNT, worker_id=WID,
                    date=datetime.date(2026, month, d), status='present'))
                days += 1
            db.session.add(m.PayrollRecord(
                account_id=ACCOUNT, worker_id=WID, year=2026, month=month,
                total_days=length, present_days=length, overtime_hours=0,
                gross_pay=length * 600, deductions=0,
                net_pay=length * 600, status='paid',
                paid_amount=length * 600))
        db.session.commit()
        return days


def exists():
    with app.app_context():
        return db.session.get(m.Worker, WID) is not None


def rows():
    with app.app_context():
        return {t: db.session.execute(
            text('select count(*) from %s where worker_id = :i' % t),
            {'i': WID}).scalar()
            for t in ('attendance_records', 'payroll_records')}


def owed():
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            return round(routes.worker_ledger(
                db.session.get(m.Worker, WID))['outstanding'], 2)


scrub()
try:
    days = build()

    print('--- three months worked, all three paid ---')
    check('the muster roll is 92 days', days, 92)
    check('and the account is square', owed(), 0.0)
    check('so the rows are there', rows(),
          {'attendance_records': 92, 'payroll_records': 3})

    print('\n--- and a settled man can be deleted, taking all of it ---')
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        client.post('/worker/%d/delete' % WID, follow_redirects=True)
    check('the worker row is gone', exists(), False)
    check('and the wage register went with him', rows(),
          {'attendance_records': 0, 'payroll_records': 0})

    print('\n--- so the dialog now says the rule, with the counts ---')
    build()
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        client.post('/language/en')
        page = client.get('/worker/%d' % WID).get_data(as_text=True)
        check('it still names what will be erased',
              'attendance day(s)' in page, True)
        check('and now the three-year rule as well',
              'kept for three years after the last entry' in page, True)
        client.post('/language/hi')
        hindi = client.get('/worker/%d' % WID).get_data(as_text=True)
        check('in Hindi too', 'तीन साल तक रखना ज़रूरी है' in hindi, True)
        check('with no English left in that sentence',
              'require wage and attendance registers' in hindi, False)

    print('\n--- and the money guard from before still holds ---')
    with app.app_context():
        # Put him back out of balance: an advance he never worked off.
        db.session.add(m.WorkerTransaction(
            account_id=ACCOUNT, worker_id=WID, txn_type='advance',
            amount=5000, date=datetime.date(2026, 10, 20),
            description='peshgi'))
        db.session.commit()
    check('he now owes the employer', owed(), -5000.0)
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        client.post('/language/en')
        refused = client.post('/worker/%d/delete' % WID,
                              follow_redirects=True).get_data(as_text=True)
    check('and the delete is refused', exists(), True)
    check('saying why', 'drawn in advance' in refused, True)
    check('with his register intact', rows(),
          {'attendance_records': 92, 'payroll_records': 3})

    print('\n--- the sentence is translated ---')
    check('Hindi exists', bool(i18n.TRANSLATIONS['hi'].get(SENTENCE)), True)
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
print('The delete says what the law asks, and still refuses to erase money.')
