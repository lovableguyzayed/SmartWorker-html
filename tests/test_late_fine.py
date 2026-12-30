"""The fine for coming late, and the day it is taken from.

₹5 for each minute, two hours late: ₹600 was cut for a day that came to ₹389, so a
man who came to work owed ₹211 for it, and one on a salary lost more than if he had
stayed away. The rule a new worker gets has a limit; whoever was here before had none.

Only the owner can say whether that is meant (Step 73). Until then nothing moves, and
the bell tells them of the days it is about. What December comes to is worked out by
hand here, without the limit and with it, and every screen and sheet is asked for it.
A month that is paid stays as it was paid, whichever way that was.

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
OWNER, OTHER, MUNSHI, NEW, PASSWORD = '9811107301', '9811107302', '9811107303', '9811107304', 'malik12345'
ALL = {'include_all_tenants': True}
fails = []


class Clock(datetime):
    """The 20th of December, or another day of it."""
    DAY = 20

    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, cls.DAY, 12, 0, tzinfo=tz)


timeutil.datetime = Clock


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


def fine(kind, amount, **k):
    return dict(k, late_policy_enabled=True, late_deduction_type=kind, late_deduction_per_day=amount)


SALARY = dict(pay_type='monthly', monthly_salary=15000)
DEC = lambda day: date(2026, 12, day)
#: Nine to six, ₹500 a day, and on time on the first three days of December. {who: (the form, the days
#: they came late on: (day, minutes, was it marked half), what is left of December with the whole fine,
#: and with a fine that stops at the day's pay, the days it is about: (day, pay, fine))}. By hand.
PEOPLE = {
    # Two hours late is 420 of 540 minutes: ₹388.89. An hour and forty: ₹407.41. Half an hour: ₹472.22, and a fine of ₹150 only.
    'Zz Minat': (fine('minute', 5), [(4, 120), (9, 100), (10, 30)], 2769 - 1250, 2769 - 946, [(4, 389, 600), (9, 407, 500)]),
    'Zz Ghante': (fine('hour', 300), [(4, 120)], 1889 - 600, 1500, [(4, 389, 600)]),
    # Marked late with no time written: the whole day, and a fine all the same.
    'Zz Din': (fine('day', 700), [(4, 60), (5, None)], 2444 - 1400, 1500, [(4, 444, 700), (5, 500, 700)]),
    'Zz Aadha': (fine('minute', 5), [(4, 120, 'half')], 1750 - 600, 1500, [(4, 250, 600)]),
    # A day of ₹15,000 is ₹500; who stays away loses that and no more.
    'Zz Mahina': (fine('minute', 5, **SALARY), [(4, 120)], 15000 - 600, 14500, [(4, 500, 600)]),
    'Zz Mahina Aadha': (fine('minute', 5, **SALARY), [(4, 120, 'half')], 14750 - 600, 14500, [(4, 250, 600)]),
    # The newer rule stops at a whole day, and half a day is worth half.
    'Zz Mahina Naya': (fine('minute', 5, late_free_minutes=10, **SALARY), [(4, 120, 'half')], 14750 - 500, 14500, [(4, 250, 500)]),
    # A rule of their own, by which no absence is cut, nor half of one: the day was worth all of it.
    'Zz Mahina Poora': (fine('minute', 5, **SALARY), [(4, 120, 'half')], 15000 - 600, 14500, [(4, 500, 600)]),
    'Zz Naya': (fine('minute', 5, late_free_minutes=10), [(4, 120)], 1500, 1500, []),
    # Nobody can write this one any more; it is in an old row.
    'Zz Ghanta': (fine('minute', 5, pay_type='hourly', hourly_rate=50), [(4, 120)], 1700 - 600, 1350, [(4, 350, 600)]),
    # No day of a job has a price.
    'Zz Theka': (fine('minute', 5, pay_type='project', project_rate=20000), [(4, 120)], 19400, 19400, []),
    'Zz Kam': (fine('minute', 1), [(4, 120)], 1889 - 120, 1889 - 120, []),
    'Zz Bina': ({}, [(4, 120)], 1889, 1889, []),
    # ₹5 until the 13th, ₹1 from the 14th.
    'Zz Badla': (fine('minute', 5), [(4, 120), (16, 120)], 2278 - 720, 2278 - 509, [(4, 389, 600)]),
    'Zz Gaya': (fine('minute', 5, status='inactive', left_on=DEC(10)), [(4, 120)], 1889 - 600, 1500, [(4, 389, 600)]),
    # Eight at night to eight in the morning, ₹600: three hours late is ₹450.
    'Zz Raat': (fine('day', 700, start_time=time(20), end_time=time(8), daily_rate=600), [(4, 180)], 2250 - 700, 1800, [(4, 450, 700)]),
}
ABOVE = [name for name in sorted(PEOPLE) if PEOPLE[name][4]]
ID, CODE = {}, {}


def person(account, name, late=(), on_time=(1, 2, 3), **k):
    code = 'LF%02d' % len(ID)
    w = m.Worker(**dict(dict(account_id=account, worker_id=code, full_name=name, phone='90000073%02d' % len(ID), department='Crushing', position='Helper', daily_rate=500,
                             employee_type='Daily Wage', status='active', pay_type='daily', join_date=DEC(1), overtime_enabled=False, no_work_no_pay=True,
                             start_time=time(9), end_time=time(18), leave_policy_enabled=False), **k))
    db.session.add(w)
    db.session.flush()
    ID[name], CODE[name] = w.id, code
    for day in on_time:
        come(w, DEC(day))
    for day, minutes, *half in late:
        come(w, day if isinstance(day, date) else DEC(day), minutes, bool(half))
    return w


def come(w, day, late=0, half=False, early=0):
    """A day at work, so many minutes late. None: marked late, and no time written."""
    began = datetime.combine(day, w.start_time)
    ended = datetime.combine(day + timedelta(days=w.end_time <= w.start_time), w.end_time)
    db.session.add(m.AttendanceRecord(
        account_id=w.account_id, worker_id=w.id, date=day, status='present' if late == 0 else 'late', leave_type='half' if half else None,
        check_in_time=None if late is None else began + timedelta(minutes=late), check_out_time=None if late is None else ended - timedelta(minutes=early)))


with app.app_context():
    malik = R.create_owner('Zz Malik', OWNER, 'Zz Crusher', None, PASSWORD)
    A, OWNER_ID = malik.account_id, malik.id
    B = R.create_owner('Zz Paraya', OTHER, 'Zz Doosra', None, PASSWORD).account_id
    munshi = m.User(username='lf3', email='lf3@x.test', phone=MUNSHI, full_name='Zz Munshi', role='attendance', account_id=A)
    munshi.set_password(PASSWORD)
    db.session.add(munshi)
    # A day away is cut from a salary, and half a day costs half.
    db.session.add(m.CompanySetting(account_id=A, name='Zz Crusher', absence_rule='cut', absence_from=date(2026, 10, 1), absence_free_days=0))
    for name, (form, late, *_) in PEOPLE.items():
        person(A, name, late, **form)
    db.session.add(m.SalaryPolicy(account_id=A, worker_id=ID['Zz Mahina Poora'], absence_deduction_enabled=False))
    person(B, 'Zz Unka', [(4, 120)], **fine('minute', 5))
    db.session.commit()


def login(mobile, lang='en'):
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': PASSWORD})
    with c.session_transaction() as s:
        s['lang'] = lang
    return c


owner, other = login(OWNER), login(OTHER)
form = dict(full_name='Zz Badla', phone='90000073%02d' % list(PEOPLE).index('Zz Badla'), position='Helper', department='Crushing', employee_type='Daily Wage', join_date='2026-12-01',
            pay_type='daily', daily_rate='500', no_work_no_pay='on', start_time='09:00', end_time='18:00', late_policy_enabled='on', late_deduction_type='minute', late_deduction='1',
            late_free_minutes='', monthly_working_days=30, standard_working_hours=8, allowed_leaves=2, terms_from='date', terms_day='2026-12-14')
owner.post('/edit_worker/%d' % ID['Zz Badla'], data=form)
made = _html.unescape(re.sub(r'<[^>]+>', ' ', owner.post('/worker/%d/login' % ID['Zz Minat'], follow_redirects=True).get_data(as_text=True)))
user, word = re.search(r'Username:\s*(\S+)\s+Password:\s*(\S+)', made).groups()
minat = app.test_client()
minat.post('/login', data={'username': user, 'password': word})
minat.post('/language/en')


def page(path, c=owner):
    return c.get(path).get_data(as_text=True)


def words(html):
    return re.sub(r'\s+', ' ', _html.unescape(re.sub(r'<[^>]+>', ' ', re.sub(r'(?s)<!--.*?-->|<(script|style).*?</\1>', ' ', html)))).strip()


def inside(html, opens):
    """The words of one section."""
    return words(html[html.index(opens):].split('</section>')[0]) if opens in html else None


def rupees(text):
    return float(re.sub(r'[₹,\s+]', '', text).replace('−', '-'))


def sheet(path):
    rows = list(load_workbook(io.BytesIO(owner.get(path).data)).worksheets[0].iter_rows(values_only=True))
    head = next(i for i, row in enumerate(rows) if row[0] == 'Worker ID')
    return {row[0]: dict(zip(rows[head], row)) for row in rows[head + 1:] if row[0]}


def slip(name, c=owner, path='/payroll/slip/%d?month=12&year=2026'):
    """(the figure in the box, what its lines add up to, the line about lateness)"""
    html = page(path % ID[name] if '%d' in path else path, c)
    lines = {words(a): words(b) for a, b in re.findall(r'(?s)<div class="pay-row">\s*<span[^>]*>(.*?)</span>\s*<span[^>]*>(.*?)</span>\s*</div>', html)}
    parts = [v for k, v in lines.items() if k.startswith('Base Pay') or v[:1] in '+−' and not k.startswith('Total')]
    return (rupees(re.search(r'text-2xl font-bold mt-0.5 leading-snug">([^<]+)<', html).group(1)), round(sum(map(rupees, parts)), 2),
            next((v for k, v in lines.items() if k.startswith('Late Deduction')), None))


def balance(name, c=owner):
    return float(re.search(r'data-owed="%d" data-base="([^"]+)"' % ID[name], page('/worker/%d/account' % ID[name], c)).group(1))


def everywhere(names=None):
    """{name: every sum that a screen or a sheet has for this December, or for what is owed}. All began on its first."""
    cards = dict(re.findall(r'(?s)data-ms-item="(\d+)".*?font-bold text-accent whitespace-nowrap">([^<]+)<', page('/payroll?month=12&year=2026')))
    rows = {r['Worker ID']: r for r in csv.DictReader(io.StringIO(page('/payroll/export.csv?month=12&year=2026').lstrip('\ufeff')))}
    book, dues = sheet('/payroll/export.xlsx?month=12&year=2026'), sheet('/dues/export.xlsx')
    found = {}
    for name in names or PEOPLE:
        row, x = rows[CODE[name]], book[CODE[name]]
        found[name] = {*slip(name)[:2], rupees(cards[str(ID[name])]), float(row['Net Payable (INR)']), round(float(row['Gross Pay (INR)']) - float(row['Deductions (INR)']), 2),
                       x['Net Payable'], round(x['Gross Pay'] - x['Deductions'], 2), balance(name), dues[CODE[name]]['Still Owed']}
    return found


WHOLE = {name: {float(PEOPLE[name][2])} for name in PEOPLE}
STOPS = {name: {float(PEOPLE[name][3])} for name in PEOPLE}


def say(how, start='this', sure=True, c=owner):
    return c.post('/settings/late-fine', data=dict({'how': how, 'start': start}, **({'sure': '1'} if sure else {})), follow_redirects=True).get_data(as_text=True)


def kept(account=None):
    with app.app_context():
        row = m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=account or A).first()
        return (row.fine_stops, row.fine_stops_from) if row else (None, None)


def unsaid():
    with app.app_context():
        m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=A).update({'fine_stops': None, 'fine_stops_from': None})
        db.session.commit()


def post(path, c=owner, **data):
    return words(c.post(path, data=data, follow_redirects=True).get_data(as_text=True))


def listed(c=owner):
    """{who: [(day, pay, fine)]} as the screen lists them."""
    html = page('/settings/late-fine', c)
    part = html[html.index('id="fined-above"'):].split('</section>')[0] if 'id="fined-above"' in html else ''
    return {words(name): [(int(day), rupees(pay), rupees(cut)) for day, pay, cut in re.findall(r'(\d+) December: pay (₹\S+), fine (₹\S+)', words(rest))]
            for name, rest in re.findall(r'(?s)<h3[^>]*>(.*?)</h3>(.*?)</div>', part)}


CARD = 'Late fine above the day\'s pay: %d workers'
print('\n== until the owner has said, nothing moves ==')
check('nothing is kept', kept(), (None, None))
check('every screen and sheet has the whole fine, as it always was', everywhere(), WHOLE)
bell = page('/notifications')
check('the bell has a card, with how many it is about', CARD % len(ABOVE) in inside(bell, 'data-late-fine '))
check('  and it leads to the days', 'href="/settings/late-fine"' in bell)
check('Home has its number only', ('late fine' in words(page('/dashboard')).lower(), '/settings/late-fine' in page('/dashboard')), (False, False))
check('the days, by hand: what each was worth and what the fine was', listed(), {name: PEOPLE[name][4] for name in ABOVE})
asks = page('/settings/late-fine')
check('  neither is ticked, and it is from this month', (asks.count(' checked'), re.search(r'<option value="(\w+)" selected', asks).group(1)), (0, 'this'))
check('  the example is the first of them', 'Pay ₹250, fine ₹600: ₹250 is cut.' in words(asks) and 'Pay ₹250, fine ₹600: ₹600 is cut.' in words(asks))
check('  and whom it is no news to', 'For new workers, and those who got their hours from Settings, it is never more than one day\'s pay.' in words(asks))
check('Settings says so too', 'Limit of the late fine Not chosen yet: the whole fine is cut.' in words(page('/settings?tab=salary')))
said = json.dumps(owner.get('/api/reminders').get_json(), ensure_ascii=False)
check('and the word on a Wednesday', 'Late fine above the day\'s pay: Zz Aadha, Zz Badla and %d more' % (len(ABOVE) - 2) in said)

print('\n== shown before it is saved ==')
html = say('day', sure=False)
shown = {words(name): (rupees(a), rupees(b)) for name, a, b in re.findall(r'(?s)<dt[^>]*>([^<]+)</dt>\s*<dd[^>]*>([^<]+)&rarr; <b[^>]*>([^<]+)</b>', html)}
check('whose balance would change, from what to what', shown, {name: (PEOPLE[name][2], PEOPLE[name][3]) for name in ABOVE})
check('nothing is saved', (kept(), everywhere() == WHOLE, CARD % len(ABOVE) in words(page('/notifications'))), ((None, None), True, True))
check('neither, or something else: refused', ['Choose one of the two.' in words(say(how)) for how in ('', 'none', 'DAY')] + [kept()], [True] * 3 + [(None, None)])

print('\n== not more than the day\'s pay ==')
check('it says that it is saved', 'Saved: the fine of a day is not more than that day\'s pay.' in words(say('day')))
check('kept, from this month', kept(), ('day', DEC(1)))
check('every screen and sheet has it', everywhere(), STOPS)
check('the bell is quiet, and so is the phone', ('data-late-fine ' in page('/notifications'), 'Late fine above' in json.dumps(owner.get('/api/reminders').get_json())), (False, False))
NOTE = 'the late fine was more than the day\'s pay, so only the day\'s pay was cut.'
check('the payslip: what was cut', [slip(name)[2] for name in ('Zz Minat', 'Zz Mahina', 'Zz Kam', 'Zz Bina')], ['−₹946', '−₹500', '−₹120', None])
check('  and why it is not the minutes times the fine, on a daily one and on a salary', [re.findall(r'On (\d+ days?) ' + re.escape(NOTE), words(page('/payroll/slip/%d?month=12&year=2026' % ID[name])))
      for name in ('Zz Minat', 'Zz Mahina', 'Zz Kam', 'Zz Theka')], [['2 days'], ['1 day'], [], []])
check('  also under the newer rule, that always had a limit', 'On 1 day ' + NOTE in words(page('/payroll/slip/%d?month=12&year=2026' % ID['Zz Naya'])))
check('the payroll says why, too', words(page('/payroll')).count(NOTE), len(ABOVE) + 1)
check('the worker sees the same', (slip('Zz Minat', minat, '/me/payslip?month=12&year=2026'), balance('Zz Minat', minat), 'Net Payable ₹1,823' in words(page('/me', minat))), (slip('Zz Minat'), 1823.0, True))
check('  the month in their attendance as well', 'Late Policy Deductions -₹946' in words(page('/worker_attendance/%d?month=12&year=2026' % ID['Zz Minat'])))
settings = words(page('/settings?tab=salary'))
check('Settings says what holds, and since when', 'Limit of the late fine Not more than that day\'s pay · from December 2026' in settings)
check('  and who changed what, in words', ('Limit of the late fine — → Not more than that day\'s pay' in settings, 'Limit of the late fine: from when — → 01 Dec 2026' in settings, 'fine_stops' in settings), (True, True, False))
check('the days are still there to be looked at', listed(), {name: PEOPLE[name][4] for name in ABOVE})
was = owner.get('/api/phone/pages').get_json()
back = say('keep', sure=False)
check('the other way round it is shown first as well', (sorted(words(x) for x in re.findall(r'(?s)<dt[^>]*>(.*?)</dt>', back)), kept()), (ABOVE, ('day', DEC(1))))
say('keep')
now = owner.get('/api/phone/pages').get_json()
check('a phone that keeps the screens fetches them again, and this one with them', (was != now, '/settings/late-fine' in json.dumps(now)), (True, True))

print('\n== the whole fine, because the owner says so ==')
check('every sum as it was', (kept(), everywhere()), (('keep', None), WHOLE))
check('and nobody is asked again', ('data-late-fine ' in page('/notifications'), 'Late fine above' in json.dumps(owner.get('/api/reminders').get_json())), (False, False))
check('  Settings has it, and it can be changed there', 'Limit of the late fine The whole fine, even above that day\'s pay' in words(page('/settings?tab=salary')))

print('\n== a month that is paid ==')


def month_of(name):
    """(its number, what was paid of it, its net, the word for it)"""
    with app.app_context():
        r = m.PayrollRecord.query.execution_options(**ALL).filter_by(worker_id=ID[name], month=12).one()
        return r.id, r.paid_amount, r.net_pay, r.payment_state


unsaid()
post('/payroll/save', month='12', year='2026')
post('/payroll/%d/toggle_paid' % month_of('Zz Minat')[0], to='paid')
post('/payroll/%d/toggle_paid' % month_of('Zz Mahina')[0], to='paid')
post('/payroll/%d/settle' % month_of('Zz Aadha')[0], paid_amount='1000')
check('paid with the whole fine: nothing is asked about it', sorted(set(ABOVE) - set(listed())), ['Zz Mahina', 'Zz Minat'])
check('  the bell counts the others', CARD % (len(ABOVE) - 2) in words(page('/notifications')))
say('day')
check('and it stays as it was paid', [(slip(name)[0], balance(name), month_of(name)[1:]) for name in ('Zz Minat', 'Zz Mahina')],
      [(1519.0, 0.0, (1519.0, 1519.0, 'paid')), (14400.0, 0.0, (14400.0, 14400.0, 'paid'))])
check('  a part paid is not paid: the rest goes by the answer', (slip('Zz Aadha')[0], balance('Zz Aadha')), (1500.0, 500.0))
rest = {name: sums for name, sums in STOPS.items() if name not in ('Zz Minat', 'Zz Mahina', 'Zz Aadha')}
check('  and everybody else has it', everywhere(rest), rest)
with app.app_context():
    come(db.session.get(m.Worker, ID['Zz Minat']), DEC(17))
    db.session.commit()
check('one more day at work since: that day is owed, and the fine that was paid by is not taken back', (balance('Zz Minat'), slip('Zz Minat')[0]), (500.0, 2019.0))
post('/payroll/%d/toggle_paid' % month_of('Zz Minat')[0], to='paid')
check('  paid too: square', (balance('Zz Minat'), month_of('Zz Minat')[1:]), (0.0, (2019.0, 2019.0, 'paid')))
for name in ('Zz Ghante', 'Zz Mahina Aadha'):
    post('/payroll/%d/toggle_paid' % month_of(name)[0], to='paid')
paid = [(slip(name)[0], balance(name), month_of(name)[1:]) for name in ('Zz Ghante', 'Zz Mahina Aadha')]
check('paid with the limit', paid, [(1500.0, 0.0, (1500.0, 1500.0, 'paid')), (14500.0, 0.0, (14500.0, 14500.0, 'paid'))])
say('keep')
check('  the owner chooses otherwise: that stays too', [(slip(name)[0], balance(name), month_of(name)[1:]) for name in ('Zz Ghante', 'Zz Mahina Aadha')], paid)
check('  whoever is not paid goes by it', (slip('Zz Din')[0], balance('Zz Aadha')), (1044.0, 150.0))
post('/payroll/%d/toggle_paid' % month_of('Zz Ghante')[0], to='pending')
check('  and a mark that is taken off is no longer paid', (slip('Zz Ghante')[0], balance('Zz Ghante')), (1289.0, 1289.0))
with app.app_context():
    m.AttendanceRecord.query.execution_options(**ALL).filter(m.AttendanceRecord.date == DEC(17)).delete(synchronize_session=False)
    m.PayrollRecord.query.execution_options(**ALL).delete(synchronize_session=False)
    db.session.commit()
unsaid()

print('\n== from which month ==')
with app.app_context():
    person(A, 'Zz Purana', [(date(2026, month, 4), 120) for month in (10, 11, 12)], on_time=(), join_date=date(2026, 10, 1), **fine('minute', 5))
    person(A, 'Zz Oktoobar', [(date(2026, 10, 4), 120)], on_time=(), join_date=date(2026, 10, 1), **fine('minute', 5))
    person(A, 'Zz Navambar', [(date(2026, 11, 4), 120)], on_time=(), join_date=date(2026, 10, 1), **fine('minute', 5))
    db.session.commit()
sums = {}
check('two months are looked at, the last one and this', (words(page('/settings/late-fine')).count('04 November: pay ₹389, fine ₹600'), CARD % (len(ABOVE) + 2) in words(page('/notifications'))), (2, True))
check('  October is not', '04 October' in page('/settings/late-fine'), False)
offered = lambda: re.search(r'<option value="(\w+)" selected', page('/settings/late-fine')).group(1)
check('and the month that is offered has all that is listed', offered(), 'last')
for start in ('this', 'last'):
    say('day', start)
    sums[start] = kept()[1], balance('Zz Purana')
check('₹211 of each month: this one; the last one too; none before that', sums, {'this': (DEC(1), -422.0), 'last': (date(2026, 11, 1), -211.0)})
check('the screen shows what holds', (offered(), 'value="day" required class="mt-1 w-5 h-5 shrink-0" checked' in page('/settings/late-fine')), ('last', True))
with app.app_context():
    m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=A).update({'fine_stops_from': date(2026, 10, 1)})
    db.session.commit()
check('  also when that is from longer ago', (offered(), 'As now, from October 2026' in page('/settings/late-fine'), balance('Zz Purana')), ('kept', True, 0.0))
say('day', 'kept')
check('  and that can be left', kept(), ('day', date(2026, 10, 1)))
back = {words(name): (rupees(a), rupees(b)) for name, a, b in re.findall(r'(?s)<dt[^>]*>([^<]+)</dt>\s*<dd[^>]*>([^<]+)&rarr; <b[^>]*>([^<]+)</b>', say('keep', sure=False))}
check('  taken back, all of its months are in what is shown', back['Zz Purana'], (0.0, -633.0))
with app.app_context():
    for name in ('Zz Purana', 'Zz Oktoobar', 'Zz Navambar'):
        m.AttendanceRecord.query.execution_options(**ALL).filter_by(worker_id=ID[name]).delete()
        m.Worker.query.execution_options(**ALL).filter_by(id=ID.pop(name)).delete()
    db.session.commit()

print('\n== nobody else ==')
unsaid()
check('the other business has its own', listed(other), {'Zz Unka': [(4, 389, 600)]})
say('day')
check('  and is not changed by ours', (kept(B), listed(other), 'data-late-fine ' in page('/notifications', other)), ((None, None), {'Zz Unka': [(4, 389, 600)]}, True))
munshi = login(MUNSHI)
for c in (munshi, minat, app.test_client()):
    say('keep', c=c)
check('not the munshi, not a worker, not whoever is signed out', (kept(), [c.get('/settings/late-fine').status_code for c in (munshi, minat, app.test_client())]), (('day', DEC(1)), [302] * 3))
check('no word of it on the munshi\'s phone', 'Late fine above' in json.dumps(munshi.get('/api/reminders').get_json()), False)
with app.app_context():
    m.Worker.query.execution_options(**ALL).filter_by(account_id=B).update({'late_policy_enabled': False})
    db.session.commit()
check('where nobody is fined there is no card, and no line in Settings', ('data-late-fine ' in page('/notifications', other), 'Limit of the late fine' in page('/settings?tab=salary', other)), (False, False))

print('\n== the bell with one card and nothing else ==')
EMPTY = 'No Notifications'


def bell_of(card=None, holds=lambda: 1):
    was = R.bell_notices
    R.bell_notices = lambda: dict(dict.fromkeys(was()), **({card: holds()} if card else {}))
    try:
        return words(page('/notifications', other))
    finally:
        R.bell_notices = was


def an_advance():
    unka = m.Worker.query.first()
    return [R.Over([m.WorkerTransaction(id=1, worker=unka, amount=18001, date=DEC(5), txn_type='advance')], unka, DEC(5), 18001, 15000, datetime(2026, 12, 19))]


check('nothing waits: it says so', EMPTY in bell_of())
check('one card waits, whichever: it does not say that there is nothing', [card for card, holds in [
      (card, lambda: 1) for card in ('needs_recovery_code', 'absence_not_asked', 'rates_changed', 'half_days_left', 'late_fine_not_asked', 'shift_not_written', 'written_before')]
      + [('over_the_month', an_advance)] if EMPTY in bell_of(card, holds)], [])

print('\n== backup, and back again ==')
want = {name: next(iter(sums)) for name, sums in everywhere().items()}
zipped = owner.get('/settings/backup').data
with app.app_context():
    C = R.create_owner('Zz Naya', NEW, 'Zz Naya', None, PASSWORD).account_id
new = login(NEW)
new.post('/settings/restore', data={'backup': (io.BytesIO(zipped), 'b.zip')})
new.post('/settings/restore', data={'action': 'load'})
with app.app_context():
    came = {w.full_name: w.id for w in m.Worker.query.execution_options(**ALL).filter_by(account_id=C)}
ours, ID = ID, dict(ID, **came)
check('the answer comes with it, and the same sums', (kept(C), {name: balance(name, new) for name in PEOPLE}), (('day', DEC(1)), want))
ID = ours

print('\n== in Hindi ==')
unsaid()
owner.post('/language/hi')
names = {word for name in PEOPLE for word in name.split()}
english = lambda html: sorted(set(re.findall(r'[A-Za-z]{2,}', words(html[html.index('<main'):html.index('</main')]))) - names)
check('no English on the days, on the choice, nor on what will change', (english(page('/settings/late-fine')), english(say('day', sure=False))), ([], []))
check('the card', 'देर का जुर्माना दिन की कमाई से ज़्यादा: %d मज़दूर' % len(ABOVE) in inside(page('/notifications'), 'data-late-fine '))
check('  and the word on a Wednesday', 'देर का जुर्माना दिन की कमाई से ज़्यादा: Zz Aadha, Zz Badla' in json.dumps(owner.get('/api/reminders').get_json(), ensure_ascii=False))
check('it says that it is saved', 'सेव हो गया: एक दिन का जुर्माना उस दिन की कमाई से ज़्यादा नहीं कटेगा।' in words(say('day')))
check('the payslip says why', '2 दिन जुर्माना उस दिन की कमाई से ज़्यादा था, इसलिए उतना ही कटा जितनी कमाई थी।' in words(page('/payroll/slip/%d?month=12&year=2026' % ID['Zz Minat'])))
check('  on a salary too', '1 दिन जुर्माना उस दिन की कमाई से ज़्यादा था' in words(page('/payroll/slip/%d?month=12&year=2026' % ID['Zz Mahina'])))
check('Settings', 'देर के जुर्माने की हद उस दिन की कमाई से ज़्यादा नहीं · दिसंबर 2026 से' in words(page('/settings?tab=salary')))
check('the whole fine', 'सेव हो गया: पूरा जुर्माना कटेगा, चाहे उस दिन की कमाई से ज़्यादा हो।' in words(say('keep')))
owner.post('/language/en')
unsaid()

print('\n== made-up workers of every kind ==')
random.seed(73)
with app.app_context():
    crowd = []
    for i in range(150):
        kind = random.choice(['daily', 'daily', 'monthly', 'monthly', 'hourly', 'project'])
        rate = {'daily': dict(daily_rate=random.choice([0, 350, 500, 612.5]), half_day_rate=random.choice([None, None, 0, 100, 250, 400])), 'monthly': dict(monthly_salary=random.choice([0, 9000, 15000, 23000])),
                'hourly': dict(hourly_rate=random.choice([20, 62.5])), 'project': dict(project_rate=9000)}[kind]
        hours = random.choice([(9, 18), (9, 18), (6, 14), (8, 20), (20, 8), (21, 5)])
        by, amount = random.choice([('minute', .5), ('minute', 1), ('minute', 5), ('minute', 20), ('hour', 25), ('hour', 300), ('day', 25), ('day', 300), ('day', 900), ('minute', 0)])
        w = person(A, 'Zz Koi %d' % i, on_time=(), pay_type=kind, join_date=random.choice([date(2026, 9, 1), date(2026, 11, 16), DEC(6)]), start_time=time(hours[0]), end_time=time(hours[1]),
                   late_free_minutes=random.choice([None, None, None, 0, 10]), left_on=random.choice([None, None, None, DEC(12)]), **fine(by, amount), **rate)
        w.late_policy_enabled = random.random() < .9
        w.status = 'inactive' if w.left_on else 'active'
        crowd.append(w.id)
        if random.random() < .4:        # another rate or another fine until some day
            before = dict(R.terms.of(w), late_deduction_per_day=random.choice([None, 2, 30]), late_policy_enabled=random.random() < .7,
                          late_free_minutes=random.choice([None, 10]), daily_rate=random.choice([200, 500]), pay_type=random.choice([kind, 'daily']))
            db.session.add(m.WorkerTerms(account_id=A, worker_id=w.id, until=random.choice([date(2026, 11, 20), DEC(8)]), terms=json.dumps(before)))
        for day in (date(2026, 11, 1) + timedelta(days=k) for k in range(49)):
            if random.random() < .5:
                come(w, day, late=random.choice([0, 0, 0, 5, 9, 12, 40, 100, 250, 400, None]), half=random.random() < .15, early=random.choice([0, 0, 0, 10, 60]))
    db.session.commit()
AS_ASKED = R._fined_above_from


def crowd_says(answer, soonest=AS_ASKED):
    """({(who, month): what the fine is}, {(who, month): how much of it is above the day}) by the payroll, and by the list."""
    with app.test_request_context('/'):
        login_user(db.session.get(m.User, OWNER_ID))
        R.g.account_id = A
        R.g._fine_answer = answer
        R._fined_above_from = soonest
        by_payroll = {}
        for month, first, last in ((11, date(2026, 11, 1), date(2026, 11, 30)), (12, DEC(1), DEC(31))):
            for wid in crowd:
                days = m.AttendanceRecord.query.filter(m.AttendanceRecord.worker_id == wid, m.AttendanceRecord.date >= first, m.AttendanceRecord.date <= last).all()
                pay = R.calculate_pay_summary(db.session.get(m.Worker, wid), days, first, last)
                by_payroll[wid, month] = pay['late_deductions'], pay['estimated_pay'], pay['late_stopped_days']
        by_list = {}
        for worker, days in R.fines_above_pay(date(2026, 11, 1)):
            for day, cut, worth in days:
                by_list.setdefault((worker.id, day.month), []).append((day, round(cut, 6), round(worth, 6)))
        R._fined_above_from = AS_ASKED
        return by_payroll, by_list


plain, days = crowd_says((None, None))
stops, _ = crowd_says(('day', date(2026, 11, 1)))
later, _ = crowd_says(('day', DEC(1)))
check('enough of them to go by', (len(days) > 80, sum(map(len, days.values())) > 200, len(plain) - len(days) > 80), (True, True, True))
every_day = crowd_says((None, None), lambda then: 0)[1]
check('reading only those who came late enough loses no day', every_day == days)
with app.test_request_context('/'):
    login_user(db.session.get(m.User, OWNER_ID))
    R.g.account_id = A
    # Of each by themselves: together, the one who can be late the least speaks for all.
    lost = []
    for (wid, _), found in every_day.items():
        for day, *_ in found:
            came = m.AttendanceRecord.query.filter_by(worker_id=wid, date=day).one().check_in_time
            soonest = AS_ASKED(R.terms.on(db.session.get(m.Worker, wid), day))
            lost += [(wid, day)] if soonest is None or soonest and came.hour * 60 + came.minute < soonest else []
    check('  nor would it for any of them alone', lost, [])
    R._fine_effect(('day', DEC(1)))
    check('looking at what would change leaves the answer as it is', R._fine_answer(), (None, None))
# A salary for which no absence is cut and one that is cut are both here; the fine itself is rounded once, at the end.
check('what the list says is above is what comes back, to the rounding', [(key, plain[key][0], stops[key][0], days.get(key)) for key in plain
      if abs((plain[key][0] - stops[key][0]) - sum(cut - worth for _, cut, worth in days.get(key, []))) > 1.001], [])
check('whoever is not on it does not move by a paisa', [key for key in plain if key not in days and plain[key][:2] != stops[key][:2]], [])
check('with the limit no day costs more than it was worth', [key for key in stops if stops[key][1] < -0.5 and not plain[key][1] < -0.5], [])
check('from December: November does not move', [key for key in plain if key[1] == 11 and plain[key] != later[key]] + [key for key in plain if key[1] == 12 and stops[key] != later[key]], [])

print('\n== on a phone ==')
with app.app_context():
    for table, column in ((m.AttendanceRecord, 'worker_id'), (m.WorkerTerms, 'worker_id'), (m.Worker, 'id')):
        table.query.execution_options(**ALL).filter(getattr(table, column).in_(crowd)).delete(synchronize_session=False)
    db.session.commit()
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
#: What sticks out of the screen, what is cut, and a sum that is on another line than its word.
SHAPE = """() => { const w = document.documentElement.clientWidth, seen = [...document.querySelectorAll('main *')].filter((e) => e.getBoundingClientRect().width);
    return [document.documentElement.scrollWidth - w, seen.filter((e) => e.getBoundingClientRect().right > w + 1).length,
            seen.filter((e) => !e.children.length && e.textContent.trim() && getComputedStyle(e).overflow !== 'visible' && e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent.trim()),
            [...document.querySelectorAll('#fined-above p, .one-of span')].filter((e) => !e.children.length && / ₹/.test(e.textContent)).length]; }"""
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
        unsaid()

        def look():
            tab.evaluate("(z) => { document.documentElement.style.fontSize = z + '%'; }", letters)
            tab.wait_for_function('() => document.getAnimations().every((a) => a.playState !== "running")')
            tab.wait_for_timeout(100)
            shapes.append(tab.evaluate(SHAPE))

        tab.goto(BASE + '/notifications')
        look()
        tab.tap('[data-late-fine] a')
        tab.wait_for_selector('#fine-form')
        look()
        tab.tap('#fine-form button[type=submit]')
        tab.wait_for_timeout(300)
        nothing = tab.locator('#fine-form').count()
        tab.tap('input[value=day]')
        tab.tap('#fine-form button[type=submit]')
        tab.wait_for_selector('#fine-effect')
        look()
        was = kept()
        tab.tap('#fine-effect button[type=submit]')
        tab.wait_for_url(lambda u: '/payroll' in u)
        look()
        tab.goto(BASE + '/notifications')
        check('%s, %d wide, letters %d%%: told, looked, chosen, shown, saved' % (lang, wide, letters), (nothing, was, kept(), tab.locator('[data-late-fine]').count(), broken), (1, (None, None), ('day', DEC(1)), 0, []))
        check('  nothing sticks out, nothing is cut, and a sum stays beside its word', shapes, [[0, 0, [], 0]] * 4)
        tab.goto(BASE + '/settings?tab=salary')
        tab.tap('#section-salary a[href*="/settings/late-fine"]')
        tab.wait_for_selector('#fine-form')
        tab.tap('header a')
        tab.wait_for_selector('#section-salary:not(.hidden)')
        check('  it is under Salary in Settings, and the arrow leads back there', tab.locator('#section-salary a[href*="/settings/late-fine"]').is_visible())
        tab.context.close()
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
os._exit(1 if fails else 0)
