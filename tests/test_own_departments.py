"""Every business says which departments it has.

The worker form came with six names of the app's own, and they went away by
themselves with the first one an owner added. Now an owner is asked once, right
after signing up; the names are kept on a screen of their own (Profile); whether
the app's six are offered beside them is the owner's to say; and one that is in no
list is written on the worker form itself, with no signal too (Step 70).

What was there before does not move: until the owner presses something, the form
of an old business offers what it did.

Runs on a database of its own, made here and thrown away.
"""
import csv
import html
import io
import os
import re
import sys
import tempfile
import threading
import time
import zipfile
from datetime import timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from timeutil import now_ist, today_ist  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
OLD, OWN, OTHER, MUNSHI, MAN = '9811107201', '9811107202', '9811107203', '9811107204', '9811107205'
PASSWORD = 'malik12345'
SIX = ['Administration', 'Cleaning', 'Construction', 'Maintenance', 'Security', 'Other']
ALL = {'include_all_tenants': True}
PAGE = '/settings/departments'
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


def signed_in(who, lang='en'):
    client = app.test_client()
    client.post('/login', data={'username': who, 'password': PASSWORD})
    with client.session_transaction() as s:
        s['lang'] = lang
    return client


def add_worker(account, code, name, department, status='active'):
    db.session.add(m.Worker(account_id=account, worker_id=code, full_name=name, phone='98000' + code[-5:].rjust(5, '0'), department=department,
                            position='Helper', employee_type='Daily Wage', pay_type='daily', daily_rate=500, status=status, join_date=today_ist()))


def form(name, department, **more):
    return dict({'full_name': name, 'phone': '9811107291', 'position': 'Helper', 'department': department, 'employee_type': 'Daily Wage',
                 'join_date': today_ist().isoformat(), 'pay_type': 'daily', 'daily_rate': '500'}, **more)


def offered(client, path='/add_worker', shown=False):
    """The names in the list on the worker form; None where there is no list."""
    page = client.get(path).get_data(as_text=True)
    found = re.search(r'<select name="department".*?</select>', page, re.S)
    if not found:
        return None
    return [html.unescape(t if shown else v).strip() for v, t in re.findall(r'<option value="([^"]*)"[^>]*>([^<]*)<', found.group(0))][1:]


def chosen(client, path):
    page = client.get(path).get_data(as_text=True)
    return [html.unescape(v) for v in re.findall(r'<option value="([^"]*)" selected>', re.search(r'<select name="department".*?</select>', page, re.S).group(0))]


def screen(client, path=PAGE):
    """What stands on the departments screen: {name: who is in it}, what was taken
    off, whether the usual names are on, and which those are."""
    page = client.get(path).get_data(as_text=True)

    def rows(section):
        part = re.search(r'<section id="%s".*?</section>' % section, page, re.S)
        words = [re.findall(r'<span class="[^"]*">([^<]+)</span>', row) for row in re.findall(r'<li class="dept-row.*?</li>', part.group(0), re.S)] if part else []
        return {html.unescape(row[0]).strip(): html.unescape(' '.join(row[1:])).strip() for row in words}

    switch = re.search(r'<form[^>]*data-usual-names>.*?</form>', page, re.S).group(0)
    names = html.unescape(re.search(r'text-sm text-gray-600 mt-1">([^<]*)<', switch).group(1)).split(', ')
    return rows('my-departments'), rows('taken-off'), 'aria-checked="true"' in switch, names


def press(client, do, name='', path=PAGE, **more):
    """A press on the screen, and what is said after it."""
    with client.session_transaction() as s:
        s.pop('_flashes', None)
    got = client.post(path, data=dict({'do': do, 'name': name}, **more))
    with client.session_transaction() as s:
        said = s.pop('_flashes', [])
    return got.status_code, got.headers.get('Location'), said


def say(client, *a, **k):
    return [text for _, text in press(client, *a, **k)[2]]


def kept(account):
    """{name: how it is kept}, and what was said about the usual names."""
    with app.app_context():
        rows = m.Department.query.execution_options(**ALL).filter_by(account_id=account).order_by(m.Department.id).all()
        company = m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=account).first()
        return {d.name: d.status for d in rows}, company and company.usual_departments


def worker(account, name):
    with app.app_context():
        w = m.Worker.query.execution_options(**ALL).filter_by(account_id=account, full_name=name).first()
        return w and (w.id, w.worker_id, w.department)


