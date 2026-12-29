"""An answer to the phone says what became of this entry, and of no other.

What is said after a form is kept for the next screen. An entry that came from
the phone in between, a payment that had waited or a mark on the day's list,
was answered with that as well. So an advance of 500 was written on the server,
and the phone was told "not saved: the amount must be more than nothing", which
was about the one before it. And the message was then never shown to anybody.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile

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

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
T = R.today_ist()
OWNER, MUNSHI = '9811107101', '9811107102'
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    ids = []
    for n in range(4):
        w = m.Worker(account_id=ACC, worker_id='CO00%d' % (n + 1), full_name='Zz %d' % n, phone='981110720%d' % n, department='Construction', position='x', employee_type='Daily Wage',
                     status='active', join_date=T, pay_type='daily', daily_rate=500)
        db.session.add(w)
        db.session.flush()
        ids.append(w.id)
    munshi = m.User(username=MUNSHI, email='mu@x.test', phone=MUNSHI, full_name='Mu', role='attendance', account_id=ACC, can_add_workers=True)
    munshi.set_password('malik12345')
    db.session.add(munshi)
    db.session.commit()


def person(phone):
    authguard.reset_for_tests()
    client = app.test_client()
    client.post('/login', data={'username': phone, 'password': 'malik12345'})
    client.post('/language/en')
    return client


def pay(client, amount, headers=None):
    return client.post('/transactions/save', data={'worker_id': ids[0], 'txn_type': 'advance', 'amount': amount, 'date': T.isoformat()}, headers=headers or {})


def later(n):
    return {'X-Once': 'said-now-%04d' % n, 'X-Waited': '30', 'Accept': 'application/json'}


def notes(client, path):
    return [text.strip() for text in re.findall(r'(?s)class="alert .*?<span[^>]*>(.*?)</span>', client.get(path).get_data(as_text=True))]


def rows(model):
    with app.app_context():
        return db.session.query(model).execution_options(include_all_tenants=True).count()


malik = person(OWNER)
REASON = 'Transaction amount must be greater than zero.'
pay(malik, '-5')
said = pay(malik, '500', later(1)).get_json()
check('a payment that waited: written, and called written', (rows(m.WorkerTransaction), said['success'], [one['text'] for one in said['messages']]),
      (1, True, ['Advance Salary of ₹500 saved for Zz 0. Payroll updates automatically.']))
check('  what was said about the one before is still there for the screen, once', (notes(malik, '/transactions'), notes(malik, '/transactions')), ([REASON], []))
said = pay(malik, '-7', later(2)).get_json()
check('  one that is not accepted is called so', (said['success'], [one['text'] for one in said['messages']]), (False, [REASON]))
check('  and is not said on a screen as well', notes(malik, '/transactions'), [])

pay(malik, '-5')
said = malik.post('/api/mark_attendance', data={'worker_id': ids[1], 'status': 'present', 'date': T.isoformat()}).get_json()
check('a mark on the list', (rows(m.AttendanceRecord), said['success'], REASON in str(said)), (1, True, False))
said = malik.post('/api/attendance/bulk', data={'action': 'absent', 'bulk_action': '1', 'status': 'absent', 'date': T.isoformat()}).get_json()
check('and all the others', (rows(m.AttendanceRecord), said['success'], REASON in str(said)), (4, True, False))
check('  the message has waited through both', notes(malik, '/transactions'), [REASON])

munshi = person(MUNSHI)
munshi.get('/transactions')             # not for a munshi: "ask the owner" waits for the next screen
said = munshi.post('/add_worker', data={'full_name': 'Zz new', 'phone': '9811107300'}, headers=later(3)).get_json()
check('a new worker from a munshi', (said['success'], said.get('worker', {}).get('name')), (True, 'Zz new'))
said = munshi.post('/api/mark_attendance', data={'worker_id': said['worker']['id'], 'status': 'present', 'date': T.isoformat()}).get_json()
check('  and their mark', said['success'])

print('\n== whose screens a phone asks for by itself ==')
asks = lambda client, path: re.search(r'data-asks="([^"]*)"', client.get(path).get_data(as_text=True)).group(1).split()
check('the owner\'s: the four that show an entry', sorted(asks(malik, '/dashboard')), ['/attendance', '/dashboard', '/transactions', '/workers'])
check('  on a screen without the bar at the foot too', sorted(asks(malik, '/dues')), ['/attendance', '/dashboard', '/transactions', '/workers'])
check('a munshi\'s: none that says "ask the owner"', [path for path in asks(munshi, '/attendance') if munshi.get(path).status_code != 200], [])
check('nobody signed in: none', asks(app.test_client(), '/login'), [])

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
