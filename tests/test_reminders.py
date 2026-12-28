"""What the phone is told to remind of, for whom, and when.

The first part is the one that keeps the list honest: every table the app has,
and every date, sum of money and status in it, must have a decision in
reminders.DECIDED. A new one without fails here.

The Android side is tested on an emulator (.github/workflows/reminders.yml).

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta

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
import reminders  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from flask_login import login_user  # noqa: E402
from timeutil import IST  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
PASSWORD = 'malik12345'
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-62s %s' % (label, repr(got)[:28]))
    else:
        fails.append(label)
        print('  FAIL %-62s got=%r want=%r' % (label, got, want))


print('== everything the app keeps has a decision ==')
MONEY = re.compile(r'amount|paid|pay\b|_pay$|rate$|salary|balance|price|penalty_value|deduction|ceiling$')
needed = set()
for table in db.metadata.tables.values():
    needed.add(table.name)
    for c in table.columns:
        kind = str(c.type).split('(')[0]
        if kind in ('DATE', 'DATETIME', 'TIME') or c.name == 'status' or (
                kind in ('FLOAT', 'NUMERIC', 'INTEGER') and MONEY.search(c.name)):
            needed.add('%s.%s' % (table.name, c.name))
check('nothing is left out (decide it in reminders.DECIDED)', sorted(needed - set(reminders.DECIDED)), [])
check('nothing is decided that is not there', sorted(k for k in reminders.DECIDED if k not in needed), [])
keys = {k.key for k in reminders.KINDS}
check('each says a reminder that exists, or why not', sorted(
    k for k, v in reminders.DECIDED.items() if v not in keys and not re.match(r'no: .{8,}', v)), [])
check('and CLAUDE.md has the rule', 'uska notification' in open(os.path.join(ROOT, 'CLAUDE.md')).read(), True)

# Friday 25 December 2026, ten in the morning.
NOW = datetime(2026, 12, 25, 10, 0)
TODAY = NOW.date()
for module in (R, reminders):
    module.today_ist, module.now_ist = (lambda: TODAY), (lambda: NOW)
import ledger  # noqa: E402
ledger.today_ist = lambda: TODAY


def add(model, account, **k):
    row = model(account_id=account, **k)
    db.session.add(row)
    db.session.flush()
    return row.id


def person(account, name, **k):
    return add(m.Worker, account, **dict(dict(
        worker_id='ZZ-' + name, full_name='Zz ' + name, phone='9000000000', department='Z', position='Z',
        pay_type='daily', daily_rate=500, status='active', employee_type='x', overtime_enabled=False,
        join_date=date(2026, 9, 1)), **k))


def login(account, name, role, **k):
    u = m.User(username=name, email=name + '@x', full_name='Zz ' + name, role=role, account_id=account, **k)
    u.set_password(PASSWORD)
    db.session.add(u)
    db.session.flush()
    return u.id


with app.app_context():
    owner = R.create_owner('Zz Malik', '9811101401', 'Zz', None, PASSWORD)
    A, OWNER = owner.account_id, owner.id
    other = R.create_owner('Zz Doosra', '9811101402', 'Zz2', None, PASSWORD)
    B, OTHER = other.account_id, other.id
    for who in (owner, other):
        who.created_at = datetime(2026, 9, 1)
        db.session.get(m.Account, who.account_id).created_at = datetime(2026, 9, 1)
    RAM, SITA, MOHAN = person(A, 'Ram'), person(A, 'Sita'), person(A, 'Mohan')
    PARAYA = person(B, 'Paraya')
    # October worked and not paid, 12% PF off it; today two came, one of them in the morning.
    for d in range(1, 11):
        for w in (RAM, SITA):
            add(m.AttendanceRecord, A, worker_id=w, date=date(2026, 10, d), status='present')
    add(m.AttendanceRecord, A, worker_id=RAM, date=TODAY, status='present', check_in_time=datetime(2026, 12, 25, 8, 5))
    add(m.AttendanceRecord, A, worker_id=SITA, date=TODAY, status='absent')
    add(m.WorkerTransaction, A, worker_id=RAM, txn_type='advance', amount=300, date=TODAY, created_at=NOW)
    add(m.Project, A, name='Zz Sadak', status='active', deadline=TODAY + timedelta(days=3))
    add(m.Project, A, name='Zz Pul', status='active', deadline=TODAY + timedelta(days=3))
    add(m.Project, A, name='Zz Purana', status='active', deadline=TODAY - timedelta(days=1))
    add(m.Project, A, name='Zz Hua', status='completed', deadline=TODAY + timedelta(days=1))
    add(m.ProjectAssignment, A, worker_id=MOHAN, start_date=date(2026, 9, 1), end_date=TODAY + timedelta(days=1), status='active')
    add(m.ClosureDay, A, date=TODAY + timedelta(days=2), reason='Zz Mela', type='holiday', scope='company', allow_attendance=False)
    add(m.StatutoryDeduction, A, name='PF', percent=12, enabled=True)
    MUNSHI = login(A, 'munshi', 'attendance')
    RAM_LOGIN = login(A, 'ram', 'worker', worker_id=RAM)
    MUKADAM = login(A, 'mukadam', 'worker', worker_id=SITA, can_mark_attendance=True, assigned_worker_ids=str(MOHAN))
    db.session.commit()


def plan(user, now=NOW, off=(), lang='en'):
    global NOW, TODAY
    keep, NOW, TODAY = (NOW, TODAY), now, now.date()
    try:
        with app.test_request_context('/api/reminders'):
            from flask import session
            session['lang'] = lang
            u = db.session.get(m.User, user)
            login_user(u)
            R.g.account_id = u.account_id
            reminders._KEPT.clear()
            return reminders.plan(off=off)[1]
    finally:
        NOW, TODAY = keep


def at(item):
    return datetime.fromtimestamp(item['at'] / 1000, IST).strftime('%d %H:%M')


def of(items, kind):
    return [(at(i), i['title'], i['body'], i['url']) for i in items if i['kind'] == kind]


mine = plan(OWNER)
print('\n== the owner, on the 25th at ten ==')
check('attendance today: who is left, twice', of(mine, 'attendance')[:2], [
    ('25 11:00', 'Attendance not marked: 1 workers', 'Press to mark it now.', '/attendance'),
    ('25 18:00', 'Attendance not marked: 1 workers', 'The day is nearly over. Mark it before it is forgotten.', '/attendance')])
check('not on the closed day', [x[0] for x in of(mine, 'attendance') if x[0].startswith('27')], [])
check('gone home not pressed, by name', of(mine, 'still_here')[0],
      ('25 20:00', '"Gone home" is not pressed: 1', 'Zz Ram. Overtime is added only then.', '/attendance'))
check('two projects are one message', of(mine, 'projects'), [
    ('25 09:00', 'Past its last day: Zz Purana', 'If it is done, write the day it was finished.', '/settings?tab=projects'),
    ('25 09:00', 'In 3 days: Zz Sadak, Zz Pul has to be finished', 'If it is done, write the day it was finished.', '/settings?tab=projects'),
    ('27 09:00', 'Tomorrow: Zz Sadak, Zz Pul has to be finished', 'If it is done, write the day it was finished.', '/settings?tab=projects'),
    ('28 09:00', 'Today is the last day: Zz Sadak, Zz Pul', 'If it is done, write the day it was finished.', '/settings?tab=projects'),
    ('29 09:00', 'Past its last day: Zz Sadak, Zz Pul', 'If it is done, write the day it was finished.', '/settings?tab=projects'),
    ('01 09:00', 'Past its last day: Zz Purana', 'If it is done, write the day it was finished.', '/settings?tab=projects')])
check('what came this morning still holds until the evening', {i['until'] - i['at'] for i in mine if at(i) == '25 09:00'}, {12 * 36e5})
check('the posting', [(x[0], x[1]) for x in of(mine, 'postings')],
      [('25 09:00', 'Tomorrow the posting ends: Zz Mohan'), ('26 09:00', 'The posting ends today: Zz Mohan'), ('27 09:00', 'The posting has ended: Zz Mohan')])
check('the closed day', [(x[0], x[1]) for x in of(mine, 'holidays')],
      [('26 18:30', 'Closed tomorrow: Zz Mela'), ('27 08:15', 'Closed today: Zz Mela')])
check('no backup, every day until there is one', [x[0] for x in of(mine, 'backup')],
      ['%s 10:00' % d for d in ('25', '26', '27', '28', '29', '30', '31', '01')])
check('Monday: everything owed', of(mine, 'all_dues'),
      [('28 09:30', 'Wages still owed: ₹8,940', '2 workers are waiting. Oldest: October.', '/dues')])
check('the first: last month\'s wages', of(mine, 'last_month_pay')[0][:2], ('01 10:00', 'December wages: ₹8,940 to pay'))
check('60 days after October', [x[:3] for x in of(mine, 'old_dues')],
      [('30 10:30', '₹8,500 owed for 60 days', 'Zz Ram, Zz Sita')])
check('Wednesday: what is left half done', of(mine, 'stuck_work'),
      [('30 10:00', 'No recovery code for a forgotten password', 'Press to finish it.', '/profile')])
check('today\'s account at nine at night', of(mine, 'day_account')[0],
      ('25 21:00', 'Today: 1 present, 1 absent', '₹300 given. Not marked: 1.', '/dashboard'))
check('the other days\' only if the phone can ask', {i['fresh'] for i in mine if i['kind'] == 'day_account'
      and not i['id'].endswith('20261225')}, {True})
check('every address opens', sorted({i['url'] for i in mine if app.test_client().get(i['url']).status_code == 404}), [])
check('no two have the same name', len({i['id'] for i in mine}), len(mine))
check('all are at most seven days off, in order', (max(i['at'] for i in mine) - min(i['at'] for i in mine) < 8 * 864e5,
      [i['at'] for i in mine] == sorted(i['at'] for i in mine)), (True, True))
check('quiet from nine to eight', [at(i) for i in mine if i['kind'] != 'day_account'
      and not '08:00' <= at(i)[3:] < '21:00'], [])
check('switched off: not in it', of(plan(OWNER, off=('attendance', 'backup')), 'attendance'), [])

print('\n== other days ==')
check('the 12th, 14th and 15th: PF', [x[0] for x in of(plan(OWNER, datetime(2026, 12, 10, 7, 0)), 'deposits')],
      ['12 10:00', '14 10:00', '15 10:00'])
check('for last month', 'For November' in of(plan(OWNER, datetime(2026, 12, 10, 7, 0)), 'deposits')[0][2], True)
check('15, 30, 45 days after October', [plan(OWNER, datetime(2026, 10, 31, 7) + timedelta(days=n)) and of(
      plan(OWNER, datetime(2026, 10, 31, 7) + timedelta(days=n)), 'old_dues')[0][1] for n in (15, 30, 45)],
      ['₹8,800 owed for 15 days', '₹8,800 owed for 30 days', '₹8,500 owed for 45 days'])
two = [{'name': 'Zz Ram', 'id': RAM, 'owed': 500, 'before': 500, 'since': datetime(2026, 10, 31).date()},
       {'name': 'Zz Sita', 'id': SITA, 'owed': 200, 'before': 200, 'since': datetime(2026, 11, 30).date()}]
as_it_is, reminders._owed = reminders._owed, lambda: two
check('two months late on one day: one message', of(plan(OWNER, datetime(2026, 12, 30, 7)), 'old_dues'),
      [('30 10:30', '₹700 owed for 30 days or more', '60 days: ₹500 · Zz Ram\n30 days: ₹200 · Zz Sita', '/dues')])
reminders._owed = as_it_is
check('three days before a closed day', of(plan(OWNER, datetime(2026, 12, 24, 7)), 'holidays')[0][:2],
      ('24 18:30', 'Closed on 27 December: Zz Mela'))

print('\n== done is done ==')
with app.app_context():
    add(m.AttendanceRecord, A, worker_id=MOHAN, date=TODAY, status='present', check_in_time=datetime(2026, 12, 25, 15))
    db.session.query(m.AttendanceRecord).filter_by(worker_id=RAM, date=TODAY).one().check_out_time = NOW
    db.session.get(m.Account, A).last_backup_at = NOW
    for w in (RAM, SITA):
        add(m.WorkerTransaction, A, worker_id=w, txn_type='wage_payment', amount=6000, date=TODAY, created_at=NOW)
    db.session.commit()
after = plan(OWNER)
check('attendance today', [x[0] for x in of(after, 'attendance') if x[0].startswith('25')], [])
check('gone home today', [x[0] for x in of(after, 'still_here') if x[0].startswith('25')], [])
check('backup: not for a week', [x[0] for x in of(after, 'backup')], ['01 10:00'])
check('old dues', of(after, 'old_dues'), [])

print('\n== whose it is ==')
theirs = plan(OTHER)
check('another business: nothing of ours', re.findall('Ram|Sita|Mohan|Sadak|Mela', str(theirs)), [])
check('the munshi: his work, and no money', ({i['kind'] for i in plan(MUNSHI)}, '₹' in str(plan(MUNSHI))),
      ({'attendance', 'still_here', 'holidays'}, False))
his = plan(RAM_LOGIN)
check('a worker: money written in his own name, and nothing else', ({i['kind'] for i in his}, his[0]['title'],
      his[0]['url'], his[0]['now']), ({'money_for_me'}, '₹6,300 written as given to you', '/worker/%d/account' % RAM, True))
check('a mukadam: his team, on his own screen', {(i['kind'], i['url']) for i in plan(MUKADAM) if i['kind'] == 'attendance'},
      {('attendance', '/me/team')})
check('and not the owner\'s accounts', {i['kind'] for i in plan(MUKADAM)} & {
      'all_dues', 'day_account', 'week_account', 'old_dues', 'backup', 'security'}, set())

print('\n== over the wire ==')


def client(who, password=PASSWORD):
    c = app.test_client()
    c.post('/login', data={'username': who, 'password': password})
    return c


c = client('9811101401')
got = c.get('/api/reminders')
check('the answer', (got.status_code, got.headers['Cache-Control'], got.get_json()['success']), (200, 'no-store', True))
nobody = app.test_client().get('/api/reminders')
check('signed out: says so and nothing more', (nobody.status_code, nobody.get_json()),
      (401, {'success': False, 'signed_out': True}))
check('no password, number or token in it', re.findall(r'pass12345|malik12345|98111|pbkdf|scrypt|csrf', got.get_data(as_text=True)), [])
page = c.get('/reminders').get_data(as_text=True)
# A free database at Render has a day on which it is shut; this one has none (test_database_home).
check('a switch for each', set(re.findall('data-remind-kind="([a-z_]+)"', page)) , {k.key for k in reminders.KINDS} - {'money_for_me', 'database'})
w = client('ram')
check('a worker opens his own, with his own switch', (w.get('/reminders').status_code,
      re.findall('data-remind-kind="([a-z_]+)"', w.get('/reminders').get_data(as_text=True))), (200, ['money_for_me']))
check('Home asks once, and only in the app', 'id="remind-card" class="hidden' in c.get('/dashboard').get_data(as_text=True), True)

print('\n== safety ==')


def security():
    with app.app_context():
        return [(n.title, n.body.split(' · ')[0]) for n in m.Notification.query.filter_by(
            account_id=A, category='security').order_by(m.Notification.id)]


with app.app_context():
    m.Notification.query.delete()
    db.session.commit()
c = client('9811101401')
check('a phone this login was never used on', security(), [('Signed in on a new phone', 'Zz Malik')])
c.post('/logout')
c.post('/login', data={'username': '9811101401', 'password': PASSWORD})
check('the same phone again: nothing', len(security()), 1)
first = next(i for i in plan(OWNER) if i['kind'] == 'security')
check('it is sent at once', (first['kind'], first['title'], first['now'], first['url']),
      ('security', 'Signed in on a new phone', True, '/notifications'))
c.post('/profile', data={'action': 'change_password', 'current_password': PASSWORD,
                         'new_password': 'nayamalik123', 'confirm_password': 'nayamalik123'})
check('a changed password', security()[-1], ('Password changed', 'Zz Malik'))
check('without the password', 'nayamalik' in str(plan(OWNER)), False)
c.post('/notifications/mark_read')
check('read: gone', of(plan(OWNER), 'security'), [])
check('the munshi is not told of the owner\'s', of(plan(MUNSHI), 'security'), [])

print('\n== in Hindi ==')
with app.app_context():
    db.session.query(m.Notification).update({'is_read': False})
    db.session.get(m.Account, A).last_backup_at = None
    db.session.commit()
english = set()
for user, when in ((OWNER, NOW), (OWNER, datetime(2026, 12, 10, 7)), (OWNER, datetime(2026, 11, 14, 7)), (RAM_LOGIN, NOW)):
    for i in plan(user, when, lang='hi'):
        text = re.sub(r'Zz \w+|\bPF\b', '', i['title'] + ' ' + i['body'])
        english |= set(re.findall('[A-Za-z]{3,}', text)) - {'Dec', 'Oct'}
check('no English left', sorted(english), [])
c.post('/language/hi')
page = re.sub(r'(?s)<script.*?</script>|<style.*?</style>|data-texts=\'.*?\'', '', c.get('/reminders').get_data(as_text=True))
main_part = re.sub('<[^>]+>|{#.*?#}', ' ', page[page.index('<main'):page.index('</main>')])
check('nor on the screen', set(re.findall('[A-Za-z]{3,}', main_part)) - {'Android', 'ESI'}, set())

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('ALL PASS')
