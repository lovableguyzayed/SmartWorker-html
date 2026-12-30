"""The worker form offers the owner's own departments.

Six names were written into the form. What the owner added in Settings never
appeared there, and a worker whose department was not one of the six opened
with the box empty: to correct his phone number he had to be put in another
department first. Adding the same name twice in Settings was an error page.

The six stay beside the owner's own until the owner takes them off; that, and the
screens of Step 70, are in test_own_departments.py.

Runs on a database of its own, made here and thrown away.
"""
import html
import os
import re
import sys
import tempfile
import threading

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
OWNER, OTHER, PASSWORD = '9811100701', '9811100702', 'malik12345'
USUAL = ['Administration', 'Cleaning', 'Construction', 'Maintenance', 'Security', 'Other']
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-60s %s' % (label, repr(got)[:28]))
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


def signed_in(who):
    client = app.test_client()
    client.post('/login', data={'username': who, 'password': PASSWORD})
    with client.session_transaction() as s:
        s['lang'] = 'en'
    return client


def box(client, path):
    """([names offered], the chosen one, [names as shown])"""
    page = client.get(path).get_data(as_text=True)
    inside = re.search(r'<select name="department".*?</select>', page, re.S).group(0)
    options = [(html.unescape(v), 'selected' in rest, html.unescape(t).strip()) for v, rest, t in
               re.findall(r'<option value="([^"]*)"([^>]*)>([^<]*)<', inside)][1:]
    return ([v for v, _, _ in options], next((v for v, on, _ in options if on), None),
            [t for _, _, t in options])


def add_department(client, name):
    """What the screen says after it."""
    got = client.post('/settings/department/save', data={'name': name}, follow_redirects=True)
    return got.status_code, html.unescape(got.get_data(as_text=True))


def departments(account):
    with app.app_context():
        return [(d.name, d.status) for d in m.Department.query.execution_options(
            include_all_tenants=True).filter_by(account_id=account).order_by(m.Department.id)]


def form(name, department, **more):
    return dict({'full_name': name, 'phone': '9811100791', 'position': 'Helper',
                 'department': department, 'employee_type': 'Daily Wage',
                 'join_date': '2026-01-01', 'pay_type': 'daily', 'daily_rate': '500'}, **more)


def worker(name):
    with app.app_context():
        w = m.Worker.query.filter_by(full_name=name).first()
        return w and (w.id, w.worker_id, w.department, w.phone)


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, PASSWORD).account_id
    THEIRS = R.create_owner('Zz Doosra', OTHER, 'Zz2', None, PASSWORD).account_id
c, other = signed_in(OWNER), signed_in(OTHER)

print('== nothing in Settings yet ==')
check('the six usual names, Other last', box(c, '/add_worker')[0], USUAL)
c.post('/language/hi')
check('shown in Hindi', 'निर्माण' in box(c, '/add_worker')[2], True)
check('and kept in English, as before', box(c, '/add_worker')[0][0].isascii(), True)
c.post('/language/en')
c.post('/add_worker', data=form('Zz Purana', 'Construction'))
check('a worker is added the old way', worker('Zz Purana')[1:3], ('CO001', 'Construction'))

print('\n== his own ==')
check('one is added', add_department(c, 'Khadan')[0], 200)
add_department(c, 'क्रशर')
names, chosen, shown = box(c, '/add_worker')
check('they are in the form beside the six, Other last',
      (names, chosen), (sorted(USUAL[:-1] + ['Khadan', 'क्रशर']) + ['Other'], None))
check('the other business sees none of it', box(other, '/add_worker')[0], USUAL)
c.post('/add_worker', data=form('Zz Naya', 'क्रशर'))
check('a worker goes in, with an ID that can be typed', worker('Zz Naya')[1:3],
      ('GN001', 'क्रशर'))
ID = worker('Zz Naya')[0]
check('his form opens on his department', box(c, '/edit_worker/%d' % ID)[1], 'क्रशर')

print('\n== the same name twice ==')
status, page = add_department(c, '  khadan ')
check('no error page, and it says why', (status, 'Khadan is already here.' in page), (200, True))
check('and there is still one', departments(ACC),
      [('Khadan', 'active'), ('क्रशर', 'active')])
