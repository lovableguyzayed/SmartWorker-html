"""Paise in what is handed over: up, down, to the nearest rupee, or left.

₹3,249.50 cannot be counted out at a gate. The "Rounding" there was works on the
day's rate and line by line, so an advance or an old balance with paise in it went
straight into the sum, and the owner looked for a setting and found none.

Now the sum that is handed over is made whole rupees once, at the end, the way the
owner chooses and from the month they say (Step 69). What December comes to is
worked out by hand here, to the paisa, and every screen and sheet is asked for it:
payroll, payslip, the worker's own screens, the account, wages owed, CSV and Excel.
A month that is paid does not move, an account that is square stays square, what
was typed stays as typed, and until the owner chooses nothing moves at all.

Runs on a database of its own, made here and thrown away.
"""
import csv
import html as _html
import io
import json
import math
import os
import random
import re
import sys
import tempfile
import threading
from datetime import date, datetime, time, timedelta
from fractions import Fraction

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
import salary  # noqa: E402
import timeutil  # noqa: E402
from app import app, db  # noqa: E402
from flask_login import login_user  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
OWNER, OTHER, MUNSHI, NEW, PASSWORD = '9811107101', '9811107102', '9811107103', '9811107104', 'malik12345'
ALL = {'include_all_tenants': True}
WAYS = ('nearest', 'up', 'down')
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


def whole(paisa_sum, how):
    """By hand, and in fractions: nothing of the app's own."""
    exact = Fraction(paisa_sum)
    return float({'up': math.ceil(exact), 'down': math.floor(exact), 'nearest': math.floor(exact + Fraction(1, 2)), None: exact}[how])


print('\n== the rounding itself ==')
for how, wants in (('up', (3250, 3249, 5121, 1, 0, -3249, 0)), ('down', (3249, 3249, 5121, 0, 0, -3250, -1)), ('nearest', (3250, 3249, 5121, 1, 0, -3249, 0))):
    sums = (3249.5, 3249.0, 5121.000000000001, 0.5, 0, -3249.5, -0.4)
    check(how, [float(salary.whole_rupees(x, how)) for x in sums], [float(x) for x in wants])
check('ten rupees more before, ten more after, below nothing as well', [(how, x) for how in WAYS for x in (-7.5, -0.5, 0.49, 0.5, 2.51)
      if salary.whole_rupees(x + 10, how) != salary.whole_rupees(x, how) + 10], [])
check('nought is not written −0', [str(salary.whole_rupees(-0.2, how)) for how in ('up', 'nearest')], ['0', '0'])

# ---------------------------------------------------------------- the people
#: What "Rounding", the setting there was, is on: it makes the day's rate of a salary
#: whole rupees, and that is another salary.
MODE = 'nearest'
#: Seven days of December each, nine to twenty past five. (what is on the form,
#: what December comes to, what is owed in all): worked out by hand.
PEOPLE = {
    'Zz Din': (dict(daily_rate=512.33), '3586.31', '3586.31'),
    'Zz Ghanta': (dict(pay_type='hourly', hourly_rate=118.75), '6927.08', '6927.08'),
    'Zz Overtime': (dict(daily_rate=500, overtime_enabled=True, overtime_rate=62.55, overtime_type='hour'), '3755.41', '3755.41'),
    'Zz Liya': (dict(daily_rate=500), '3249.50', '3249.50'),
    'Zz Pahle': (dict(daily_rate=500, opening_balance=900.75), '3500', '4400.75'),
    # Seventeen days at ₹22,000 a month: at ₹733, at ₹734, and at ₹733.3333.
    'Zz Mahina': (dict(pay_type='monthly', monthly_salary=22000, join_date=date(2026, 12, 15)), *[{'nearest': '12461', 'up': '12478', 'none': '12466.67'}] * 2),
    # ₹23,000 less three days: at ₹767, and at ₹766.6667, which is ₹2,300 and not a paisa more.
    'Zz Teen': (dict(pay_type='monthly', monthly_salary=23000), *[{'nearest': '20699', 'up': '20699', 'none': '20700'}] * 2),
    'Zz Zyada': (dict(daily_rate=500), '-1249.50', '-1249.50'),
    'Zz Theka': (dict(pay_type='project', project_rate=8000.40), '8000.40', '8000.40'),
    'Zz Der': (dict(daily_rate=450, late_policy_enabled=True, late_deduction_per_day=12.75, late_deduction_type='day'), '3124.50', '3124.50'),
    'Zz Badla': (dict(daily_rate=500), '3549.32', '3549.32'),
    # Paid by an entry what the screen said: ₹3,586 for ₹3,586.31, and ₹3,249.50 to the paisa. (Without
    # any rounding, or with every line rounded up, the screen did not say ₹3,586.)
    'Zz Barabar': (dict(daily_rate=512.33), {'nearest': '3586', 'none': '3586.31', 'up': '3586.31'}, {'nearest': '0', 'none': '0.31', 'up': '0.31'}),
    'Zz Paisa': (dict(daily_rate=500), '3249.50', '0'),
    'Zz Kal': (dict(daily_rate=500, join_date=date(2026, 12, 28)), '-250.50', '-250.50'),       # Comes next week, and has had an advance.
}
#: Taken in December, as it was typed.
TAKEN = {'Zz Liya': [('advance', 250.50)], 'Zz Kal': [('advance', 250.50)], 'Zz Zyada': [('advance', 4000.25), ('cash_advance', 749.25)],
         'Zz Barabar': [('wage_payment', 3586)], 'Zz Paisa': [('advance', 250.50), ('wage_payment', 3249.50)]}
