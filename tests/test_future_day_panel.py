"""The attendance screen walked past today, and took the money box with it.

The date picker on /attendance is capped at today — `max="{{ today }}"` in
the markup. The "next day" arrow sitting beside it was capped by nothing,
and the route did not clamp either, so one tap landed on tomorrow and a few
more on next February.

Almost nothing works on a future day. Attendance is refused there by six
separate guards. What still worked was the one thing that should not have:
the day panel's money box, `/api/attendance/transaction`, which had no date
guard at all while BOTH browser money routes had one.

Measured, the same ₹5,000 advance dated 10 February from a 7 December
screen:

    /transactions/save          refused, 0 rows written
    /api/attendance/transaction SAVED, and answered
                                "Advance Salary of ₹5,000.00 added"

A statement runs from the joining month to the end of the current month, so
that ₹5,000 sat in no month payroll could deduct it from and no month the
account could show it in. Measured on the same worker afterwards: ₹10,000
of advances on his record, ₹5,000 showing as drawn on his account, ₹5,000
deducted by this month's payroll, and nothing anywhere for the February
one. Money handed over, recorded, and reckoned nowhere — the same hole that
was closed on the browser routes, still open on the phone's.

Two fixes:
  * the money endpoint refuses a future date, in the same words as the
    browser routes, so the one Hindi sentence already written covers all
    three;
  * /attendance clamps a future date to today, the way the supervisor's
    team screen already clamps. The arrow is left where it is: a planned
    shutdown is still entered on the closures screen, which takes a future
    date on purpose.

Past dates must keep working, because correcting last week's attendance is
an ordinary day's work — so every check here has a past-date twin.

Run from the project root:  python3 tests/test_future_day_panel.py
"""
import datetime
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)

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

MARK = 'ZZPanel'
TODAY = routes.today_ist()
TOMORROW = TODAY + datetime.timedelta(days=1)
# Past the end of this month, so it is outside the ledger span entirely and
# not merely a day that has not happened.
FAR = (TODAY.replace(day=1) + datetime.timedelta(days=75)).replace(day=10)
YESTERDAY = TODAY - datetime.timedelta(days=1)
ACCOUNT = None
WID = None

DATE_INPUT = re.compile(r'<input type="date" name="date" value="([^"]+)" '
                        r'max="([^"]+)"')


def scrub():
    with app.app_context():
        ids = [r[0] for r in db.session.execute(text(
            "select id from workers where full_name like :p"),
            {'p': MARK + '%'}).all()]
        for table in ('worker_transactions', 'attendance_records',
                      'payroll_records', 'project_assignments',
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
    w = m.Worker(account_id=ACCOUNT, worker_id='ZZPN1',
                 full_name=MARK + ' AADMI', phone='9000008111',
                 position='Helper', department='Civil',
                 employee_type='permanent',
                 join_date=TODAY.replace(day=1) - datetime.timedelta(days=60),
                 pay_type='daily', daily_rate=600, status='active')
    db.session.add(w)
    db.session.commit()
    WID = w.id

print('today %s, tomorrow %s, far %s, yesterday %s'
      % (TODAY, TOMORROW, FAR, YESTERDAY))


def txn_rows(on=None):
    with app.app_context():
        q = m.WorkerTransaction.query.filter_by(worker_id=WID)
        if on is not None:
            q = q.filter_by(date=on)
        return q.count()


try:
    with app.test_client() as c:
        c.post('/login', data={'username': 'demo@acme.test',
                               'password': 'demo12345'})

        print('\n--- the screen cannot be walked past today ---')
        for label, d, want in [('tomorrow', TOMORROW, TODAY),
                               ('next february', FAR, TODAY)]:
            body = c.get('/attendance?date=%s' % d.isoformat()).get_data(
                as_text=True)
            hit = DATE_INPUT.search(body)
            check('%s lands on today' % label,
                  hit.group(1) if hit else None, TODAY.isoformat())

        print('\n--- but history is untouched, which is the whole job ---')
        for label, d in [('yesterday', YESTERDAY),
                         ('a day last month', datetime.date(2026, 11, 3))]:
            body = c.get('/attendance?date=%s' % d.isoformat()).get_data(
                as_text=True)
            hit = DATE_INPUT.search(body)
            check('%s still opens' % label,
                  hit.group(1) if hit else None, d.isoformat())
        body = c.get('/attendance').get_data(as_text=True)
        hit = DATE_INPUT.search(body)
        check('no date given still means today',
              hit.group(1) if hit else None, TODAY.isoformat())
        check('and the picker is still capped at today',
              hit.group(2) if hit else None, TODAY.isoformat())

        print('\n--- money on a future day, from the day panel ---')
        for label, d in [('tomorrow', TOMORROW), ('next february', FAR)]:
            r = c.post('/api/attendance/transaction',
                       data={'worker_id': str(WID), 'date': d.isoformat(),
                             'txn_type': 'advance', 'amount': '5000'})
            body = r.get_json() or {}
            texts = ' '.join(x.get('text', '')
                             for x in (body.get('messages') or []))
            check('%s is refused' % label, txn_rows(d), 0)
            check('and it does not claim success' % (), body.get('success'),
                  False)
            check('and it says why',
                  'in the future' in texts or 'भविष्य' in texts, True)

        print('\n--- money today and yesterday still goes in ---')
        for label, d in [('today', TODAY), ('yesterday', YESTERDAY)]:
            r = c.post('/api/attendance/transaction',
                       data={'worker_id': str(WID), 'date': d.isoformat(),
                             'txn_type': 'advance', 'amount': '1200'})
            body = r.get_json() or {}
            check('%s is accepted' % label, txn_rows(d), 1)
            check('and it says so', body.get('success'), True)

        print('\n--- the phone and the browser now agree ---')
        before = txn_rows(FAR)
        c.post('/transactions/save',
               data={'worker_id': str(WID), 'txn_type': 'advance',
                     'amount': '5000', 'date': FAR.isoformat()},
               follow_redirects=True)
        check('the browser route refuses it too', txn_rows(FAR), before)
        check('neither route wrote a future-dated rupee', txn_rows(FAR), 0)
        check('and between them they wrote only the two real days',
              txn_rows(), 2)

    print('\n--- the sentence was already translated, and is reused ---')
    en = ('That date is in the future. Record the money on the day it '
          'actually changed hands.')
    hi = i18n.translate_flash(en, 'hi')
    check('one Hindi sentence covers all three routes', hi != en, True)
    check('and no English is left in it',
          bool(re.search(r'[A-Za-z]', hi)), False)
finally:
    scrub()
    with app.app_context():
        left = db.session.execute(text(
            "select count(*) from workers where full_name like :p"),
            {'p': MARK + '%'}).scalar()
        orph = db.session.execute(text(
            'select count(*) from worker_transactions t where not exists '
            '(select 1 from workers w where w.id = t.worker_id)')).scalar()
    print('\ncleanup: %s workers left, %s orphan transactions' % (left, orph))
    if left or orph:
        fails.append(('left debris behind', (left, orph), (0, 0)))

print('\n%d check(s) failed' % len(fails))
for f in fails:
    print('  %s: got %r want %r' % f)
sys.exit(1 if fails else 0)
