"""Deleting a worker erased the money nobody could then prove.

The worker screen has two buttons side by side. One marks a man inactive
and says so: "keeps all records". The other deletes him, and did exactly
that — attendance, payroll months, assignments, modifications, leave
adjustments and every money entry, gone in one statement each, with no
undo and no copy anywhere.

An earlier round put the figures into the confirmation dialog, so it now
says how many attendance days, payroll months and money entries are
about to go. That is a real improvement and it is not enough. A count is
not a rupee figure. On the live roster here, one man's dialog read "64
attendance day(s)" — the thing actually at stake was ₹6,08,225 that no
screen would ever be able to show again, and the dialog never said the
number.

So the delete now refuses while the account has money in it, in either
direction, because both directions are somebody's loss:

    still owed to him      the only record of a wage debt
    drawn beyond earnings   the only record of peshgi to recover

and it names the figure and points at the inactive button, which is one
tap away on the same screen and keeps everything.

This is not a ban on deleting people. A worker entered by mistake, with
nothing earned and nothing drawn, is settled at ₹0 and still goes — so
does one whose months have all been paid. What cannot be done any more
is erasing money.

Run from the project root:  python3 tests/test_delete_unsettled.py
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

MARK = 'ZZDelUnsettled'
TODAY = routes.today_ist()
JOIN = TODAY.replace(day=1)
made = {}

with app.app_context():
    m.Worker.query.filter(m.Worker.full_name.like(MARK + '%')).delete(
        synchronize_session=False)
    db.session.commit()
    admin = m.User.query.filter_by(role='admin').first()
    ACCOUNT = admin.account_id

    def make(suffix, phone, days=0, advance=0.0, wage_paid=0.0):
        w = m.Worker(account_id=ACCOUNT, worker_id='ZZDU' + suffix,
                     full_name=MARK + ' ' + suffix, phone=phone,
                     position='Helper', department='Civil',
                     employee_type='permanent', join_date=JOIN,
                     pay_type='daily', daily_rate=600, status='active')
        db.session.add(w)
        db.session.commit()
        for n in range(days):
            d = JOIN + datetime.timedelta(days=n)
            if d <= TODAY:
                db.session.add(m.AttendanceRecord(
                    account_id=ACCOUNT, worker_id=w.id, date=d,
                    status='present'))
        if advance:
            db.session.add(m.WorkerTransaction(
                account_id=ACCOUNT, worker_id=w.id, txn_type='advance',
                amount=advance, date=TODAY, description='peshgi'))
        if wage_paid:
            db.session.add(m.WorkerTransaction(
                account_id=ACCOUNT, worker_id=w.id, txn_type='wage_payment',
                amount=wage_paid, date=TODAY, description='wages'))
        db.session.commit()
        made[suffix] = w.id
        return w.id

    # Five days worked, nothing paid: Rs 3,000 owed to him.
    make('OWED', '9000000971', days=5)
    # Nothing worked, Rs 4,000 of peshgi taken: Rs 4,000 owed BY him.
    make('DREW', '9000000972', days=0, advance=4000)
    # Entered by mistake. Nothing earned, nothing drawn.
    make('EMPTY', '9000000973')
    # Five days worked and all five paid. Square.
    make('SQUARE', '9000000974', days=5, wage_paid=3000)
    # The same pair again, for the bulk path, which has no dialog at all.
    make('BOWED', '9000000975', days=5)
    make('BEMPTY', '9000000976')


def balance(suffix):
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            return routes.worker_ledger(
                db.session.get(m.Worker, made[suffix]))['outstanding']


def still_there(suffix):
    with app.app_context():
        return db.session.get(m.Worker, made[suffix]) is not None


def rows_left(suffix):
    with app.app_context():
        wid = made[suffix]
        return (m.AttendanceRecord.query.filter_by(worker_id=wid).count()
                + m.WorkerTransaction.query.filter_by(worker_id=wid).count())


def press_delete(suffix):
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        page = client.post('/worker/%d/delete' % made[suffix],
                           follow_redirects=True)
        return page.get_data(as_text=True)


try:
    print('--- the money the delete was about to erase ---')
    check('five days worked and unpaid', balance('OWED'), 3000.0)
    check('peshgi drawn against nothing', balance('DREW'), -4000.0)
    check('entered by mistake, nothing either way', balance('EMPTY'), 0.0)
    check('worked and paid in full', balance('SQUARE'), 0.0)

    print('\n--- so a wage debt cannot be deleted ---')
    html = press_delete('OWED')
    check('he is still on the roll', still_there('OWED'), True)
    check('with his attendance and money untouched', rows_left('OWED'), 5)
    check('and the refusal names the figure',
          '3,000.00 is still owed' in html, True)
    check('and points at the button that keeps everything',
          'mark the worker inactive instead' in html, True)

    print('\n--- nor peshgi the employer still has to recover ---')
    html = press_delete('DREW')
    check('he is still on the roll', still_there('DREW'), True)
    check('with the advance still recorded', rows_left('DREW'), 1)
    check('and the refusal names that figure too',
          '4,000.00 drawn in advance' in html, True)

    print('\n--- while a settled account still deletes ---')
    press_delete('EMPTY')
    check('the worker entered by mistake is gone',
          still_there('EMPTY'), False)
    press_delete('SQUARE')
    check('and so is the one who was paid in full',
          still_there('SQUARE'), False)
    check('taking his records with him, as it says it will',
          rows_left('SQUARE'), 0)

    print('\n--- and ticking boxes is not a way round it ---')
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        reply = client.post('/api/bulk/workers', data={
            'action': 'delete',
            'ids': [str(made['BOWED']), str(made['BEMPTY'])],
        })
        said = ' '.join(m['text'] for m in reply.get_json()['messages'])
    check('the settled one in the batch is gone',
          still_there('BEMPTY'), False)
    check('the one with wages owed is not', still_there('BOWED'), True)
    check('his records are all still there', rows_left('BOWED'), 5)
    check('and the reply says one was kept and why',
          '1 worker kept: money is still on their account' in said, True)
    check('while still reporting the one it did delete',
          'Deleted 1 worker and their records.' in said, True)

    print('\n--- and the alternative it offers really is there ---')
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        client.post('/worker/%d/deactivate' % made['OWED'],
                    follow_redirects=True)
    with app.app_context():
        w = db.session.get(m.Worker, made['OWED'])
        check('inactive works on him', w.status, 'inactive')
        check('and kept every record', rows_left('OWED'), 5)
    check('and his money is still on the books', balance('OWED'), 3000.0)

    print('\n--- and Javed reads both refusals in Hindi ---')
    owed = ('ZZ cannot be deleted while ₹3,000.00 is still owed. Settle the '
            'account or mark the worker inactive instead — inactive keeps '
            'every record.')
    drew = ('ZZ cannot be deleted while ₹4,000.00 drawn in advance has not '
            'been earned back. Recover it or mark the worker inactive '
            'instead — inactive keeps every record.')
    check('the wage-debt refusal is translated',
          i18n.translate_flash(owed, 'hi') != owed, True)
    check('the peshgi refusal is translated',
          i18n.translate_flash(drew, 'hi') != drew, True)
finally:
    with app.app_context():
        ids = list(made.values())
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
            "select count(*) from workers where full_name like 'ZZDelUnsettled%'"
        )).scalar(), 0)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('A delete can no longer erase money nobody could then prove.')
