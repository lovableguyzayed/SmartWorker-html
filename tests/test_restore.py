"""The backup zip goes back in, and every rupee is where it was.

The backup could be taken and not loaded: with the database gone, the owner
held a zip of spreadsheets and had to type a year back in by hand.

Two databases, both made here and thrown away. The first is a business with a
bit of everything in it. The second is a new one that already belongs to
somebody else, so that the numbers of the rows cannot be the same. What the
app works out from the second has to be what it worked out from the first.
"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from datetime import date, datetime, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
PART = sys.argv[1] if len(sys.argv) > 1 else None
WORK = sys.argv[2] if PART else tempfile.mkdtemp()

if not PART:
    # One process, one database: the address is read once, at import.
    for part in ('old', 'new'):
        env = dict(os.environ, DATABASE_URL='sqlite:///' + os.path.join(WORK, part + '.db'),
                   SESSION_SECRET='test', ADMIN_DEFAULT_PASSWORD='seed-pass-123',
                   TMPDIR=WORK)
        env.pop('SMS_PROVIDER', None)
        code = subprocess.run([sys.executable, os.path.abspath(__file__), part, WORK],
                              env=env, cwd=ROOT).returncode
        if code:
            sys.exit(code)
    print('ALL PASS')
    sys.exit(0)

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import ledger  # noqa: E402
import models as m  # noqa: E402
import restore  # noqa: E402
import routes as R  # noqa: E402
import terms  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import today_ist  # noqa: E402

logging.disable(logging.ERROR)
app.config['WTF_CSRF_ENABLED'] = False
OWNER, OTHER = '9811100301', '9811100302'
TODAY = today_ist()
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-60s %s' % (label, repr(got)[:28]))
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


def done():
    if fails:
        print('%d FAILED: %s' % (len(fails), ', '.join(fails)))
    sys.exit(1 if fails else 0)


def signed_in(mobile, password):
    client = app.test_client()
    client.post('/login', data={'username': mobile, 'password': password})
    with client.session_transaction() as s:
        s['lang'] = 'en'
    return client


def figures(account):
    """What the app says about each worker, by his employee code."""
    out = {}
    with app.test_request_context('/'):
        R.g.account_id = account
        for w in m.Worker.query.order_by(m.Worker.worker_id).all():
            for mode in ledger.ALLOCATION_MODES:
                s = R.worker_ledger(w, allocation=mode)
                out['%s %s' % (w.worker_id, mode)] = [
                    s['earned'], s['drawn'], s['settled'], s['outstanding'],
                    [[r['label'], r['opening'], r['earned'], r['drawn'], r['settled'],
                      r['closing']] for r in s['rows']]]
            now = w.current_assignment
            out[w.worker_id + ' where'] = [now and now.site and now.site.name,
                                           now and now.project and now.project.name,
                                           now and now.task and now.task.name]
        out['policy'] = [R.resolve_salary_policy(w)
                         for w in m.Worker.query.order_by(m.Worker.worker_id)]
    return json.loads(json.dumps(out, default=str))


if PART == 'old':
    with app.app_context():
        owner = R.create_owner('Zz Malik', OWNER, 'Zz Crusher', None, 'malik12345')
        ACC = owner.account_id

        def put(model, **k):
            row = model(account_id=ACC, **k)
            db.session.add(row)
            db.session.flush()
            return row

        put(m.CompanySetting, name='Zz Crusher, "Bada" Unit', phone=OWNER,
            dues_allocation='oldest_first', logo='data:image/png;base64,' + 'A' * 200000)
        put(m.Department, name='Civil')
        site = put(m.Site, name='Zz Khadan')
        project = put(m.Project, name='Zz Sadak', site_id=site.id, penalty_type='fixed',
                      penalty_value=100, deadline=TODAY - timedelta(days=3))
        task = put(m.WorkTask, name='Zz Todai', project_id=project.id)
        put(m.SalaryPolicy, basis_days=26, salary_basis='fixed', rounding='nearest')
        put(m.StatutoryDeduction, name='ESI', percent=0.75, ceiling=21000,
            ceiling_mode='eligibility', enabled=True)
        put(m.MinimumWage, category='helper', daily_amount=450)
        start = (TODAY.replace(day=1) - timedelta(days=62)).replace(day=1)
        put(m.ClosureDay, date=start + timedelta(days=9), reason='Diwali', type='holiday',
            scope='site', site_id=site.id)
        munshi = m.User(username='zzmunshi', email='zzmunshi@x.test', phone='9811100303',
                        full_name='Zz Munshi', role='attendance', account_id=ACC,
                        assigned_site_ids=str(site.id), created_by=owner.id)
        munshi.set_password('munshi12345')
        db.session.add(munshi)
        db.session.flush()

        kinds = [('daily', dict(daily_rate=500, start_time=time(9), end_time=time(18),
                                overtime_rate=70, break_duration=None)),
                 ('monthly', dict(monthly_salary=18000)),
                 ('hourly', dict(hourly_rate=62.5, start_time=time(9), end_time=time(18))),
                 ('project', dict(project_rate=50000)),
                 ('daily', dict(daily_rate=433.33, account_from=start + timedelta(days=5),
                                opening_balance=2000.5))]
        people = []
        for i, (pay, extra) in enumerate(kinds):
            w = put(m.Worker, worker_id='ZZ%03d' % i, full_name='रमेश, "%d"\nकुमार' % i,
                    phone='98111004%02d' % i, position='helper', department='Civil',
                    employee_type='Daily Wage', pay_type=pay, join_date=start,
                    status='inactive' if i == 2 else 'active', aadhaar_number='4321',
                    bank_account_number='00123456789', bank_ifsc='SBIN0001234', **extra)
            w.break_duration = extra.get('break_duration', 60)
            people.append(w)
            put(m.ProjectAssignment, worker_id=w.id, project_id=project.id, site_id=site.id,
                task_id=task.id, start_date=start, created_by=owner.id)
            day, n = start, 0
            while day <= TODAY:
                status = ('present', 'present', 'late', 'present', 'absent', 'leave')[n % 6]
                came = status in ('present', 'late')
                put(m.AttendanceRecord, worker_id=w.id, date=day, status=status,
                    check_in_time=datetime.combine(day, time(9, 40)) if came else None,
                    check_out_time=datetime.combine(day, time(18, 5)) if came else None,
                    overtime_minutes=45 if n % 9 == 0 else 0, site_id=site.id,
                    marked_by=munshi.id if n % 2 else owner.id)
                day, n = day + timedelta(days=1), n + 1
            put(m.WorkerTransaction, worker_id=w.id, txn_type='advance', amount=1500.25,
                date=start + timedelta(days=12), created_by=owner.id, payment_mode='upi',
                reference_no='000123', description='पेशगी')
            put(m.WorkerTransaction, worker_id=w.id, txn_type='wage_payment', amount=4000,
                date=start + timedelta(days=40), created_by=munshi.id)
            put(m.WorkerTransaction, worker_id=w.id, txn_type='bonus', amount=999,
                date=start + timedelta(days=41), status='cancelled')
            put(m.LeaveAdjustment, worker_id=w.id, days=2, effective_date=start)
            # Another rate until the twentieth day: the figures below need it.
            put(m.WorkerTerms, worker_id=w.id, until=start + timedelta(days=19), created_by=owner.id,
                terms=json.dumps(dict(terms.of(w), daily_rate=450, monthly_salary=12000)))
            put(m.WorkerModification, worker_id=w.id, mod_type='salary_change',
                field_name='daily_rate', old_value='450', new_value='500',
                effective_date=start + timedelta(days=20), created_by=owner.id)
        put(m.SalaryPolicy, worker_id=people[1].id, basis_days=30, salary_basis='calendar',
            absence_deduction_enabled=True)
        put(m.SalaryPolicyAudit, worker_id=people[1].id, field='basis_days', old_value='26',
            new_value='30', changed_by=owner.id)
        # An audit line of a worker who was deleted since.
        put(m.SalaryPolicyAudit, worker_id=99999, field='basis_days', new_value='30')
        put(m.PayrollRecord, worker_id=people[0].id, month=start.month, year=start.year,
            total_days=30, present_days=20, gross_pay=10000, net_pay=8500, status='partial',
            paid_amount=6000, paid_on_account=1000, breakdown_json='{"a": [1, "दो"]}')
        put(m.Notification, title='Zz')
        mukadam = m.User(username='9811100400', email='9811100400@worker.invalid',
                         phone='9811100400', full_name='Zz Mukadam', role='worker',
                         account_id=ACC, worker_id=people[0].id, can_mark_attendance=True,
                         assigned_worker_ids='%d,%d' % (people[1].id, people[3].id))
        mukadam.set_password('mukadam12345')
        db.session.add(mukadam)
        db.session.commit()

    print('A business with something in it')
    client = signed_in(OWNER, 'malik12345')
    got = client.get('/settings/backup')
    check('the backup is a zip', got.headers.get('Content-Type'), 'application/zip')
    with open(os.path.join(WORK, 'b.zip'), 'wb') as fh:
        fh.write(got.data)
    with open(os.path.join(WORK, 'old.json'), 'w') as fh:
        json.dump(figures(ACC), fh)

    print('It cannot be loaded over a business that is running')
    page = client.get('/settings/restore').get_data(as_text=True)
    check('the screen says why', 'already has 5 workers' in page, True)
    check('and has nowhere to put a file', 'type="file"' in page, False)
    for data in ({'backup': (io.BytesIO(got.data), 'b.zip')}, {'action': 'load'}):
        client.post('/settings/restore', data=data)
    with app.app_context():
        check('and refuses one sent anyway', m.Worker.query.count(), 5)

    print('Every table is in the backup, and every number that points somewhere is known')
    inside = {model for _, model in R.BACKUP_TABLES}
    check('tables not backed up', sorted(
        x.class_.__name__ for x in db.Model.registry.mappers if x.class_ not in inside), ['SentOnce'])
    unknown = []
    for model in inside:
        t = model.__table__
        for c in t.columns:
            if (c.name.endswith(('_id', '_by')) and isinstance(c.type, db.Integer)
                    and c.name != 'account_id' and not restore.refers_to(t.name, c.name)):
                unknown.append(t.name + '.' + c.name)
            if c.name.endswith('_ids') and c.name not in restore.LISTS:
                unknown.append(t.name + '.' + c.name)
    check('numbers nobody told restore.py about', unknown, [])
    done()


# --- the new database -------------------------------------------------------
with open(os.path.join(WORK, 'b.zip'), 'rb') as fh:
    ZIP = fh.read()
with open(os.path.join(WORK, 'old.json')) as fh:
    OLD = json.load(fh)
with app.app_context():
    THEIRS = R.create_owner('Zz Paraya', OTHER, 'Zz2', None, 'paraya12345').account_id
    for i in range(7):
        s = m.Site(account_id=THEIRS, name='Paraya %d' % i)
        w = m.Worker(account_id=THEIRS, worker_id='ZZ%03d' % i, full_name='Paraya', position='x',
                     phone='9000000000', department='x', employee_type='x', join_date=TODAY,
                     pay_type='daily', daily_rate=1, status='active')
        db.session.add_all([s, w])
    db.session.commit()
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz naya', None, 'naya12345').account_id
    ME = R.user_by_mobile(OWNER).id


def workers(account=None):
    with app.app_context():
        return m.Worker.query.filter_by(account_id=account or ACC).count()


def send(client, data=None, **form):
    if data is not None:
        form['backup'] = (io.BytesIO(data), 'b.zip')
    return client.post('/settings/restore', data=form, follow_redirects=True).get_data(as_text=True)


def rewritten(change):
    """The backup with some of its files changed."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(ZIP)) as src, zipfile.ZipFile(out, 'w') as dst:
        for name in src.namelist():
            text = change(name, src.read(name).decode())
            if text is not None:
                dst.writestr(name, text)
    return out.getvalue()