SQUARE = ('Zz Barabar', 'Zz Paisa')
WORKED = [date(2026, 12, d) for d in (1, 2, 3, 14, 15, 16, 17)]
ID, CODE = {}, {}


def person(account, name, days=WORKED, **k):
    code = 'RO%02d' % len(ID)
    w = m.Worker(**dict(dict(account_id=account, worker_id=code, full_name=name, phone='90000071%02d' % len(ID), department='Crushing', position='Helper',
                             employee_type='Daily Wage', status='active', pay_type='daily', join_date=date(2026, 12, 1), overtime_enabled=False, no_work_no_pay=True), **k))
    if w.opening_balance:
        w.account_from = w.join_date
    db.session.add(w)
    db.session.flush()
    ID[name], CODE[name] = w.id, code
    come(account, name, [d for d in days if d >= w.join_date])
    return w


def come(account, name, days):
    for d in days:
        late = name == 'Zz Der' and d.day in (1, 2)
        db.session.add(m.AttendanceRecord(account_id=account, worker_id=ID[name], date=d, status='late' if late else 'present', check_in_time=datetime.combine(d, time(9, 0)),
                                          check_out_time=datetime.combine(d, time(17, 20)), overtime_minutes=35 if name == 'Zz Overtime' else 0))


def give(account, name, kind, amount, day=date(2026, 12, 18)):
    db.session.add(m.WorkerTransaction(account_id=account, worker_id=ID[name], txn_type=kind, amount=amount, date=day))


with app.app_context():
    malik = R.create_owner('Zz Malik', OWNER, 'Zz Crusher', None, PASSWORD)
    A, OWNER_ID = malik.account_id, malik.id
    B = R.create_owner('Zz Paraya', OTHER, 'Zz Doosra', None, PASSWORD).account_id
    munshi = m.User(username='ro3', email='ro3@x.test', phone=MUNSHI, full_name='Zz Munshi', role='attendance', account_id=A)
    munshi.set_password(PASSWORD)
    db.session.add(munshi)
    for name, (form, _, _) in PEOPLE.items():
        person(A, name, **form)
        for kind, amount in TAKEN.get(name, ()):
            give(A, name, kind, amount)
    db.session.add(m.SalaryPolicy(account_id=A, worker_id=ID['Zz Teen'], absence_deduction_enabled=True, monthly_leave_allowance=0))
    for d in (4, 5, 7):
        db.session.add(m.AttendanceRecord(account_id=A, worker_id=ID['Zz Teen'], date=date(2026, 12, d), status='absent'))
    person(B, 'Zz Unka', daily_rate=512.33)
    db.session.commit()


def login(mobile, lang='en'):
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': PASSWORD})
    with c.session_transaction() as s:
        s['lang'] = lang
    return c


owner, other = login(OWNER), login(OTHER)
form = dict(full_name='Zz Badla', phone='9000007109', position='Helper', department='Crushing', employee_type='Daily Wage', join_date='2026-12-01', pay_type='daily',
            daily_rate='512.33', no_work_no_pay='on', monthly_working_days=30, standard_working_hours=8, allowed_leaves=2, terms_from='date', terms_day='2026-12-14')
owner.post('/edit_worker/%d' % ID['Zz Badla'], data=form)       # Three days at ₹500, four at ₹512.33.
made = _html.unescape(re.sub(r'<[^>]+>', ' ', owner.post('/worker/%d/login' % ID['Zz Liya'], follow_redirects=True).get_data(as_text=True)))
user, word = re.search(r'Username:\s*(\S+)\s+Password:\s*(\S+)', made).groups()
liya = app.test_client()
liya.post('/login', data={'username': user, 'password': word})


def page(path, c=owner):
    return c.get(path).get_data(as_text=True)


def words(html):
    return re.sub(r'\s+', ' ', _html.unescape(re.sub(r'<[^>]+>', ' ', re.sub(r'(?s)<!--.*?-->|<(script|style).*?</\1>', ' ', html)))).strip()


def rupees(text):
    return float(re.sub(r'[₹,\s+]', '', text).replace('−', '-'))


def sheet(path, c=owner):
    """The rows of an Excel file, by their headings."""
    rows = list(load_workbook(io.BytesIO(c.get(path).data)).worksheets[0].iter_rows(values_only=True))
    head = next(i for i, row in enumerate(rows) if row[0] == 'Worker ID')
    return {row[0]: dict(zip(rows[head], row)) for row in rows[head + 1:] if row[0]}


