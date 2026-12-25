"""A worker who came late came to work, and one nobody marked is not absent.

Home counted only the status 'present'. A register filled in the evening marks
everybody late, and Home then said nobody had come and everybody was absent.

Home also counted as absent whoever had not been marked yet, while payroll paid
a monthly man for the same day. Each screen now says that nobody marked it.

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


def home_says(client):
    """{'came': '3', …} off the one card on Home."""
    page = client.get('/dashboard').get_data(as_text=True)
    return dict(re.findall(r'data-count="(came|away|unmarked)"[^>]*>(\d+)<', page),
                total=re.search(r'Workers: (\d+)', page).group(1))


client = app.test_client()
client.post('/login', data={'username': OWNER, 'password': 'malik12345'})
with client.session_transaction() as s:
    s['lang'] = 'en'

print('Three came, all late, one did not')
for n in ('Ek', 'Do', 'Teen'):
    worker(n, 'late')
worker('Chaar', 'absent')
home = home_says(client)
check('Home: present today', home['came'], '3')
check('Home: absent today', home['away'], '1')
check('Profile says the same as Home', cards(client, '/profile').get('Present Today'), '3')

print('On time and late together; leave and unmarked are not present')
worker('Paanch', 'present')
worker('Chhah', 'leave')
worker('Saat')
home = home_says(client)
check('Home: present today', home['came'], '4')
check('Home: total', home['total'], '7')
check('Profile: present today', cards(client, '/profile').get('Present Today'), '4')

print('What must not be counted')
worker('Kal', 'late', on=TODAY - timedelta(days=1))
worker('Paraya', 'late', account=THEIRS)
worker('Band', 'present', state='inactive')
home = home_says(client)
check('yesterday, another business, a closed worker', home['came'], '4')
check('absent is who was marked absent', home['away'], '1')


def to_mark(c=None):
    page = (c or client).get('/dashboard').get_data(as_text=True)
    left = int(re.search(r'data-count="unmarked"[^>]*>(\d+)<', page).group(1))
    # The button to mark is there when somebody is left, "everybody is marked" when not.
    shown = ['hidden' not in re.search(r'id="%s"\s+class="([^"]*)"' % which, page).group(1).split()
             for which in ('to-mark', 'all-marked')]
    assert shown == [left > 0, left == 0], shown
    return left


# Saat was never marked; Kal was, but yesterday.
check('not marked yet, on its own', to_mark(), 2)
check('on leave, on its own', 'On leave: 1' in client.get('/dashboard').get_data(as_text=True), True)
check('present, absent, leave and not marked add up to the total', 4 + 1 + 1 + to_mark(),
      int(home['total']))

print('Same figure as the Attendance screen for the day')
day = client.get('/api/attendance/day/' + TODAY.isoformat())
if day.status_code == 200:
    c = day.get_json()['day']['counts']
    check('present + late', c['present'] + c['late'], int(home['came']))
else:
    check('day panel answers', day.status_code, 200)


print('Who is not waiting to be marked')
with app.app_context():
    late = m.Worker.query.filter_by(worker_id='ZZ-Saat').one()
    late.join_date = TODAY + timedelta(days=3)
    db.session.commit()
check('one who joins on Monday', to_mark(), 1)
with app.app_context():
    site = m.Site(account_id=ACCOUNT, name='Zz Band')
    db.session.add(site)
    db.session.flush()
    kal = m.Worker.query.filter_by(worker_id='ZZ-Kal').one()
    db.session.add(m.ProjectAssignment(account_id=ACCOUNT, worker_id=kal.id, site_id=site.id,
                                       start_date=TODAY - timedelta(days=9)))
    db.session.add(m.ClosureDay(account_id=ACCOUNT, date=TODAY, reason='x', type='holiday',
                                scope='site', site_id=site.id, allow_attendance=False))
    munshi = m.User(username='zzmunshi', email='zz@x.test', phone='9811100203', full_name='Zz Munshi',
                    role='attendance', account_id=ACCOUNT)
    munshi.set_password('munshi12345')
    db.session.add(munshi)
    db.session.commit()
    SITE = site.id
check('one whose site is shut today', to_mark(), 0)
with app.app_context():
    m.ClosureDay.query.delete()
    other = m.Site(account_id=ACCOUNT, name='Zz Doosri')
    db.session.add(other)
    db.session.flush()
    m.User.query.filter_by(username='zzmunshi').one().assigned_site_ids = str(other.id)
    db.session.commit()
    OTHER_SITE = other.id
his = app.test_client()
his.post('/login', data={'username': '9811100203', 'password': 'munshi12345'})
with his.session_transaction() as s:
    s['lang'] = 'en'
check('the owner is told of him again', to_mark(), 1)
check('a munshi of another site is not', to_mark(his), 0)
with app.app_context():
    m.User.query.filter_by(username='zzmunshi').one().assigned_site_ids = str(SITE)
    db.session.commit()
check('his own munshi is', to_mark(his), 1)

print('Payroll says the same of a monthly man')
FIRST = TODAY.replace(day=1)
with app.app_context():
    def monthly(name, days):
        w = m.Worker(account_id=ACCOUNT, worker_id='ZZ-' + name, full_name='Zz ' + name,
                     phone='9000000000', department='Zz', position='Zz', pay_type='monthly',
                     monthly_salary=15000, status='active', employee_type='Full Time',
                     join_date=FIRST - timedelta(days=60))
        db.session.add(w)
        db.session.flush()
        for d in days:
            db.session.add(m.AttendanceRecord(account_id=ACCOUNT, worker_id=w.id,
                                              date=FIRST + timedelta(days=d), status='present'))
    monthly('Poora', range(TODAY.day))
    monthly('Aadha', range(1))
    monthly('Kabhi', ())
    db.session.commit()
page = client.get('/payroll?month=%d&year=%d' % (TODAY.month, TODAY.year)).get_data(as_text=True)
rows = {n: page[page.index('name-wrap">Zz ' + n):][:2500] for n in ('Poora', 'Aadha', 'Kabhi')}
said = {n: (re.findall(r'(\d+) unmarked day\(s\) being paid', r.split('name-wrap">Zz ', 2)[1]) or [None])[0]
        for n, r in rows.items()}
check('marked every day: nothing to say', said['Poora'], None)
if TODAY.day > 1:
    check('marked once: the other days are counted', said['Aadha'], str(TODAY.day - 1))
check('never marked: it already said so, once', [said['Kabhi'], 'Attendance never marked' in rows['Kabhi']],
      [None, True])

print()
if fails:
    print('%d FAILED: %s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
