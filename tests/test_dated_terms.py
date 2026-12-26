"""A new rate or shift counts from its own day.

The worker's row holds one rate and one shift, and every past day was priced by
it. Measured on 600 a day, shift 9 to 6, ten days in October (paid) and ten in
November: a shift changed to 8 to 8 turned the 6,000 still owed into 3,000, and
a raise to 700 turned it into 8,000. Paid months moved with the open ones.

What held before a change is now kept with its last day (terms.py). Checked
here to the rupee: every way to change a rate or a shift, for each way of being
paid; paid months; a day still to come; a correction from the beginning; and
the rates that were changed before any of this, which the owner answers for.

Runs on a database of its own, made here and thrown away.
"""
import json
import os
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
import i18n  # noqa: E402
import models as m  # noqa: E402
import routes as R  # noqa: E402
import terms  # noqa: E402
from app import app, db  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.ERROR)
app.config['WTF_CSRF_ENABLED'] = False
fails = []

# The middle of a month, so that there are days on both sides of a change.
TODAY = date(2026, 12, 16)
for module in (R, terms, m):
    if hasattr(module, 'today_ist'):
        module.today_ist = lambda: TODAY


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


ID = {}


def account(mobile, name):
    with app.app_context():
        acc = R.create_owner(name, mobile, name, None, 'malik12345').account_id
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': 'malik12345'})
    with c.session_transaction() as s:
        s['lang'] = 'en'
    return acc, c


A, owner = account('9811101801', 'Zz Malik')
B, other = account('9811101802', 'Zz Paraya')


def worker(name, months=((10, 10), (11, 10), (12, 15)), acc=A, **kw):
    """Present from nine to six on the first so many days of each month."""
    row = dict(account_id=acc, worker_id='DT%d' % len(ID), full_name='Zz ' + name, phone='98111%05d' % len(ID),
               department='Crushing', position='Helper', employee_type='Daily Wage', status='active',
               join_date=date(2026, months[0][0], 1), pay_type='daily', daily_rate=600, half_day_rate=300,
               start_time=time(9), end_time=time(18), overtime_enabled=False, no_work_no_pay=True,
               created_at=datetime(2026, 10, 1, 9))
    with app.app_context():
        w = m.Worker(**dict(row, **kw))
        db.session.add(w)
        db.session.flush()
        for month, days in months:
            for d in range(1, days + 1):
                db.session.add(m.AttendanceRecord(
                    account_id=acc, worker_id=w.id, date=date(2026, month, d), status='present',
                    check_in_time=datetime(2026, month, d, 9), check_out_time=datetime(2026, month, d, 18)))
        db.session.commit()
        ID[name] = w.id
    return w


def work(name, day, begins=9, ends=18):
    with app.app_context():
        db.session.add(m.AttendanceRecord(
            account_id=A, worker_id=ID[name], date=day, status='present',
            check_in_time=datetime.combine(day, time(begins)), check_out_time=datetime.combine(day, time(ends))))
        db.session.commit()


def seen(name, fn):
    with app.test_request_context('/'):
        R.g.account_id = A
        return fn(db.session.get(m.Worker, ID[name]))


def month(name, number, key='base_pay'):
    first = date(2026, number, 1)
    last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return seen(name, lambda w: R.calculate_pay_summary(w, m.AttendanceRecord.query.filter(
        m.AttendanceRecord.worker_id == w.id, m.AttendanceRecord.date >= first,
        m.AttendanceRecord.date <= last).order_by(m.AttendanceRecord.date).all(), first, last)[key])


def owed(name):
    return seen(name, lambda w: R.worker_ledger(w)['outstanding'])