check('another business may use the name', add_department(other, 'Khadan')[0], 200)
long = 'Zz ' + 'b' * 90
add_department(c, long)
check('a long name is cut to what a worker can hold', [n for n in box(c, '/add_worker')[0] if n[:2] == 'Zz'], [long[:50]])

print('\n== put away ==')
with app.app_context():
    ids = {d.name: d.id for d in m.Department.query.filter_by(account_id=ACC)}
c.post('/settings/department/%d/archive' % ids['क्रशर'])
check('not offered to a new worker', 'क्रशर' in box(c, '/add_worker')[0], False)
check('but he keeps it', box(c, '/edit_worker/%d' % ID)[1], 'क्रशर')
status, page = add_department(c, 'क्रशर')
check('adding it again says where it is', (status, 'but archived. Restore it below' in page),
      (200, True))
c.post('/settings/department/%d/archive' % ids['Khadan'])
c.post('/settings/department/%d/archive' % ids[long[:50]])
check('all put away: the six are there', box(c, '/add_worker')[0], USUAL)

print('\n== one from a list that is not here ==')
with app.app_context():
    m.Worker.query.filter_by(id=ID).first().department = "Zz 'Purani' & Co"
    db.session.commit()
names, chosen, _ = box(c, '/edit_worker/%d' % ID)
check('the form opens on it', chosen, "Zz 'Purani' & Co")
c.post('/edit_worker/%d' % ID, data=form('Zz Naya', chosen, phone='9811100799'))
check('a new phone number is saved and nothing else moves', worker('Zz Naya')[1:],
      ('GN001', "Zz 'Purani' & Co", '9811100799'))

print('\n== IDs ==')
with app.test_request_context():
    R.g.account_id = THEIRS
    check('the English ones are as they were',
          [R.generate_worker_id(n) for n in ('Construction', 'IT', 'other', None)],
          ['CO001', 'IT001', 'OT001', 'GN001'])
    check('and no odd marks', [R.generate_worker_id(n) for n in ('निर्माण', 'A B', '%%', 'K')],
          ['GN001', 'AB001', 'GN001', 'GN001'])

# --- on the phone ---------------------------------------------------------
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://127.0.0.1:%d' % server.server_port
EXE = os.environ.get('UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
NAMES = '() => [...document.querySelectorAll("select[name=department] option")].map((o) => o.value)'

print('\n== the phone does not show the form from last time ==')
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=EXE, args=['--no-sandbox'])
    ctx = br.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.goto(B + '/login')
    pg.fill('input[name=username]', OWNER)
    pg.fill('input[name=password]', PASSWORD)
    pg.click('#signin-form button[type=submit]')
    pg.wait_for_url(lambda u: '/login' not in u)
    pg.wait_for_function('() => navigator.serviceWorker.controller')
    for path in ('/add_worker', '/edit_worker/%d' % ID):
        pg.goto(B + path)
    pg.wait_for_timeout(16000)      # past the time in which pages are asked for afresh
    # From another phone:
    c.post('/settings/department/%d/archive' % ids['Khadan'])
    c.post('/edit_worker/%d' % ID, data=form('Zz Naya', 'Khadan', daily_rate='650'))
    pg.goto(B + '/add_worker')
    check('a new department is there the first time', 'Khadan' in pg.evaluate(NAMES), True)
    pg.goto(B + '/edit_worker/%d' % ID)
    check('and a wage changed elsewhere, which saving would have undone',
          float(pg.input_value('[name=daily_rate]')), 650.0)
    check('the box is wide enough and on the screen', pg.evaluate("""() => {
        const b = document.querySelector('select[name=department]').getBoundingClientRect();
        return b.left >= 0 && b.right <= innerWidth && b.height >= 44; }"""), True)
    ctx.set_offline(True)
    pg.goto(B + '/edit_worker/%d' % ID)
    check('with no signal the kept copy still opens', pg.input_value('[name=full_name]'),
          'Zz Naya')
    br.close()
server.shutdown()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('ALL PASS')
