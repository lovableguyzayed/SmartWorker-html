"""The penalty of a job that is late, and what it may come to.

A job of ₹20,000 at ₹1,000 for each day it is late: two months later the worker owed
₹41,000 for having worked. And it was cut for days that had not come, the whole month
on its first day; for months after the worker had left; and on, for a job that was
called finished with no day written.

Only the owner can say what was agreed (Step 74). Until then nothing moves, and the
bell tells of the jobs it is about, with what is owed either way. A job written from
now on is cut for the days it has been late, up to its price. Every sum here is worked
out by hand, a hundred made-up jobs are counted day by day apart from the app, and a
month that is paid stays as it was paid.

Runs on a database of its own, made here and thrown away.
"""
import csv
import html as _html
import io
import json
import os
import random
import re
import sys
import tempfile
import threading
from datetime import date, datetime, time, timedelta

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
import timeutil  # noqa: E402
from app import app, db  # noqa: E402
from flask_login import login_user  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
OWNER, OTHER, MUNSHI, NEW, PASSWORD = '9811107401', '9811107402', '9811107403', '9811107404', 'malik12345'
ALL = {'include_all_tenants': True}
fails = []


class Clock(datetime):
    """The 5th of December, or another day."""
    DAY = date(2026, 12, 5)

    @classmethod
    def now(cls, tz=None):
        return datetime(cls.DAY.year, cls.DAY.month, cls.DAY.day, 12, 0, tzinfo=tz)


timeutil.datetime = Clock


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


OCT = lambda day: date(2026, 10, day)
NOV = lambda day: date(2026, 11, day)
DEC = lambda day: date(2026, 12, day)
#: A job of ₹20,000 from the 1st of October, whose last day was the 20th of November, at ₹100 a day; and it
#: is the 5th of December. So November had ten late days, and December has had five, of its 31.
#: {who: (the jobs, the worker, the posting, what is owed as it was, and with the limit, what December came
#: to as it was, and with the limit)}
PEOPLE = {
    'Zz Chalu': ([{}], {}, {}, 15900, 18500, -3100, -500),
    'Zz Pura': ([dict(status='completed', completion_date=NOV(25))], {}, {}, 19500, 19500, 0, 0),
    'Zz Bina Din': ([dict(status='completed')], {}, {}, 15900, 18500, -3100, -500),
    'Zz Rakha': ([dict(status='archived')], {}, {}, 15900, 18500, -3100, -500),
    'Zz Utha Liya': ([{}], {}, dict(end_date=NOV(22)), 19800, 19800, 0, 0),
    'Zz Gaya': ([{}], dict(status='inactive', left_on=DEC(2)), {}, 15900, 18800, -3100, -200),
    # Five in a hundred of ₹20,000 is ₹1,000 a day.
    'Zz Pratishat': ([dict(penalty_type='percent', penalty_value=5)], {}, {}, -21000, 5000, -31000, -5000),
    'Zz Do Kaam': ([{}, dict(penalty_value=300)], {}, {}, 3600, 14000, -12400, -2000),
    # One that has the limit from the start and was finished on the 25th, five days late, and one of before.
    'Zz Naya Purana': ([dict(status='completed', completion_date=NOV(25), penalty_value=300, penalty_stops=True), {}], {}, {}, 14400, 17000, -3100, -500),
    'Zz Der Se Aaya': ([{}], {}, dict(start_date=DEC(1)), 16900, 19500, -3100, -500),
    # The job was late before the worker came, on the 10th: 22 days of October, and not all of them.
    'Zz Naya Aadmi': ([dict(deadline=date(2026, 9, 1))], dict(join_date=OCT(10)), dict(start_date=date(2026, 9, 1)), 10800, 14300, -3100, -500),
    # The account starts on the 1st of December with ₹5,000 owed. What was late before then is in that.
    'Zz Khata': ([{}], dict(account_from=DEC(1), opening_balance=5000), {}, 21900, 24500, 16900, 19500),
    # On a daily wage until the 14th of November, and by the job from the 15th: 16 days of it, and not 29.
    'Zz Theka Baad Me': ([dict(deadline=NOV(1))], {}, {}, 14000, 17900, -3100, -500),
    # By the job until the last of November, 41 days late at ₹1,000, and on a daily wage since.
    'Zz Ab Roz': ([dict(deadline=OCT(20), penalty_value=1000)], dict(pay_type='daily', project_rate=None, daily_rate=500), {}, -21000, 0, 0, 0),
    # One in a hundred: ₹50 a day while the price was ₹5,000, until the 10th of November, and then ₹200. A price put right is the price.
    'Zz Bhav Badla': ([dict(deadline=OCT(20), penalty_type='percent', penalty_value=1)], {}, {}, 7250, 10800, -6200, -1000),
    # Gone on the last of November: the account ends there.
    'Zz Navambar Me Gaya': ([{}], dict(status='inactive', left_on=NOV(30)), {}, 19000, 19000, 0, 0),
    # The same, and the last money came on the 3rd of December, so the account goes on to there.
    'Zz Baad Me Liya': ([{}], dict(status='inactive', left_on=NOV(30)), {}, 10900, 14000, 0, 0),
    # Begins next week.
    'Zz Agle Hafte': ([{}], dict(join_date=DEC(10)), dict(start_date=DEC(1)), 0, 0, 0, 0),
    'Zz Roz Wala': ([{}], dict(pay_type='daily', project_rate=None, daily_rate=500), {}, 500, 500, 500, 500),
    'Zz Sasta': ([dict(penalty_value=1000)], dict(project_rate=5000), {}, -36000, 0, -31000, 0),
    # Not late yet, and eleven days of it were cut already. The next is not even due in this month.
    'Zz Abhi Nahi': ([dict(deadline=DEC(20))], {}, {}, 18900, 20000, -1100, 0),
    'Zz Agle Mahine': ([dict(deadline=date(2027, 1, 10))], {}, {}, 20000, 20000, 0, 0),
    'Zz Bina Jurmana': ([dict(penalty_type='none')], {}, {}, 20000, 20000, 0, 0),
    # All of it in December: the price, and 28 days or two.
    'Zz Isi Mahine': ([dict(deadline=DEC(3))], dict(join_date=DEC(1)), dict(start_date=DEC(1)), 17200, 19800, 17200, 19800),
    'Zz Isi Mahine Do': ([dict(deadline=DEC(3))], dict(join_date=DEC(1)), dict(start_date=DEC(1)), 17200, 19800, 17200, 19800),
}
#: The jobs that are asked about: {job: {who: what is owed if this one alone gets the limit}}
ASKED = {'Kaam ' + name[3:]: {name: row[4]} for name, row in PEOPLE.items() if row[3] < row[4] and len(row[0]) == 1}
ASKED.update({'Kaam Do Kaam': {'Zz Do Kaam': 6200}, 'Kaam Do Kaam 2': {'Zz Do Kaam': 11400}, 'Kaam Naya Purana 2': {'Zz Naya Purana': 17000}})
ID, CODE, JOB = {}, {}, {}


