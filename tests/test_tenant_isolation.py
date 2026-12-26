"""Can one customer reach another customer's workers, wages and money?

This is the question that decides whether the app can be sold to more than
one business, and until now nothing tested it. Eighty-eight test files and
not one of them tried to reach another account's data.

The isolation is enforced in the application layer, not by the database.
tenancy.py's own docstring says why: the app connects to Postgres as the
table owner, which BYPASSES Supabase Row Level Security, so a SQLAlchemy
with_loader_criteria hook keyed on flask.g.account_id is the only thing
standing between two customers. One mistake in that hook, one route that
reaches past the ORM, and customer A reads customer B's wage register.

So this test is an attack, not a unit test. A worker is created under
account 2 with a Rs 31,000 salary and a Rs 7,777 advance on him, and then
every route that takes a worker id is called while logged in as account 1's
admin. Anything that answers 200 with his name or a figure, or changes him,
is a leak.

Reading the code is not enough, and proving it is not either: while writing
this, a plain db.session.get(Worker, id) inside the request context returned
None for the other account's worker. That is the hook working -- and it also
means the ORM cannot be used to read what the row really says. Ground truth
here comes from raw SQL, which is not filtered.

Every blocking check has a twin on account 1's OWN worker, because a test
that simply refused everything would pass the attack half and hide a broken
application.

Teeth, and where they stop. Five ways to break the isolation were tried:

    tenant_get_or_404 stripped of its account filter   caught
    tenant_get stripped of its account filter          caught
    the ORM hook disabled                              caught
    both layers at once                                caught -- and account
                                                       1 then read account
                                                       2's worker, http 200
    the fail-safe -1 changed to None                   NOT caught

The first two are caught only by the per-layer section below, and only
because it runs outside a request context. The first attempt put those
checks inside the test client's block and they passed for the wrong reason:
Flask's test client preserves its request context, so current_account_id()
answered 1 there rather than None, and the hook was still doing the work.

The fail-safe break is not caught and cannot be, which is worth stating
rather than papering over. That -1 is returned only while Flask-Login is
resolving the user, and tenancy.py's own comment explains why the value
cannot matter: "the only query in that window is the user lookup itself,
and ``users`` is never tenant-filtered". So -1 and None are
indistinguishable through every route today. The -1 stays correct as a
guard for a future change that makes some other query run in that window.

Run from the project root:  python3 tests/test_tenant_isolation.py
"""
import datetime
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)

from sqlalchemy import text

from app import app, db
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

MARK = 'ZZIso'
THEIRS = MARK + ' GUPTA'      # account 2's worker -- the victim
MINE = MARK + ' SHARMA'       # account 1's worker -- the twin
TODAY = routes.today_ist()
MY_ACCOUNT = None
THEIR_ACCOUNT = None
VICTIM = None
OWN = None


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
            db.session.execute(text(
                'delete from users where worker_id in (%s)'
                % ','.join(str(int(i)) for i in ids)))
            m.Worker.query.filter(m.Worker.id.in_(ids)).delete(
                synchronize_session=False)
        db.session.commit()


with app.app_context():
    admin = m.User.query.filter_by(username='demo').first()
    if admin is None:
        admin = m.User.query.filter_by(role='admin').first()
    MY_ACCOUNT = admin.account_id
    other = db.session.execute(text(
        'select id from accounts where id != :m order by id limit 1'),
        {'m': MY_ACCOUNT}).scalar()
    THEIR_ACCOUNT = other

if THEIR_ACCOUNT is None:
    print('BLOCKED: the fixture has only one account, so there is no second '
          'customer to isolate from. Not run.')
    sys.exit(2)

scrub()


def make(account_id, name, worker_id, salary):
    with app.app_context():
        w = m.Worker(account_id=account_id, worker_id=worker_id,
                     full_name=name, phone='90000' + worker_id[-5:],
                     position='Operator', department='Civil',
                     employee_type='permanent',
                     join_date=TODAY.replace(day=1)
                     - datetime.timedelta(days=40),
                     pay_type='monthly', monthly_salary=salary,
                     status='active')
        db.session.add(w)
        db.session.commit()
        wid = w.id
        db.session.add(m.WorkerTransaction(
            account_id=account_id, worker_id=wid, txn_type='advance',
            amount=7777, date=TODAY, description='peshgi'))
        for d in range(1, 6):
            db.session.add(m.AttendanceRecord(
                account_id=account_id, worker_id=wid,
                date=TODAY.replace(day=d), status='present'))
        db.session.commit()
        return wid


