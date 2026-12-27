"""How many minutes late are forgiven, and one cut for the rest.

The hours of the place, the allowance and the fine are written once
(/settings/shift). A new worker's form starts with them. The workers who are
here already are put on them by the owner, from a day he chooses, after seeing
what it does to what each is owed; nobody else's figures move.

Before, on Rs 600 a day and nine to six: 9:07 paid 592, or 578 with a fine of
Rs 2 a minute, because the time and the fine were both cut; 1:30 with that fine
came to minus 240.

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
from app import app, db  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.ERROR)
app.config['WTF_CSRF_ENABLED'] = False
fails = []
TODAY = date(2026, 12, 16)
R.today_ist = lambda: TODAY


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


def account(mobile, name):
    with app.app_context():
        acc = R.create_owner(name, mobile, name, None, 'malik12345').account_id
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': 'malik12345'})
    with c.session_transaction() as s:
        s['lang'] = 'en'
    return acc, c


A, owner = account('9811101901', 'Zz Malik')
B, other = account('9811101902', 'Zz Paraya')
ID = {}
FINE = dict(late_policy_enabled=True, late_deduction_type='minute', late_deduction_per_day=2)


def worker(name, days=(), acc=A, **kw):
    """``days``: [(date, came, went)]"""
    row = dict(account_id=acc, worker_id='LA%d' % len(ID), full_name='Zz ' + name, phone='98111%05d' % len(ID),
               department='Crushing', position='Helper', employee_type='Daily Wage', status='active',
               join_date=date(2026, 11, 1), pay_type='daily', daily_rate=600, half_day_rate=300,
               start_time=time(9), end_time=time(18), overtime_enabled=False, no_work_no_pay=True)
    with app.app_context():
        w = m.Worker(**dict(row, **kw))
        db.session.add(w)
        db.session.flush()
        for day, came, went in days:
            at = [datetime.combine(day, time(*map(int, x.split(':')))) for x in (came, went)]
            r = m.AttendanceRecord(account_id=acc, worker_id=w.id, date=day, status='present', check_in_time=at[0],
                                   check_out_time=at[1] + timedelta(days=at[1] <= at[0]))
            r.status = 'late' if R.is_late_check_in(w, day, at[0]) else 'present'
            r.overtime_minutes = R.calculate_overtime_minutes_for_record(w, r)
            db.session.add(r)
        db.session.commit()
        ID[name] = w.id


def seen(name, fn):
    with app.test_request_context('/'):
        R.g.account_id = A
        return fn(db.session.get(m.Worker, ID[name]))


def owed(name):
    return seen(name, lambda w: R.worker_ledger(w)['outstanding'])


D = date(2026, 11, 10)
N = [0]


def day(came, went, **kw):
    """What one such day pays, whole."""
    N[0] += 1
    name = 'd%d' % N[0]
    worker(name, [(D, came, went)], **kw)
    return owed(name)


print('Nobody is asked: as it was')
check('9:07, 9:45, half a day', [day('9:07', '18:00'), day('9:45', '18:00'), day('9:00', '13:00')], [592.0, 550.0, 300.0])
check('and with a fine, both are cut', [day('9:07', '18:00', **FINE), day('9:45', '18:00', **FINE)], [578.0, 460.0])

print('Ten minutes forgiven')
TEN = dict(late_free_minutes=10)
check('9:07 and 9:10 are the whole day', [day('9:07', '18:00', **TEN), day('9:10', '18:00', **TEN)], [600.0, 600.0])
check('  with a fine as well', day('9:10', '18:00', **TEN, **FINE), 600.0)
check('9:11 is counted from nine', day('9:11', '18:00', **TEN), 588.0)
check('going at 17:52 is the whole day, at 17:30 not', [day('9:00', '17:52', **TEN), day('9:00', '17:30', **TEN)],
      [600.0, 567.0])
check('9:45 without a fine: the time', day('9:45', '18:00', **TEN), 550.0)
check('9:45 with one: only the fine, by minute, hour and day',
      [day('9:45', '18:00', **TEN, late_policy_enabled=True, late_deduction_type=k, late_deduction_per_day=v)
       for k, v in (('minute', 2), ('hour', 60), ('day', 50))], [510.0, 555.0, 550.0])
check('late and early too: the fine, and the time at the end only', day('9:45', '17:30', **TEN, **FINE), 477.0)
check('half a day is half, with no fine on it', day('13:30', '18:00', **TEN, **FINE), 300.0)
check('a fine never takes more than the day', day('12:00', '18:00', **TEN, late_policy_enabled=True,
                                                 late_deduction_type='minute', late_deduction_per_day=5), 0.0)
check('nothing forgiven is a choice too', day('9:01', '18:00', late_free_minutes=0), 599.0)
NIGHT = dict(TEN, start_time=time(20), end_time=time(5))
check('a night worker by his own hours', [day('20:07', '5:00', **NIGHT), day('20:45', '5:00', **NIGHT, **FINE)],
      [600.0, 510.0])
check('another shift is not lateness', day('20:00', '6:00', **TEN, **FINE), 600.0)
worker('Mahina', [(D, '9:07', '18:00'), (D + timedelta(days=1), '9:45', '18:00')], pay_type='monthly',
       daily_rate=None, half_day_rate=None, monthly_salary=15000, leave_policy_enabled=False, **TEN, **FINE)
check('on a salary: the fine of the one late day', seen('Mahina', lambda w: R.calculate_pay_summary(
    w, m.AttendanceRecord.query.filter_by(worker_id=w.id).all(), date(2026, 11, 1), date(2026, 11, 30))
    ['late_deductions']), 90.0)
worker('Note', [(D, '9:07', '18:00')], **TEN)
note = seen('Note', lambda w: R.calculate_pay_summary(w, m.AttendanceRecord.query.filter_by(worker_id=w.id).all(),
                                                      date(2026, 11, 1), date(2026, 11, 30))['policy_note'])
check('the payslip says so', 'Up to 10 minutes late or early: not cut on 1 day(s).' in note)
check('  in Hindi', re.findall('[A-Za-z]{3,}', i18n.translate_notes(note, 'hi')), [])
check('at the gate: 9:10 is present, 9:11 late',
      [seen('Note', lambda w: R.is_late_check_in(w, D, datetime(2026, 11, 10, 9, x, 40))) for x in (10, 11)],
      [False, True])

print('The hours of the place')
owner.post('/login', data={'username': '9811101901', 'password': 'malik12345'})
check('the bell asks for them', 'How many minutes late are forgiven?' in owner.get('/notifications').get_data(as_text=True))
check('Home does not', 'minutes late' in owner.get('/dashboard').get_data(as_text=True), False)
check('no workers can be put on them before', owner.get('/settings/shift/workers').status_code, 302)


def write(**kw):
    return owner.post('/settings/shift', data=dict(dict(start='08:00', end='18:00', free='15', fine_type='none', fine=''),
                                                   **kw), follow_redirects=True).get_data(as_text=True)


check('a fine wants a sum', 'Write how much the fine is' in write(fine_type='hour'))
before = [owed(n) for n in ID]
check('saved', 'Saved. A new worker gets these hours' in write(fine_type='hour', fine='60'))
check('and nobody\'s money moved', [owed(n) for n in ID], before)
check('the bell is quiet', 'How many minutes late' in owner.get('/notifications').get_data(as_text=True), False)
form = owner.get('/add_worker').get_data(as_text=True)
check('the form of a new worker has them', [bool(re.search(x, form)) for x in (
    r'name="start_time" value="08:00"', r'name="end_time" value="18:00"', r'value="15"\s+class',
    r'name="late_policy_enabled" checked', r'value="hour" selected>Per Hour', r'name="late_deduction"\s+value="60.0"')],
      [True] * 6)
owner.post('/add_worker', data=dict(
    full_name='Zz Naya', phone='9811100999', position='Helper', department='Crushing', employee_type='Daily Wage',
    join_date='2026-12-16', pay_type='daily', daily_rate='600', no_work_no_pay='on', start_time='08:00',
    end_time='18:00', late_free_minutes='15', late_policy_enabled='on', late_deduction='60', late_deduction_type='hour'))
with app.app_context():
    w = m.Worker.query.execution_options(include_all_tenants=True).filter_by(full_name='Zz Naya').one()
    check('and saves them', (w.start_time, w.late_free_minutes, w.late_deduction_per_day), (time(8), 15, 60.0))

print('On the workers who are here')
WEEK = [date(2026, 11, d) for d in (10, 11)] + [date(2026, 12, d) for d in (1, 2, 14, 15)]
for name in ('Ek', 'Do', 'Teen'):
    worker(name, [(d, '9:07', '18:00') for d in WEEK])
worker('Paid', [(d, '9:07', '18:00') for d in WEEK])
owner.post('/payroll/save', data={'month': 11, 'year': 2026})
owner.post('/api/bulk/payroll', data={'action': 'paid', 'ids': str(ID['Paid']), 'month': 11, 'year': 2026})


def put(names, sure=False, parts=('free',), start='month', day_=''):
    data = {'ids': [str(ID[n]) for n in names], 'parts': list(parts), 'from': start, 'day': day_}
    if sure:
        data['sure'] = '1'
    return owner.post('/settings/shift/workers', data=data, follow_redirects=True).get_data(as_text=True)


was = {n: owed(n) for n in ('Ek', 'Do', 'Teen', 'Paid')}
check('two days of November and four of December at 9:07', was['Ek'], 1184.0 + 2369.0)
page = put(['Ek', 'Do'])
check('both are shown, old and new', len(re.findall(r'₹3,553 &rarr; <b[^>]*>₹3,584<', page)), 2)
check('and nothing is saved', {n: owed(n) for n in was}, was)
page = put(['Ek', 'Do'], sure=True)
check('saved: four days of December in full', [owed('Ek'), owed('Do')], [3584.0, 3584.0])
check('the one not chosen as he was', owed('Teen'), was['Teen'])
check('it is in his list of changes', 'Minutes late that cost nothing' in owner.get(
    '/worker/%d' % ID['Ek']).get_data(as_text=True))
check('choosing nobody is refused', 'Choose at least one worker.' in put([]))
check('again: they have it', 'They have these already.' in put(['Ek']))

print('Put back')
page = owner.post('/settings/shift/undo', follow_redirects=True).get_data(as_text=True)
check('as it was, to the rupee', [owed('Ek'), owed('Do'), 'Put back on 2 worker(s).' in page], [was['Ek'], was['Do'], True])
check('once', 'Put it back as it was' in owner.get('/settings/shift').get_data(as_text=True), False)
put(['Ek'], sure=True, start='date', day_='2026-11-01')
check('from November', owed('Ek'), 3600.0)
with app.app_context():
    db.session.get(m.Worker, ID['Ek']).late_free_minutes = 30
    db.session.commit()
owner.post('/settings/shift/undo')
check('what was changed by hand since is left', seen('Ek', lambda w: w.late_free_minutes), 30)

print('A paid month, and a day to come')
put(['Paid'], sure=True, start='date', day_='2026-11-01')
check('November was paid: only December moves', owed('Paid'), was['Paid'] - 2369 + 2400)
put(['Do'], sure=True, start='date', day_='2027-01-01')
check('from the first of January: nothing yet', owed('Do'), was['Do'])
check('  and then it holds', seen('Do', lambda w: [R.terms.on(w, d).late_free_minutes for d in (
    date(2026, 12, 31), date(2027, 1, 1))]), [None, 15])

print('The hours, and the overtime counted by them')
worker('Overtime', [(d, '9:00', '20:00') for d in (date(2026, 12, 1), date(2026, 12, 10))],
       overtime_enabled=True, overtime_rate=100, overtime_type='hour')
check('two hours over, twice', owed('Overtime'), 1600.0)
put(['Overtime'], sure=True, parts=('hours',), start='date', day_='2026-12-10')
check('ten hours from the 10th: one hour over that day', owed('Overtime'), 1500.0)
owner.post('/settings/shift/undo')
check('  and back', owed('Overtime'), 1600.0)

print('Who may')
with app.app_context():
    munshi = m.User(username='zzmunshi', email='mu@x.test', phone='9811101903', full_name='Mu', role='attendance',
                    account_id=A)
    munshi.set_password('malik12345')
    db.session.add(munshi)
    db.session.commit()
c = app.test_client()
c.post('/login', data={'username': '9811101903', 'password': 'malik12345'})
check('not a munshi', [c.get(p).status_code == 200 for p in ('/settings/shift', '/settings/shift/workers')], [False, False])
check('another business has its own', 'value="09:00"' in other.get('/settings/shift').get_data(as_text=True))
other.post('/settings/shift', data=dict(start='07:00', end='15:00', free='5', fine_type='none'))
other.post('/settings/shift/workers', data={'ids': str(ID['Teen']), 'parts': 'free', 'from': 'today', 'sure': '1'})
check('  and cannot reach these workers', owed('Teen'), was['Teen'])

print('On a small phone')
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL, SHOTS = 'http://127.0.0.1:%d' % server.server_port, os.environ.get('SHOTS')
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get(
        'UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'))
    ctx = browser.new_context(viewport={'width': 360 if SHOTS else 320, 'height': 760},
                              device_scale_factor=2 if SHOTS else 1, service_workers='block')
    page, wrong = ctx.new_page(), []
    page.on('pageerror', lambda e: wrong.append(str(e)))
    page.goto(URL + '/login')
    page.fill('[name=username]', '9811101901')
    page.fill('[name=password]', 'malik12345')
    page.keyboard.press('Enter')
    page.wait_for_url('**/dashboard')
    page.evaluate("""() => fetch('/language/hi', {method: 'POST'})""")

    def look(name):
        page.wait_for_timeout(500)                    # the screen has slid in
        check('%s fits' % name, page.evaluate('document.documentElement.scrollWidth') <= page.viewport_size['width'])
        check('  no English on it', [x for x in re.findall(r'[A-Za-z]{3,}', re.sub(r'Zz \S+', '', page.inner_text('main')))
                                     if x not in ('Zz',)], [])
        if SHOTS:
            page.screenshot(path=os.path.join(SHOTS, name + '.png'))

    page.goto(URL + '/settings/shift')
    page.check('[value=none]')
    check('no fine: no box for it', page.is_visible('#fine'), False)
    page.check('[value=minute]')
    check('a fine: there is', page.is_visible('#fine'))
    look('shift')
    page.goto(URL + '/settings/shift/workers')
    page.check('#everyone')
    check('all are ticked with one press', page.evaluate('[...document.querySelectorAll("[name=ids]")].every((b) => b.checked)'))
    page.uncheck('#everyone')
    page.check('[name=ids][value="%d"]' % ID['Teen'])
    page.uncheck('[name=parts][value=hours]')
    page.uncheck('[name=parts][value=fine]')
    page.check('[name=from][value=month]')
    look('workers')
    page.click('#put-on button[type=submit]')
    page.wait_for_selector('#shift-effect')
    look('effect')
    page.click('#shift-effect button[type=submit]')
    page.wait_for_url('**/settings/shift')
    check('saved by the thumb', owed('Teen'), was['Teen'] - 2369 + 2400)
    look('after')
    page.goto(URL + '/add_worker')
    check('the hours wait for the kind of pay', page.is_visible('#shift-box'), False)
    page.select_option('#pay-type-select', 'daily')
    check('and then are on the first card', page.is_visible('#late-free'))
    page.locator('#shift-box').scroll_into_view_if_needed()
    if SHOTS:
        page.screenshot(path=os.path.join(SHOTS, 'naya.png'))
    page.select_option('#pay-type-select', 'project')
    check('by the job there are none', page.is_visible('#shift-box'), False)
    check('no error on the pages', wrong, [])
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
