"""An owner can delete the business, all of it, and nobody else's.

Google Play asks for it. What it destroys is every wage record a business has,
so most of this file is about when it must not happen: not on a wrong password,
not on a slip, not by the munshi, not by halves, and never next door.

Databases of its own, made here and thrown away. Give an empty Postgres in
TEST_DATABASE_URL to run it there: only Postgres refuses to delete a row that
another still points at.
"""
import json
import os
import re
import sys
import tempfile
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = (os.environ.get('TEST_DATABASE_URL')
                              or 'sqlite:///' + os.path.join(tmp, 't.db'))
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
for name in ('SMS_PROVIDER', 'PUBLISHER_NAME', 'PUBLISHER_EMAIL', 'PUBLISHER_ADDRESS'):
    os.environ.pop(name, None)

import main  # noqa: F401
import bulk  # noqa: F401
import account_delete
import authguard
import models as m
import routes as R
import storage
import supabase_auth
from app import app, db
from timeutil import today_ist

app.config['WTF_CSRF_ENABLED'] = False
app.static_folder = tmp
TODAY = today_ist()
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-62s %s' % (label, repr(got)[:28]))
    else:
        fails.append(label)
        print('  FAIL %-62s got=%r want=%r' % (label, got, want))


def business(mobile, tag, uid=None):
    """One of every kind of row a business can have."""
    with app.app_context():
        owner = R.create_owner('Zz ' + tag, mobile, 'Zz ' + tag, None, 'malik12345')
        acc = owner.account_id
        owner.supabase_uid = uid

        def put(model, **k):
            row = model(account_id=acc, **k)
            db.session.add(row)
            db.session.flush()
            return row

        put(m.CompanySetting, name='Zz ' + tag)
        put(m.Department, name='Civil')
        site = put(m.Site, name='S')
        project = put(m.Project, name='P', site_id=site.id)
        task = put(m.WorkTask, name='T', project_id=project.id)
        w = put(m.Worker, worker_id='ZZ1', full_name='Zz ' + tag + ' Mazdoor', phone='9000000000',
                position='x', department='Civil', employee_type='Daily Wage', pay_type='daily',
                daily_rate=500, join_date=TODAY - timedelta(days=40), status='active',
                profile_image='/static/uploads/workers/%s.jpg' % tag)
        put(m.ProjectAssignment, worker_id=w.id, project_id=project.id, site_id=site.id,
            task_id=task.id, start_date=TODAY)
        for d in range(5):
            put(m.AttendanceRecord, worker_id=w.id, date=TODAY - timedelta(days=d), status='present')
        put(m.WorkerTransaction, worker_id=w.id, txn_type='advance', amount=100, date=TODAY)
        put(m.PayrollRecord, worker_id=w.id, month=1, year=2026, total_days=1, present_days=1,
            gross_pay=1, net_pay=1)
        put(m.LeaveAdjustment, worker_id=w.id, days=1)
        put(m.WorkerTerms, worker_id=w.id, until=TODAY, terms='{}')
        put(m.WorkerModification, worker_id=w.id, mod_type='other')
        put(m.ClosureDay, date=TODAY, reason='x', type='holiday', site_id=site.id)
        put(m.SalaryPolicy, worker_id=w.id)
        put(m.SalaryPolicyAudit, worker_id=w.id, field='x')
        put(m.StatutoryDeduction, name='ESI')
        put(m.MinimumWage, category='x')
        put(m.Notification, title='x')
        put(m.SentOnce, ref='r-' + tag)
        for role, extra in (('attendance', {}), ('worker', {'worker_id': w.id}), ('manager', {})):
            u = put(m.User, username='zz%s%s' % (tag, role), email='%s%s@x.test' % (tag, role),
                    full_name=role, role=role, **extra)
            u.set_password('staff12345')
        db.session.commit()
        os.makedirs(os.path.join(tmp, 'uploads', 'workers'), exist_ok=True)
        open(os.path.join(tmp, 'uploads', 'workers', tag + '.jpg'), 'w').close()
        return acc


def rows(acc):
    """{table: rows} for one business, straight from the database."""
    with app.app_context():
        out = {t.name: db.session.execute(
            db.select(db.func.count()).select_from(t).where(t.c.account_id == acc)).scalar()
            for t in db.metadata.sorted_tables if 'account_id' in t.columns}
        out['accounts'] = db.session.execute(db.select(db.func.count()).select_from(
            m.Account.__table__).where(m.Account.__table__.c.id == acc)).scalar()
        return out