def slip(name, c=owner, path='/payroll/slip/%d?month=%d&year=2026', month=12):
    """(the figure in the box, the one that is sent with the PDF, what its lines add up to, the line about rounding)"""
    html = page(path % (ID[name], month) if path.count('%d') == 2 else path % month, c)
    lines = {}
    for label, sum_ in re.findall(r'(?s)<div class="pay-row">\s*<span[^>]*>(.*?)</span>\s*<span[^>]*>(.*?)</span>\s*</div>', html):
        lines[words(label)] = words(sum_)
    parts = [v for k, v in lines.items() if k.startswith('Base Pay') or v[:1] in '+−' and not k.startswith('Total')]
    sent = re.search(r'Net Payable: (\S+)', json.loads(re.search(r'PAYSLIP_SHARE_TEXT = (".*?");', html).group(1))).group(1)
    return (rupees(re.search(r'text-2xl font-bold mt-0.5 leading-snug">([^<]+)<', html).group(1)), rupees(sent), round(sum(map(rupees, parts)), 2),
            next(((k, v) for k, v in lines.items() if k.startswith('Round off')), None))


def everywhere(month=12):
    """{name: {screen: what it says}}: this month's sum on eight of them, and all that is owed on three."""
    found = {}
    cards = dict(re.findall(r'(?s)data-ms-item="(\d+)".*?font-bold text-accent whitespace-nowrap">([^<]+)<', page('/payroll?month=%d&year=2026' % month)))
    rows = {r['Worker ID']: r for r in csv.DictReader(io.StringIO(page('/payroll/export.csv?month=%d&year=2026' % month).lstrip('\ufeff')))}
    book, dues, dues_page = sheet('/payroll/export.xlsx?month=%d&year=2026' % month), sheet('/dues/export.xlsx'), page('/dues')
    more = words(dues_page[dues_page.index('id="took-more"'):]) if 'id="took-more"' in dues_page else ''
    for name in PEOPLE:
        box, sent, lines, _ = slip(name, month=month)
        row, x, account = rows[CODE[name]], book[CODE[name]], page('/worker/%d/account' % ID[name])
        owed = re.search(r'data-owed="%d" data-base="([^"]+)"' % ID[name], dues_page)
        found[name] = {'payslip': box, 'sent with it': sent, 'its lines': lines, 'payroll': rupees(cards[str(ID[name])]), 'CSV': float(row['Net Payable (INR)']),
                       'CSV lines': round(float(row['Gross Pay (INR)']) - float(row['Deductions (INR)']) + float(row.get('Round Off (INR)') or 0), 2),
                       'Excel': x['Net Payable'], 'Excel lines': round(x['Gross Pay'] - x['Deductions'] + (x.get('Round Off') or 0), 2)}, {
                           'account': float(re.search(r'data-owed="%d" data-base="([^"]+)"' % ID[name], account).group(1)), 'Excel of wages owed': dues[CODE[name]]['Still Owed'],
                           'wages owed': float(owed.group(1)) if owed else -rupees(re.search(name + r'.*? (₹[\d,.]+)', more).group(1)) if name in more else 0.0}
    return found


def wrong(month_of, owed_of, month=12):
    """Every screen that says something else than what was worked out by hand."""
    off = []
    for name, (in_month, in_all) in everywhere(month).items():
        off += [(name, where, got, month_of(name)) for where, got in in_month.items() if abs(got - month_of(name)) > 0.001]
        # The list of those who took more has whole rupees only, as it always had.
        off += [(name, where, got, owed_of(name)) for where, got in in_all.items() if abs(got - owed_of(name)) > (0.501 if where == 'wages owed' and got < 0 else 0.001)]
    return off


def worth(name, col):
    by_hand = PEOPLE[name][col]
    return by_hand[MODE] if isinstance(by_hand, dict) else by_hand


def due(how):
    return lambda name: whole(worth(name, 1), None if worth(name, 2) == '0' else how)


def owed(how):
    return lambda name: whole(worth(name, 2), how)


def say(how, start='this', sure=True, c=owner):
    return c.post('/settings/round', data=dict({'how': how, 'start': start}, **({'sure': '1'} if sure else {})), follow_redirects=True).get_data(as_text=True)


def old_rounding(mode):
    global MODE
    MODE = mode
    with app.app_context():
        # Of the business, and in the rule of their own that Teen has.
        if not m.SalaryPolicy.query.execution_options(**ALL).filter_by(account_id=A, worker_id=None).first():
            db.session.add(m.SalaryPolicy(account_id=A))
            db.session.flush()
        m.SalaryPolicy.query.execution_options(**ALL).filter_by(account_id=A).update({'rounding': mode})
        db.session.commit()


def kept(account=None):
    with app.app_context():
        row = m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=account or A).first()
        return (row.round_last, row.round_from) if row else (None, None)


