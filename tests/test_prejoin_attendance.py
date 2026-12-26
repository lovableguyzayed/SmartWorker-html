"""A man who starts next month was on the gate list today, and got paid.

Hiring somebody in December to start on the 1st is ordinary, and a joining
date in the future is accepted on purpose. What was not ordinary is that
every browser path then treated him as staff from the day he was typed in:

    the gate screen /attendance          listed him
    /mark_attendance, one man            marked him
    /mark_attendance, "mark all"         marked him
    /api/mark_attendance, the phone      REFUSED him

The phone was right. The rule lived inside _visible_active_workers, whose
own docstring calls it the "single enforcement point ... so every caller
inherits", and the two screens that actually mark attendance did not call
it. So the browser and the phone disagreed about the same man on the same
day.

Then the money. Measured on a daily man at Rs 600 hired on 7 December to
start 1 January, marked present for the first seven days of December:

    december payroll screen     gross Rs 4,200    net Rs 4,200
    his own account             Rs 0, and no months at all
    the dues screen             does not list him

All of Rs 4,200 payable on the screen an employer pays from, and invisible
on the two screens that say what is owed -- because a statement spans the
joining month onwards and December is before it. The same unreconcilable
shape as money dated in the future, reached from the attendance side.

Two fixes, because one does not cover the other:
  * employed_on() is now applied by the gate screen and both mark paths, so
    the day cannot be recorded (the cause).
  * calculate_pay_summary() drops records before the joining date, so a day
    that is already recorded cannot be paid (the money). Needed separately:
    a joining date can be edited to a LATER date after days were marked,
    which leaves rows nobody goes back to delete.

Every check here has a negative twin on a worker who HAS joined, because a
filter that excludes everybody would pass every positive check.

Run from the project root:  python3 tests/test_prejoin_attendance.py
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

MARK = 'ZZJoin'
ACCOUNT = None
FUTURE_ID = None
NOW_ID = None
TODAY = routes.today_ist()
# Far enough ahead that his joining month is after this one, so the ledger
# span half of the bug is exercised and not just the day comparison.
STARTS = TODAY + datetime.timedelta(days=40)
JOINED = TODAY.replace(day=1)
BULK_DAY = None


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
        # "Mark all present" walks the WHOLE roster, not this test's two
        # workers, so it writes a row for every fixture worker on the day it
        # is given. BULK_DAY is chosen below precisely because it had none,
        # which makes "delete every row on that day" exact.
        if BULK_DAY is not None:
            db.session.execute(text(
                'delete from attendance_records where date = :d'),
                {'d': BULK_DAY.isoformat()})
        db.session.commit()


with app.app_context():
    # A day this month, on or after the 1st and not in the future, that has
    # no attendance at all. Asserted empty below rather than assumed.
    for day in range(1, TODAY.day + 1):
        cand = TODAY.replace(day=day)
        n = db.session.execute(text(
            'select count(*) from attendance_records where date = :d'),
            {'d': cand.isoformat()}).scalar()
        if not n:
            BULK_DAY = cand
            break

scrub()

if BULK_DAY is None:
    print('BLOCKED: every day of this month already has attendance, so the '
          'bulk check cannot be cleaned up exactly. Not run.')
    sys.exit(2)

with app.app_context():
    admin = m.User.query.filter_by(role='admin').first()
    ACCOUNT = admin.account_id
    future = m.Worker(account_id=ACCOUNT, worker_id='ZZJN1',
                      full_name=MARK + ' AAGE', phone='9000005111',
                      position='Helper', department='Civil',
                      employee_type='permanent', join_date=STARTS,
                      pay_type='daily', daily_rate=600, status='active')
    now = m.Worker(account_id=ACCOUNT, worker_id='ZZJN2',
                   full_name=MARK + ' ABHI', phone='9000005222',
                   position='Helper', department='Civil',
                   employee_type='permanent', join_date=JOINED,
                   pay_type='daily', daily_rate=600, status='active')
    db.session.add_all([future, now])
    db.session.commit()
    FUTURE_ID, NOW_ID = future.id, now.id
    check('the bulk day really is empty', db.session.execute(text(
        'select count(*) from attendance_records where date = :d'),
        {'d': BULK_DAY.isoformat()}).scalar(), 0)

print('AAGE starts %s, ABHI joined %s, today is %s'
      % (STARTS, JOINED, TODAY))


def rows_for(wid, on=None):
    with app.app_context():
        q = m.AttendanceRecord.query.filter_by(worker_id=wid)
        if on is not None:
            q = q.filter_by(date=on)
        return q.count()


try:
    with app.test_client() as c:
        c.post('/login', data={'username': 'demo@acme.test',
                               'password': 'demo12345'})

        print('\n--- the gate screen ---')
        body = c.get('/attendance').get_data(as_text=True)
        check('a man who starts next month is not on it',
              MARK + ' AAGE' in body, False)
        check('and the man who has joined still is',
              MARK + ' ABHI' in body, True)

        print('\n--- marking one man ---')
        r = c.post('/mark_attendance',
                   data={'worker_id': str(FUTURE_ID),
                         'date': TODAY.isoformat(), 'status': 'present'},
                   follow_redirects=True)
        check('refused for the man who has not started', rows_for(FUTURE_ID), 0)
        said = r.get_data(as_text=True)
        check('and it says why, naming the date he starts',
              ('joins on' in said and 'cannot be marked before' in said)
              or 'को काम पर आएँगे' in said, True)
        r = c.post('/mark_attendance',
                   data={'worker_id': str(NOW_ID),
                         'date': TODAY.isoformat(), 'status': 'present'},
                   follow_redirects=True)
        check('still works for the man who has joined',
              rows_for(NOW_ID, TODAY), 1)

        print('\n--- "mark all present", which is the one a mukadam taps ---')
        r = c.post('/mark_attendance',
                   data={'bulk_action': '1', 'date': BULK_DAY.isoformat(),
                         'status': 'present'}, follow_redirects=True)
        check('skips the man who has not started',
              rows_for(FUTURE_ID, BULK_DAY), 0)
        check('and still marks the man who has joined',
              rows_for(NOW_ID, BULK_DAY), 1)

        print('\n--- the phone api, which was right all along ---')
        c.post('/api/mark_attendance',
               json={'worker_id': FUTURE_ID, 'date': TODAY.isoformat(),
                     'status': 'present'})
        check('refuses him too, as it did before', rows_for(FUTURE_ID), 0)

    print('\n--- the money, on days that are already recorded ---')
    # A joining date edited to a LATER date leaves rows behind. Written
    # straight to the table because the routes now refuse to create them,
    # which is the whole point of fixing both halves.
    with app.app_context():
        for d in range(1, 8):
            db.session.add(m.AttendanceRecord(
                account_id=ACCOUNT, worker_id=FUTURE_ID,
                date=TODAY.replace(day=1) + datetime.timedelta(days=d - 1),
                status='present'))
        db.session.commit()
    check('seven pre-joining days exist on him', rows_for(FUTURE_ID), 7)

    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            rows, _t, _s = routes._build_payroll_rows(TODAY.month, TODAY.year)

            hit = [x for x in rows if x['worker'].id == FUTURE_ID]
            check('he is on the payroll screen', bool(hit), True)
            if hit:
                check('but not a rupee of it is his', hit[0]['gross_pay'], 0.0)
                check('and his net is nothing too', hit[0]['net_pay'], 0.0)

            twin = [x for x in rows if x['worker'].id == NOW_ID]
            check('the man who has joined is still on it', bool(twin), True)
            if twin:
                # Two days: today and the bulk day. Rs 600 each.
                check('and still paid for every day he worked',
                      twin[0]['gross_pay'], 1200.0)

            st = routes.worker_ledger(db.session.get(m.Worker, FUTURE_ID))
            check('his account shows nothing earned', st['earned'], 0.0)
            check('and nothing owed', st['outstanding'], 0.0)
            check('the screen and the account now agree',
                  (hit[0]['net_pay'] if hit else None), st['earned'])

            twin_st = routes.worker_ledger(db.session.get(m.Worker, NOW_ID))
            check('the joined man is owed what he earned',
                  twin_st['outstanding'], 1200.0)

    print('\n--- the sentence in Hindi ---')
    en = ('%s AAGE joins on %s. Attendance cannot be marked before someone '
          'starts.' % (MARK, STARTS.strftime('%d %B %Y')))
    hi = i18n.translate_flash(en, 'hi')
    check('it is translated', hi != en, True)
    check('no English month is left stranded in it',
          STARTS.strftime('%B') in hi, False)
    check('and his name is not rewritten', MARK + ' AAGE' in hi, True)
finally:
    scrub()
    with app.app_context():
        left = db.session.execute(text(
            "select count(*) from workers where full_name like :p"),
            {'p': MARK + '%'}).scalar()
        on_bulk = db.session.execute(text(
            'select count(*) from attendance_records where date = :d'),
            {'d': BULK_DAY.isoformat()}).scalar()
        orph = db.session.execute(text(
            'select count(*) from attendance_records a where not exists '
            '(select 1 from workers w where w.id = a.worker_id)')).scalar()
    print('\ncleanup: %s workers left, %s rows on the bulk day, %s orphans'
          % (left, on_bulk, orph))
    if left or on_bulk or orph:
        fails.append(('left debris behind',
                      (left, on_bulk, orph), (0, 0, 0)))

print('\n%d check(s) failed' % len(fails))
for f in fails:
    print('  %s: got %r want %r' % f)
sys.exit(1 if fails else 0)