def edit(name, c=owner, **kw):
    """The edit form as the browser sends it, with these boxes changed."""
    with app.app_context():
        w = db.session.get(m.Worker, ID[name])
        form = dict(full_name=w.full_name, phone=w.phone, position=w.position, department=w.department,
                    employee_type=w.employee_type, join_date=w.join_date.isoformat(), pay_type=w.pay_type,
                    daily_rate=w.daily_rate, monthly_salary=w.monthly_salary, hourly_rate=w.hourly_rate,
                    project_rate=w.project_rate, half_day_rate=w.half_day_rate, no_work_no_pay='on',
                    start_time=w.start_time and w.start_time.strftime('%H:%M'),
                    end_time=w.end_time and w.end_time.strftime('%H:%M'),
                    monthly_working_days=w.monthly_working_days or 30,
                    standard_working_hours=w.standard_working_hours or 8,
                    allowed_leaves=w.allowed_leaves_per_month)
        for box, on in (('overtime_enabled', w.overtime_enabled), ('late_policy_enabled', w.late_policy_enabled),
                        ('leave_policy_enabled', w.leave_policy_enabled)):
            if on:
                form[box] = 'on'
    form.update(kw)
    return c.post('/edit_worker/%d' % ID[name], data={k: v for k, v in form.items() if v is not None},
                  follow_redirects=True).get_data(as_text=True)


def modify(name, rate, day, c=owner):
    return c.post('/worker/%d/modify' % ID[name], data={
        'mod_type': 'salary_change', 'new_salary': rate, 'effective_date': day and day.isoformat()},
        follow_redirects=True).get_data(as_text=True)


def pay_month(name, number):
    owner.post('/payroll/save', data={'month': number, 'year': 2026})
    owner.post('/api/bulk/payroll', data={'action': 'paid', 'ids': str(ID[name]), 'month': number, 'year': 2026})


def lines(name):
    with app.app_context():
        return [(t.until.isoformat(), json.loads(t.terms)) for t in m.WorkerTerms.query.filter_by(
            worker_id=ID[name]).order_by(m.WorkerTerms.until)]


def kept(name):
    """The last day of each spell that is over, as the pay code sees them."""
    return seen(name, lambda w: [until.isoformat() for until, _ in terms.kept(w)])


print('A shift changed today')
worker('Shift')
pay_month('Shift', 10)
check('before: 6,000 of November and 9,000 of December', owed('Shift'), 15000.0)
page = edit('Shift', start_time='08:00', end_time='20:00', terms_from='today')
check('after: the same', owed('Shift'), 15000.0)
check('it says from which day', 'The new rate or shift counts from 16 Dec 2026.' in page)
check('one line is kept, to the day before', kept('Shift'), ['2026-12-15'])
work('Shift', TODAY)
check('nine hours of a shift of twelve, today: not a whole day', owed('Shift') < 15600.0)
check('  but the days before it were', month('Shift', 11), 6000.0)

print('A raise')
worker('Raise')
pay_month('Raise', 10)
modify('Raise', 700, None)
check('no day written: from today, nothing moves', owed('Raise'), 15000.0)
work('Raise', TODAY)
check('and today is 700', owed('Raise'), 15700.0)
worker('RaiseFirst')
modify('RaiseFirst', 700, date(2026, 12, 1))
check('from the first: December at 700, the rest at 600', [month('RaiseFirst', n) for n in (10, 11, 12)],
      [6000.0, 6000.0, 10500.0])
worker('RaiseMid')
modify('RaiseMid', 700, date(2026, 12, 6))
check('from the 6th: five days at 600, ten at 700', month('RaiseMid', 12), 10000.0)
note = month('RaiseMid', 12, 'policy_note')
check('and the payslip says both', 'Until 05 Dec 2026: ₹600 a day. From 06 Dec 2026: ₹700 a day.' in note)
said = i18n.translate_notes(note, 'hi')
check('  in Hindi too', '₹600 रोज़' in said and not re.search('Until|From|a day', said))
check('half a day kept to half the new rate', seen('RaiseMid', lambda w: w.half_day_rate), 350.0)