def signed_in(name, password='malik12345'):
    c = app.test_client()
    c.post('/login', data={'username': name, 'password': password})
    with c.session_transaction() as s:
        s['lang'] = 'en'
    return c


def number(client):
    found = re.search(r'Write this number below: (\d{4})', client.get('/account/delete').get_data(as_text=True))
    return found and found.group(1)


def ask(client, num, password='malik12345'):
    return client.post('/account/delete', data={'number': num, 'current_password': password},
                       follow_redirects=True).get_data(as_text=True)


def photo(tag):
    return os.path.exists(os.path.join(tmp, 'uploads', 'workers', tag + '.jpg'))


A, B = business('9811100701', 'ek'), business('9811100702', 'do')
before_a, before_b = rows(A), rows(B)
check('the test has a row in every table', [t for t, n in before_a.items() if not n], [])

print('The screen says what goes')
owner = signed_in('9811100701')
page = owner.get('/account/delete').get_data(as_text=True)
figures = dict(re.findall(r'<dt[^>]*>([^<]+)</dt>\s*<dd[^>]*>([^<]+)</dd>', page))
check('in numbers', figures, {'Workers': '1', 'Attendance entries, all': '5',
                              'Payments and advances': '1', 'Payroll months': '1',
                              'Other logins (staff and workers)': '3'})
check('and the money still owed', '₹2,400' in page and 'still owed to 1 worker.' in page, True)
check('and offers the backup first', page.index('/settings/backup') < page.index('del-password'), True)
check('the profile has the way in', '/account/delete' in owner.get('/profile').get_data(as_text=True), True)

# The stylesheet holds only the classes it was built with. A red header it did
# not have came out as white writing on nothing.
css = ''
for name in ('vendor/tailwind.min.css', 'css/custom.css'):
    with open(os.path.join(ROOT, 'static', name), encoding='utf-8') as fh:
        css += fh.read()
for name in ('account_delete', 'account_deleted', 'restore'):
    with open(os.path.join(ROOT, 'templates', name + '.html'), encoding='utf-8') as fh:
        used = set(re.findall(r'(?<![\w-])(?:bg|text|border|from|via|to)-[a-z]+-\d+(?![\w-])', fh.read()))
    check('%s: every colour is in the stylesheet' % name,
          sorted(c for c in used if '.' + c not in css), [])

print('When it must not happen')
good = number(owner)
wrong = '%04d' % ((int(good) + 1) % 10000)
check('wrong number', 'The number did not match' in ask(owner, wrong), True)
check('no number', 'The number did not match' in ask(owner, ''), True)
check('wrong password', 'The password is wrong' in ask(owner, good, 'galat12345'), True)
check('no password', 'The password is wrong' in ask(owner, good, ''), True)
for role in ('attendance', 'worker', 'manager'):
    c = signed_in('zzek' + role, 'staff12345')
    ask(c, good, 'staff12345')
    check('%s: no button' % role, '/account/delete' in c.get('/profile').get_data(as_text=True), False)
ask(app.test_client(), good)
for i in range(8):
    ask(owner, good, 'galat%d' % i)
check('guessing the password is stopped', 'Too many attempts' in ask(owner, good), True)
check('nothing went in all that', rows(A), before_a)
authguard.reset_for_tests()

print('A fault half way leaves everything')
real = account_delete.tables_of


def broken(database):
    some = real(database)
    yield from some[:9]
    raise R.SQLAlchemyError('gone')


account_delete.tables_of = broken
check('it says so', 'could not be deleted just now' in ask(owner, good), True)
account_delete.tables_of = real
check('every row is still there', rows(A), before_a)
check('and the photograph', photo('ek'), True)

print('Yes')
other_phone = signed_in('zzekattendance', 'staff12345')
with owner.session_transaction() as s:
    me = s['_user_id'].partition('.')[0]
page = ask(owner, good)
check('it says it is done', 'Account deleted' in page, True)
check('and tells the phone whose entries to drop', 'data-deleted-login="%s"' % me in page, True)
check('not one row is left', {t: n for t, n in rows(A).items() if n}, {})
check('nor the photograph', photo('ek'), False)
check('he is signed out', owner.get('/dashboard').status_code, 302)
check('so is the munshi on the other phone', other_phone.get('/attendance').status_code, 302)
check('and cannot come back', signed_in('9811100701').get('/dashboard').status_code, 302)
check('the business next door is untouched', rows(B), before_b)
check('with its photograph', photo('do'), True)
again = business('9811100701', 'phir')
check('the same number can start again', rows(again)['workers'], 1)