ASKS = 'There are paise (.) in the sum of'
#: Line by line, as it was, where that is not the sum to the paisa.
LINE_BY_LINE = {'Zz Din': '3586', 'Zz Ghanta': '6927', 'Zz Overtime': '3755', 'Zz Theka': '8000', 'Zz Der': '3124', 'Zz Badla': '3549'}

print('\n== until the owner chooses, nothing moves ==')
check('nothing is chosen', kept(), (None, None))
as_was = lambda col: lambda name: float(Fraction(LINE_BY_LINE.get(name, worth(name, col))))
check('every sum is as it was: rounded line by line, a typed 250.50 and all', wrong(as_was(1), as_was(2)), [])
before = everywhere()
check('the payroll screen asks, about the one who would be handed paise', ASKS + ' 1 worker ' in words(page('/payroll')))
check('  and leads to the choice', '/settings/round"' in page('/payroll'))
check('Home says nothing of it, nor does the bell', [path for path in ('/dashboard', '/notifications') if 'paise' in page(path) or 'round' in words(page(path)).lower()], [])
settings = page('/settings?tab=salary')
first_row = words(settings[settings.index('id="section-salary"'):][:1500])
check('it is the first row under Salary in Settings', 'Whole rupees (round off) Not chosen yet. There can be paise (.) in a sum.' in first_row)
sent = lambda html: re.search(r'PAYSLIP_SHARE_TEXT = (".*?");', html).group(1)
check('no .00 behind whole rupees on a payslip, nor in what goes with it', [name for name in PEOPLE for html in [page('/payroll/slip/%d?month=12&year=2026' % ID[name])] if '.00' in words(html) + sent(html)], [])
check('and no line about it', [name for name in PEOPLE if slip(name)[3]], [])

print('\n== shown before it is saved ==')
html = say('up', sure=False)
shown = {name: (a, b) for name, a, b in re.findall(r'(?s)<dt[^>]*>([^<]+)</dt>\s*<dd[^>]*>([^<]+)&rarr; <b[^>]*>([^<]+)</b>', html)}
check('whose balance would change, from what to what', {n: (rupees(a), rupees(b)) for n, (a, b) in shown.items()},
      {n: (as_was(2)(n), owed('up')(n)) for n in PEOPLE if as_was(2)(n) != owed('up')(n)})
check('  not whoever is square', [name for name in SQUARE if name in html], [])
check('  why a sum without paise changes too', 'from now on the whole sum is, once' in words(html))
check('nothing is saved', (kept(), everywhere() == before), ((None, None), True))
check('none chosen, or something else: refused', ['Choose one of the four' in say(how) for how in ('', 'sideways')] + [kept()], [True, True, (None, None)])

print('\n== each way, on every screen ==')
for mode in ('nearest', 'none', 'up'):
    old_rounding(mode)
    for how in WAYS:
        say(how)
        check('%s, with "Rounding" on %s' % (how, mode), (kept(), wrong(due(how), owed(how))), ((how, date(2026, 12, 1)), []))
    if mode == 'none':
        check('  the paisa that three days at ₹766.67 are over comes back, and that is not called "down"', slip('Zz Teen')[3], ('Round off', '+₹0.01'))
old_rounding('nearest')
say('up')
check('the payslip says by how much', [slip(name)[3] for name in ('Zz Liya', 'Zz Overtime', 'Zz Pahle', 'Zz Barabar')], [('Round off (up)', '+₹0.50'), ('Round off (up)', '+₹1'), None, None])
check('so does the payroll', 'Net Payable ₹3,250 Round off: +₹0.50' in words(page('/payroll')))
check('  the account, in its month and above it', (words(page('/worker/%d/account' % ID['Zz Liya'])).count('Round off +₹0.50'), words(page('/worker/%d/account' % ID['Zz Liya'])).count('Round off + ₹0.50')), (1, 1))
check('  and wages owed, beside the old balance', 'Old balance: ₹900.75 · Round off: +₹0.25' in words(page('/dues')))
check('what was typed is as it was typed', ('Advances / Loans / Recoveries −₹250.50' in words(page('/payroll/slip/%d?month=12&year=2026' % ID['Zz Liya'])),
                                            'Taken during the month − ₹250.50' in words(page('/worker/%d/account' % ID['Zz Liya']))), (True, True))
liya.post('/language/en')
check('the worker sees the same', (slip('Zz Liya', liya, '/me/payslip?month=%d&year=2026'), 'Net Payable ₹3,250' in words(page('/me', liya)), 'all months ₹3,250' in words(page('/me', liya)),
                                   'data-base="3250.0"' in page('/worker/%d/account' % ID['Zz Liya'], liya)), (slip('Zz Liya'), True, True, True))
