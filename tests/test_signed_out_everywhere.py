"""A new password puts every other phone out, and so does switching a login off.

The owner's password changed because somebody else knew it: that somebody's
phone stayed signed in, for thirty days and more, and could download the whole
business. A munshi switched off in Settings went on marking attendance on the
phone he was signed in on, and a mukadam who had left went on with his team.

Runs on a database of its own, made here and thrown away.
"""
import io
import os
import sys
import tempfile
import threading
import zipfile
from datetime import date, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import authguard  # noqa: E402
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from flask_login import encode_cookie  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
fails = []
T = R.today_ist()
OWNER, MUNSHI, MUKADAM = '9811102401', '9811102402', '9811102403'


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    ids = []
    for n in range(3):
        w = m.Worker(account_id=ACC, worker_id='SO%d' % n, full_name='Zz %d' % n, phone='981150000%d' % n, department='Crushing', position='Helper',
                     employee_type='Daily Wage', status='active', join_date=T - timedelta(days=30), pay_type='daily', daily_rate=500,
                     start_time=time(9), end_time=time(18))
        db.session.add(w)
        db.session.flush()
        ids.append(w.id)
    for mobile, role, more in ((MUNSHI, 'attendance', {}), (MUKADAM, 'worker', dict(worker_id=ids[0], can_mark_attendance=True, can_record_transactions=True,
                                                                                   assigned_worker_ids=str(ids[1])))):
        u = m.User(username=mobile, email=mobile + '@x.test', phone=mobile, full_name='Zz ' + role, role=role, account_id=ACC, **more)
        u.set_password('malik12345')
        db.session.add(u)
    db.session.commit()
    munshi_id = m.User.query.filter_by(phone=MUNSHI).one().id


def sign_in(mobile, password='malik12345'):
    authguard.reset_for_tests()
    c = app.test_client()
    r = c.post('/login', data={'username': mobile, 'password': password})
    c.came_in = '/login' not in (r.headers.get('Location') or '/login')
    with c.session_transaction() as s:
        s['lang'] = 'en'
    return c


def inside(c, path='/dashboard'):
    r = c.get(path)
    return r.status_code == 200, r.headers.get('X-Signed-Out')


def marked(who):
    with app.app_context():
        return m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=who, date=T).count()


print('== everybody who is signed in today stays signed in ==')
with app.app_context():                     # as every row was before this was written
    m.User.query.filter_by(phone=OWNER).one().session_key = None
    db.session.commit()
mine, other = sign_in(OWNER), sign_in(OWNER)
for c in (mine, other):                     # and as every phone was, with no number to its login
    with c.session_transaction() as s:
        s['_user_id'] = who = s['_user_id'].partition('.')[0]
    c.set_cookie('remember_token', encode_cookie(who, key=app.secret_key))
check('a login of before is good', (inside(mine), inside(other)), ((True, None), (True, None)))

print('\n== the password is changed on one phone ==')
page = mine.post('/profile', data=dict(action='change_password', current_password='malik12345', new_password='naya12345',
                                       confirm_password='naya12345'), follow_redirects=True).get_data(as_text=True)
check('it says what that does', 'Every other phone has been signed out.' in page)
check('this phone is still in', inside(mine), (True, None))
with mine.session_transaction() as s:        # a late answer to an earlier question put this phone's old session back
    s['_user_id'] = s['_user_id'].partition('.')[0]
check('  with an old session as well: its other cookie is good, and it is told to forget nothing', inside(mine), (True, None))
check('the other is out, and told to forget what it keeps', inside(other), (False, '1'))
check('  the whole business cannot be downloaded there any more', other.get('/settings/backup').status_code, 302)
page = other.get('/login', follow_redirects=True).get_data(as_text=True)
check('  and the sign-in screen says why', 'The password was changed, or this login was switched off. Sign in again.' in page)
again = other.get('/login')
check('  however often it is asked for, and nothing else', (again.headers.get('X-Signed-Out'),
      again.get_data(as_text=True).count('The password was changed'), 'Please log in' in again.get_data(as_text=True)), ('1', 1, False))
check('  the app opened there leads to it, and not to the front page', other.get('/').headers.get('Location'), '/login')
check('the old password opens nothing', sign_in(OWNER).came_in, False)
check('the new one does', sign_in(OWNER, 'naya12345').came_in, True)
page = mine.post('/profile', data=dict(action='change_password', current_password='galat12345', new_password='doosra12345',
                                       confirm_password='doosra12345'), follow_redirects=True).get_data(as_text=True)
