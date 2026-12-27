"""The extra for a closed day: for daily workers too, and by the real shift.

Only the form of a monthly worker offered it, so a daily worker who came in on
Diwali had his ordinary day. And the percentage on hours worked took an hour to
be an eighth of the day whatever the shift: nine hours at 50% of 500 rupees
paid 281 on top and not 250.

What was set before stays as it was until the owner writes it anew.

Runs on a database of its own, made here and thrown away.
"""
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


SHUT, SHUT_TOO, LOCKED = date(2026, 12, 8), date(2026, 12, 12), date(2026, 12, 9)
with app.app_context():
    A = R.create_owner('Zz Malik', '9811102101', 'Zz', None, 'malik12345').account_id
    for day, may in ((SHUT, True), (SHUT_TOO, True), (LOCKED, False)):
        db.session.add(m.ClosureDay(account_id=A, date=day, reason='Diwali', type='holiday', allow_attendance=may))
    db.session.commit()
owner = app.test_client()
owner.post('/login', data={'username': '9811102101', 'password': 'malik12345'})
with owner.session_transaction() as s:
    s['lang'] = 'en'
ID = {}
FIFTY = dict(closure_extra_pay_enabled=True, closure_extra_percentage=50, closure_by_shift=True)
MONTH = dict(pay_type='monthly', daily_rate=None, half_day_rate=None, monthly_salary=15000, monthly_working_days=30,
             leave_policy_enabled=False, employee_type='Full Time')


def worker(name, days, **kw):
    row = dict(account_id=A, worker_id='CD%d' % len(ID), full_name='Zz ' + name, phone='98111%05d' % len(ID),
               department='Crushing', position='Helper', employee_type='Daily Wage', status='active',
               join_date=date(2026, 12, 1), pay_type='daily', daily_rate=600, half_day_rate=300, start_time=time(9),
               end_time=time(18), overtime_enabled=False, no_work_no_pay=True, standard_working_hours=8)
    with app.app_context():
        w = m.Worker(**dict(row, **kw))
        db.session.add(w)
        db.session.flush()
        for day, came, went in days:
            at = [x and datetime.combine(day, time(*map(int, x.split(':')))) for x in (came, went)]
            db.session.add(m.AttendanceRecord(account_id=A, worker_id=w.id, date=day, status='present',
                                              check_in_time=at[0], check_out_time=at[1]))
        db.session.commit()
        ID[name] = w.id


def seen(name, fn):
    with app.test_request_context('/'):
        R.g.account_id = A
        return fn(db.session.get(m.Worker, ID[name]))


def pay(name, key='closure_extra_pay'):
    return seen(name, lambda w: R.calculate_pay_summary(
        w, m.AttendanceRecord.query.filter_by(worker_id=w.id).all(), date(2026, 12, 1), date(2026, 12, 31))[key])


def owed(name):
    return seen(name, lambda w: R.worker_ledger(w)['outstanding'])


N = [0]


def extra(came='9:00', went='18:00', day=SHUT, **kw):
    N[0] += 1
    worker('x%d' % N[0], [(day, came, went)], **kw)
    return pay('x%d' % N[0])


HOURS = dict(FIFTY, closure_calculation_method='hourly_percent')
print('Paid by the day, 600')
check('50% of the day: 300 on top', extra(**FIFTY), 300.0)
check('  and 900 in all', pay('x1', 'estimated_pay'), 900.0)
check('half a day: on the half', extra(went='13:00', **FIFTY), 150.0)
check('an ordinary day, and a day nobody may work: none', [extra(day=date(2026, 12, 10), **FIFTY), extra(day=LOCKED, **FIFTY)],
      [0.0, 0.0])
check('on the hours: nine, six, and no times written', [extra(**HOURS), extra(went='15:00', **HOURS),
                                                        extra(None, None, **HOURS)], [300.0, 200.0, 300.0])