def person(account, name, **k):
    code = 'LJ%03d' % len(CODE)
    w = m.Worker(**dict(dict(account_id=account, worker_id=code, full_name=name, phone='9000074%03d' % len(CODE), department='Civil', position='Mistri',
                             employee_type='Contract', status='active', pay_type='project', project_rate=20000, join_date=OCT(1), overtime_enabled=False), **k))
    db.session.add(w)
    db.session.flush()
    ID[name], CODE[name] = w.id, code
    return w


def job(account, name, **k):
    row = m.Project(**dict(dict(account_id=account, name=name, start_date=OCT(1), deadline=NOV(20), penalty_type='fixed', penalty_value=100), **k))
    db.session.add(row)
    db.session.flush()
    # As one that was closed before the app kept the day.
    row.closed_on = None
    JOB[name] = row.id
    return row


def post_there(w, project, **k):
    db.session.add(m.ProjectAssignment(**dict(dict(account_id=w.account_id, worker_id=w.id, project_id=project.id, start_date=OCT(1)), **k)))


with app.app_context():
    malik = R.create_owner('Zz Malik', OWNER, 'Zz Crusher', None, PASSWORD)
    A, OWNER_ID = malik.account_id, malik.id
    B = R.create_owner('Zz Paraya', OTHER, 'Zz Doosra', None, PASSWORD).account_id
    munshi = m.User(username='lj3', email='lj3@x.test', phone=MUNSHI, full_name='Zz Munshi', role='attendance', account_id=A)
    munshi.set_password(PASSWORD)
    db.session.add(munshi)
    for name, (jobs, worker, posting, *_) in PEOPLE.items():
        w = person(A, name, **worker)
        for n, how in enumerate(jobs):
            post_there(w, job(A, 'Kaam ' + name[3:] + (' %d' % (n + 1) if n else ''), **how), **posting)
    db.session.add(m.AttendanceRecord(account_id=A, worker_id=ID['Zz Roz Wala'], date=DEC(1), status='present'))
    db.session.add(m.WorkerTransaction(account_id=A, worker_id=ID['Zz Baad Me Liya'], txn_type='wage_payment', amount=5000, date=DEC(3)))
    over_now = db.session.get(m.Worker, ID['Zz Ab Roz'])
    db.session.add(m.WorkerTerms(account_id=A, worker_id=over_now.id, until=NOV(30), terms=json.dumps(dict(R.terms.of(over_now), pay_type='project', project_rate=20000))))
    changed = db.session.get(m.Worker, ID['Zz Bhav Badla'])
    db.session.add(m.WorkerTerms(account_id=A, worker_id=changed.id, until=NOV(10), terms=json.dumps(dict(R.terms.of(changed), project_rate=5000))))
    was_daily = db.session.get(m.Worker, ID['Zz Theka Baad Me'])
    db.session.add(m.WorkerTerms(account_id=A, worker_id=was_daily.id, until=NOV(14), terms=json.dumps(dict(R.terms.of(was_daily), pay_type='daily', daily_rate=400))))
    # Three in one job, and one of them was taken off it on the 22nd.
    both = job(A, 'Kaam Saath Ka')
    post_there(person(A, 'Zz Saathi Teen', project_rate=30000), both)
    post_there(person(A, 'Zz Saathi Ek'), both)
    post_there(person(A, 'Zz Saathi Do'), both, end_date=NOV(22))
    # There, away, and there again; and there twice over on the same days.
    again = person(A, 'Zz Dobara')
    twice = job(A, 'Kaam Dobara')
    post_there(again, twice, end_date=NOV(22))
    post_there(again, twice, start_date=DEC(1))
    over = person(A, 'Zz Ek Saath')
    post_there(over, job(A, 'Kaam Ek Saath'))
    post_there(over, m.Project.query.execution_options(**ALL).filter_by(name='Kaam Ek Saath').one(), start_date=NOV(1))
    # Taken off on the 3rd, and there again for the 5th alone. Only the last of the two was ever counted for a month: with the limit more would be cut, so it is not asked.
    pieces, bits = person(A, 'Zz Tukde'), job(A, 'Kaam Tukde')
    post_there(pieces, bits, end_date=DEC(3))
    post_there(pieces, bits, start_date=DEC(5), end_date=DEC(5))
    post_there(person(B, 'Zz Unka'), job(B, 'Kaam Unka'))
    db.session.commit()
PEOPLE.update({'Zz Saathi Teen': (0, 0, 0, 25900, 28500, -3100, -500), 'Zz Saathi Ek': (0, 0, 0, 15900, 18500, -3100, -500), 'Zz Saathi Do': (0, 0, 0, 19800, 19800, 0, 0),
               'Zz Tukde': (0, 0, 0, 18900, 18900, -100, -100), 'Zz Dobara': (0, 0, 0, 16700, 19300, -3100, -500), 'Zz Ek Saath': (0, 0, 0, 15900, 18500, -3100, -500)})
ASKED.update({'Kaam Saath Ka': {'Zz Saathi Ek': 18500, 'Zz Saathi Teen': 28500}, 'Kaam Dobara': {'Zz Dobara': 19300}, 'Kaam Ek Saath': {'Zz Ek Saath': 18500}})


def login(mobile, lang='en'):
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': PASSWORD})
    with c.session_transaction() as s:
        s['lang'] = lang
    return c


owner, other = login(OWNER), login(OTHER)


def page(path, c=None):
    return (c or owner).get(path).get_data(as_text=True)


def words(html):
    return re.sub(r'\s+', ' ', _html.unescape(re.sub(r'<[^>]+>', ' ', re.sub(r'(?s)<!--.*?-->|<(script|style).*?</\1>', ' ', html)))).strip()


def inside(html, opens):
    """The words of one section."""
    return words(html[html.index(opens):].split('</section>')[0].split('>', 1)[1]) if opens in html else None


def rupees(text):
    return float(re.sub(r'[₹,\s+]', '', text).replace('−', '-'))


def post(path, c=None, **data):
    return words((c or owner).post(path, data=data, follow_redirects=True).get_data(as_text=True))


def sheet(path):
    rows = list(load_workbook(io.BytesIO(owner.get(path).data)).worksheets[0].iter_rows(values_only=True))
    head = next(i for i, row in enumerate(rows) if row[0] == 'Worker ID')
    return {row[0]: dict(zip(rows[head], row)) for row in rows[head + 1:] if row[0]}