client = signed_in(OWNER, 'naya12345')
print('Files that must not go in')
WRONG, BROKEN = 'This is not a SmartWorker backup', 'This backup is damaged'
photo = io.BytesIO()
with zipfile.ZipFile(photo, 'w') as z:
    z.writestr('photo.jpg', 'x')
check('no file', 'Choose the backup file first' in send(client, b''), True)
check('not a zip', WRONG in send(client, b'hello'), True)
check('some other zip', WRONG in send(client, photo.getvalue()), True)
check('half a zip', WRONG in send(client, ZIP[:len(ZIP) // 2]), True)
check('one without attendance', WRONG in send(client, rewritten(
    lambda n, t: None if n == 'attendance.csv' else t)), True)
check('dates rewritten by a spreadsheet', BROKEN in send(client, rewritten(
    lambda n, t: re.sub(r'(\d{4})-(\d\d)-(\d\d)', r'\3/\2/\1', t) if n == 'attendance.csv' else t)), True)
check('an amount that is not a number', BROKEN in send(client, rewritten(
    lambda n, t: t.replace('1500.25', 'nan') if n == 'transactions.csv' else t)), True)
check('nothing was written by any of them', workers(), 0)

print('It asks first')
page = send(client, ZIP)
check('it says how many workers', 'Is this the right backup?' in page and '>5<' in page, True)
check('and the last day in it', TODAY.strftime('%Y') in page, True)
check('still nothing written', workers(), 0)
kept = os.path.join(WORK, 'smartworker-restore')
check('the file waits', len(os.listdir(kept)), 1)
send(client, action='cancel')
check('No: the file is gone', os.listdir(kept), [])
check('Yes with no file waiting', 'Choose the backup file again' in send(client, action='load'), True)

print('A fault half way leaves nothing')
send(client, ZIP)
real = restore.insert
calls = []


def failing(table):
    calls.append(table)
    if len(calls) > 6:
        raise R.SQLAlchemyError('gone')
    return real(table)


restore.insert = failing
page = send(client, action='load')
restore.insert = real
check('it says nothing was loaded', BROKEN in page, True)
with app.app_context():
    check('no worker, site or login stayed', [
        workers(), m.Site.query.filter_by(account_id=ACC).count(),
        m.User.query.filter_by(account_id=ACC).count()], [0, 0, 1])

print('Yes')
send(client, ZIP)
page = send(client, action='load')
check('it says what came back', 'Backup loaded: 5 workers' in page, True)
check('and whose passwords to set', 'Zz Munshi' in page and 'Zz Mukadam' in page, True)
check('and what was left out', '1 entries were left out' in page, True)
check('the file does not stay on the server', os.listdir(kept), [])
new = figures(ACC)
check('workers', workers(), 5)
check('every worker, every month, every rupee', new == OLD, True)
if new != OLD:
    for k in OLD:
        if new.get(k) != OLD[k]:
            print('   ', k, OLD[k], '->', new.get(k))
check('there is money in those figures', OLD['ZZ000 month'][0] > 10000, True)

print('Nothing changed on the way')
again = client.get('/settings/backup').data


def plain(data, name):
    """The rows with the row numbers taken out; those are new."""
    import csv
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        rows = list(csv.DictReader(io.StringIO(z.read(name).decode(), newline='')))
    for r in rows:
        for c in list(r):
            if c in ('id', 'account_id') or c.endswith(('_by', '_ids')) or (
                    c.endswith('_id') and name != 'workers.csv'):
                r[c] = bool(r[c])
    return sorted(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in rows)


for name in sorted(zipfile.ZipFile(io.BytesIO(ZIP)).namelist()):
    # The workspace keeps the day it was really made; logins are looked at below.
    if name in ('README.txt', 'logins.csv', 'workspace.csv'):
        continue
    before, after = plain(ZIP, name), plain(again, name)
    if name == 'salary_policy_changes.csv':
        before = [r for r in before if '"old_value": "26"' in r]
    check(name, after == before, True)
    if after != before:
        for a, b in zip(before, after):
            if a != b:
                print('   ', a[:600], '\n   ', b[:600])
                break

print('Who is who')
with app.app_context():
    check('the business has its name back', db.session.get(m.Account, ACC).name, 'Zz Crusher')
    munshi = m.User.query.filter_by(username='zzmunshi').one()
    mukadam = m.User.query.filter_by(username='9811100400').one()
    by_code = {w.worker_id: w for w in m.Worker.query.filter_by(account_id=ACC)}
    site = m.Site.query.filter_by(account_id=ACC).one()
    check('the munshi has his site', munshi.site_id_list, [site.id])
    check('the mukadam is his own worker', mukadam.worker_id, by_code['ZZ000'].id)
    check('and has his team', mukadam.worker_id_list, [by_code['ZZ001'].id, by_code['ZZ003'].id])
    check('the munshi was made by the owner', munshi.created_by, ME)
    check('attendance says who marked it', {
        r.marked_by for r in m.AttendanceRecord.query.filter_by(account_id=ACC)}, {ME, munshi.id})
    check('no passwords came', [munshi.password_hash, mukadam.password_hash], [None, None])
    check('the owner is not there twice', m.User.query.filter_by(phone=OWNER).count(), 1)
    check('all of it is in this workspace', {
        r.account_id for r in m.AttendanceRecord.query.all()}, {ACC})
signed_out = app.test_client().get('/api/session').get_json().get('user')
for who in ('zzmunshi', '9811100400'):
    c = app.test_client()
    c.post('/login', data={'username': who, 'password': ''})
    check('%s cannot get in without a password' % who,
          c.get('/api/session').get_json().get('user'), signed_out)
check('the owner still can', signed_in(OWNER, 'naya12345').get('/dashboard').status_code, 200)

print('One worker is enough to refuse')
with app.app_context():
    fourth = R.create_owner('Zz Chautha', '9811100310', 'Zz4', None, 'chautha12345').account_id
c = signed_in('9811100310', 'chautha12345')
send(c, ZIP)
with app.app_context():
    db.session.add(m.Worker(account_id=fourth, worker_id='APNA1', full_name='Apna', position='x',
                            phone='9000000000', department='x', employee_type='x', join_date=TODAY,
                            pay_type='daily', daily_rate=1, status='inactive'))
    db.session.commit()
page = send(c, action='load')
check('one added after the file was shown', workers(fourth), 1)
check('and it says so', 'already has workers, so nothing was loaded' in page, True)

print('Other people')
check('the other business still has its own', workers(THEIRS), 7)
client.post('/settings/restore', data={'backup': (io.BytesIO(ZIP), 'b.zip')})
client.post('/settings/restore', data={'action': 'load'})
check('a second time does nothing', workers(), 5)
other = signed_in(OTHER, 'paraya12345')
with app.app_context():
    m.Worker.query.filter_by(account_id=THEIRS).delete()
    db.session.commit()
send(other, ZIP)
page = send(other, action='load')
check('logins already in use are not taken', 'These logins were not made' in page, True)
with app.app_context():
    check('and stay where they were', m.User.query.filter_by(username='zzmunshi').one().account_id, ACC)

print('A backup from before some columns existed')
gone = {'workers.csv': ('account_from', 'opening_balance'), 'payroll.csv': ('paid_on_account',),
        'logins.csv': ('can_mark_attendance',)}


def older(name, text):
    if name not in gone:
        return None if name == 'minimum_wages.csv' else text
    import csv
    rows = list(csv.reader(io.StringIO(text, newline='')))
    keep = [i for i, h in enumerate(rows[0]) if h not in gone[name]]
    out = io.StringIO(newline='')
    csv.writer(out, lineterminator='\n').writerows([[r[i] for i in keep] for r in rows])
    return out.getvalue()


with app.app_context():
    third = R.create_owner('Zz Teesra', '9811100309', 'Zz3', None, 'teesra12345').account_id
c = signed_in('9811100309', 'teesra12345')
send(c, rewritten(older))
send(c, action='load')
check('goes in as well', workers(third), 5)
done()