check('nobody is asked any more', ASKS in words(page('/payroll')), False)
say('down')
check('down, and what is taken off', slip('Zz Liya')[3], ('Round off (down)', '−₹0.50'))
settings = words(page('/settings?tab=salary'))
check('Settings says what holds, and since when', ('Always down (round down) · from December 2026' in settings, 'Only for the daily rate of a monthly salary now.' in settings), (True, True))
check('and who changed what, in words', ('Whole rupees (round off) To the nearest rupee → Always up (round up)' in settings, 'Whole rupees: from when — → 01 Dec 2026' in settings, 'round_' in settings), (True, True, False))

was = owner.get('/api/phone/pages').get_json()
say('nearest')
now = owner.get('/api/phone/pages').get_json()
check('a phone that keeps the screens fetches them again, and this one with them', (was != now, '/settings/round' in json.dumps(now)), (True, True))

print('\n== the house rule for payments ==')
totals = {}
for rule in ('month', 'oldest_first'):
    with app.app_context():
        m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=A).one().dues_allocation = rule
        db.session.commit()
    totals[rule] = {name: both[1] for name, both in everywhere().items()}
check('what is owed does not hang on it', totals['month'], totals['oldest_first'])
with app.app_context():
    m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=A).one().dues_allocation = None
    db.session.commit()

print('\n== paying it ==')


def month_of(name, month=12):
    """(paid, net, the word for it) of the saved month."""
    with app.app_context():
        r = m.PayrollRecord.query.execution_options(**ALL).filter_by(worker_id=ID[name], month=month).one()
        return r.id, r.paid_amount, r.net_pay, r.payment_state


def post(path, **data):
    return words(owner.post(path, data=data, follow_redirects=True).get_data(as_text=True))


def balance(name):
    return float(re.search(r'data-owed="%d" data-base="([^"]+)"' % ID[name], page('/worker/%d/account' % ID[name])).group(1))


say('keep')
check('left as it comes: every sum as before', everywhere() == before)
check('  and nobody is asked', ASKS in words(page('/payroll')), False)
post('/payroll/save', month='12', year='2026')
settle = '/payroll/%d/settle' % month_of('Zz Liya')[0]
check('₹3,250 for ₹3,249.50 was refused', 'more than the month is worth (₹3,249.50)' in post(settle, paid_amount='3250'))
post(settle, paid_amount='1000')
say('up')
check('  a part paid before: fifty paise are not "worth more since it was paid"', 'since it was paid' in words(page('/payroll')), False)
check('  and is taken now', ('settled in full' in post(settle, paid_amount='3250'), month_of('Zz Liya')[1:], balance('Zz Liya')), (True, (3250.0, 3250.0, 'paid'), 0.0))
post('/payroll/%d/toggle_paid' % month_of('Zz Overtime')[0], to='paid')
check('marked paid: what the screen said, and the account is square', (month_of('Zz Overtime')[1:], balance('Zz Overtime')), ((3756.0, 3756.0, 'paid'), 0.0))
part = month_of('Zz Din')[0]
check('a part of it: the rest is whole', ('₹2,587 still owed' in post('/payroll/%d/settle' % part, paid_amount='1000'), balance('Zz Din')), (True, 2587.0))
check('  also after a part with paise in it', ('₹2,586 still owed' in post('/payroll/%d/settle' % part, paid_amount='1000.50'), balance('Zz Din'), slip('Zz Din')[0]), (True, 2586.0, 3586.5))
post('/payroll/%d/settle' % part, paid_amount='0')
paid = ('Zz Liya', 'Zz Overtime')
moves = {}
for how in ('down', 'nearest', 'keep'):
    say(how)
    moves[how] = [(slip(name)[0], balance(name), month_of(name)[3]) for name in paid]
check('the owner chooses otherwise: the paid months do not move', moves, {how: [(3250.0, 0.0, 'paid'), (3756.0, 0.0, 'paid')] for how in moves})
check('  the others go by it', [slip(name)[0] for name in ('Zz Din', 'Zz Mahina')], [3586.0, 12461.0])
post('/payroll/%d/toggle_paid' % month_of('Zz Liya')[0], to='pending')
check('  and a mark that is taken off is no longer paid', (slip('Zz Liya')[0], balance('Zz Liya')), (3249.5, 3249.5))

print('\n== paid before there was a choice ==')
post('/payroll/%d/toggle_paid' % month_of('Zz Overtime')[0], to='pending')
for name in ('Zz Liya', 'Zz Din', 'Zz Pahle'):
    post('/payroll/%d/toggle_paid' % month_of(name)[0], to='paid')
say('up')
check('they stay as they were paid', [(slip(name)[0], balance(name), month_of(name)[1:]) for name in ('Zz Liya', 'Zz Din')],
      [(3249.5, 0.0, (3249.5, 3249.5, 'paid')), (3586.0, 0.0, (3586.0, 3586.0, 'paid'))])
check('  and an old balance that is left beside a paid month is whole', (slip('Zz Pahle')[0], balance('Zz Pahle')), (3500.0, 901.0))
with app.app_context():
    come(A, 'Zz Din', [date(2026, 12, 18)])
    come(A, 'Zz Liya', [date(2026, 12, 18)])
    give(A, 'Zz Liya', 'advance', 100.25)
    db.session.commit()
