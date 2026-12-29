"""A munshi marks attendance. What anybody earns is not his to see.

Settings promises the owner so when he makes the login, and yet the munshi had
every rate on the workers' list, the salary on the profile, the whole account,
and the day's advances in the day panel. A mukadam could open his team's
accounts. Every address of the app is opened here as each of them, so a new
screen that forgets fails too.

Runs on a database of its own, made here and thrown away.
"""
import json
import os
import re
import sys
import tempfile
import threading
from datetime import datetime, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

import logging  # noqa: E402
from flask import url_for  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import today_ist  # noqa: E402

logging.disable(logging.ERROR)
app.config['WTF_CSRF_ENABLED'] = False
TODAY, fails, ids = today_ist(), [], []
OWNER, MUNSHI, MUKADAM, LABOUR = ('9811100%d' % n for n in range(901, 905))


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    A = R.create_owner('Malik', OWNER, 'Namuna', None, 'malik12345').account_id
    # Figures found nowhere else on a page.
    for n, (kind, rate) in enumerate((('monthly', {'monthly_salary': 18765}), ('daily', {'daily_rate': 543}),
                                      ('hourly', {'hourly_rate': 87}), ('project', {'project_rate': 54321}))):
        w = m.Worker(account_id=A, worker_id='ZP%d' % n, full_name='Zz %s' % kind, phone='980000000%d' % n,
                     department='Crushing', position='Helper', employee_type='Daily Wage', pay_type=kind, status='active',
                     join_date=TODAY - timedelta(days=40), overtime_enabled=True, overtime_rate=61, start_time=time(0, 0),
                     end_time=time(0, 1), bank_account_number='777788889999', upi_id='zz@bank', pan_number='ABCDE1234F', **rate)
        db.session.add(w)
        db.session.flush()
        ids.append(w.id)
        for d in range(1, 20):
            day = TODAY - timedelta(days=d)
            db.session.add(m.AttendanceRecord(account_id=A, worker_id=w.id, date=day, status='present', overtime_minutes=60,
                                              check_in_time=datetime.combine(day, time(8)), check_out_time=datetime.combine(day, time(19))))
        db.session.add(m.WorkerTransaction(account_id=A, worker_id=w.id, txn_type='advance', amount=1234, date=TODAY))
        db.session.add(m.WorkerModification(account_id=A, worker_id=w.id, mod_type='salary_change', field_name='Rate',
                                            old_value='17654', new_value='18765', effective_date=TODAY))
    for phone, role, extra in ((MUNSHI, 'attendance', {}), (LABOUR, 'worker', {'worker_id': ids[1]}),
                               (MUKADAM, 'worker', {'worker_id': ids[0], 'can_mark_attendance': True, 'can_record_transactions': True,
                                                    'assigned_worker_ids': ','.join(map(str, ids[1:]))})):
        u = m.User(username='u' + phone, email=phone + '@x.test', phone=phone, full_name='Zz ' + role, role=role, account_id=A, **extra)
        u.set_password('malik12345')
        db.session.add(u)
    db.session.commit()

SUMS = re.compile(r'₹\s*[\d,.]*\d|18,?765|17,?654|\b543\b|54,?321|1,?234\b|777788889999|zz@bank|ABCDE1234F')


def login(who):
    c = app.test_client()
    c.post('/login', data={'username': who, 'password': 'malik12345'})
    return c


def everywhere(client):
    """{address: the sums on it} for every page and answer there is."""
    found, opened = {}, 0
    for rule in app.url_map.iter_rules():
        if 'GET' not in rule.methods or rule.endpoint in ('static', 'logout'):
            continue
        for who in (ids if 'worker_id' in rule.arguments else ids[:1]):
            values = {a: {'worker_id': who, 'day': TODAY.isoformat(), 'lang': 'en'}.get(a, 1 if a.endswith('id') else 'x')
                      for a in rule.arguments}
            try:
                with app.test_request_context():
                    path = url_for(rule.endpoint, **values)
            except Exception:
                continue
            answer = client.get(path + '?code=ZP1')
            opened += 1
            text = re.sub(r'(?s)<style.*?</style>', '', answer.get_data().decode('utf-8', 'ignore')) if answer.status_code == 200 else ''
            sums = sorted(set(x.group(0) for x in SUMS.finditer(text)))
            if sums:
                found[path] = sums
    return found, opened