print('Pictures and logins kept at Supabase')


class Supabase(BaseHTTPRequestHandler):
    files, users, down = {}, set(), None

    def answer(self):
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        body = json.loads(body) if body else {}
        code, out = 200, {}
        if self.down and self.down in self.path:
            code = 500
        elif '/token' in self.path:
            out = {'access_token': 'x', 'user': {'id': 'uid-owner'}}
            code = 200 if body['password'] == 'malik12345' else 400
        elif '/object/list/' in self.path:
            under = [f for f in sorted(self.files) if f.startswith(body['prefix'] + '/')]
            out = [{'name': f.rsplit('/', 1)[1], 'id': f}
                   for f in under[body['offset']:body['offset'] + body['limit']]]
        elif self.command == 'DELETE' and '/object/' in self.path:
            for f in body['prefixes']:
                self.files.pop(f, None)
        elif self.command == 'DELETE' and '/admin/users/' in self.path:
            uid = self.path.rsplit('/', 1)[1]
            code = 200 if uid in self.users else 404
            self.users.discard(uid)
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(out).encode())

    do_GET = do_POST = do_DELETE = answer

    def log_message(self, *a):
        pass


server = HTTPServer(('127.0.0.1', 0), Supabase)
threading.Thread(target=server.serve_forever, daemon=True).start()
here = 'http://127.0.0.1:%d' % server.server_port
storage.SUPABASE_URL = supabase_auth.SUPABASE_URL = here
storage.SUPABASE_SERVICE_KEY = supabase_auth.SUPABASE_SERVICE_KEY = 'k'
supabase_auth.SUPABASE_ANON_KEY = 'a'
C = business('9811100703', 'teen', uid='uid-owner')
with app.app_context():
    m.User.query.filter_by(username='zzteenmanager').one().supabase_uid = 'uid-gone-already'
    m.Worker.query.filter_by(account_id=C).one().profile_image = storage.public_url('workers/old.jpg')
    db.session.commit()
mine = ['acc%d/workers/%d.jpg' % (C, i) for i in range(1203)] + ['acc%d/avatars/a.jpg' % C, 'workers/old.jpg']
theirs = ['acc%d/workers/x.jpg' % B, 'acc%d0/workers/x.jpg' % C, 'workers/theirs.jpg']
Supabase.files = dict.fromkeys(mine + theirs)
Supabase.users = {'uid-owner', 'uid-paraya'}
before_c = rows(C)
c = app.test_client()
with app.app_context():
    uid = m.User.query.filter_by(phone='9811100703').one().id
with c.session_transaction() as s:
    s['_user_id'], s['_fresh'], s['lang'] = str(uid), True, 'en'
check('the password is asked of Supabase', 'The password is wrong' in ask(c, number(c), 'galat'), True)
for part in ('/storage/', '/admin/users/'):
    Supabase.down = part
    check('%s not answering: refused' % part, 'could not be deleted just now' in ask(c, number(c)), True)
    check('  and every row is still there', rows(C), before_c)
Supabase.down = None
check('answering: done', 'Account deleted' in ask(c, number(c)), True)
check('its pictures are gone, nobody else\'s', sorted(Supabase.files), sorted(theirs))
check('its login is gone, nobody else\'s', Supabase.users, {'uid-paraya'})
check('its rows are gone', {t: n for t, n in rows(C).items() if n}, {})
server.shutdown()

print('The privacy page says how, and who')
public = app.test_client()
for lang, words in (('en', 'Delete this account for good'), ('hi', 'खाता')):
    page = public.get('/privacy?lang=' + lang).get_data(as_text=True)
    check('%s: how to delete, at its own address' % lang,
          'id="delete-account"' in page and words in page, True)
    check('%s: shows what has not been set yet' % lang, '[COMPANY NAME]' in page, True)
os.environ.update(PUBLISHER_NAME='Zz & Sons', PUBLISHER_EMAIL='zz@x.test', PUBLISHER_ADDRESS='Zz Nagar')
page = public.get('/privacy?lang=en').get_data(as_text=True)
check('and what has', ['Zz &amp; Sons' in page, 'zz@x.test' in page, 'Zz Nagar' in page,
                       '[COMPANY NAME]' in page], [True, True, True, False])

print()
if fails:
    print('%d FAILED: %s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