with app.app_context():
    A = R.create_owner('Zz Purana', OLD, 'Zz A', None, PASSWORD).account_id
    B = R.create_owner('Zz Apna', OWN, 'Zz B', None, PASSWORD).account_id
    C = R.create_owner('Zz Doosra', OTHER, 'Zz C', None, PASSWORD).account_id
    add_worker(A, 'CO001', 'Zz Ram', 'Construction')
    add_worker(A, 'CO002', 'Zz Shyam', 'Construction')
    add_worker(A, 'MA001', 'Zz Gaya', 'Maintenance', 'inactive')
    # Added one by one in Settings, as it was until now.
    for name, status in (('Khadan', 'active'), ('Bhatti', 'active'), ('Tolai', 'archived')):
        db.session.add(m.Department(account_id=B, name=name, status=status))
    add_worker(B, 'KH001', 'Zz Kallu', 'Khadan')
    add_worker(B, 'LO001', 'Zz Lallu', 'Loading')
    add_worker(B, 'TO001', 'Zz Tolu', 'Tolai')
    # Entered by somebody else, in small letters.
    add_worker(B, 'KH002', 'Zz Kalia', 'khadan')
    for name, role, number, more in (('Zz Munshi', 'attendance', MUNSHI, {'can_add_workers': True}), ('Zz Mazdoor', 'worker', MAN, {})):
        u = m.User(username=number, email=number + '@x.test', phone=number, full_name=name, role=role, account_id=B, **more)
        u.set_password(PASSWORD)
        db.session.add(u)
    db.session.commit()
    munshi_makes = m.Worker.query.filter_by(account_id=B, full_name='Zz Kallu').first()
    m.User.query.filter_by(username=MAN).first().worker_id = munshi_makes.id
    db.session.commit()
a, b, other = signed_in(OLD), signed_in(OWN), signed_in(OTHER)

print('== an old business that never wrote one ==')
check('the form offers the six, as ever', offered(a), SIX)
check('its screen: who is in what, those who left not counted, and the six are on',
      screen(a), ({'Construction': '2 workers', 'Maintenance': 'Nobody'}, {}, True, list(R.USUAL_DEPARTMENTS)))
check('looking does not write anything', kept(A), ({}, None))
check('one of its own beside them', (say(a, 'add', ' Crusher  Plant '), offered(a)),
      (['Department Crusher Plant added.'], ['Administration', 'Cleaning', 'Construction', 'Crusher Plant', 'Maintenance', 'Security', 'Other']))
check('  they do not go by themselves any more', kept(A), ({'Crusher Plant': 'active'}, True))
check('the same again is not added', (press(a, 'add', 'CRUSHER plant')[2], say(a, 'add', 'construction'), kept(A)[0]),
      ([('info', 'Crusher Plant is already here.')], ['Construction is already here.'], {'Crusher Plant': 'active'}))
check('an empty box', press(a, 'add', '   ')[2], [('error', 'Department name is required.')])
check('off: its own, and those somebody is in', (press(a, 'usual', to='no')[1:], offered(a), screen(a)[2]),
      ((PAGE, [('success', 'Only your own departments are on the worker form now.')]), ['Construction', 'Crusher Plant', 'Maintenance'], False))
check('the same press sent twice does not turn it over', (say(a, 'usual', to='no'), offered(a)),
      (['It was so already. Nothing was changed.'], ['Construction', 'Crusher Plant', 'Maintenance']))
check('and on again', (say(a, 'usual', to='yes'), len(offered(a))), (["The app's usual names are on the worker form too now."], 7))
check('pressed in Settings it goes back there', press(a, 'usual', to='no', back='settings')[1], '/settings')
check('  where it shows the same', screen(a, '/settings')[2:], (False, list(R.USUAL_DEPARTMENTS)))
check('the other business sees none of it', (offered(other), screen(other)), (SIX, ({}, {}, True, list(R.USUAL_DEPARTMENTS))))

print('\n== an old one with its own already ==')
check('the form offers those, as ever, and those somebody is in', offered(b), ['Bhatti', 'Khadan', 'Loading'])
check('the screen says the same; one name, however it was typed', screen(b)[:3],
      ({'Khadan': '2 workers', 'Bhatti': 'Nobody', 'Loading': '1 worker'}, {'Tolai': '1 worker'}, False))
check('one more changes nothing else', (say(b, 'add', 'Kitchen'), offered(b), kept(B)[1]),
      (['Department Kitchen added.'], ['Bhatti', 'Khadan', 'Kitchen', 'Loading'], None))
