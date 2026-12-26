"""Payroll for a month that has not happened, generated and marked paid.

A monthly man's pay is his salary minus the absences somebody marked. In a
month nobody has marked, that is the whole salary -- right for a month in
progress, fiction for a month that has not begun.

The payroll screen's year dropdown runs to next year, so on 7 December 2026
it offers 2027, and after December the next click is January. Measured on
that screen for January 2027:

    every monthly worker          his full salary (this one Rs 23,000)
    the roster's net total        Rs 1,24,000
    /payroll/save                 wrote a row for all eleven, no word said
    mark that row paid            settled_amount Rs 23,000
    his own account               never saw a rupee of it

A month nobody had worked a day of, frozen and settled. June 2027 behaved
the same, and so would any month up to 2099. The "nobody marked this
month" banner was there, which for a past month means go and mark it, and
for a future month is the wrong prompt entirely.

The rule is named month_has_started() and asked in three places, because
three places needed it: the screen, /payroll/save, and bulk's generate
action, which writes the same rows for a few selected workers. The last
bug of this kind came from a rule living inside one helper while the
callers that mattered never asked it.

The CURRENT month is allowed and must be -- wages are worked out before the
month ends -- so every check here has a current-month or past-month twin.

Run from the project root:  python3 tests/test_future_month_payroll.py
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

MARK = 'ZZMon'
TODAY = routes.today_ist()
NEXT = TODAY.replace(day=1) + datetime.timedelta(days=40)
FAR = TODAY.replace(day=1) + datetime.timedelta(days=200)
LAST = TODAY.replace(day=1) - datetime.timedelta(days=1)
WID = None
# Payroll rows that already exist for every month this test posts to.
PRE = {}
PERIODS = [(NEXT.month, NEXT.year), (FAR.month, FAR.year),
           (TODAY.month, TODAY.year), (12, 2099)]


def scrub():
    with app.app_context():
        ids = [r[0] for r in db.session.execute(text(
            "select id from workers where full_name like :p"),
            {'p': MARK + '%'}).all()]
        for table in ('worker_transactions', 'attendance_records',
                      'payroll_records', 'worker_modifications', 'worker_terms',
                      'leave_adjustments', 'project_assignments'):
            for wid in ids:
                db.session.execute(
                    text('delete from %s where worker_id = :i' % table),
                    {'i': wid})
        if ids:
            m.Worker.query.filter(m.Worker.id.in_(ids)).delete(
                synchronize_session=False)
        # Saving a month writes a row for the WHOLE roster, not just this
        # test's worker, so everything this test could have caused goes.
        for (mo, yr), keep in PRE.items():
            ids_keep = keep or [-1]
            db.session.execute(text(
                'delete from payroll_records where month = :m and year = :y '
                'and id not in (%s)'
                % ','.join(str(int(i)) for i in ids_keep)),
                {'m': mo, 'y': yr})
        db.session.commit()


with app.app_context():
    for mo, yr in PERIODS:
        PRE[(mo, yr)] = [r[0] for r in db.session.execute(text(
            'select id from payroll_records where month = :m and year = :y'),
            {'m': mo, 'y': yr}).all()]

scrub()

with app.app_context():
    admin = m.User.query.filter_by(role='admin').first()
    w = m.Worker(account_id=admin.account_id, worker_id='ZZMN1',
                 full_name=MARK + ' AADMI', phone='9000013111',
                 position='Operator', department='Civil',
                 employee_type='permanent',
                 join_date=TODAY.replace(day=1) - datetime.timedelta(days=60),
                 pay_type='monthly', monthly_salary=23000, status='active')
    db.session.add(w)
    db.session.commit()
    WID = w.id

print('today %s. next %s/%s, far %s/%s, last %s/%s'
      % (TODAY, NEXT.month, NEXT.year, FAR.month, FAR.year,
         LAST.month, LAST.year))


def rows_for(mo, yr, mine=True):
    with app.app_context():
        q = m.PayrollRecord.query.filter_by(month=mo, year=yr)
        if mine:
            q = q.filter_by(worker_id=WID)
        return q.count()


def heading(query):
    with app.test_client() as c:
        c.post('/login', data={'username': 'demo@acme.test',
                               'password': 'demo12345'})
        body = c.get('/payroll' + query).get_data(as_text=True)
    hit = re.findall(r'<option value="(\d+)"[^>]*selected', body)
    return hit


try:
    print('\n--- the rule itself ---')
    check('this month has started',
          routes.month_has_started(TODAY.month, TODAY.year), True)
    check('last month has started',
          routes.month_has_started(LAST.month, LAST.year), True)
    check('next month has not', routes.month_has_started(NEXT.month,
                                                         NEXT.year), False)
    check('nor has 2099', routes.month_has_started(12, 2099), False)
    check('and nonsense is not treated as started',
          routes.month_has_started('x', None), False)

    print('\n--- the screen lands on a month that exists ---')
    cur = [str(TODAY.month), str(TODAY.year)]
    check('next month clamps to this one',
          heading('?month=%d&year=%d' % (NEXT.month, NEXT.year)), cur)
    check('a far month too',
          heading('?month=%d&year=%d' % (FAR.month, FAR.year)), cur)
    check('and 2099', heading('?month=12&year=2099'), cur)

    print('\n--- but this month and last month are untouched ---')
    check('no arguments means this month', heading(''), cur)
    check('this month stays',
          heading('?month=%d&year=%d' % (TODAY.month, TODAY.year)), cur)
    check('last month opens',
          heading('?month=%d&year=%d' % (LAST.month, LAST.year)),
          [str(LAST.month), str(LAST.year)])

    with app.test_client() as c:
        c.post('/login', data={'username': 'demo@acme.test',
                               'password': 'demo12345'})

        print('\n--- saving a month that has not begun ---')
        for label, d in [('next month', NEXT), ('far month', FAR)]:
            r = c.post('/payroll/save',
                       data={'month': str(d.month), 'year': str(d.year)},
                       follow_redirects=True)
            said = r.get_data(as_text=True)
            check('%s writes nothing at all' % label,
                  rows_for(d.month, d.year, mine=False),
                  len(PRE[(d.month, d.year)]))
            check('and says why',
                  'has not started yet' in said
                  or 'अभी शुरू ही नहीं हुआ' in said, True)

        print('\n--- bulk generate cannot slip round it ---')
        r = c.post('/api/bulk/payroll',
                   data={'action': 'generate', 'ids': str(WID),
                         'month': str(NEXT.month), 'year': str(NEXT.year)})
        body = r.get_json() or {}
        texts = ' '.join(x.get('text', '')
                         for x in (body.get('messages') or []))
        check('it refuses too', body.get('success'), False)
        check('with the same sentence',
              'has not started yet' in texts
              or 'अभी शुरू ही नहीं हुआ' in texts, True)
        check('and wrote nothing', rows_for(NEXT.month, NEXT.year), 0)

        print('\n--- this month still generates, which is the point ---')
        r = c.post('/payroll/save',
                   data={'month': str(TODAY.month), 'year': str(TODAY.year)},
                   follow_redirects=True)
        check('his row for this month is written',
              rows_for(TODAY.month, TODAY.year), 1)
        with app.app_context():
            rec = m.PayrollRecord.query.filter_by(
                worker_id=WID, month=TODAY.month, year=TODAY.year).first()
            check('and it carries a figure', bool(rec and rec.net_pay
                                                  is not None), True)

        print('\n--- and bulk generate for this month still works ---')
        with app.app_context():
            db.session.execute(text(
                'delete from payroll_records where worker_id = :i'),
                {'i': WID})
            db.session.commit()
        r = c.post('/api/bulk/payroll',
                   data={'action': 'generate', 'ids': str(WID),
                         'month': str(TODAY.month), 'year': str(TODAY.year)})
        body = r.get_json() or {}
        check('it goes through', body.get('success'), True)
        check('and writes his row', rows_for(TODAY.month, TODAY.year), 1)

    print('\n--- the sentence in Hindi, in the right table ---')
    s = ('That month has not started yet. Payroll can only be generated '
         'once a month has begun.')
    check('it is in the flash table, where the flash and the JSON read it',
          s in i18n.FLASH_MESSAGES['hi'], True)
    check('and not in the interface table', s in i18n.TRANSLATIONS['hi'],
          False)
    check('and it carries no English',
          bool(re.search(r'[A-Za-z]', i18n.translate_flash(s, 'hi'))), False)
finally:
    scrub()
    with app.app_context():
        left = db.session.execute(text(
            "select count(*) from workers where full_name like :p"),
            {'p': MARK + '%'}).scalar()
        after = {}
        for key in PRE:
            after[key] = db.session.execute(text(
                'select count(*) from payroll_records where month = :m '
                'and year = :y'), {'m': key[0], 'y': key[1]}).scalar()
        orph = db.session.execute(text(
            'select count(*) from payroll_records p where not exists '
            '(select 1 from workers w where w.id = p.worker_id)')).scalar()
    want = {k: len(v) for k, v in PRE.items()}
    print('\ncleanup: %s workers left, payroll rows %s (was %s), orphans %s'
          % (left, after, want, orph))
    if left or after != want or orph:
        fails.append(('left debris behind', (left, after, orph),
                      (0, want, 0)))

print('\n%d check(s) failed' % len(fails))
for f in fails:
    print('  %s: got %r want %r' % f)
sys.exit(1 if fails else 0)