VICTIM = make(THEIR_ACCOUNT, THEIRS, 'ZZIS01', 31000)
OWN = make(MY_ACCOUNT, MINE, 'ZZIS02', 31000)

print('account %s has worker %d (%s)' % (THEIR_ACCOUNT, VICTIM, THEIRS))
print('account %s has worker %d (%s), and we log in as account %s'
      % (MY_ACCOUNT, OWN, MINE, MY_ACCOUNT))


def truth(wid):
    """What the row really says. Raw SQL: the ORM is filtered."""
    with app.app_context():
        row = db.session.execute(text(
            'select full_name, monthly_salary, status from workers '
            'where id = :i'), {'i': wid}).first()
        tx = db.session.execute(text(
            'select count(*) from worker_transactions where worker_id = :i'),
            {'i': wid}).scalar()
        at = db.session.execute(text(
            'select count(*) from attendance_records where worker_id = :i'),
            {'i': wid}).scalar()
    return row, tx, at


ID_ROUTES = [
    ('profile', '/worker/%d'),
    ('account page', '/worker/%d/account'),
    ('attendance calendar', '/worker_attendance/%d'),
    ('report', '/worker/%d/report'),
    ('payslip', '/payroll/slip/%d'),
    ('edit form', '/edit_worker/%d'),
    ('ID card', '/id_card/%d'),
    ('login powers', '/worker/%d/login/powers'),
    ('salary preview', '/api/salary-preview/%d'),
]