b.post('/add_worker', data=form('Zz Chhota', 'LOADING'))
check('one that only a worker is in is known too', (worker(B, 'Zz Chhota')[2], kept(B)[0].keys() & {'Loading', 'LOADING'}), ('Loading', set()))
check('the six beside them, when the owner says so', (say(b, 'usual', to='yes') and offered(b)),
      ['Administration', 'Bhatti', 'Cleaning', 'Construction', 'Khadan', 'Kitchen', 'Loading', 'Maintenance', 'Security', 'Other'])

print('\n== taken off, and back ==')
check('nobody is in it: it is gone', (say(b, 'remove', 'Kitchen'), 'Kitchen' in kept(B)[0], say(b, 'remove', 'Kitchen')),
      (['Department Kitchen removed.'], False, ['It was so already. Nothing was changed.']))
LALLU = worker(B, 'Zz Lallu')[0]
check('somebody is: it is off the form of a new worker', (say(b, 'remove', 'Loading'), 'Loading' in offered(b), kept(B)[0]['Loading']),
      (['Loading is not on the form of a new worker any more. Whoever is in it stays in it.'], False, 'archived'))
check('  and they keep it', (chosen(b, '/edit_worker/%d' % LALLU), screen(b)[1]), (['Loading'], {'Tolai': '1 worker', 'Loading': '2 workers'}))
b.post('/edit_worker/%d' % LALLU, data=form('Zz Lallu', 'Loading', phone='9811107292'))
check('  a new number for one of them does not bring it back', (worker(B, 'Zz Lallu')[2], kept(B)[0]['Loading']), ('Loading', 'archived'))
check('back', (say(b, 'add', 'Loading'), 'Loading' in offered(b)), (['Loading is on the worker form again.'], True))
check('one of the usual names alone, while the others stay', (say(b, 'remove', 'Cleaning'), 'Cleaning' in offered(b), 'Cleaning' in screen(b)[3], 'Security' in offered(b)),
      (['Cleaning is not on the form of a new worker any more.'], False, False, True))
check('  and back, by its Hindi name, without the dot', (say(b, 'add', 'सफाई'), 'Cleaning' in offered(b), len(kept(B)[0])),
      (['Cleaning is on the worker form again.'], True, 5))
hindi = signed_in(OWN, 'hi')
check('in Hindi it is said in Hindi', press(hindi, 'remove', 'Cleaning')[2] and 'सफ़ाई' in ' '.join(screen(hindi)[1]))
with app.test_request_context():
    said = [R.i18n.translate_flash(text, 'hi') for text in ('Department सफ़ाई removed.', 'सफ़ाई is not on the form of a new worker any more.')]
check('  every word', re.findall('[A-Za-z]+', ' '.join(said)), [])
say(b, 'add', 'Cleaning')
check('Settings has it by the same word', 'सफ़ाई' in re.search(r'data-ms-label="([^"]*)">\s*<div class="font-semibold text-gray-800">सफ़ाई',
                                                           hindi.get('/settings').get_data(as_text=True)).group(0))
with app.app_context():
    ID = m.Department.query.execution_options(**ALL).filter_by(account_id=B, name='Cleaning').one().id
    add_worker(B, 'CL009', 'Zz Jhadu', 'Cleaning')
    db.session.commit()
with hindi.session_transaction() as s:
    s.pop('_flashes', None)
page = hindi.post('/settings/department/%d/delete' % ID, follow_redirects=True).get_data(as_text=True)
said = hindi.post('/api/bulk/departments', data={'action': 'delete', 'ids': str(ID)}).get_json()['messages'][0]['text']
check('  and so has what it says when it does not delete one', (R.i18n.translate_flash('Not deleted, because it has been used: सफ़ाई. Archive it: old records keep the name.', 'hi') in page, 'सफ़ाई' in said, 'Cleaning' in said), (True, True, False))
with app.app_context():
    db.session.delete(m.Worker.query.execution_options(**ALL).filter_by(account_id=B, worker_id='CL009').one())
    db.session.commit()
check('adding there is as it was', (hindi.post('/settings/department/save', data={'name': 'Hammali'}).headers['Location'], kept(B)[0].get('Hammali')), ('/settings', 'active'))
say(b, 'remove', 'Hammali')