def slip(name, month=12, year=2026, c=None, path='/payroll/slip/%d?month=%d&year=%d'):
    """(the figure in the box, what its lines add up to, {the line about the delay: its sum})"""
    html = page(path % (ID[name], month, year) if '%d' in path else path, c)
    lines = {words(a): words(b) for a, b in re.findall(r'(?s)<div class="pay-row">\s*<span[^>]*>(.*?)</span>\s*<span[^>]*>(.*?)</span>\s*</div>', html)}
    parts = [v for k, v in lines.items() if k.startswith('Base Pay') or v[:1] in '+−' and not k.startswith('Total')]
    return (rupees(re.search(r'text-2xl font-bold mt-0.5 leading-snug">([^<]+)<', html).group(1)), round(sum(map(rupees, parts)), 2),
            {k: v for k, v in lines.items() if k.startswith('Project Delay Penalty')})


def balance(name, c=None):
    return float(re.search(r'data-owed="%d" data-base="([^"]+)"' % ID[name], page('/worker/%d/account' % ID[name], c)).group(1))


def owed():
    """{who: what is owed}, where the account and the sheet of wages owed say the same."""
    dues = sheet('/dues/export.xlsx')
    return {name: {balance(name), float(dues[CODE[name]]['Still Owed'])} for name in PEOPLE}


def december(names):
    """{who: every sum that a screen or a sheet has for December}, but for those who are on
    none: they have left and there is nothing to pay them for it, or they have not begun."""
    cards = dict(re.findall(r'(?s)data-ms-item="(\d+)".*?font-bold text-accent whitespace-nowrap">([^<]+)<', page('/payroll?month=12&year=2026')))
    rows = {r['Worker ID']: r for r in csv.DictReader(io.StringIO(page('/payroll/export.csv?month=12&year=2026').lstrip('\ufeff')))}
    book, found = sheet('/payroll/export.xlsx?month=12&year=2026'), {}
    for name in set(names) - AWAY:
        row, x = rows[CODE[name]], book[CODE[name]]
        found[name] = {*slip(name)[:2], rupees(cards[str(ID[name])]), float(row['Net Payable (INR)']), round(float(row['Gross Pay (INR)']) - float(row['Deductions (INR)']), 2),
                       x['Net Payable'], round(x['Gross Pay'] - x['Deductions'], 2)}
    return found


def listed(c=None):
    """{job: {who: (owed with the limit, owed as it is)}}, as the screen says it."""
    found = {}
    for part in page('/payroll/late-jobs', c).split('data-late-job="')[1:]:
        name = words(re.search(r'(?s)<h2[^>]*>(.*?)</h2>', part).group(1))
        who = [words(x).split(', Price')[0] for x in re.findall(r'(?s)<p class="text-sm text-gray-600 mt-1 break-words">(.*?)</p>', part)]
        ways = [[rupees(x) for x in re.findall(r'Still owed: (\S+)', words(b))] for b in re.findall(r'(?s)<button.*?</button>', part)]
        found[name] = {w: (then, now) for w, then, now in zip(who, *ways)}
    return found


def say(name, answer, shown=None, c=None):
    """An answer on the screen that is open now, or on one from before."""
    if shown is None:
        found = re.search(r'(?s)data-late-job="%d".*?name="shown" value="([^"]*)"' % JOB[name], page('/payroll/late-jobs'))
        shown = found.group(1) if found else ''
    return post('/settings/project/%d/penalty' % JOB[name], c=c, answer=answer, shown=shown)


def stops_of(name):
    with app.app_context():
        row = db.session.get(m.Project, JOB[name], execution_options=ALL)
        return row.penalty_stops, row.closed_on, row.status


def on_day(day):
    """Another day, and signed in again."""
    global owner
    Clock.DAY = day
    owner = login(OWNER)


CARD, AWAY = 'Delay penalty: %d projects', {'Zz Gaya', 'Zz Navambar Me Gaya', 'Zz Baad Me Liya', 'Zz Agle Hafte'}
NOW = {name: {float(row[3])} for name, row in PEOPLE.items()}
print('\n== until the owner has said, nothing moves ==')
check('what is owed is what it always was', owed(), NOW)
check('  and so is December, on every screen and sheet', december(PEOPLE), {name: {float(row[5])} for name, row in PEOPLE.items() if name not in AWAY})
check('the jobs, with what is owed with the limit and as it is, by hand', listed(), {name: {who: (float(then), float(PEOPLE[who][3])) for who, then in people.items()} for name, people in ASKED.items()})
bell = page('/notifications')
check('the bell has a card, with how many jobs', inside(bell, 'data-late-jobs '), CARD % len(ASKED) + ' More is cut than the job has been late. Look, and say what is right. Look')
check('  and it leads to them', 'href="/payroll/late-jobs"' in bell)
check('Home has its number only', ('delay penalty' in words(page('/dashboard')).lower(), '/payroll/late-jobs' in page('/dashboard')), (False, False))
check('and the word on a Wednesday', 'Delay penalty: %s, %s and %d more' % (*sorted(ASKED)[:2], len(ASKED) - 2) in json.dumps(owner.get('/api/reminders').get_json(), ensure_ascii=False))
asks = page('/payroll/late-jobs')
one = lambda name: words(asks[asks.index('data-late-job="%d"' % JOB[name]):].split('>', 1)[1].split('</section>')[0])
check('what is said of a job', one('Kaam Chalu').startswith('Kaam Chalu Last day 20 Nov 2026, 15 days late Cut for each day: ₹100 Zz Chalu, Price of the job: ₹20,000 Only the days it is late, up to the price of the job Still owed: ₹18,500'))
check('  where there are two, whose sum it is', 'up to the price of the job Zz Saathi Ek, Still owed: ₹18,500 Zz Saathi Teen, Still owed: ₹28,500 Leave it as it is Zz Saathi Ek, Still owed: ₹15,900 Zz Saathi Teen, Still owed: ₹25,900' in one('Kaam Saath Ka'))
check('  by the hundred', 'Cut for each day: 5% of the price' in one('Kaam Pratishat'))
check('  one that is not late yet', 'Last day 20 Dec 2026, not late yet' in one('Kaam Abhi Nahi'))
check('  one that was called finished, and nobody wrote on which day', ['It is marked finished, but not on which day. Write the day' in one(name) for name in ('Kaam Bina Din', 'Kaam Rakha', 'Kaam Chalu')], [True, True, False])
check('  and that leads to its own form', '/settings?tab=projects&amp;project=%d"' % JOB['Kaam Bina Din'] in asks)
check('the payslip: how many days, at how much', [slip(name)[2] for name in ('Zz Chalu', 'Zz Do Kaam', 'Zz Pura')],
      [{'Project Delay Penalty (31 days × ₹100)': '−₹3,100'}, {'Project Delay Penalty (31 days × ₹100, 31 days × ₹300)': '−₹12,400'}, {}])

