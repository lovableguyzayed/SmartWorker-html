"""A worker who came late came to work.

Home counted only the status 'present'. A register filled in the evening marks
everybody late, and Home then said nobody had come and everybody was absent.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

from datetime import timedelta

import main  # noqa: F401
import bulk  # noqa: F401
import models as m
import routes as R
from app import app, db
from timeutil import today_ist

app.config['WTF_CSRF_ENABLED'] = False
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-60s %s' % (label, repr(got)[:28]))
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


OWNER, OTHER = '9811100201', '9811100202'
TODAY = today_ist()
with app.app_context():
    ACCOUNT = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    THEIRS = R.create_owner('Zz Doosra', OTHER, 'Zz2', None, 'doosra12345').account_id


def worker(name, status=None, on=TODAY, account=None, state='active'):
    with app.app_context():
        account = account or ACCOUNT
        w = m.Worker(account_id=account, worker_id='ZZ-' + name, full_name='Zz ' + name,
                     phone='9000000000', department='Zz', position='Zz', pay_type='daily',
                     daily_rate=500, status=state, employee_type='Daily Wage',
                     join_date=TODAY - timedelta(days=30))
        db.session.add(w)
        db.session.flush()
        if status:
            db.session.add(m.AttendanceRecord(account_id=account, worker_id=w.id,
                                              date=on, status=status))
        db.session.commit()


def cards(client, path):
    """{label: figure} as the page prints them."""
    page = client.get(path + '?lang=en').get_data(as_text=True)
    return dict((label, figure) for figure, label in re.findall(
        r'text-2xl font-bold">([^<]+)</div>\s*<div class="text-sm opacity-90">([^<]+)<', page))


client = app.test_client()
client.post('/login', data={'username': OWNER, 'password': 'malik12345'})
with client.session_transaction() as s:
    s['lang'] = 'en'

print('Three came, all late, one did not')
for n in ('Ek', 'Do', 'Teen'):
    worker(n, 'late')
worker('Chaar', 'absent')
home = cards(client, '/dashboard')
check('Home: present today', home.get('Present Today'), '3')
check('Home: absent today', home.get('Absent Today'), '1')
check('Home: attendance rate', home.get('Attendance Rate'), '75.0%')
check('Profile says the same as Home', cards(client, '/profile').get('Present Today'), '3')

print('On time and late together; leave and unmarked are not present')
worker('Paanch', 'present')
worker('Chhah', 'leave')
worker('Saat')
home = cards(client, '/dashboard')
check('Home: present today', home.get('Present Today'), '4')
check('Home: total', home.get('Total Workers'), '7')
check('Profile: present today', cards(client, '/profile').get('Present Today'), '4')

print('What must not be counted')
worker('Kal', 'late', on=TODAY - timedelta(days=1))
worker('Paraya', 'late', account=THEIRS)
worker('Band', 'present', state='inactive')
home = cards(client, '/dashboard')
check('yesterday, another business, a closed worker', home.get('Present Today'), '4')
check('present and absent add up to the total',
      int(home['Present Today']) + int(home['Absent Today']), int(home['Total Workers']))

print('Same figure as the Attendance screen for the day')
day = client.get('/api/attendance/day/' + TODAY.isoformat())
if day.status_code == 200:
    c = day.get_json()['day']['counts']
    check('present + late', c['present'] + c['late'], int(home['Present Today']))
else:
    check('day panel answers', day.status_code, 200)

print()
if fails:
    print('%d FAILED: %s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