print('\n== one that is in no list, on the worker form ==')
b.post('/add_worker', data=form('Zz Rasoiya', ' Rasoi  Ghar '))
check('the worker is in it, and has a number by it', worker(B, 'Zz Rasoiya')[1:], ('RA001', 'Rasoi Ghar'))
check('and it is in the list from now on', ('Rasoi Ghar' in offered(b), kept(B)[0]['Rasoi Ghar']), (True, 'active'))
b.post('/add_worker', data=form('Zz Do', 'rasoi ghar'))
b.post('/add_worker', data=form('Zz Teen', 'सुरक्षा'))
b.post('/add_worker', data=form('Zz Chaar', 'सफाई'))
check('written another way it is the same one', [worker(B, n)[1:] for n in ('Zz Do', 'Zz Teen', 'Zz Chaar')],
      [('RA002', 'Rasoi Ghar'), ('SE001', 'Security'), ('CL001', 'Cleaning')])
check('  and nothing is there twice', len(offered(b)), len({n.casefold() for n in offered(b, shown=True)}))
b.post('/edit_worker/%d' % worker(B, 'Zz Do')[0], data=form('Zz Do', 'Hammali'))
check('on the form of somebody who is here already, too', (worker(B, 'Zz Do')[2], kept(B)[0]['Hammali']), ('Hammali', 'active'))
with app.app_context():
    note = m.WorkerModification.query.execution_options(**ALL).filter_by(field_name='Department').order_by(m.WorkerModification.id.desc()).first()
    check('  with the line in the list of changes', (note.old_value, note.new_value), ('Rasoi Ghar', 'Hammali'))
say(b, 'remove', 'Hammali')
b.post('/add_worker', data=form('Zz Paanch', 'hammali'))
check('one that was taken off comes back with it', (worker(B, 'Zz Paanch')[2], kept(B)[0]['Hammali']), ('Hammali', 'active'))
before = kept(B)
b.post('/add_worker', data=form('', 'Naya Vibhag'))
b.post('/add_worker', data=form('Zz Galat', 'Naya Vibhag', join_date='kal'))
b.post('/edit_worker/%d' % LALLU, data=form('Zz Lallu', 'Naya Vibhag', join_date=''))
check('a form that is not accepted leaves nothing behind', (kept(B), worker(B, 'Zz Galat'), worker(B, 'Zz Lallu')[2]), (before, None, 'Loading'))
long = 'Zz ' + 'x' * 90
b.post('/add_worker', data=form('Zz Lamba', long))
b.post('/add_worker', data=form('Zz Lambi', long))
check('a long one is cut, and is one', (worker(B, 'Zz Lamba')[2], worker(B, 'Zz Lambi')[2], list(kept(B)[0]).count(long[:50])), (long[:50], long[:50], 1))
b.post('/add_worker', data=form('Zz Tag', '<b>Mota</b> "%s"'))
check('letters stay letters', all('<b>Mota' not in b.get(path).get_data(as_text=True) and '&lt;b&gt;Mota' in b.get(path).get_data(as_text=True)
                                  for path in (PAGE, '/add_worker', '/settings', '/workers')))
check('  and it can be taken off', '<b>Mota</b> "%s" is not on the form' in say(b, 'remove', '<b>Mota</b> "%s"')[0])
with app.app_context():
    db.session.add(m.Department(account_id=C, name='Zz ' + 'purana ' * 12))
    db.session.commit()
check('one from before there was a limit can be taken off too', (list(kept(C)[0]) == ['Zz ' + 'purana ' * 12], say(other, 'remove', 'Zz ' + 'purana ' * 12) and kept(C)), (True, ({}, None)))
say(a, 'usual', to='no')
a.post('/add_worker', data=form('Zz Chowkidar', 'सुरक्षा'))
check('with the usual names off, one of them alone', (offered(a), kept(A)[1]), (['Construction', 'Crusher Plant', 'Maintenance', 'Security'], False))
check('the munshi form has none, and makes none', (offered(signed_in(MUNSHI)), kept(B)[0].keys() - before[0].keys()), (None, {long[:50], '<b>Mota</b> "%s"'}))

print('\n== who may ==')
before = kept(B), kept(C)
for who, name in ((MUNSHI, 'a munshi'), (MAN, 'a worker')):
    c = signed_in(who)
    sent = [c.get(PAGE).status_code, press(c, 'add', 'Chori')[0], press(c, 'usual', to='no')[0], c.get(PAGE + '/first').status_code,
            c.post(PAGE + '/first', data={'name': 'Chori'}).status_code]
    check('not ' + name, sent, [302] * 5)
check('nor whoever is not signed in', app.test_client().get(PAGE).status_code, 302)
press(other, 'remove', 'Khadan')
check('and nothing was changed, there or in the other business', (kept(B), kept(C)), before)