print('A month that is paid')
page = modify('Raise', 800, date(2026, 10, 5))
check('cannot be given another rate', 'October 2026 is paid and does not change. Choose 01 Nov 2026 or later.' in page)
check('  and none was given', seen('Raise', lambda w: w.daily_rate), 700.0)
edit('Raise', daily_rate=650, half_day_rate=325, terms_from='start')
check('"from the beginning" is from after it', [month('Raise', 10), month('Raise', 11)], [6000.0, 6500.0])

print('A day still to come')
worker('Later')
modify('Later', 700, date(2026, 12, 20))
check('nothing moves', owed('Later'), 21000.0)
work('Later', TODAY)
work('Later', date(2026, 12, 20))
check('the 16th at 600 and the 20th at 700', month('Later', 12), 9000.0 + 600 + 700)
page = owner.get('/workers').get_data(as_text=True)
check('the list shows the rate of today', re.search(r'Zz Later.*?(₹\d+)/', page, re.S).group(1), '₹600')
page = owner.get('/edit_worker/%d' % ID['Later']).get_data(as_text=True)
check('the form says it is ahead', 'begins on 20 Dec 2026' in page and 'value="700' in page)
check('too far ahead is refused', 'too far ahead' in modify('Later', 900, date(2029, 1, 1)))

print('Put right from the beginning')
worker('Wrong')
modify('Wrong', 700, date(2026, 12, 1))
edit('Wrong', start_time='08:00', end_time='17:00', terms_from='start')
check('the shift is right on every day, the raise is still of December', [month('Wrong', n) for n in (11, 12)],
      [6000.0, 10500.0])
check('  and the shift of old days is the new one', {t['start_time'] for _, t in lines('Wrong')}, {'08:00'})
worker('Undo')
modify('Undo', 700, date(2026, 12, 1))
modify('Undo', 600, date(2026, 12, 1))
check('put back to what it was: nothing is left behind', [kept('Undo'), owed('Undo')], [[], 21000.0])

print('Nothing of the pay changed')
worker('Name')
edit('Name', full_name='Zz Name Badla')
check('a name is not a rate: nothing is kept', lines('Name'), [])

print('On a monthly salary')
MONTHLY = dict(pay_type='monthly', daily_rate=None, half_day_rate=None, monthly_salary=15000,
               leave_policy_enabled=False, monthly_working_days=30, months=((10, 31), (11, 30), (12, 15)))
worker('Mahina', **MONTHLY)
modify('Mahina', 18000, date(2026, 11, 16))
check('fifteen days of each: 16,500, and October stays', [month('Mahina', n) for n in (10, 11, 12)],
      [15000.0, 16500.0, 18000.0])
worker('MahinaShift', **MONTHLY)
edit('MahinaShift', start_time='08:00', end_time='20:00', terms_from='date', terms_day='2026-11-10')
check('a shift alone does not touch the salary', month('MahinaShift', 11), 15000.0)

print('From paid by the day to paid by the month')
worker('Badla', months=((11, 30), (12, 15)))
edit('Badla', pay_type='monthly', daily_rate='', half_day_rate='', monthly_salary=18000,
     terms_from='date', terms_day='2026-11-16')
check('fifteen days at 600, then half of 18,000', month('Badla', 11), 9000.0 + 9000.0)
note = month('Badla', 11, 'policy_note')
check('and it says so', 'From 16 Nov 2026: ₹18,000 a month.' in note)
check('  in Hindi with no English left', re.findall('[A-Za-z]{3,}', i18n.translate_notes(note, 'hi')), [])
check('December is the salary', month('Badla', 12), 18000.0)

print('By the hour, and by the job')
worker('Ghanta', pay_type='hourly', daily_rate=None, half_day_rate=None, hourly_rate=100)
modify('Ghanta', 120, date(2026, 12, 6))
check('nine hours: five days at 100, ten at 120', month('Ghanta', 12), 5 * 900.0 + 10 * 1080.0)
worker('Theka', pay_type='project', daily_rate=None, half_day_rate=None, project_rate=50000)
modify('Theka', 60000, TODAY)
check('a job has one price, counted once', owed('Theka'), 60000.0)