check('by the minute it is the same', extra(went='15:00', **dict(HOURS, closure_calculation_method='minute_percent')), 200.0)
check('a shift of twelve: an hour is a twelfth', extra('8:00', '14:00', **dict(HOURS, start_time=time(8), end_time=time(20))), 150.0)
check('no shift written: by the eight hours', extra(went='13:00', **dict(HOURS, start_time=None, end_time=None)), 150.0)

print('On a monthly salary of 15,000, 500 a day')
check('a nine-hour day on the hours: 250', extra(**MONTH, **HOURS), 250.0)
check('set before: 281, as it was', extra(**dict(MONTH, **dict(HOURS, closure_by_shift=None))), 281.0)
check('the whole day either way: 250', [extra(**MONTH, **FIFTY), extra(**dict(MONTH, **dict(FIFTY, closure_by_shift=None)))],
      [250.0, 250.0])

print('Saved for something else, an old one stays')


def edit(name, **kw):
    with app.app_context():
        w = db.session.get(m.Worker, ID[name])
        form = dict(full_name=w.full_name, phone=w.phone, position=w.position, department=w.department,
                    employee_type=w.employee_type, join_date=w.join_date.isoformat(), pay_type=w.pay_type,
                    daily_rate=w.daily_rate or '', monthly_salary=w.monthly_salary or '', half_day_rate=w.half_day_rate or '',
                    start_time='09:00', end_time='18:00', no_work_no_pay='on', monthly_working_days=30, standard_working_hours=8,
                    allowed_leaves=2, closure_calculation_method=w.closure_calculation_method or 'daily_percent',
                    closure_extra_percentage='%g' % (w.closure_extra_percentage or 0))
        if w.closure_extra_pay_enabled:
            form['closure_extra_pay_enabled'] = 'on'
    form.update(kw)
    return owner.post('/edit_worker/%d' % ID[name], data=form, follow_redirects=True).get_data(as_text=True)


worker('Purana', [(SHUT, '9:00', '18:00'), (SHUT_TOO, '9:00', '18:00')], **dict(MONTH, **dict(HOURS, closure_by_shift=None)))
check('two closed days at the old hour: 563', pay('Purana'), 563.0)
edit('Purana', full_name='Zz Naam Badla')
check('a new name', pay('Purana'), 563.0)
edit('Purana', closure_extra_percentage='100', terms_from='date', terms_day='2026-12-10')
check('100% from the 10th: 281 before, 500 after', pay('Purana'), 781.0)

print('The form')
worker('Roz', [(SHUT, '9:00', '18:00'), (SHUT_TOO, '9:00', '18:00')])
check('a daily worker with nothing written has nothing', pay('Roz'), 0.0)
edit('Roz', closure_extra_pay_enabled='on', closure_extra_percentage='50', terms_from='date', terms_day='2026-12-10')
check('written from the 10th: the second day only', pay('Roz'), 300.0)
check('it is in the list of changes', 'Extra on a closed day (%)' in owner.get('/worker/%d' % ID['Roz']).get_data(as_text=True))
page = owner.get('/payroll/slip/%d?month=12&year=2026' % ID['Roz']).get_data(as_text=True)
check('and on the payslip', 'Closure Day Bonus' in page and '300.00' in page)

print('Written once for all')


def write(**kw):
    return owner.post('/settings/shift', data=dict(dict(start='09:00', end='18:00', free='10', fine_type='none', over='15',
                                                        holiday_method='daily_percent', holiday_percent='50'), **kw),
                      follow_redirects=True).get_data(as_text=True)


check('a percentage wants a figure', 'Write how much the extra is' in write(holiday_percent=''))
worker('Ek', [(SHUT, '9:00', '18:00')])
write()
check('saved, and nobody moves', owed('Ek'), 600.0)
form = owner.get('/add_worker').get_data(as_text=True)
check('a new worker has it', bool(re.search(r'name="closure_extra_pay_enabled"[^>]*\s+checked', form))
      and bool(re.search(r'name="closure_extra_percentage"\s+value="50"', form)))