print('\n== one job, one answer ==')
old = page('/payroll/late-jobs')
html = say('Kaam Chalu', 'stop')
check('it says what was chosen', 'Kaam Chalu: The penalty is for the days it is late, up to the price of the job.' in html)
check('what is owed is what the button said, and nobody else moves', owed(), dict(NOW, **{'Zz Chalu': {18500.0}}))
check('  December too', december(['Zz Chalu']), {'Zz Chalu': {-500.0}})
check('  and the payslip', slip('Zz Chalu')[2], {'Project Delay Penalty (5 days × ₹100)': '−₹500'})
check('it is on the record of the worker', 'Project Delay Penalty : — → Kaam Chalu The penalty is for the days it is late, up to the price of the job.' in words(page('/worker/%d' % ID['Zz Chalu'])))
check('the bell counts one less', CARD % (len(ASKED) - 1) in words(page('/notifications')))
check('pressed again on the old screen: it is answered', ('This has been answered already.' in say('Kaam Chalu', 'keep', 'x'), stops_of('Kaam Chalu')[0]), (True, True))
say('Kaam Dobara', 'keep')
check('left as it is: nothing moves, and it is not asked again', (owed(), 'Kaam Dobara' in listed(), stops_of('Kaam Dobara')[0]), (dict(NOW, **{'Zz Chalu': {18500.0}}), False, False))
check('a word that is neither, and a screen from before another sum: refused', ['The sums have changed meanwhile. Look again.' in say('Kaam Gaya', answer, shown) for answer, shown in (
    ('', None), ('yes', None), ('stop', '%d:15900.00:18900.00' % ID['Zz Gaya']), ('stop', ''))] + [stops_of('Kaam Gaya')[0]], [True] * 4 + [None])
say('Kaam Do Kaam', 'stop')
check('two jobs of one worker: the second is counted with the first', (listed()['Kaam Do Kaam 2'], balance('Zz Do Kaam')), ({'Zz Do Kaam': (14000.0, 6200.0)}, 6200.0))
with app.app_context():
    m.Project.query.execution_options(**ALL).filter_by(name='Kaam Dobara').update({'penalty_stops': None})
    db.session.commit()

print('\n== a month that is paid ==')


def month_of(name, month=12):
    """(its number, what was paid of it, its net, the word for it)"""
    with app.app_context():
        r = m.PayrollRecord.query.execution_options(**ALL).filter_by(worker_id=ID[name], month=month).one()
        return r.id, r.paid_amount, r.net_pay, r.payment_state


post('/payroll/save', month='12', year='2026')
post('/payroll/%d/toggle_paid' % month_of('Zz Isi Mahine')[0], to='paid')
check('paid as it was: nothing is asked about it', ('Kaam Isi Mahine' in listed(), 'Kaam Isi Mahine Do' in listed(), balance('Zz Isi Mahine')), (False, True, 0.0))
with app.app_context():
    m.Project.query.execution_options(**ALL).filter_by(name='Kaam Isi Mahine').update({'penalty_stops': True})
    db.session.commit()
check('  and with the limit from now on, it stays as it was paid', (slip('Zz Isi Mahine')[:2], balance('Zz Isi Mahine'), month_of('Zz Isi Mahine')[1:]), ((17200.0, 17200.0), 0.0, (17200.0, 17200.0, 'paid')))
# A part of it is handed over: not paid, so the rest goes by the answer.
with app.app_context():
    w = person(A, 'Zz Aadha Diya', join_date=DEC(1))
    post_there(w, job(A, 'Kaam Aadha Diya', deadline=DEC(3)), start_date=DEC(1))
    db.session.commit()
post('/payroll/save', month='12', year='2026')
post('/payroll/%d/settle' % month_of('Zz Aadha Diya')[0], paid_amount='10000')
check('a part paid: 17,200 less 10,000', (month_of('Zz Aadha Diya')[3], balance('Zz Aadha Diya')), ('partial', 7200.0))
say('Kaam Aadha Diya', 'stop')
check('  the rest goes by the answer', (slip('Zz Aadha Diya')[0], balance('Zz Aadha Diya')), (19800.0, 9800.0))
for name in ASKED:
    say(name, 'stop')
check('every job has its answer, and the bell is quiet', (listed(), 'data-late-jobs ' in page('/notifications'), 'Delay penalty: ' in json.dumps(owner.get('/api/reminders').get_json())), ({}, False, False))
THEN = dict({name: {float(row[4])} for name, row in PEOPLE.items()}, **{'Zz Isi Mahine': {0.0}})
check('what is owed, by hand', owed(), THEN)
check('  and December', december([name for name in PEOPLE if name != 'Zz Isi Mahine']), {name: {float(row[6])} for name, row in PEOPLE.items() if name not in {'Zz Isi Mahine'} | AWAY})
post('/payroll/save', month='12', year='2026')
post('/payroll/%d/toggle_paid' % month_of('Zz Isi Mahine Do')[0], to='paid')
check('paid with the limit', (balance('Zz Isi Mahine Do'), month_of('Zz Isi Mahine Do')[1:]), (0.0, (19800.0, 19800.0, 'paid')))
with app.app_context():
    m.Project.query.execution_options(**ALL).filter_by(name='Kaam Isi Mahine Do').update({'penalty_stops': False})
    db.session.commit()
check('  the owner takes the tick off: it stays as it was paid', (slip('Zz Isi Mahine Do')[:2], balance('Zz Isi Mahine Do')), ((19800.0, 19800.0), 0.0))
with app.app_context():
    m.Project.query.execution_options(**ALL).filter_by(name='Kaam Isi Mahine Do').update({'penalty_stops': True})
    db.session.commit()
check('the payslip has the jobs that were late in its month, and no others', [slip('Zz Naya Purana', month)[2] for month in (11, 12)],
      [{'Project Delay Penalty (5 days × ₹300, 10 days × ₹100)': '−₹2,500'}, {'Project Delay Penalty (5 days × ₹100)': '−₹500'}])
NOTE = 'The delay penalty has reached the price of the job (₹5,000), so no more is cut.'
check('the payslip says why it is not the days times the penalty', [NOTE in words(page('/payroll/slip/%d?month=%d&year=2026' % (ID['Zz Sasta'], month))) for month in (10, 11, 12)], [False, True, True])
check('  and November is the price itself', (slip('Zz Sasta', 11)[0], slip('Zz Sasta', 11)[2]), (-5000.0, {'Project Delay Penalty (10 days × ₹1,000)': '−₹5,000'}))
check('  nobody else has that sentence', [name for name in PEOPLE if 'has reached the price' in words(page('/payroll/slip/%d?month=12&year=2026' % ID[name]))], ['Zz Sasta'])
made = _html.unescape(re.sub(r'<[^>]+>', ' ', owner.post('/worker/%d/login' % ID['Zz Sasta'], follow_redirects=True).get_data(as_text=True)))
user, word = re.search(r'Username:\s*(\S+)\s+Password:\s*(\S+)', made).groups()
sasta = app.test_client()
sasta.post('/login', data={'username': user, 'password': word})
sasta.post('/language/en')
check('the worker sees the same', (slip('Zz Sasta', c=sasta, path='/me/payslip?month=11&year=2026'), balance('Zz Sasta', sasta)), (slip('Zz Sasta', 11), 0.0))