print('Fine and overtime')
worker('Late', months=((11, 10), (12, 10)), late_policy_enabled=True, late_deduction_per_day=50,
       late_deduction_type='day')
with app.app_context():
    for rec in m.AttendanceRecord.query.filter_by(worker_id=ID['Late']):
        rec.status, rec.late_minutes = 'late', 60
        rec.check_in_time = rec.check_in_time.replace(hour=10)
    db.session.commit()
was = month('Late', 11, 'late_deductions')
edit('Late', late_deduction=100, late_deduction_type='day', terms_from='month')
check('a bigger fine: November as it was, December the new one',
      [was, month('Late', 11, 'late_deductions'), month('Late', 12, 'late_deductions')], [500.0, 500.0, 1000.0])

print('Rates changed before this was kept')
with app.app_context():
    def changed(name, old, new, day, label='Daily Rate'):
        db.session.add(m.WorkerModification(
            account_id=A, worker_id=ID[name], mod_type='salary_change', field_name=label, old_value=str(old),
            new_value=str(new), effective_date=day, description=label + ' changed'))
    worker('Purana', daily_rate=700, half_day_rate=350)
    worker('PuranaSahi', daily_rate=700, half_day_rate=350)
    worker('PehlaRate')
    worker('PuranaNaya', daily_rate=700, half_day_rate=350)
    changed('PuranaNaya', 600.0, 700.0, date(2026, 11, 1))
    changed('Purana', 600.0, 700.0, date(2026, 12, 1))
    changed('PuranaSahi', 600.0, 700.0, date(2026, 12, 1))
    changed('PehlaRate', None, 600.0, date(2026, 10, 5))
    db.session.commit()
# And one of them raised again since, before the owner had answered.
modify('PuranaNaya', 750, date(2026, 12, 1))
check('raised again: both old months still at 700', [month('PuranaNaya', n) for n in (10, 11, 12)],
      [7000.0, 7000.0, 11250.0])
bell = owner.get('/notifications').get_data(as_text=True)
check('behind the bell, three of them', 'Rate changed earlier: 3 worker(s)' in bell)
check('not on Home', 'Rate changed earlier' in owner.get('/dashboard').get_data(as_text=True), False)
page = owner.get('/payroll/old-rates').get_data(as_text=True)
card = re.search(r'data-old-rate="%d".*?</section>' % ID['Purana'], page, re.S).group(0)
check('both answers in rupees', re.findall(r'Still owed: (\S+?)<', card), ['₹22,500', '₹24,500'])
check('looking changes nothing', [owed('Purana'), kept('Purana')], [24500.0, []])
check('a first rate is not a change', 'data-old-rate="%d"' % ID['PehlaRate'] in page, False)
with owner.session_transaction() as s:
    s['lang'] = 'hi'
check('in Hindi', 'पुराने दिनों का पुराना रेट' in owner.get('/payroll/old-rates').get_data(as_text=True))
with owner.session_transaction() as s:
    s['lang'] = 'en'
owner.post('/worker/%d/old-rate' % ID['Purana'], data={'answer': 'old'})
check('old days at the old rate', [month('Purana', n) for n in (10, 11, 12)], [6000.0, 6000.0, 10500.0])
owner.post('/worker/%d/old-rate' % ID['PuranaNaya'], data={'answer': 'old'})
check('three rates, each on its own days', [month('PuranaNaya', n) for n in (10, 11, 12)], [6000.0, 7000.0, 11250.0])
owner.post('/worker/%d/old-rate' % ID['PuranaSahi'], data={'answer': 'new'})
check('left as it was', owed('PuranaSahi'), 24500.0)
check('none is asked again', ['Rate changed earlier' in owner.get('/notifications').get_data(as_text=True),
                                 'data-old-rate' in owner.get('/payroll/old-rates').get_data(as_text=True)],
      [False, False])