page = owner.get('/settings/shift/workers').get_data(as_text=True)
check('no fine is written: it is not ticked for the old ones', re.findall(
    r'name="parts" value="(\w+)" checked', page), ['hours', 'free', 'over', 'holiday'])


def put(sure=False):
    return owner.post('/settings/shift/workers', data=dict(
        {'ids': [str(ID['Ek'])], 'parts': 'holiday', 'from': 'month'}, **({'sure': '1'} if sure else {})),
        follow_redirects=True).get_data(as_text=True)


check('shown first', '₹600 &rarr;' in put() and '₹900<' in put() and owed('Ek') == 600.0)
put(True)
check('then his closed day is 900', owed('Ek'), 900.0)
owner.post('/settings/shift/undo')
check('and back', owed('Ek'), 600.0)
write(holiday_method='none', holiday_percent='')
check('nothing extra again: the form is empty', bool(re.search(
    r'name="closure_extra_percentage"\s+value="0"', owner.get('/add_worker').get_data(as_text=True))))

print('On a small phone')
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL, SHOTS = 'http://127.0.0.1:%d' % server.server_port, os.environ.get('SHOTS')
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get(
        'UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'))
    page = browser.new_context(viewport={'width': 360 if SHOTS else 320, 'height': 760}, service_workers='block',
                               device_scale_factor=2 if SHOTS else 1).new_page()
    wrong = []
    page.on('pageerror', lambda e: wrong.append(str(e)))
    page.goto(URL + '/login')
    page.fill('[name=username]', '9811102101')
    page.fill('[name=password]', 'malik12345')
    page.keyboard.press('Enter')
    page.wait_for_url('**/dashboard')
    page.evaluate("() => fetch('/language/hi', {method: 'POST'})")
    page.goto(URL + '/settings/shift')
    check('nothing extra: no box', page.is_visible('#holiday-percent'), False)
    page.check('[name=holiday_method][value=daily_percent]')
    page.fill('#holiday-percent', '50')
    page.wait_for_timeout(500)
    check('it fits, with no English', [page.evaluate('document.documentElement.scrollWidth') <= page.viewport_size['width'],
                                       re.findall('[A-Za-z]{3,}', page.inner_text('main'))], [True, []])
    if SHOTS:
        page.locator('#holiday-percent').scroll_into_view_if_needed()
        page.mouse.wheel(0, 200)
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(SHOTS, 'chhutti1.png'))
    page.click('#shift-form button[type=submit]')
    page.wait_for_selector('text=सेव हो गया')
    page.goto(URL + '/add_worker')
    page.evaluate("document.getElementById('more-details').open = true")
    for kind, there in (('project', False), ('hourly', False), ('monthly', True), ('daily', True)):
        page.select_option('#pay-type-select', kind)
        check('%s: %s' % (kind, 'the box' if there else 'no box'), page.is_visible('#closure-box'), there)
    check('with what was written', page.input_value('[name=closure_extra_percentage]'), '50')
    if SHOTS:
        page.locator('#closure-box').scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(SHOTS, 'chhutti2.png'))
    for box, text in (('full_name', 'Zz Asli'), ('phone', '9811109999'), ('position', 'Helper'), ('daily_rate', '600')):
        page.fill('[name=%s]' % box, text)
    page.select_option('[name=department]', index=1)
    page.click('header button[form=worker-form]')
    page.wait_for_url('**/workers')
    with app.app_context():
        w = m.Worker.query.execution_options(include_all_tenants=True).filter_by(full_name='Zz Asli').one()
        check('a daily worker added with it', (w.pay_type, w.closure_extra_pay_enabled, w.closure_extra_percentage,
                                               w.closure_by_shift), ('daily', True, 50.0, True))
    check('no error on the pages', wrong, [])
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