print('\n== the days go on, up to the price ==')
#: Zz Bina Din and Zz Rakha were finished: the answer of the 5th was their last day.
LATER = {DEC(31): {'Zz Chalu': 15900, 'Zz Pura': 19500, 'Zz Bina Din': 18500, 'Zz Rakha': 18500, 'Zz Utha Liya': 19800, 'Zz Gaya': 18800, 'Zz Pratishat': 0, 'Zz Do Kaam': 3600, 'Zz Abhi Nahi': 18900},
         date(2027, 1, 31): {'Zz Chalu': 12800, 'Zz Bina Din': 18500, 'Zz Rakha': 18500, 'Zz Gaya': 18800, 'Zz Pratishat': 0, 'Zz Do Kaam': 0, 'Zz Abhi Nahi': 15800, 'Zz Naya Aadmi': 8600},
         date(2027, 3, 31): {'Zz Chalu': 6900, 'Zz Bina Din': 18500, 'Zz Gaya': 18800, 'Zz Do Kaam': 0, 'Zz Sasta': 0, 'Zz Khata': 12900}}
for day, sums in LATER.items():
    on_day(day)
    check('on %s, by hand' % day.strftime('%d %B %Y'), {name: balance(name) for name in sums}, {name: float(x) for name, x in sums.items()})
check('a job without an answer that was not late: asked once it is, and only while it differs', [(on_day(day), sorted(listed()))[1] for day in (date(2027, 1, 5), date(2027, 1, 31), date(2027, 2, 1))],
      # Whoever came on the 10th was cut from the 1st on.
      [['Kaam Agle Hafte', 'Kaam Agle Mahine'], ['Kaam Agle Hafte'], ['Kaam Agle Hafte', 'Kaam Agle Mahine']])
on_day(DEC(20))
check('paid with the limit on the 5th, and late for fifteen days more: that is still to be worked off', (balance('Zz Isi Mahine Do'), slip('Zz Isi Mahine Do')[2]), (-1500.0, {'Project Delay Penalty (17 days × ₹100)': '−₹1,700'}))
kept_on_phone = {}
for day in (DEC(20), DEC(21)):
    on_day(day)
    pages = dict(owner.get('/api/phone/pages').get_json()['pages'])
    kept_on_phone[day] = [pages['/worker/%d/account' % ID[name]] for name in ('Zz Chalu', 'Zz Roz Wala')]
check('and a phone that keeps the account fetches it again the next day, but not one that stands still', [a == b for a, b in zip(*kept_on_phone.values())], [False, True])
on_day(DEC(5))

print('\n== a job is finished, and nobody writes on which day ==')
TODAY_IT_IS = 'No day is written for when the work was finished, so the delay is counted up to today. Write the day if it was another one.'
SAVE = '/settings/project/save'


def form(which, **k):
    """The project's form, as the screen fills it."""
    with app.app_context():
        row = db.session.get(m.Project, JOB[which], execution_options=ALL)
        iso = lambda day: day.isoformat() if day else ''
        filled = dict(id=row.id, name=row.name, start_date=iso(row.start_date), deadline=iso(row.deadline), completion_date=iso(row.completion_date), status=row.status,
                      penalty_type=row.penalty_type, penalty_value=row.penalty_value, penalty_asked='1',
                      **({'penalty_stops': 'on'} if row.penalty_stops or row.penalty_type == 'none' else {}))
    return {key: value for key, value in dict(filled, **k).items() if value is not None}


def after(day):
    """What Zz Chalu is owed on a later day, and back again."""
    on_day(day)
    found = balance('Zz Chalu')
    on_day(DEC(5))
    return found


check('it says that it is counted up to today', TODAY_IT_IS in post(SAVE, **form('Kaam Chalu', status='completed')))
check('  kept apart: the day of completion is as the owner left it', (stops_of('Kaam Chalu')[1:], form('Kaam Chalu')['completion_date']), ((DEC(5), 'completed'), ''))
check('  and the penalty stops there', (balance('Zz Chalu'), after(date(2027, 1, 31))), (18500.0, 18500.0))
on_day(DEC(31))
check('  and so do the days it is late, in the list of projects', re.search(r'Kaam Chalu Completed .{0,60}?(\d+ days) delayed', words(page('/settings?tab=projects'))).group(1), '15 days')
on_day(DEC(5))
check('saved again the next week: still the day it was closed', (on_day(DEC(12)), TODAY_IT_IS in post(SAVE, **form('Kaam Chalu')), stops_of('Kaam Chalu')[1], on_day(DEC(5)))[1:3], (False, DEC(5)))
check('it goes on after all: as if it had not been', (TODAY_IT_IS in post(SAVE, **form('Kaam Chalu', status='active')), stops_of('Kaam Chalu')[1:], after(date(2027, 1, 31))), (False, (None, 'active'), 12800.0))
check('the day is written: that is the day', (TODAY_IT_IS in post(SAVE, **form('Kaam Chalu', status='completed', completion_date='2026-11-25')), balance('Zz Chalu'), after(date(2027, 1, 31))), (False, 19500.0, 19500.0))
post(SAVE, **form('Kaam Chalu', status='active', completion_date=''))
check('put away with the button in the list', (TODAY_IT_IS in post('/settings/project/%d/archive' % JOB['Kaam Chalu'], to='archived'), after(date(2027, 1, 31))), (True, 18500.0))
check('  and brought back', (TODAY_IT_IS in post('/settings/project/%d/archive' % JOB['Kaam Chalu'], to='active'), stops_of('Kaam Chalu')[1:], after(date(2027, 1, 31))), (False, (None, 'active'), 12800.0))
many = lambda action, *names: json.dumps(owner.post('/api/bulk/projects', data={'action': action, 'ids': ','.join(str(JOB[n]) for n in names)}).get_json(), ensure_ascii=False)
check('several put away together', (TODAY_IT_IS in many('archive', 'Kaam Chalu', 'Kaam Agle Mahine'), stops_of('Kaam Chalu')[1:], after(date(2027, 1, 31))), (True, (DEC(5), 'archived'), 18500.0))
check('  and brought back', (TODAY_IT_IS in many('restore', 'Kaam Chalu', 'Kaam Agle Mahine'), stops_of('Kaam Chalu')[1:]), (False, (None, 'active')))
quiet = {'Kaam Agle Mahine': 'not late', 'Kaam Bina Jurmana': 'no penalty', 'Kaam Pura': 'the day is written'}
check('no word of it where nothing is cut for it', ([name for name in quiet if TODAY_IT_IS in post(SAVE, **form(name, status='completed', penalty_stops='on'))], [stops_of(name)[0] for name in quiet]), ([], [True] * 3))
for name in ('Kaam Agle Mahine', 'Kaam Bina Jurmana'):
    post(SAVE, **form(name, status='active'))