print('Who may')
check('another business cannot see it', other.get('/worker/%d' % ID['Raise']).status_code, 404)
check('  nor answer for it', other.post('/worker/%d/old-rate' % ID['Purana'], data={'answer': 'new'}).status_code, 404)
with app.app_context():
    munshi = m.User(username='zzmunshi', email='mu@x.test', phone='9811101803', full_name='Mu', role='attendance',
                    account_id=A)
    munshi.set_password('malik12345')
    db.session.add(munshi)
    db.session.commit()
c = app.test_client()
c.post('/login', data={'username': '9811101803', 'password': 'malik12345'})
page = c.get('/worker/%d' % ID['Raise']).get_data(as_text=True)
check('a munshi sees no old rates', 'id="spells"' in page or '₹600' in page, False)
check('  nor the list to answer', c.get('/payroll/old-rates').status_code != 200)

print('On the screens')
page = owner.get('/worker/%d' % ID['RaiseMid']).get_data(as_text=True)
spells = re.search(r'id="spells".*?</section>', page, re.S).group(0)
check('the worker page has both rates', ['From 06 Dec 2026' in spells, 'Until 05 Dec 2026' in spells,
                                         '₹700 / day' in spells, '₹600 / day' in spells], [True] * 4)
for path in ('/payroll', '/worker/%d/report', '/worker/%d/account', '/worker_attendance/%d?month=11&year=2026',
             '/payroll/slip/%d?month=11&year=2026', '/payroll/export.csv?month=11&year=2026', '/payroll/preview?month=12&year=2026', '/settings/absence'):
    check('%s opens' % path, owner.get(path % ID['Badla'] if '%d' in path else path).status_code, 200)

print('Backup and delete')
with app.app_context():
    names = [n for n, _ in R.BACKUP_TABLES]
check('the kept rates are in the backup', 'worker_terms' in names)
owner.post('/delete_worker/%d' % ID['RaiseMid'], data={'permanent': '1', 'confirm': '1'})
with app.app_context():
    left = db.session.get(m.Worker, ID['RaiseMid'])
    rows = m.WorkerTerms.query.filter_by(worker_id=ID['RaiseMid']).count()
    check('and they go or stay with the worker', bool(left), bool(rows))

print('The question on the form, in a browser')
worker('Browser')
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B_URL = 'http://127.0.0.1:%d' % server.server_port
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get(
        'UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'))
    page = browser.new_context(viewport={'width': 320, 'height': 740}, service_workers='block').new_page()
    wrong = []
    page.on('pageerror', lambda e: wrong.append(str(e)))
    page.goto(B_URL + '/login')
    page.fill('[name=username]', '9811101801')
    page.fill('[name=password]', 'malik12345')
    page.keyboard.press('Enter')
    page.wait_for_url('**/dashboard')
    form = B_URL + '/edit_worker/%d' % ID['Browser']
    save = 'header button[type=submit]'
    page.goto(form)
    page.fill('[name=full_name]', 'Zz Browser Do')
    page.click(save)
    page.wait_for_url('**/worker/%d' % ID['Browser'])
    check('a new name alone: saved, nothing asked', lines('Browser'), [])
    page.goto(form)
    page.fill('[name=daily_rate]', '700')
    page.click(save)
    check('a new rate: asked first', [page.is_visible('#terms-modal'), page.url], [True, form])
    check('  and it fits a small phone', page.evaluate('document.documentElement.scrollWidth') <= 320)
    page.click('#terms-cancel')
    check('  cancel saves nothing', [page.is_visible('#terms-modal'), lines('Browser')], [False, []])
    page.click(save)
    page.check('[value=date]')
    page.click('#terms-modal button[type=submit]')
    check('  another day must be written', page.url, form)
    page.fill('#terms-day', '2026-12-06')
    page.click('#terms-modal button[type=submit]')
    page.wait_for_url('**/worker/%d' % ID['Browser'])
    check('  saved from that day', [kept('Browser'), month('Browser', 12)], [['2026-12-05'], 10000.0])
    check('no error on the page', wrong, [])
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