print('\n== a new business ==')
new = app.test_client()
got = new.post('/register', data={'full_name': 'Naya Malik', 'mobile': '9811107211', 'password': PASSWORD})
with app.app_context():
    N = m.User.query.filter_by(phone='9811107211').first().account_id
check('after signing up it is asked', (got.status_code, got.headers['Location']), (303, PAGE + '/first'))
page = new.get(PAGE + '/first').get_data(as_text=True)
check('five to press, none pressed for them', (re.findall(r'<input type="checkbox" name="name" value="(\w+)"', page), 'checked' in page.split('<script')[0]),
      (['Construction', 'Security', 'Maintenance', 'Cleaning', 'Administration'], False))
check('Later is Home, and writes nothing', ('href="/dashboard"' in page, kept(N), offered(new)), (True, ({}, None), SIX))
with new.session_transaction() as s:
    s.pop('_flashes', None)
got = new.post(PAGE + '/first', data={'more': ' , '})
with new.session_transaction() as s:
    said = s.pop('_flashes', [])
check('nothing chosen: it is said, and nothing written', (got.headers['Location'], said, kept(N)), (PAGE + '/first', [('error', 'Press at least one, or Later.')], ({}, None)))
got = new.post(PAGE + '/first', data={'name': ['Security', 'Maintenance', 'Kitchen'], 'more': 'Driver, kitchen ,सुरक्षा\nPacking'})
check('saved: those and no others', (got.headers['Location'], kept(N), offered(new)),
      ('/dashboard', (dict.fromkeys(['Security', 'Maintenance', 'Kitchen', 'Driver', 'Packing'], 'active'), False),
       ['Driver', 'Kitchen', 'Maintenance', 'Packing', 'Security']))
check('gone back to, it is the list and not the question', new.get(PAGE + '/first').headers.get('Location'), PAGE)
check('the usual ones beside them, when wanted', (say(new, 'usual', to='yes') and offered(new)),
      ['Administration', 'Cleaning', 'Construction', 'Driver', 'Kitchen', 'Maintenance', 'Packing', 'Security', 'Other'])
otp = app.test_client()
with otp.session_transaction() as s:
    s['signup_mobile'], s['signup_verified_at'] = '9811107212', now_ist().timestamp()
check('signed up by a code on the mobile, the same', otp.post('/register/details', json={'full_name': 'Doosra Naya'}).get_json(),
      {'success': True, 'redirect_url': PAGE + '/first'})
# With an email Supabase keeps the password, and lets nobody in before the email is confirmed.
real = {name: getattr(R.supabase_auth, name) for name in ('enabled', 'sign_up', 'sign_in')}
R.supabase_auth.enabled = lambda: True
R.supabase_auth.sign_up = lambda email, password, name: {'ok': True, 'user': {'id': 'uid-1', 'email': email}, 'needs_confirmation': True}
R.supabase_auth.sign_in = lambda email, password: {'ok': True, 'user': {'id': 'uid-1', 'email': email}}
mail = app.test_client()
got = [mail.post('/register', data={'full_name': 'Email Wala', 'mobile': '9811107214', 'password': PASSWORD, 'email': 'naya@x.test'})]
got += [c.post('/login', data={'username': 'naya@x.test', 'password': PASSWORD}) for c in (mail, mail, app.test_client())]
check('signed up with an email, at the first sign-in, and only then', [g.headers.get('Location') for g in got], ['/login', PAGE + '/first', '/dashboard', '/dashboard'])
for name, was in real.items():
    setattr(R.supabase_auth, name, was)

print('\n== in the backup, and back out of it ==')
say(a, 'usual', to='no')
pack = a.get('/settings/backup').data
with zipfile.ZipFile(io.BytesIO(pack)) as z:
    name = next(n for n in z.namelist() if 'company' in n)
    row = next(csv.DictReader(io.StringIO(z.read(name).decode('utf-8-sig'))))
check('it is in the file', row.get('usual_departments') not in (None, ''))
fresh = app.test_client()
fresh.post('/register', data={'full_name': 'Wapas', 'mobile': '9811107213', 'password': PASSWORD})
with app.app_context():
    W = m.User.query.filter_by(phone='9811107213').first().account_id
fresh.post(PAGE + '/first', data={'name': ['Security', 'Crusher Plant']})
say(fresh, 'usual', to='yes')
fresh.post('/settings/restore', data={'backup': (io.BytesIO(pack), 'b.zip')})
fresh.post('/settings/restore', data={'action': 'load'})
check('put back where the question was answered already: as in the file', (kept(W), offered(fresh)), (kept(A), offered(a)))

