"""The worker's own payslip told him he was paid more than he got.

The payslip's "Net Payable" figure is computed fresh from the attendance.
The green Paid tick beside it comes from the saved payroll record. Nothing
on the sheet came from what was actually handed over.

So when attendance is corrected after the money changes hands — a mukadam
missed five days at the gate, the employer paid the month, the days were
marked afterwards — the slip reads:

    Net Payable  ₹9,000      with a green ✓ Paid

while ₹6,000 was handed over. Measured exactly that way, a daily man at
₹600, October, ten days paid then five days marked.

The employer-side version of this was fixed in the round before: the
payroll row now says "worth ₹3,000 more since it was paid". This is the
worse half. The payslip is the sheet the worker keeps, and it is what he
would show anybody if he were short — and it was telling him the month was
settled at a figure he never received.

So the box now carries the amount handed over beside the tick, and a
sentence underneath says what is still owed. Both directions, because
attendance gets corrected downwards too and an overpayment is as much
worth knowing — two sentences rather than one with the direction in a
slot, since still-owed and paid-in-excess are opposite facts and a Hindi
pattern copies a slot across untouched.

No figure changes. The fresh total stays the fresh total, the saved record
stays frozen, and the account was right all along: it is the only screen
that already knew about the ₹3,000.

Run from the project root:  python3 tests/test_slip_paid_amount.py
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

MARK = 'ZZSlipPaid'
WID = None
ACCOUNT = None

with app.app_context():
    # /payroll/save writes a row for every worker on the roster, so the
    # rows this month already had are recorded and everything else goes.
    PRE_EXISTING = [r[0] for r in db.session.execute(text(
        'select id from payroll_records where month = 10 and year = 2026'
    )).all()]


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
        keep = PRE_EXISTING or [-1]
        db.session.execute(text(
            'delete from payroll_records where month = 10 and year = 2026'
            ' and id not in (%s)' % ','.join(str(int(i)) for i in keep)))
        db.session.commit()


scrub()

with app.app_context():
    admin = m.User.query.filter_by(role='admin').first()
    ACCOUNT = admin.account_id
    w = m.Worker(account_id=ACCOUNT, worker_id='ZZSP0',
                 full_name=MARK + ' MAN', phone='9000002199',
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


def mark(days):
    with app.app_context():
        for d in days:
            db.session.add(m.AttendanceRecord(
                account_id=ACCOUNT, worker_id=WID,
                date=datetime.date(2026, 10, d), status='present'))
        db.session.commit()


def unmark(days):
    with app.app_context():
        for d in days:
            db.session.execute(text(
                'delete from attendance_records where worker_id = :i '
                'and date = :d'),
                {'i': WID, 'd': datetime.date(2026, 10, d).isoformat()})
        db.session.commit()


def net_on_slip(page):
    found = re.search(r'Net Payable.*?₹\s*([\d,]+\.?\d*)', page, re.S)
    return found.group(1) if found else None


def owed_note(page):
    found = re.search(r'([₹\d,]+) is still owed', page)
    return found.group(1) if found else None


def excess_note(page):
    found = re.search(r'which is ([₹\d,]+) more than it now comes to', page)
    return found.group(1) if found else None


try:
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        client.post('/payroll/save', data={'month': '10', 'year': '2026'},
                    follow_redirects=True)
        with app.app_context():
            record = m.PayrollRecord.query.filter_by(
                worker_id=WID, month=10, year=2026).first()
            rid = record.id
        client.post('/payroll/%d/toggle_paid' % rid, follow_redirects=True)

        def slip():
            return client.get(
                '/payroll/slip/%d?month=10&year=2026' % WID).get_data(
                    as_text=True)

        print('--- ten days, paid in full, nothing to explain ---')
        page = slip()
        check('the slip shows the month at Rs 6,000',
              net_on_slip(page), '6,000.00')
        check('and says Rs 6,000 was handed over',
              '₹6,000' in page, True)
        check('with no owed note, because nothing is owed',
              owed_note(page), None)
        check('and no excess note either', excess_note(page), None)
        with app.app_context():
            paid = m.PayrollRecord.query.filter_by(
                worker_id=WID, month=10, year=2026).first().settled_amount
        check('the record agrees that Rs 6,000 went out', paid, 6000.0)

        print('\n--- then five missed days are marked ---')
        mark(range(11, 16))
        page = slip()
        check('the slip now says the month is worth Rs 9,000',
              net_on_slip(page), '9,000.00')
        check('but it says what was actually handed over',
              '₹6,000' in page, True)
        check('and that Rs 3,000 is still owed',
              owed_note(page), '₹3,000')
        check('and not the opposite sentence', excess_note(page), None)
        with app.app_context():
            still = m.PayrollRecord.query.filter_by(
                worker_id=WID, month=10, year=2026).first().settled_amount
        check('and the money handed over did not change', still, 6000.0)

        print('\n--- and his account agreed all along ---')
        with app.app_context():
            with app.test_request_context():
                admin = m.User.query.filter_by(role='admin').first()
                login_user(admin)
                flask.g.account_id = admin.account_id
                statement = routes.worker_ledger(
                    db.session.get(m.Worker, WID),
                    upto=datetime.date(2026, 10, 31))
        check('the account says Rs 3,000 owed',
              statement['outstanding'], 3000.0)

        print('\n--- the other direction, when days are taken away ---')
        unmark(range(4, 11))
        page = slip()
        check('the month is worth Rs 4,800 now',
              net_on_slip(page), '4,800.00')
        check('and the slip says Rs 1,200 was paid in excess',
              excess_note(page), '₹1,200')
        check('and not the owed sentence', owed_note(page), None)

        print('\n--- in Hindi ---')
        client.post('/language/hi')
        hindi = slip()
        check('the note is translated', 'ज़्यादा है' in hindi, True)
        check('with no English left in it',
              'more than it now comes to' in hindi, False)
        client.post('/language/en')

    for sentence in (
        '%(paid)s was handed over for this month. %(owed)s is still owed, '
        'because the attendance changed after payment.',
        '%(paid)s was handed over for this month, which is %(extra)s more '
        'than it now comes to, because the attendance changed after '
        'payment.',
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
        check('and the month has only the rows it started with',
              db.session.execute(text(
                  'select count(*) from payroll_records where month = 10 '
                  'and year = 2026')).scalar(), len(PRE_EXISTING))
        check('and no orphan rows', db.session.execute(text(
            'select count(*) from attendance_records where worker_id '
            'not in (select id from workers)')).scalar(), 0)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('The payslip says what was handed over, not only what is due.')