check('a wrong old password changes nothing and puts nobody out', ('Current password is incorrect' in page, inside(mine)), (True, (True, None)))

print('\n== nobody signed in at all ==')
stranger = app.test_client()
check('is only sent to sign in, with nothing said of a password', (stranger.get('/dashboard').status_code,
      'The password was changed' in stranger.get('/login').get_data(as_text=True), stranger.get('/').status_code), (302, False, 200))

print('\n== a munshi is switched off ==')
munshi = sign_in(MUNSHI)
check('he can mark', (munshi.post('/mark_attendance', data=dict(worker_id=ids[1], date=T.isoformat(), status='present')).status_code, marked(ids[1])), (302, 1))
page = mine.post('/settings/attendance_user/%d/toggle' % munshi_id, data={'to': 'disabled'}, follow_redirects=True).get_data(as_text=True)
check('the owner is told it is off', 'is now disabled' in page)
munshi.post('/mark_attendance', data=dict(worker_id=ids[2], date=T.isoformat(), status='present'))
check('the phone in his hand marks nobody any more', (inside(munshi, '/workers')[0], marked(ids[2])), (False, 0))
got = munshi.post('/api/mark_attendance', data=dict(worker_id=ids[2], date=T.isoformat(), status='present'), headers={'Accept': 'application/json'})
check('nor does an entry that waited on it', (got.status_code != 200 or not (got.get_json(silent=True) or {}).get('success'), marked(ids[2])), (True, 0))
mine.post('/settings/attendance_user/%d/toggle' % munshi_id, data={'to': 'disabled'})
check('pressed twice he is still off', sign_in(MUNSHI).came_in, False)
mine.post('/settings/attendance_user/%d/toggle' % munshi_id, data={'to': 'active'})
check('on again: he signs in anew', (inside(munshi, '/workers')[0], sign_in(MUNSHI).came_in), (False, True))

print('\n== a mukadam who has left ==')
mukadam = sign_in(MUKADAM)
team = mukadam.get('/me/team')
check('while he works here he has his team', (team.status_code, 'Zz 1' in team.get_data(as_text=True)), (200, True))
mine.post('/worker/%d/deactivate' % ids[0], data={'to': 'inactive', 'left_on': T.isoformat()})
with app.app_context():
    gone = db.session.get(m.Worker, ids[0]).status
check('he leaves', gone, 'inactive')


with app.app_context():                     # one who is not marked yet
    m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=ids[1]).delete()
    db.session.commit()
mukadam.post('/me/team/mark', data=dict(worker_id=ids[1], date=T.isoformat(), status='present'))
mukadam.post('/me/team/transaction', data=dict(worker_id=ids[1], txn_type='advance', amount='500', date=T.isoformat()))
with app.app_context():
    money = m.WorkerTransaction.query.execution_options(include_all_tenants=True).count()
check('no team, no marks, no advances', (mukadam.get('/me/team').status_code, marked(ids[1]), money), (302, 0, 0))
check('his own pay he still sees', mukadam.get('/me').status_code, 200)

print('\n== the key itself ==')
page = mine.get('/settings/backup')
with app.app_context():
    key = m.User.query.filter_by(phone=OWNER).one().session_key
with zipfile.ZipFile(io.BytesIO(page.data)) as box:
    inside_it = b' '.join(box.read(name) for name in box.namelist())
check('is in no backup', (len(key) >= 16, len(inside_it) > 1000, key.encode() in inside_it, b'session_key' in inside_it), (True, True, False, False))

print('\n== a phone that keeps the whole business on it ==')
app.config['WTF_CSRF_ENABLED'] = True
authguard.reset_for_tests()
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
exe = os.environ.get('UX_CHROME')
COPIES = 'phoneCopies().then((all) => all.length)'
WAITING = 'entriesHere().then((h) => h.waiting.length)'
KEPT = "caches.keys().then((names) => Promise.all(names.map((n) => caches.open(n).then((c) => c.keys())))).then((all) => all.flat().filter((r) => new URL(r.url).pathname === '/workers').length)"
# Read without the app: on the sign-in screen nobody is signed in, so it shows nothing of anybody's.
LEFT = '''async (name) => { if (!(await indexedDB.databases()).some((one) => one.name === name)) return 0;
    return new Promise((done) => { const o = indexedDB.open(name); o.onsuccess = () => { const db = o.result, all = db.objectStoreNames[0];
        const got = db.transaction(all).objectStore(all).count(); got.onsuccess = () => { db.close(); done(got.result); }; }; }); }'''