# --- on the phone -----------------------------------------------------------
say(other, 'usual', to='no')        # for the last part
app.config['WTF_CSRF_ENABLED'] = True
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
exe = os.environ.get('UX_CHROME')
WAITING = """() => new Promise((done) => { const q = indexedDB.open('smartworker-offline', 1);
    q.onsuccess = () => { q.result.transaction('sync-queue').objectStore('sync-queue').getAll().onsuccess = (e) => { q.result.close();
        done(e.target.result.map((one) => new URLSearchParams(one.body).get('department'))); }; }; })"""
BOX = """() => { const all = [...document.querySelectorAll('#worker-form [name=department]')];
    return [all.length, all[0].id, all[0].offsetParent !== null, all[0].required, all[0].value]; }"""

with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    wrong, asked, answer = [], [], ['accept']

    def phone(lang='hi'):
        tab = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, device_scale_factor=2 if SHOTS else 1).new_page()
        tab.set_default_timeout(9000)
        tab.on('dialog', lambda d: (asked.append(d.message), getattr(d, answer[0])()))
        tab.on('pageerror', lambda e: wrong.append(str(e)[:200]))
        tab.goto(BASE + '/login')
        tab.evaluate("""(lang) => fetch('/language/' + lang, {method: 'POST', headers: {'X-CSRFToken': document.querySelector('meta[name=csrf-token]').content}})
            .then(() => navigator.serviceWorker.ready).then(() => 0)""", lang)
        return tab

    def sign(tab, who):
        tab.goto(BASE + '/login')
        tab.fill('#signin-form [name=username]', who)
        tab.fill('#signin-form [name=password]', PASSWORD)
        tab.locator('#signin-form button[type=submit]').tap()
        tab.wait_for_url(lambda u: '/login' not in u)
        tab.wait_for_function('() => navigator.serviceWorker.controller')

    def until(found, seconds=12):
        end = time.time() + seconds
        while time.time() < end:
            if found():
                return True
            tab.wait_for_timeout(60)
        return False

    def shot(name):
        if SHOTS:
            tab.wait_for_timeout(500)
            tab.screenshot(path=os.path.join(SHOTS, name + '.png'), full_page=True)

    def names():
        return tab.evaluate("() => [...document.querySelectorAll('#my-departments .dept-row > :first-child')].map((e) => e.textContent.trim())")

    print('\n== the first minutes on the phone ==')
    tab = phone()
    tab.goto(BASE + '/register')
    for field, value in (('full_name', 'Pehla Din'), ('mobile', '9811107221'), ('password', PASSWORD)):
        tab.fill('[name=%s]' % field, value)
    tab.locator('#register-btn').tap()
    tab.wait_for_url('**' + PAGE + '/first')
    where = "() => [...document.querySelectorAll('#picks label')].map((e) => { const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width)]; })"
    tab.wait_for_timeout(400)       # the screen has slid in
    places = tab.evaluate(where)
    shot('pehli-1')
    for name in ('सुरक्षा', 'मरम्मत', 'सफ़ाई'):
        tab.locator('#picks label', has_text=name).tap()
    tab.locator('#picks label', has_text='सफ़ाई').tap()
    check('a press ticks it, another takes the tick away, and the others stay where they were', (tab.evaluate(where), tab.evaluate(
          "() => [...document.querySelectorAll('#picks input:checked')].map((e) => e.value)")), (places, ['Security', 'Maintenance']))
    check('the tick is seen', [e.is_visible() for e in tab.locator('#picks .pick i').all()], [False, True, True, False, False])
    tab.fill('#one-more', 'Kitchen')
    tab.locator('[data-act=pickOneMore]').tap()
    tab.fill('#one-more', 'Driver, kitchen')
    tab.press('#one-more', 'Enter')
    check('what is written becomes one to press, pressed, and once', (tab.evaluate("() => [...document.querySelectorAll('#picks label')].map((e) => e.textContent.trim())"),
          tab.evaluate("() => [...document.querySelectorAll('#picks input:checked')].map((e) => e.value)"), tab.input_value('#one-more')),
          (['निर्माण', 'सुरक्षा', 'मरम्मत', 'सफ़ाई', 'प्रशासन', 'Kitchen', 'Driver'], ['Security', 'Maintenance', 'Kitchen', 'Driver'], ''))
    tab.fill('#one-more', 'Packing')
    shot('pehli-2')
    check('all of it with one hand: every press is 44 or more', tab.evaluate("""() => [...document.querySelectorAll('main .pick, main button, main a, main input[type=text]')]
          .filter((e) => e.offsetParent && e.getBoundingClientRect().height < 44).map((e) => e.outerHTML.slice(0, 80))"""), [])
    tab.locator('#first-departments button[type=submit]').tap()
    tab.wait_for_url('**/dashboard')
    check('Home is as it was, and says it is saved', (tab.locator('#first-worker').count(), 'विभाग सेव हो गए।' in tab.inner_text('body')), (1, True))
    with app.app_context():
        P = m.User.query.filter_by(phone='9811107221').first().account_id
    check('and what was left in the box is there too', list(kept(P)[0]), ['Security', 'Maintenance', 'Kitchen', 'Driver', 'Packing'])
    tab.go_back()
    five = ['सुरक्षा', 'मरम्मत', 'Kitchen', 'Driver', 'Packing']
    check('Back shows the list', until(lambda: names() == five))
    # The address is that of the question still. A press on the list is no answer to it.
    tab.locator('.dept-row', has_text='Packing').locator('button').tap()
    check('  one taken off there is taken off', (until(lambda: names() == five[:4]), list(kept(P)[0])), (True, ['Security', 'Maintenance', 'Kitchen', 'Driver']))
    tab.goto(BASE + '/dashboard')
    tab.evaluate("(path) => NativeShell.visit(path, { push: false })", PAGE + '/first')
    until(lambda: names() == five[:4])
    tab.fill('#my-departments .box-and-button [name=name]', 'Packing')
    tab.locator('#my-departments .box-and-button button').tap()
    check('  and one added is added', (until(lambda: names() == five), tab.url), (True, BASE + PAGE))

    print('\n== the screen behind the profile ==')
    tab.goto(BASE + '/profile')
    tab.locator('main a[href="%s"]' % PAGE).tap()
    tab.wait_for_url('**' + PAGE)
    answer[0] = 'dismiss'
    tab.locator('.dept-row', has_text='Packing').locator('button').tap()
    tab.wait_for_timeout(300)
    check('taking one off is asked about, and No is no', (asked[-1:], len(names())), (['“Packing” को सूची से हटाएँ?'], 5))
    answer[0] = 'accept'
    tab.locator('.dept-row', has_text='Packing').locator('button').tap()
    check('Yes', (until(lambda: 'Packing' not in names()), 'विभाग Packing हटा दिया।' in tab.inner_text('body')), (True, True))
    tab.fill('#my-departments .box-and-button [name=name]', 'Loading')
    tab.locator('#my-departments .box-and-button button').tap()
    check('one more, at the foot of the list', (until(lambda: names()[-1:] == ['Loading']), tab.url), (True, BASE + PAGE))
    tab.locator('[data-usual-names] button').tap()
    check('the tick box is ticked by a press', until(lambda: tab.locator('[data-usual-names] [aria-checked=true]').count() == 1))
    shot('vibhag')
    check('and it is saved', kept(P)[1], True)
    tab.locator('header a').tap()
    tab.wait_for_url('**/profile')

    print('\n== on the worker form ==')
    tab.goto(BASE + '/add_worker')
    check('the list is there, and the way to write one', (tab.evaluate(BOX), tab.locator('[data-act=writeDepartment]').inner_text().strip()),
          ([1, 'department-list', True, True, ''], 'नया विभाग लिखें'))
    tab.locator('[data-act=writeDepartment]').tap()
    check('pressed: a box to write in, ready, and the list is away', (tab.evaluate(BOX), tab.evaluate('document.activeElement.id'), tab.locator('#department-list').is_visible(),
          tab.locator('[data-act=writeDepartment]').inner_text().strip()), ([1, 'department-written', True, True, ''], 'department-written', False, 'सूची से चुनें'))
    shot('form')
    tab.locator('[data-act=writeDepartment]').tap()
    check('and back', tab.evaluate(BOX), [1, 'department-list', True, True, ''])

    def fill(name, mobile):
        for field, value in (('full_name', name), ('phone', mobile), ('position', 'Helper')):
            tab.fill('#worker-form [name=%s]' % field, value)
        tab.select_option('#worker-form [name=pay_type]', 'daily')
        tab.fill('#worker-form [name=daily_rate]', '450')

    def save():
        tab.evaluate('document.activeElement.blur()')
        tab.locator('header button[form=worker-form]').tap()

    fill('Zz Welder', '9811107231')
    tab.locator('[data-act=writeDepartment]').tap()
    save()
    tab.wait_for_timeout(500)
    check('left empty it is not sent', (tab.url, worker(P, 'Zz Welder')), (BASE + '/add_worker', None))
    tab.fill('#department-written', 'Welding')
    save()
    tab.wait_for_url('**/workers')
    check('written: the worker is in it', worker(P, 'Zz Welder')[1:], ('WE001', 'Welding'))
    tab.goto(BASE + '/add_worker')
    check('and the next one finds it in the list', 'Welding' in tab.locator('#department-list option').all_inner_texts())

    print('\n== with no signal ==')
    until(lambda: tab.evaluate('!!window.wholeApp'))
    tab.evaluate('() => wholeApp()')
    until(lambda: tab.evaluate("async () => !!((await phoneKeep.get('whole-app')) || {}).whole"), 30)
    tab.context.set_offline(True)
    tab.wait_for_selector('#offline-indicator:not(.hidden)')
    tab.goto(BASE + PAGE)
    check('the screen opens', names(), ['सुरक्षा', 'मरम्मत', 'Kitchen', 'Driver', 'Loading', 'Welding'])
    tab.goto(BASE + '/add_worker')
    fill('Zz Mistri', '9811107232')
    tab.locator('[data-act=writeDepartment]').tap()
    tab.fill('#department-written', 'Mistri Khana')
    save()
    tab.wait_for_url('**/workers')
    tab.wait_for_selector('#men-waiting button')
    check('the worker waits on the phone with it', (tab.evaluate(WAITING), 'Mistri Khana' in tab.inner_text('#men-waiting')), (['Mistri Khana'], True))

    def correct():
        tab.locator('#offline-indicator').tap()
        tab.locator('#entries-list button', has_text='ठीक करें').first.tap()
        tab.wait_for_function("() => (document.getElementById('worker-form') || {dataset: {}}).dataset.entry")

    correct()
    check('put right there: the box, with what was written', tab.evaluate(BOX), [1, 'department-written', True, True, 'Mistri Khana'])
    tab.locator('[data-act=writeDepartment]').tap()
    tab.select_option('#department-list', 'Security')
    save()
    tab.wait_for_url('**/workers')
    check('another one from the list instead', until(lambda: tab.evaluate(WAITING) == ['Security'], 4))
    correct()
    check('  then the list is there, on it', tab.evaluate(BOX), [1, 'department-list', True, True, 'Security'])
    tab.locator('[data-act=writeDepartment]').tap()
    tab.fill('#department-written', 'Mistri Khana')
    save()
    tab.wait_for_url('**/workers')
    until(lambda: tab.evaluate(WAITING) == ['Mistri Khana'], 4)
    tab.goto(BASE + '/add_worker')
    check('the next one finds it in the list already', until(lambda: 'Mistri Khana' in tab.locator('#department-list option').all_inner_texts(), 4))
    fill('Zz Mistri Do', '9811107234')
    tab.select_option('#department-list', 'Mistri Khana')
    save()
    tab.wait_for_url('**/workers')
    until(lambda: len(tab.evaluate(WAITING)) == 2, 4)
    tab.context.set_offline(False)
    check('the signal is back: both are there, and the department in the list, once',
          (until(lambda: worker(P, 'Zz Mistri') and worker(P, 'Zz Mistri Do')), worker(P, 'Zz Mistri')[1:], worker(P, 'Zz Mistri Do')[1:],
           [n for n in kept(P)[0] if 'istri' in n]), (True, ('MI001', 'Mistri Khana'), ('MI002', 'Mistri Khana'), ['Mistri Khana']))

    print('\n== nothing in the list at all ==')
    tab.context.close()
    tab = phone('en')
    sign(tab, OTHER)
    tab.goto(BASE + '/add_worker')
    check('the box is there at once', (tab.evaluate(BOX), tab.locator('[data-act=writeDepartment]').count(), tab.locator('#department-list').count()),
          ([1, 'department-written', True, True, ''], 0, 0))
    fill('Zz First', '9811107233')
    tab.fill('#department-written', 'Gate')
    save()
    tab.wait_for_url('**/workers')
    check('and it works', (worker(C, 'Zz First')[1:], kept(C)), (('GA001', 'Gate'), ({'Gate': 'active'}, False)))
    check('nothing broke', wrong, [])
    browser.close()
server.shutdown()

print('\n' + ('ALL PASS' if not fails else 'FAILED: %d -> %s' % (len(fails), fails)))
sys.exit(1 if fails else 0)