listed = words(page('/payroll'))
check('one more day at ₹512.33: what is still to be handed over is whole', (balance('Zz Din'), 'The other ₹513 is paid too' in listed, slip('Zz Din')[0]), (513.0, True, 4099.0))
check('  ₹500 less ₹100.25 that was taken: ₹400', (balance('Zz Liya'), 'The other ₹400 is paid too' in listed, slip('Zz Liya')[0]), (400.0, True, 3649.5))
with app.app_context():
    m.AttendanceRecord.query.execution_options(**ALL).filter(m.AttendanceRecord.worker_id == ID['Zz Liya'], m.AttendanceRecord.date.in_((date(2026, 12, 17), date(2026, 12, 18)))).delete(synchronize_session=False)
    db.session.commit()
check('  and paid more than it is worth now, it is left to the paisa', slip('Zz Liya')[0], 2649.25)
with app.app_context():
    m.WorkerTransaction.query.execution_options(**ALL).filter_by(worker_id=ID['Zz Liya'], amount=100.25).delete()
    come(A, 'Zz Liya', [date(2026, 12, 17)])
    db.session.commit()
post('/payroll/%d/toggle_paid' % month_of('Zz Din')[0], to='paid')
check('  that is paid too: square', (balance('Zz Din'), month_of('Zz Din')[1:]), (0.0, (4099.0, 4099.0, 'paid')))
with app.app_context():
    m.AttendanceRecord.query.execution_options(**ALL).filter(m.AttendanceRecord.date == date(2026, 12, 18)).delete(synchronize_session=False)
    m.PayrollRecord.query.execution_options(**ALL).delete(synchronize_session=False)
    db.session.commit()

print('\n== from which month ==')
with app.app_context():
    person(A, 'Zz Purana', join_date=date(2026, 11, 1), days=[date(2026, 11, d) for d in range(2, 9)] + [date(2026, 12, 2)], daily_rate=433.67)
    db.session.commit()
# Seven days of November ₹3,035.69 (₹3,036 line by line), and one of December ₹433.67 (₹434).
sums = {}
for start in ('next', 'this', 'last'):
    say('down', start)
    sums[start] = kept()[1], slip('Zz Purana', month=11)[0], slip('Zz Purana')[0], balance('Zz Purana')
check('next month: nothing yet; this one; the last one too', sums, {'next': (date(2027, 1, 1), 3036.0, 434.0, 3470.0), 'this': (date(2026, 12, 1), 3036.0, 433.0, 3469.0),
                                                                   'last': (date(2026, 11, 1), 3035.0, 433.0, 3468.0)})
with app.app_context():
    m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=A).one().dues_allocation = 'oldest_first'
    give(A, 'Zz Purana', 'wage_payment', 3235)
    db.session.commit()
    with app.test_request_context('/'):
        R.g.account_id = A
        rows = R.worker_ledger(db.session.get(m.Worker, ID['Zz Purana']))['rows']
        check('paid by the oldest month first: ₹3,035 close it, rounded down as it is, and the other ₹200 are for the next', [(r['settled'], r['closing'], r['paid']) for r in rows],
              [(3035.0, 0.0, True), (200.0, 233.0, False)])
    m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=A).one().dues_allocation = None
    m.WorkerTransaction.query.execution_options(**ALL).filter_by(worker_id=ID['Zz Purana']).delete()
    db.session.commit()


def offered():
    """(the way that is ticked, the month that is offered)"""
    html = page('/settings/round')
    ticked = re.search(r'value="(\w+)" required[^>]*checked', html)
    return ticked and ticked.group(1), re.search(r'<option value="(\w+)" selected', html).group(1)


check('the screen shows what holds', offered(), ('down', 'last'))
with app.app_context():
    row = m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=A).one()
    row.round_from = date(2026, 10, 1)
    db.session.commit()
check('  also when that is from longer ago', (offered(), 'As now, from October 2026' in page('/settings/round')), (('down', 'kept'), True))
say('up', 'kept')
check('  and another way can keep that month', kept(), ('up', date(2026, 10, 1)))
with app.app_context():
    row = m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=A).one()
    row.round_last = row.round_from = None
    db.session.commit()
offers = {}
for Clock.DAY in (2, 15, 16, 30):
    offers[Clock.DAY] = offered()
Clock.DAY = 20
check('first days of a month: the last one is offered, its wages are often still to be paid', offers, {2: (None, 'last'), 15: (None, 'last'), 16: (None, 'this'), 30: (None, 'this')})

print('\n== nobody else ==')
theirs = page('/dues', other)
say('up')
check('the other business is as it was, and is asked itself', (kept(B), words(page('/dues', other)) == words(theirs), page('/settings/round', other).count('checked')), ((None, None), True, 0))
munshi = login(MUNSHI)
for c in (munshi, liya, app.test_client()):
    say('down', c=c)