print('== every address there is ==')
found, opened = everywhere(login(MUNSHI))
check('many were opened', opened > 60)
check('the munshi: no money anywhere', found, {})
mine = {'/me', '/me/payslip', '/api/reminders'}
found, _ = everywhere(login(MUKADAM))
check('the mukadam: his own only', set(found) - mine, {'/worker/%d/account' % ids[0]})
found, _ = everywhere(login(LABOUR))
check('a labourer: his own only', set(found) - mine, {'/worker/%d/account' % ids[1]})
found, _ = everywhere(login(OWNER))
check('the owner: everything, as before', [p for p in ['/workers', '/api/attendance/day/%s' % TODAY] + [
    path % i for i in ids for path in ('/worker/%d', '/worker/%d/account')] if p not in found], [])

print('\n== what is said when a button is pressed ==')
for who, name in ((MUNSHI, 'the munshi'), (OWNER, 'the owner')):
    c = login(who)
    with app.app_context():
        m.AttendanceRecord.query.filter_by(date=TODAY).delete()
        for i in ids:
            db.session.add(m.AttendanceRecord(account_id=A, worker_id=i, date=TODAY, status='present',
                                              check_in_time=datetime.combine(TODAY, time(0, 0))))
        db.session.commit()
    said = ''
    for i in ids:
        for action in ('gone', 'present', 'absent', 'late', 'leave'):
            said += c.post('/mark_attendance', data={'worker_id': i, 'status': action, 'date': TODAY.isoformat()},
                           headers={'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest'},
                           follow_redirects=True).get_data(as_text=True)
    if name == 'the munshi':
        # Minutes are no money. At four past nine the overtime was 543 of them, and
        # 543 is a daily rate here.
        check('nothing of money to him', sorted(set(SUMS.findall(re.sub(r'Overtime: \d+ minutes', '', said)))), [])
        check('but he is told the overtime', bool(re.search(r'Overtime: \d+ minutes\.', said)))
    else:
        check('the owner is told what the overtime comes to', bool(re.search(r'Overtime: \d+ minutes \(₹', said)))
page = login(MUNSHI).get('/attendance').get_data(as_text=True)
check('no tabs that would turn him away', 'class="ep-tabs"' in page, False)
check('the owner has them', 'class="ep-tabs"' in login(OWNER).get('/attendance').get_data(as_text=True))
hindi = login(MUNSHI)
hindi.post('/language/hi')
with app.app_context():
    m.AttendanceRecord.query.filter_by(date=TODAY, worker_id=ids[1]).delete()
    db.session.add(m.AttendanceRecord(account_id=A, worker_id=ids[1], date=TODAY, status='present', check_in_time=datetime.combine(TODAY, time(0, 0))))
    db.session.commit()
said = hindi.post('/mark_attendance', data={'worker_id': ids[1], 'status': 'gone', 'date': TODAY.isoformat()},
                  headers={'Accept': 'application/json'}, follow_redirects=True).get_data(as_text=True)
check('in Hindi when he reads Hindi', ('ओवरटाइम:' in said or json.dumps('ओवरटाइम:')[1:-1] in said, 'Shift closed' in said), (True, False))

print('\n== on the phone ==')
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://127.0.0.1:%d' % server.server_port
exe = os.environ.get('UX_CHROME')
with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    for who, money_there in ((MUNSHI, False), (OWNER, True)):
        tab = browser.new_context(viewport={'width': 360, 'height': 740}, service_workers='block').new_page()
        broken = []
        tab.on('pageerror', lambda e: broken.append(str(e)))
        tab.goto(BASE + '/login')
        tab.fill('#signin-form [name=username]', who)
        tab.fill('#signin-form [name=password]', 'malik12345')
        tab.evaluate("document.getElementById('signin-form').requestSubmit()")
        tab.wait_for_url(lambda u: '/login' not in u)
        tab.goto(BASE + '/attendance')
        tab.evaluate("fetch('/api/attendance/day/%s').then(r => r.json()).then(d => dvRender(d.day || d))" % TODAY)
        tab.wait_for_timeout(500)
        panel = tab.evaluate("document.getElementById('day-panel-body').textContent")
        check('%s: the day panel lists the workers' % ('owner' if money_there else 'munshi'), 'Zz daily' in panel)
        check('  and money%s' % ('' if money_there else ' is not mentioned'), '1,234' in panel or 'Transactions' in panel, money_there)
        check('  and nothing broke', broken, [])
    browser.close()
server.shutdown()

print('\n' + ('ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)))
sys.exit(1 if fails else 0)