print('\n== the form of a project ==')
check('a new one has the tick', 'id="project-penalty-stops" checked' in page('/settings?tab=projects'))


def new_job(**k):
    post(SAVE, **dict(dict(name='Kaam Naya', start_date='2026-10-01', deadline='2026-11-20', penalty_type='fixed', penalty_value='2000', status='active'), **k))
    with app.app_context():
        row = m.Project.query.execution_options(**ALL).filter_by(name='Kaam Naya').one()
        found = row.penalty_stops
        db.session.delete(row)
        db.session.commit()
    return found


check('  saved with it, without it, and from a form that does not know of it', [new_job(penalty_asked='1', penalty_stops='on'), new_job(penalty_asked='1'), new_job()], [True, False, True])
with app.app_context():
    post_there(person(A, 'Zz Purana'), job(A, 'Kaam Purana'))
    post_there(person(A, 'Zz Khaali'), job(A, 'Kaam Khaali', penalty_type='none', penalty_value=0))
    db.session.commit()
ticked = lambda name: json.loads(_html.unescape(re.search(r"data-act=\"editProject\" data-act-args='(\[%d, .*?\])'" % JOB[name], page('/settings?tab=projects')).group(1)))[-1]
check('the box, filled in: where it stops, where there is no penalty yet; not where it has not been asked', [ticked(name) for name in ('Kaam Chalu', 'Kaam Khaali', 'Kaam Purana')], [True, True, False])
check('finished without a day while it has not been asked: nothing is counted up to today, so nothing is said of it', TODAY_IT_IS in post(SAVE, **form('Kaam Purana', status='completed')), False)
post(SAVE, **form('Kaam Purana', name='Kaam Purana Naam', status='active'))
check('an old one saved with the box as it is: no answer, so it is still asked', (stops_of('Kaam Purana')[0], 'Kaam Purana Naam' in listed()), (None, True))
post(SAVE, **form('Kaam Purana', penalty_stops='on'))
check('  with the tick: answered', (stops_of('Kaam Purana')[0], balance('Zz Purana'), listed()), (True, 18500.0, {}))
post(SAVE, **form('Kaam Purana', penalty_asked=None, penalty_stops=None))
check('  a form that does not know of it does not take it off', stops_of('Kaam Purana')[0], True)
post(SAVE, **form('Kaam Purana', penalty_stops=None))
check('  the tick taken off: the whole month again, and nothing is asked', (stops_of('Kaam Purana')[0], balance('Zz Purana'), listed()), (False, 15900.0, {}))

print('\n== a job written after the month was paid ==')
with app.app_context():
    w = person(A, 'Zz Baad Ka', project_rate=1000, join_date=NOV(1))
    db.session.commit()
post('/payroll/save', month='11', year='2026')
post('/payroll/%d/toggle_paid' % month_of('Zz Baad Ka', 11)[0], to='paid')
Clock.DAY = DEC(6)
with app.app_context():
    post_there(db.session.get(m.Worker, ID['Zz Baad Ka'], execution_options=ALL), job(A, 'Kaam Baad Ka', deadline=NOV(10), penalty_stops=True), start_date=NOV(1))
    db.session.commit()
check('it has its limit there as well: 20 days at ₹100, and the price is ₹1,000', (balance('Zz Baad Ka'), slip('Zz Baad Ka', 11)[0]), (-1000.0, 0.0))
Clock.DAY = DEC(5)

print('\n== nobody else ==')
check('the other business has its own', listed(other), {'Kaam Unka': {'Zz Unka': (18500.0, 15900.0)}})
munshi = login(MUNSHI)
for c in (owner, munshi, sasta, app.test_client()):
    say('Kaam Unka', 'stop', '%d:15900.00:18500.00' % ID['Zz Unka'], c=c)
check('  and nobody of ours can answer for it', stops_of('Kaam Unka')[0], None)
with app.app_context():
    m.Project.query.execution_options(**ALL).filter_by(name='Kaam Chalu').update({'penalty_stops': None})
    db.session.commit()
for c in (munshi, sasta, app.test_client(), other):
    say('Kaam Chalu', 'stop', '%d:15900.00:18500.00' % ID['Zz Chalu'], c=c)
check('not the munshi, not a worker, not whoever is signed out', (stops_of('Kaam Chalu')[0], [c.get('/payroll/late-jobs').status_code for c in (munshi, sasta, app.test_client())]), (None, [302] * 3))
check('no word of it on the munshi\'s phone', 'Delay penalty' in json.dumps(munshi.get('/api/reminders').get_json()), False)
say('Kaam Unka', 'stop', c=other, shown=re.search(r'name="shown" value="([^"]*)"', page('/payroll/late-jobs', other)).group(1))
check('they answer for themselves', (stops_of('Kaam Unka')[0], page('/payroll/late-jobs', other).count('data-late-job='), 'Nothing to answer here.' in page('/payroll/late-jobs', other)), (True, 0, True))

print('\n== backup, and back again ==')
say('Kaam Chalu', 'stop')
want = {name: balance(name) for name in PEOPLE}
closed = {name: stops_of(name) for name in JOB if name not in ('Kaam Unka',)}
zipped = owner.get('/settings/backup').data
with app.app_context():
    C = R.create_owner('Zz Naya', NEW, 'Zz Naya', None, PASSWORD).account_id
new = login(NEW)
new.post('/settings/restore', data={'backup': (io.BytesIO(zipped), 'b.zip')})
new.post('/settings/restore', data={'action': 'load'})
with app.app_context():
    came = {w.full_name: w.id for w in m.Worker.query.execution_options(**ALL).filter_by(account_id=C)}
    jobs = {p.id: (p.penalty_stops, p.closed_on, p.status) for p in m.Project.query.execution_options(**ALL).filter_by(account_id=C)}
    names = {p.name: p.id for p in m.Project.query.execution_options(**ALL).filter_by(account_id=C)}
    kept = {r.worker_id: json.loads(r.policy_json or '{}').get('penalty_stops') for r in m.PayrollRecord.query.execution_options(**ALL).filter_by(account_id=C, month=12)}
ours, theirs = (ID, JOB), dict(ID, **came)
ID = theirs
check('the answers come with it, and the days', {name: jobs[names.get(name, names.get('Kaam Purana Naam'))] for name in closed}, closed)
check('  the same sums', {name: balance(name, new) for name in PEOPLE}, want)
check('  also of the month that was paid with the limit, by the number its job has now', (kept[came['Zz Isi Mahine Do']], kept[came['Zz Isi Mahine']]), ([names['Kaam Isi Mahine Do']], None))
ID, JOB = ours