check('not the munshi, not a worker, not whoever is signed out', (kept(), [c.get('/settings/round').status_code for c in (munshi, liya, app.test_client())]), (('up', date(2026, 12, 1)), [302] * 3))

print('\n== backup, and back again ==')
want = {name: (both[0]['payslip'], both[1]['account']) for name, both in everywhere().items()}
zipped = owner.get('/settings/backup').data
with app.app_context():
    C = R.create_owner('Zz Naya', NEW, 'Zz Naya', None, PASSWORD).account_id
new = login(NEW)
new.post('/settings/restore', data={'backup': (io.BytesIO(zipped), 'b.zip')})
new.post('/settings/restore', data={'action': 'load'})
with app.app_context():
    came = {w.full_name: w.id for w in m.Worker.query.execution_options(**ALL).filter_by(account_id=C)}
ours, ID = ID, dict(ID, **came)
check('the choice comes with it, and the same sums', (kept(C), {name: (slip(name, new)[0], float(re.search(r'data-base="([^"]+)"', page('/worker/%d/account' % ID[name], new)).group(1))) for name in PEOPLE}),
      (('up', date(2026, 12, 1)), want))
ID = ours

print('\n== in Hindi ==')
owner.post('/language/hi')
names = {word for name in PEOPLE for word in name.split()} | {'Zz', 'Purana'}
english = lambda html: sorted(set(re.findall(r'[A-Za-z]{2,}', words(html[html.index('<main'):html.index('</main')]))) - names)
check('no English on the choice, nor on what will change', (english(page('/settings/round')), english(say('down', sure=False))), ([], []))
settings = page('/settings?tab=salary')
check('the setting there was before keeps its own words', re.findall(r'<option[^>]*>([^<]+)</option>', settings[settings.index('name="rounding"'):settings.index('name="rounding_stage"')]),
      ['गोल नहीं करना', 'नज़दीकी रुपए तक', 'हमेशा ऊपर', 'हमेशा नीचे'])
said = say('down')
check('it says that it is saved', 'सेव हो गया: देने की रक़म नीचे की तरफ़, पूरे रुपये में होगी।' in words(said))
check('the payslip and the account have the line', ('राउंड ऑफ़ (नीचे) −₹0.50' in words(page('/payroll/slip/%d?month=12&year=2026' % ID['Zz Liya'])), 'राउंड ऑफ़ − ₹0.50' in words(page('/worker/%d/account' % ID['Zz Liya']))), (True, True))
owner.post('/language/en')

print('\n== made-up workers of every kind, months paid, half paid and open ==')
random.seed(69)
with app.app_context():
    db.session.add(m.StatutoryDeduction(account_id=A, name='PF', percent=12, employer_percent=13, enabled=True, ceiling=15000))
    crowd = []
    for i in range(36):
        kind = ('monthly', 'daily', 'hourly')[i % 3]
        rate = {'monthly': dict(monthly_salary=random.choice([10000, 17777, 23000])), 'daily': dict(daily_rate=random.choice([500, 512.33, 601.5])), 'hourly': dict(hourly_rate=random.choice([60, 118.75, 71.4]))}[kind]
        first = date(2026, 11, random.choice([1, 9, 22]))
        w = person(A, 'Zz Koi %d' % i, days=[], pay_type=kind, join_date=first, opening_balance=random.choice([None, 900.75]), overtime_enabled=i % 2 == 0, overtime_rate=62.55, overtime_type='hour',
                   late_policy_enabled=i % 5 == 0, late_deduction_per_day=12.75, late_deduction_type='day', **rate)
        crowd.append(w.id)
        for day in (first + timedelta(days=k) for k in range((date(2026, 12, 19) - first).days)):
            if random.random() < .85:
                db.session.add(m.AttendanceRecord(account_id=A, worker_id=w.id, date=day, status=random.choice(['present'] * 6 + ['late', 'absent']), check_in_time=datetime.combine(day, time(9, 0)),
                                                  check_out_time=datetime.combine(day, time(17, random.choice([0, 20, 50]))), overtime_minutes=random.choice([0, 35])))
            if random.random() < .05:
                db.session.add(m.WorkerTransaction(account_id=A, worker_id=w.id, txn_type=random.choice(['advance', 'bonus', 'cash_advance', 'wage_payment']), amount=random.choice([250.5, 100, 33.33, 120.75]), date=day))
    db.session.commit()
say('keep')
post('/payroll/save', month='11', year='2026')
with app.app_context():
    saved = {r.worker_id: r.id for r in m.PayrollRecord.query.execution_options(**ALL).filter_by(account_id=A, month=11)}
for i, wid in enumerate(crowd):
    if i % 4 == 0:
        post('/payroll/%d/toggle_paid' % saved[wid], to='paid')
    elif i % 4 == 1:
        post('/payroll/%d/settle' % saved[wid], paid_amount='700.25')