WHY = 'पासवर्ड बदला गया है'


def new_password(old, new):
    """On another phone."""
    app.config['WTF_CSRF_ENABLED'] = False
    mine.post('/profile', data=dict(action='change_password', current_password=old, new_password=new, confirm_password=new))
    app.config['WTF_CSRF_ENABLED'] = True


with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    phone = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True)
    tab = phone.new_page()
    tab.set_default_timeout(15000)

    def come_in(password):
        """Signs in, opens two screens, and has a copy of the business kept."""
        if '/login' not in tab.url:
            tab.goto(BASE + '/login')
        tab.fill('[name=username]', OWNER)
        tab.fill('[name=password]', password)
        tab.keyboard.press('Enter')
        tab.wait_for_url(lambda u: '/login' not in u)
        tab.wait_for_function('() => navigator.serviceWorker.controller')
        for screen in ('/dashboard', '/workers', '/attendance'):
            tab.goto(BASE + screen)
        tab.wait_for_timeout(1000)
        tab.evaluate('takePhoneCopy()')
        for _ in range(30):
            if tab.evaluate(COPIES):
                return
            tab.wait_for_timeout(300)

    def left():
        """Has it gone to the sign-in screen by itself, and does that say why?"""
        for _ in range(50):
            if '/login' in tab.url:
                break
            tab.wait_for_timeout(200)
        tab.wait_for_timeout(1000)
        return '/login' in tab.url and tab.locator('[name=password]').count() > 0, tab.locator('body').inner_text().count(WHY)

    tab.goto(BASE + '/login')
    tab.evaluate("""() => fetch('/language/hi', {method: 'POST', headers: {
        'X-CSRFToken': document.querySelector('meta[name=csrf-token]').content}})""")
    come_in('naya12345')
    phone.set_offline(True)
    tab.evaluate("document.querySelector('.ep-row [data-status=present]').click()")
    tab.wait_for_timeout(1200)
    check('a copy of the business, kept screens, and an entry that waits for the internet',
          (tab.evaluate(COPIES), tab.evaluate(KEPT) > 0, tab.evaluate(WAITING)), (1, True, 1))
    new_password('naya12345', 'teesra12345')
    phone.set_offline(False)
    tab.goto(BASE + '/')                        # the app is opened, and nothing is pressed
    check('the password is changed elsewhere, the app is opened here: it leaves by itself, and the sign-in screen says why', left(), (True, 1))
    check('  with neither the kept screens nor the copy of the business', (tab.evaluate(KEPT), tab.evaluate(LEFT, 'smartworker-backup')), (0, 0))
    check('  but the entry nobody has sent yet is still there', tab.evaluate(LEFT, 'smartworker-offline') > 0)

    come_in('teesra12345')
    for _ in range(30):
        if not tab.evaluate(WAITING):
            break
        tab.wait_for_timeout(300)
    check('signed in again: the entry is sent, and a new copy is kept', (tab.evaluate(WAITING), tab.evaluate(COPIES)), (0, 1))
    new_password('teesra12345', 'chautha12345')
    tab.evaluate('wholeApp()')                  # as when it is brought back to the front, with nothing pressed
    check('it lay open: it leaves by itself as well', left(), (True, 1))
    check('  and keeps nothing', (tab.evaluate(KEPT), tab.evaluate(LEFT, 'smartworker-backup')), (0, 0))
    tab.evaluate("navigator.serviceWorker.controller.postMessage({type: 'purge-pages'})")
    tab.wait_for_timeout(800)
    check('  the sign-in screen it keeps for no signal tells nobody, later, to forget anything',
          tab.evaluate("caches.match('/login', {ignoreVary: true}).then((r) => [!!r, r && r.headers.get('X-Signed-Out')])"), [True, None])

    print('\n== the server has lost everything ==')
    come_in('chautha12345')
    check('a copy of the business is on the phone', tab.evaluate(COPIES), 1)
    with app.app_context():
        for table in reversed(db.metadata.sorted_tables):
            db.session.execute(table.delete())
        db.session.commit()
        R.create_owner('Koi Aur', '9811102499', 'Koi Aur', None, 'malik12345')
        check('somebody else has the first number now', m.User.query.one().id, 1)
    tab.evaluate("document.querySelector('a[href=\"/workers\"]').click()")
    check('the next press leads to the sign-in screen, and not into their business; it says nothing of a password', left(), (True, 0))
    check('  the copy, all that is left of the business, stays', tab.evaluate(LEFT, 'smartworker-backup'), 1)
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