print('\n== in Hindi ==')


def unsaid(*names):
    with app.app_context():
        m.Project.query.execution_options(**ALL).filter(m.Project.id.in_([JOB[n] for n in names])).update({'penalty_stops': None}, synchronize_session=False)
        db.session.commit()


unsaid('Kaam Chalu', 'Kaam Bina Din', 'Kaam Abhi Nahi', 'Kaam Saath Ka', 'Kaam Pratishat')
owner.post('/language/hi')
own_words = {word for name in [*PEOPLE, *JOB, 'Zz Unka', 'Kaam Purana Naam'] for word in name.split()}
english = lambda html: sorted(set(re.findall(r'[A-Za-z]{2,}', words(html[html.index('<main'):html.index('</main')]))) - own_words)
check('no English on the question', (len(listed_hi := re.findall('data-late-job=', page('/payroll/late-jobs'))), english(page('/payroll/late-jobs'))), (5, []))
check('the card', inside(page('/notifications'), 'data-late-jobs '), 'देरी की कटौती: 5 प्रोजेक्ट जितनी देर हुई, उससे ज़्यादा कट रहा है। देखकर बताएँ कि सही क्या है। देखें')
check('  and the word on a Wednesday', 'देरी की कटौती: Kaam Abhi Nahi, Kaam Bina Din' in json.dumps(owner.get('/api/reminders').get_json(), ensure_ascii=False))
check('it says what was chosen', ['%s: %s' % (name, said) in say(name, answer) for name, answer, said in (
    ('Kaam Chalu', 'stop', 'कटौती सिर्फ़ देर के दिनों की, और ठेके की रक़म से ज़्यादा नहीं।'), ('Kaam Pratishat', 'keep', 'कटौती जैसी थी वैसी रहेगी।'))], [True, True])
record = words(page('/worker/%d' % ID['Zz Chalu']))
check('the record of the worker', ('कटौती सिर्फ़ देर के दिनों की, और ठेके की रक़म से ज़्यादा नहीं।' in record, 'The penalty' in record), (True, False))
check('an old screen, and one that is answered', ['इस बीच रक़म बदल गई। फिर से देखें।' in say('Kaam Bina Din', 'stop', 'x'), 'इसका जवाब पहले दिया जा चुका है।' in say('Kaam Chalu', 'stop', 'x')], [True, True])
check('finished with no day', 'काम किस दिन पूरा हुआ, यह नहीं लिखा है, इसलिए देर आज तक गिनी गई है।' in post(SAVE, **form('Kaam Chalu', status='completed')))
post(SAVE, **form('Kaam Chalu', status='active'))
check('the payslip', ('प्रोजेक्ट देरी की कटौती (5 दिन × ₹100)' in words(page('/payroll/slip/%d?month=12&year=2026' % ID['Zz Chalu'])),
                      'देरी की कटौती ठेके की पूरी रक़म (₹5,000) तक पहुँच गई, इसलिए अब और नहीं कटती।' in words(page('/payroll/slip/%d?month=11&year=2026' % ID['Zz Sasta']))), (True, True))
check('the form', 'सिर्फ़ देर के दिन, और ठेके की रक़म से ज़्यादा नहीं' in words(page('/settings?tab=projects')))
owner.post('/language/en')

print('\n== a hundred made-up jobs, counted day by day ==')
random.seed(74)
with app.app_context():
    m.Project.query.execution_options(**ALL).filter_by(account_id=A).update({'penalty_type': 'none'}, synchronize_session=False)
    crowd, facts = [], {}
    for i in range(130):
        begins = random.choice([date(2026, 7, 1), date(2026, 9, 10), OCT(1), NOV(16), DEC(2)])
        left = random.choice([None, None, None, NOV(30), DEC(2)])
        w = person(A, 'Zz Koi %d' % i, project_rate=random.choice([3000, 20000, 47500.5]), join_date=begins, left_on=left if left and left >= begins else None)
        w.status = 'inactive' if w.left_on else 'active'
        if random.random() < .2:
            w.account_from = begins + timedelta(days=random.choice([10, 45]))
        contract_from = w.pay_start
        if random.random() < .2 and w.pay_start < NOV(20):          # a daily wage before the job
            until = w.pay_start + timedelta(days=random.choice([5, 20]))
            db.session.add(m.WorkerTerms(account_id=A, worker_id=w.id, until=until, terms=json.dumps(dict(R.terms.of(w), pay_type='daily', daily_rate=300))))
            contract_from = until + timedelta(days=1)
        mine = []
        for n in range(random.choice([1, 1, 2])):
            kind, value = random.choice([('fixed', 50), ('fixed', 333.33), ('fixed', 2500), ('percent', 1), ('percent', 12.5)])
            p = job(A, 'Kaam %d %d' % (i, n), deadline=random.choice([date(2026, 6, 1), OCT(20), NOV(20), NOV(30), DEC(4), DEC(5), DEC(12), DEC(31)]), penalty_type=kind, penalty_value=value,
                    completion_date=random.choice([None, None, NOV(25), DEC(5), DEC(9)]))
            if random.random() < .3 and not p.completion_date:
                p.status, p.closed_on = 'archived', random.choice([None, NOV(28), DEC(3)])
            spells = []
            for _ in range(random.choice([1, 1, 2])):
                start = begins + timedelta(days=random.choice([0, 0, 20, 60]))
                spells.append((start, random.choice([None, None, start + timedelta(days=25), start + timedelta(days=70)])))
                post_there(w, p, start_date=spells[-1][0], end_date=spells[-1][1])
            mine.append((p.deadline, p.completion_date or p.closed_on, value if kind == 'fixed' else float(w.project_rate) * value / 100, spells))
        crowd.append(w.id)
        # The price is theirs once the account has begun, unless they left before the job.
        facts[w.id] = float(w.project_rate), contract_from, w.left_on, mine, w.pay_start <= DEC(5) and contract_from <= (w.left_on or contract_from)
    db.session.commit()


def by_days(wid, today=DEC(5)):
    """What the days themselves come to: each of them looked at, one after the other."""
    price, begins, left, jobs, _ = facts[wid]
    cut, day = 0.0, date(2026, 6, 1)
    while day <= min(today, left or today):
        cut += sum(per_day for deadline, ended, per_day, spells in jobs if day >= begins and day > deadline and day <= (ended or day)
                   and any(start <= day <= (end or day) for start, end in spells))
        day += timedelta(days=1)
    return min(cut, price)


