"""A site, project, task or department that was ever used is not deleted.

The bin beside each one asked first. Press and hold, choose several, Delete, did
not: the site went, and every old posting to it lost its name. Both ask the
same now, and those never used still go.

Runs on a database of its own, made here and thrown away.
"""
import os
import sys
import tempfile
import threading
from datetime import date, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import today_ist  # noqa: E402

logging.disable(logging.ERROR)
app.config['WTF_CSRF_ENABLED'] = False
TODAY, fails = today_ist(), []
OWNER, OTHER = '9811101201', '9811101202'


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


MODELS = {'sites': m.Site, 'projects': m.Project, 'tasks': m.WorkTask, 'departments': m.Department}
ONE = {'sites': 'site', 'projects': 'project', 'tasks': 'task', 'departments': 'department'}
with app.app_context():
    A = R.create_owner('Malik', OWNER, 'Namuna', None, 'malik12345').account_id
    B = R.create_owner('Doosra', OTHER, 'Doosra', None, 'malik12345').account_id
    used, unused = {}, {}

    def make(scope, name, account=A, **k):
        row = MODELS[scope](account_id=account, name=name, status='active', **k)
        db.session.add(row)
        db.session.flush()
        return row.id
    for scope in MODELS:
        used[scope], unused[scope] = make(scope, 'Purana ' + scope), make(scope, 'Khali ' + scope)
    munshi_only, closed_only, marked_only = (make('sites', n) for n in ('Munshi Ki', 'Band Thi', 'Haaziri Wali'))
    theirs = make('sites', 'Unki', B)
    w = m.Worker(account_id=A, worker_id='UP1', full_name='Zz Ram', phone='9800000000', department='Purana departments',
                 position='Helper', employee_type='Daily Wage', pay_type='daily', daily_rate=500, status='active',
                 join_date=TODAY - timedelta(days=60))
    db.session.add(w)
    db.session.flush()
    WORKER = w.id
    # Over long ago: it is the history that has to keep the names.
    db.session.add(m.ProjectAssignment(account_id=A, worker_id=w.id, site_id=used['sites'], project_id=used['projects'],
                                       task_id=used['tasks'], start_date=TODAY - timedelta(days=50),
                                       end_date=TODAY - timedelta(days=20), status='transferred'))
    db.session.add(m.ClosureDay(account_id=A, date=TODAY, reason='Zz', type='holiday', scope='site', site_id=closed_only))
    db.session.add(m.AttendanceRecord(account_id=A, worker_id=w.id, date=TODAY, status='present', site_id=marked_only))
    u = m.User(username='mu', email='mu@x.test', phone='9811101203', full_name='Zz Munshi', role='attendance', account_id=A,
               assigned_site_ids=str(munshi_only))
    u.set_password('malik12345')
    db.session.add(u)
    db.session.commit()


def left(scope):
    with app.app_context():
        return sorted(r.name for r in MODELS[scope].query.execution_options(include_all_tenants=True).all()
                      if r.account_id == A)


def posting():
    with app.app_context():
        a = m.ProjectAssignment.query.execution_options(include_all_tenants=True).one()
        return [x and x.name for x in (a.site, a.project, a.task)]


c = app.test_client()
c.post('/login', data={'username': OWNER, 'password': 'malik12345'})


def several(scope, *ids):
    answer = c.post('/api/bulk/' + scope, data={'action': 'delete', 'ids': [str(i) for i in ids]}).get_json()
    return answer['success'], [x['text'] for x in answer['messages']]


print('== several at once ==')
WHY = 'Not deleted, because it has been used: %s. Archive it: old records keep the name.'
for scope in MODELS:
    before = left(scope)
    check('%s: the used one stays, the unused one goes' % scope, several(scope, used[scope], unused[scope]),
          (True, ['Deleted 1 %s.' % ONE[scope], WHY % ('Purana ' + scope)]))
    check('  and that is what happened', left(scope), [n for n in before if n != 'Khali ' + scope])
check('the old posting keeps its three names', posting(), ['Purana sites', 'Purana projects', 'Purana tasks'])
check('only used ones: nothing is deleted, and it says why', several('sites', used['sites'], closed_only, marked_only, munshi_only),
      (False, [WHY % 'Band Thi, Haaziri Wali, Munshi Ki, Purana sites']))
check('another business: not found', several('sites', theirs)[0], False)

print('\n== one at a time, the same ==')
with app.app_context():
    empty = make('sites', 'Nayi Khali')
    db.session.commit()
for i, name, stays in ((used['sites'], 'Purana sites', True), (munshi_only, 'Munshi Ki', True), (empty, 'Nayi Khali', False)):
    page = c.post('/settings/site/%d/delete' % i, follow_redirects=True).get_data(as_text=True)
    check('%s %s' % (name, 'stays' if stays else 'goes'), (name in left('sites'), 'because it has been used' in page), (stays, stays))

print('\n== put away instead ==')
answer = c.post('/api/bulk/sites', data={'action': 'archive', 'ids': [str(used['sites'])]}).get_json()
check('it can be archived', answer['success'])
profile = c.get('/worker/%d/report' % WORKER).get_data(as_text=True)
check('and the worker\'s history still names it', 'Purana sites' in profile and 'Purana projects' in profile)

print('\n== in Hindi, on the phone ==')
app.config['WTF_CSRF_ENABLED'] = True
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://127.0.0.1:%d' % server.server_port
exe = os.environ.get('UX_CHROME')
with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    tab = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, service_workers='block').new_page()
    tab.goto(BASE + '/login')
    tab.evaluate("fetch('/language/hi', {method: 'POST', body: new URLSearchParams({csrf_token: document.querySelector('meta[name=csrf-token]').content})})")
    tab.wait_for_timeout(500)
    tab.goto(BASE + '/login')
    tab.fill('#signin-form [name=username]', OWNER)
    tab.fill('#signin-form [name=password]', 'malik12345')
    tab.evaluate("document.getElementById('signin-form').requestSubmit()")
    tab.wait_for_url(lambda u: '/login' not in u)
    tab.goto(BASE + '/settings?tab=sites')
    asked = []
    tab.on('dialog', lambda d: (asked.append(d.message), d.accept()))
    item = tab.locator('[data-ms-scope=sites] [data-ms-item="%d"]' % closed_only)
    item.evaluate("(e) => e.scrollIntoView({block: 'center'})")
    tab.wait_for_timeout(300)
    box = item.bounding_box()
    tab.mouse.move(box['x'] + 40, box['y'] + 20)
    tab.mouse.down()
    tab.wait_for_timeout(900)
    tab.mouse.up()
    tab.locator('[data-ms-bar=sites] [data-ms-action=delete]').click()
    tab.wait_for_timeout(1200)
    body = tab.evaluate("document.body.innerText") + ' '.join(asked)
    check('pressed, held, deleted: it stays and says why',
          ('Band Thi' in left('sites'), 'नहीं मिटाया, क्योंकि इस्तेमाल हो चुका है: Band Thi' in body), (True, True))
    check('asked in Hindi, of one', asked, ['चुने हुए 1 हमेशा के लिए मिटाएँ? जो इस्तेमाल हो चुके हैं वे नहीं मिटेंगे।'])
    if len(sys.argv) > 1:
        tab.screenshot(path=sys.argv[1])
    browser.close()
server.shutdown()

print('\n' + ('ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)))
sys.exit(1 if fails else 0)