def all_of_them():
    """[(who, month, what is wrong)], and what each is owed."""
    off, sums = [], {}
    with app.test_request_context('/'):
        login_user(db.session.get(m.User, OWNER_ID))
        R.g.account_id = A
        rows = {(r['worker'].id, month): r for month in (11, 12) for r in R._build_payroll_rows(month, 2026)[0]}
        how, _ = R._round_answer()
        for wid in crowd:
            w = db.session.get(m.Worker, wid)
            account, by_rule = R.worker_ledger(w), R.worker_ledger(w, allocation='oldest_first')
            sums[wid] = account['outstanding']
            months = {r['month']: r for r in account['rows']}
            for month in (11, 12):
                slip_of = R._worker_slip_context(w, month, 2026)
                p, left = slip_of['pay_summary'], round(slip_of['pay_summary']['estimated_pay'] - slip_of['slip_paid'], 2)
                parts = p['base_pay'] + p['overtime_pay'] + p['transaction_earnings'] - p['deductions'] - p['transaction_deductions'] + p['round_off']
                off += [(w.full_name, month, what) for what, bad in {
                    'the lines do not add up': abs(parts - p['estimated_pay']) > .001,
                    'payroll and payslip differ': abs(rows[wid, month]['fresh_net'] - p['estimated_pay']) > .001,
                    'paise are left': how and month == 12 and left != round(left),
                    'more than a rounding': how and month == 12 and abs(p['round_off'] - p['paise']) >= 1,
                    'November has moved': p['round_off'] and month == 11,
                    'account and payslip differ': month == 12 and abs(months[month]['round_off'] - p['round_off']) >= 1}.items() if bad]
            off += [(w.full_name, 0, what) for what, bad in {
                'the account does not add up': abs(account['opening'] + sum(r['earned'] + r['round_off'] - r['drawn'] - r['settled'] for r in account['rows']) - account['outstanding']) > .001,
                'the two house rules differ': abs(account['outstanding'] - by_rule['outstanding']) > .001,
                'paise are owed': how and account['outstanding'] != round(account['outstanding'])}.items() if bad]
    return off, sums


off, plain = all_of_them()
check('as it comes: all of it adds up', off, [])
for how in WAYS:
    say(how)
    off, sums = all_of_them()
    check('%s: all of it adds up, and no paise are left' % how, off, [])
    # Two months of up to five lines each that were rounded one by one.
    check('  nobody moved by more than three rupees', [plain[k] - sums[k] for k in plain if abs(plain[k] - sums[k]) > 3], [])
say('keep')
check('taken back: everybody is owed what they were', all_of_them(), ([], plain))
with app.app_context():
    m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=A).update({'round_last': None, 'round_from': None})
    db.session.commit()

print('\n== on a phone ==')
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
        say('keep')
        with app.app_context():
            m.CompanySetting.query.execution_options(**ALL).filter_by(account_id=A).update({'round_last': None, 'round_from': None})
            db.session.commit()

        def look():
            tab.evaluate("(z) => { document.documentElement.style.fontSize = z + '%'; }", letters)
            tab.wait_for_function('() => document.getAnimations().every((a) => a.playState !== "running")')
            tab.wait_for_timeout(100)
            shapes.append(tab.evaluate(SHAPE))

        tab.goto(BASE + '/payroll')
        look()
        tab.tap('[data-round-question] a')
        tab.wait_for_selector('#round-form')
        look()
        tab.tap('#round-form button[type=submit]')
        tab.wait_for_timeout(300)
        nothing = tab.locator('#round-form').count()
        tab.tap('input[value=up]')
        looks = tab.evaluate("() => [...document.querySelectorAll('.one-of')].map((e) => getComputedStyle(e).backgroundColor)")
        waits = tab.get_attribute('#round-form button[type=submit]', 'data-wait')
        tab.tap('#round-form button[type=submit]')
        tab.wait_for_selector('#round-effect')
        look()
        was = kept()
        tab.tap('#round-effect button[type=submit]')
        tab.wait_for_url(lambda u: '/payroll' in u)
        look()
        check('%s, %d wide, letters %d%%: asked, chosen, shown, saved' % (lang, wide, letters), (nothing, was, kept(), tab.locator('[data-round-question]').count(), broken),
              (1, (None, None), ('up', date(2026, 12, 1)), 0, []))
        check('  the ticked one is another colour, and the wait says what is being done', ([looks.count(x) for x in looks], waits), ([3, 1, 3, 3], {'hi': 'हिसाब लग रहा है…', 'en': 'Working it out…'}[lang]))
        check('  nothing sticks out, nothing is cut', shapes, [[0, 0, []]] * 4)
        tab.goto(BASE + '/settings/round')
        tab.tap('header a')
        tab.wait_for_selector('#section-salary:not(.hidden)')
        check('  the arrow leads back to Salary in Settings', tab.locator('#section-salary a[href*="/settings/round"]').is_visible())
        tab.context.close()
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
os._exit(1 if fails else 0)