try:
    with app.test_client() as c:
        c.post('/login', data={'username': 'demo@acme.test',
                               'password': 'demo12345'})

        print('\n--- the other customer\'s worker, by id, on every screen ---')
        for label, pattern in ID_ROUTES:
            r = c.get(pattern % VICTIM)
            body = r.get_data(as_text=True)
            shown = (THEIRS in body) or ('31000' in body) or ('7777' in body)
            check('his %s is refused' % label, r.status_code, 404)
            if shown:
                fails.append(('his %s leaked a name or figure' % label,
                              True, False))

        print('\n--- the same screens for OUR OWN worker are NOT refused ---')
        # "Not 404" rather than "200", because tenant_get_or_404 runs first
        # and a route may then legitimately redirect for its own reasons:
        # /login/powers answers 302 with "create a login for this worker
        # first" when the worker has no login. That 302 is the proof -- the
        # other account's worker never gets that far, it gets 404.
        for label, pattern in ID_ROUTES:
            r = c.get(pattern % OWN)
            check('our %s is not refused (%s)' % (label, r.status_code),
                  r.status_code == 404, False)

        print('\n--- listing screens name ours and not theirs ---')
        for label, url in [
            ('workers list', '/workers'),
            ('attendance roster', '/attendance'),
            ('payroll', '/payroll'),
            ('transactions', '/transactions'),
        ]:
            body = c.get(url).get_data(as_text=True)
            check('%s: theirs absent' % label, THEIRS in body, False)
            check('%s: ours present' % label, MINE in body, True)

        print('\n--- the files an employer downloads ---')
        for label, url in [
            ('payroll csv', '/payroll/export.csv'),
            ('payroll xlsx', '/payroll/export.xlsx'),
            ('dues xlsx', '/dues/export.xlsx'),
            ('whole-database export', '/export_data.xlsx'),
        ]:
            raw = c.get(url).get_data()
            check('%s carries nothing of theirs' % label,
                  THEIRS.encode() in raw, False)

        print('\n--- eight attempts to CHANGE their worker ---')
        before, before_tx, before_at = truth(VICTIM)
        c.post('/worker/%d/modify' % VICTIM,
               data={'mod_type': 'bonus', 'amount': '5000',
                     'effective_date': TODAY.isoformat()},
               follow_redirects=True)
        c.post('/worker/%d/deactivate' % VICTIM, follow_redirects=True)
        c.post('/worker/%d/delete' % VICTIM, follow_redirects=True)
        c.post('/mark_attendance',
               data={'worker_id': str(VICTIM), 'date': TODAY.isoformat(),
                     'status': 'absent'}, follow_redirects=True)
        c.post('/api/attendance/transaction',
               data={'worker_id': str(VICTIM), 'date': TODAY.isoformat(),
                     'txn_type': 'advance', 'amount': '9999'})
        c.post('/transactions/save',
               data={'worker_id': str(VICTIM), 'txn_type': 'advance',
                     'amount': '9999', 'date': TODAY.isoformat()},
               follow_redirects=True)
        c.post('/api/bulk/workers',
               data={'action': 'delete', 'ids': str(VICTIM)})
        c.post('/api/bulk/workers',
               data={'action': 'deactivate', 'ids': str(VICTIM)})

        after, after_tx, after_at = truth(VICTIM)
        check('he still exists', after is not None, True)
        if after is not None:
            check('his name is untouched', after[0], THEIRS)
            check('his salary is untouched', after[1], 31000.0)
            check('his status is untouched', after[2], 'active')
        check('no money was added to him', after_tx, before_tx)
        check('no attendance was marked on him', after_at, before_at)

        print('\n--- but we can still change our OWN worker ---')
        own_before, own_tx, _own_at = truth(OWN)
        c.post('/worker/%d/modify' % OWN,
               data={'mod_type': 'bonus', 'amount': '5000',
                     'effective_date': TODAY.isoformat()},
               follow_redirects=True)
        own_after, own_tx_after, _a = truth(OWN)
        check('a bonus reaches our own worker', own_tx_after, own_tx + 1)
        c.post('/worker/%d/deactivate' % OWN, follow_redirects=True)
        own_after, _t, _a = truth(OWN)
        check('and deactivating ours works', own_after[2] != 'active', True)
    print('\n--- each layer on its own ---')
    # There are TWO layers, and that is worth knowing precisely, because
    # while proving this test had teeth each single-layer break passed:
    #
    #   tenant_get_or_404 stripped of its account filter   not caught
    #   tenant_get stripped of its account filter          not caught
    #   the ORM hook disabled                              caught
    #   BOTH at once                                       caught, and
    #     account 1 then read account 2's worker: http 200
    #
    # The load-bearing layer is the ORM hook in tenancy.py, which adds
    # the account to every SELECT on a tenant model. The explicit filter
    # in tenant_get/tenant_get_or_404 is a second layer that the hook
    # makes invisible -- which is exactly how a security layer rots
    # unnoticed.
    #
    # So the explicit layer is tested where the hook is NOT in play:
    # outside a request context current_account_id() returns None and
    # the hook adds no criteria, so a cross-account id is refused only
    # if the helper's own filter is still there.
    import tenancy as _t
    with app.app_context():
        check('outside a request, the hook adds no filter',
              _t.current_account_id(), None)
        check("so tenant_get's OWN filter is what refuses their worker",
              routes.tenant_get(m.Worker, VICTIM), None)
        refused = False
        try:
            routes.tenant_get_or_404(m.Worker, VICTIM)
        except Exception:
            refused = True
        check("and tenant_get_or_404's own filter refuses it too",
              refused, True)
finally:
    scrub()
    with app.app_context():
        left = db.session.execute(text(
            "select count(*) from workers where full_name like :p"),
            {'p': MARK + '%'}).scalar()
        orph = db.session.execute(text(
            'select count(*) from worker_transactions t where not exists '
            '(select 1 from workers w where w.id = t.worker_id)')).scalar()
        orpha = db.session.execute(text(
            'select count(*) from attendance_records a where not exists '
            '(select 1 from workers w where w.id = a.worker_id)')).scalar()
    print('\ncleanup: %s workers left, %s orphan txns, %s orphan attendance'
          % (left, orph, orpha))
    if left or orph or orpha:
        fails.append(('left debris behind', (left, orph, orpha), (0, 0, 0)))

print('\n%d check(s) failed' % len(fails))
for f in fails:
    print('  %s: got %r want %r' % f)
sys.exit(1 if fails else 0)