with app.test_request_context('/'):
    login_user(db.session.get(m.User, OWNER_ID))
    R.g.account_id = A
    everyone = {wid: db.session.get(m.Worker, wid) for wid in crowd}
    owes = lambda: {wid: R.worker_ledger(w)['outstanding'] for wid, w in everyone.items()}
    as_it_is, asked = owes(), {job.id: [w.id for w in people] for job, people in R.late_jobs()}
    theirs = {p.id for w in everyone.values() for posting in w.assignments for p in [posting.project]}
    R.g._penalty_answer = {key: True for key in theirs}
    with_limit = owes()
    R.g._penalty_answer = {}
    # Which of them the bell asks about, and which it should: by the accounts themselves, one job after the other.
    should = {}
    for key in theirs:
        people = [w for w in everyone.values() if any(p.project_id == key for p in w.assignments)]
        if any(then - now >= 1 for _, now, then in R._owed_under({key: True}, R._penalty_answer, people)):
            should[key] = [w.id for w in people]
    left_alone = R._penalty_answer() == {} and owes() == as_it_is
priced = {wid: with_limit[wid] - facts[wid][0] * facts[wid][4] for wid in crowd}
check('enough of them to go by', (sum(by_days(wid) > 0 for wid in crowd) > 40, sum(by_days(wid) == facts[wid][0] for wid in crowd) > 10, len(asked) > 40, len(theirs) - len(asked) > 30), (True,) * 4)
check('with the limit, each is what its days come to, and not more than its price', [(wid, priced[wid], -by_days(wid)) for wid in crowd if abs(priced[wid] + by_days(wid)) > 4], [])
check('  so nobody is below nothing', [wid for wid in crowd if with_limit[wid] < -4], [])
check('the bell asks about those that differ, and no others', {k: sorted(v) for k, v in asked.items()}, {k: sorted(v) for k, v in should.items()})
check('looking leaves every sum as it is', left_alone)

print('\n== on a phone ==')
with app.app_context():
    for table, column in ((m.ProjectAssignment, 'worker_id'), (m.WorkerTerms, 'worker_id'), (m.Worker, 'id')):
        table.query.execution_options(**ALL).filter(getattr(table, column).in_(crowd)).delete(synchronize_session=False)
    m.Project.query.execution_options(**ALL).filter(m.Project.id.in_(theirs)).delete(synchronize_session=False)
    m.Project.query.execution_options(**ALL).filter(m.Project.name.in_(['Kaam Chalu', 'Kaam Saath Ka', 'Kaam Bina Din'])).update({'penalty_type': 'fixed'}, synchronize_session=False)
    db.session.commit()
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
#: What sticks out of the screen, and what is cut.
SHAPE = """() => { const w = document.documentElement.clientWidth, seen = [...document.querySelectorAll('main *')].filter((e) => e.getBoundingClientRect().width);
    return [document.documentElement.scrollWidth - w, seen.filter((e) => e.getBoundingClientRect().right > w + 1).length,
            seen.filter((e) => !e.children.length && e.textContent.trim() && getComputedStyle(e).overflow !== 'visible' && e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent.trim())]; }"""
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('UX_CHROME') or None, args=['--no-sandbox'])
    for lang, wide, letters in (('hi', 360, 100), ('en', 320, 130), ('hi', 320, 130)):
        tab = browser.new_context(viewport={'width': wide, 'height': 640}, is_mobile=True, has_touch=True, service_workers='block').new_page()
        tab.set_default_timeout(8000)
        broken, shapes = [], []
        tab.on('pageerror', lambda e: broken.append(str(e)[:200]))
        tab.goto(BASE + '/login')
        tab.fill('#signin-form [name=username]', OWNER)
        tab.fill('#signin-form [name=password]', PASSWORD)
        tab.tap('#signin-form button[type=submit]')
        tab.wait_for_url(lambda u: '/login' not in u)
        tab.request.post(BASE + '/language/' + lang)
        unsaid('Kaam Chalu', 'Kaam Saath Ka', 'Kaam Bina Din')
        with app.app_context():
            m.Project.query.execution_options(**ALL).filter_by(name='Kaam Bina Din').update({'completion_date': None, 'closed_on': None})
            db.session.commit()

        def look():
            tab.evaluate("(z) => { document.documentElement.style.fontSize = z + '%'; }", letters)
            tab.wait_for_function('() => document.getAnimations().every((a) => a.playState !== "running")')
            tab.wait_for_timeout(100)
            shapes.append(tab.evaluate(SHAPE))

        tab.goto(BASE + '/notifications')
        look()
        tab.tap('[data-late-jobs] a')
        tab.wait_for_selector('[data-late-job]')
        look()
        tab.tap('[data-late-job="%d"] button[value=stop]' % JOB['Kaam Chalu'])
        tab.wait_for_function('() => document.querySelectorAll("[data-late-job]").length === 2')
        tab.tap('[data-late-job="%d"] button[value=keep]' % JOB['Kaam Saath Ka'])
        tab.wait_for_function('() => document.querySelectorAll("[data-late-job]").length === 1')
        look()
        tab.tap('[data-late-job="%d"] a' % JOB['Kaam Bina Din'])
        tab.wait_for_function('() => document.activeElement.id === "project-completion"')
        look()
        filled = (tab.input_value('#project-name'), tab.input_value('#project-deadline'), tab.input_value('#project-status'), tab.is_checked('#project-penalty-stops'))
        tab.fill('#project-completion', '2026-11-25')
        tab.tap('#section-projects form[action="/settings/project/save"] button[type=submit]')
        tab.wait_for_url(lambda u: u.endswith('/settings'))
        tab.goto(BASE + '/notifications')
        look()
        check('%s, %d wide, letters %d%%: told, looked, answered, and the day written' % (lang, wide, letters),
              ([stops_of(n)[0] for n in ('Kaam Chalu', 'Kaam Saath Ka', 'Kaam Bina Din')], filled, form('Kaam Bina Din')['completion_date'], tab.locator('[data-late-jobs]').count(), broken),
              ([True, False, None], ('Kaam Bina Din', '2026-11-20', 'completed', False), '2026-11-25', 0, []))
        check('  nothing sticks out, and nothing is cut', shapes, [[0, 0, []]] * 5)
        tab.goto(BASE + '/settings?tab=projects')
        tab.tap('[data-act=editProject][data-act-args*="Kaam Chalu"]')
        check('  the pencil fills the box in', (tab.input_value('#project-name'), tab.is_checked('#project-penalty-stops')), ('Kaam Chalu', True))
        tab.tap('#project-penalty-stops')
        tab.tap('#section-projects form[action="/settings/project/save"] button[type=submit]')
        tab.wait_for_url(lambda u: u.endswith('/settings'))
        check('  and the tick can be taken off there', stops_of('Kaam Chalu')[0], False)
        tab.context.close()
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
os._exit(1 if fails else 0)
