"""Half a day is half a day's pay, for whoever it is pressed on.

It could be written only by holding a name down and choosing from a bar, and on
two kinds of worker it did nothing without saying so: a monthly man lost
nothing, and a daily man with no shift written was paid the whole day.

Pay first, then the button in a browser. On a database made here and thrown
away.
"""
import os
import sys
import tempfile
import threading
from datetime import datetime, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

import logging

import main  # noqa: F401
import bulk  # noqa: F401
import models as m
import routes as R
from app import app, db
from timeutil import today_ist
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

logging.disable(logging.ERROR)
app.config['WTF_CSRF_ENABLED'] = False
EXE = os.environ.get('UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
OWNER, MUNSHI = '9811101101', '9811101102'
# A month that is over, so that no day of it is still to come.
FIRST = (today_ist().replace(day=1) - timedelta(days=1)).replace(day=1)
LAST = today_ist().replace(day=1) - timedelta(days=1)
DAY = FIRST + timedelta(days=9)
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-62s %s' % (label, repr(got)[:36]))
    else:
        fails.append(label)
        print('  FAIL %-62s got=%r want=%r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    IDS = {}
    nine = dict(start_time=time(9), end_time=time(18))
    for name, pay in (('Roz', dict(pay_type='daily', daily_rate=800, half_day_rate=450, **nine)),
                      ('BinaShift', dict(pay_type='daily', daily_rate=800)),
                      ('Mahina', dict(pay_type='monthly', monthly_salary=15000, **nine)),
                      ('Ghanta', dict(pay_type='hourly', hourly_rate=100, **nine)),
                      ('Theka', dict(pay_type='project', project_rate=50000))):
        w = m.Worker(account_id=ACC, worker_id='ZZ' + name.upper(), full_name='Zz ' + name,
                     phone='9811101199', position='x', department='x', employee_type='x',
                     join_date=FIRST - timedelta(days=40), status='active', overtime_enabled=False, **pay)
        db.session.add(w)
        db.session.flush()
        IDS[name] = w.id
    munshi = m.User(username='zzmunshi', email='mu@x.test', phone=MUNSHI, full_name='M',
                    role='attendance', account_id=ACC)
    munshi.set_password('malik12345')
    db.session.add(munshi)
    db.session.add(m.SalaryPolicy(account_id=ACC, basis_days=30, absence_deduction_enabled=False))
    db.session.commit()


def rule(**k):
    with app.app_context():
        p = m.SalaryPolicy.query.filter_by(account_id=ACC, worker_id=None).one()
        for name, value in k.items():
            setattr(p, name, value)
        db.session.commit()


def signed_in(who):
    c = app.test_client()
    c.post('/login', data={'username': who, 'password': 'malik12345'})
    with c.session_transaction() as s:
        s['lang'] = 'en'
    return c


owner, munshi = signed_in(OWNER), signed_in(MUNSHI)


def mark(name, status, c=None, day=None):
    a = (c or owner).post('/api/mark_attendance', data={
        'worker_id': IDS[name], 'date': (day or DAY).isoformat(), 'status': status}).get_json()
    return ' '.join(x['text'] for x in a['messages']), a


def clear():
    with app.app_context():
        m.AttendanceRecord.query.delete()
        db.session.commit()


def pay(name, note=False):
    """What the account says he earned that month."""
    with app.test_request_context('/'):
        R.g.account_id = ACC
        w = db.session.get(m.Worker, IDS[name])
        s = R.calculate_pay_summary(w, m.AttendanceRecord.query.filter(
            m.AttendanceRecord.worker_id == w.id, m.AttendanceRecord.date >= FIRST,
            m.AttendanceRecord.date <= LAST).all(), FIRST, LAST)
        return s['policy_note'] if note else round(s['base_pay'] - s['leave_deductions'], 2)


def row(name):
    with app.app_context():
        r = m.AttendanceRecord.query.filter_by(worker_id=IDS[name], date=DAY).first()
        return r and (r.day_name, r.check_in_time.strftime('%H:%M') if r.check_in_time else '',
                      r.check_out_time.strftime('%H:%M') if r.check_out_time else '')


print('Paid by the day')
said, a = mark('Roz', 'half')
check('half his nine hours', row('Roz'), ('Half Day', '09:00', '13:30'))
check('his half-day rate', pay('Roz'), 450.0)
check('  and it says how much', said, 'Zz Roz: half day written, ₹450.')
check('  and the row knows', [a['row']['half'], a['row']['open'], 'Half Day' in a['row']['meta']], [True, False, True])
said, _ = mark('BinaShift', 'half')
check('no shift written, no half-day rate either: half', [pay('BinaShift'), said],
      [400.0, 'Zz BinaShift: half day written, ₹400.'])

print('On a monthly salary')
said, _ = mark('Mahina', 'half')
check('no cut for absence: none for half a day', pay('Mahina'), 15000.0)
check('  and it says so', 'no pay is cut. The cut for absence is switched off in Settings' in said, True)
check('  as does the payslip', 'so 1 half day(s) were not charged' in pay('Mahina', note=True), True)
rule(absence_deduction_enabled=True)
check('with the cut on: half of 500', pay('Mahina'), 14750.0)
check('  explained', '1 half day(s) count as 0.5 day(s) absent. ' in pay('Mahina', note=True) + ' ', True)
check('  and said', 'counts as half a day absent' in mark('Mahina', 'half')[0], True)
mark('Mahina', 'absent', day=DAY + timedelta(days=1))
check('and a whole day beside it: 750', pay('Mahina'), 14250.0)
rule(paid_leave_enabled=True, monthly_leave_allowance=1.0)
check('one paid day a month covers the most of it', pay('Mahina'), 14750.0)
rule(monthly_leave_allowance=0.0)
with app.app_context():
    db.session.add(m.ClosureDay(account_id=ACC, date=DAY, reason='x', type='holiday', scope='company',
                                allow_attendance=True, half_day=True))
    db.session.commit()
check('the office itself shut at half day: not his half', pay('Mahina'), 14500.0)
check('  nor the daily man\'s', pay('Roz'), 800.0)
with app.app_context():
    m.ClosureDay.query.delete()
    db.session.commit()

print('By the hour, and by the job')
mark('Ghanta', 'half')
check('four and a half hours', pay('Ghanta'), 450.0)
check('the contract is what it was, and it says so',
      'contract amount does not change' in mark('Theka', 'half')[0], True)

print('Changed again')
mark('Roz', 'present')
check('present: the whole day', [row('Roz'), pay('Roz')], [('Present', '09:00', '18:00'), 800.0])
mark('Roz', 'half')
mark('Roz', 'absent')
check('absent', [row('Roz')[0], pay('Roz')], ['Absent', 0.0])
mark('Roz', 'half')
owner.post('/api/attendance/times', data={'worker_id': IDS['Roz'], 'date': DAY.isoformat(),
                                          'check_in': '09:00', 'check_out': '18:00'})
check('hours written by hand: the hours speak', [row('Roz')[0], pay('Roz')], ['Present', 800.0])
mark('Roz', 'half')
with app.app_context():
    rid = m.AttendanceRecord.query.filter_by(worker_id=IDS['Roz'], date=DAY).one().id
owner.post('/attendance/%d/adjust' % rid, data={'status': 'present', 'check_in_time': '09:00',
                                                'check_out_time': '13:30', 'notes': 'x'})
check('a note added, same hours: still half', [row('Roz')[0], pay('Roz')], ['Half Day', 450.0])
owner.post('/attendance/%d/adjust' % rid, data={'status': 'leave'})
with app.app_context():
    check('made leave: it does not stay marked as half', db.session.get(m.AttendanceRecord, rid).leave_type, None)
owner.post('/api/bulk/attendance', data={'date': DAY.isoformat(), 'action': 'half_day',
                                         'ids': [IDS['BinaShift'], IDS['Mahina']]})
check('chosen from the list: the same half', [row('BinaShift')[0], pay('BinaShift'), row('Mahina')[0]],
      ['Half Day', 400.0, 'Half Day'])
owner.post('/api/bulk/attendance', data={'date': DAY.isoformat(), 'action': 'present', 'ids': [IDS['BinaShift']]})
check('  and present from the list: whole', pay('BinaShift'), 800.0)

print('Only the owner')
clear()
said, a = mark('Roz', 'half', munshi)
check('the munshi is refused', [a['success'], row('Roz')], [False, None])
check('  and has no such button', 'data-status="half"' in munshi.get('/attendance').get_data(as_text=True), False)
mark('Roz', 'half')
said, a = mark('Roz', 'present', munshi)
check('  nor can he make the half whole', row('Roz')[0], 'Half Day')

print('What was there before is worth what it was')
clear()
with app.app_context():
    for name in ('Roz', 'BinaShift', 'Mahina'):
        db.session.add(m.AttendanceRecord(
            account_id=ACC, worker_id=IDS[name], date=DAY, status='present',
            check_in_time=datetime.combine(DAY, time(9)), check_out_time=datetime.combine(DAY, time(13, 30))))
    db.session.commit()
check('short days with nobody\'s word on them', [pay('Roz'), pay('BinaShift'), pay('Mahina')],
      [450.0, 800.0, 15000.0])

print('The button')
clear()
app.config['WTF_CSRF_ENABLED'] = True
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://127.0.0.1:%d' % server.server_port
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=EXE)
    for lang in ('hi', 'en'):
        for width in (320, 360, 412):
            ctx = browser.new_context(viewport={'width': width, 'height': 740}, has_touch=True,
                                      is_mobile=True, service_workers='block')
            page = ctx.new_page()
            page.goto(B + '/login')
            page.fill('[name=username]', OWNER)
            page.fill('[name=password]', 'malik12345')
            page.keyboard.press('Enter')
            page.wait_for_url(lambda u: '/login' not in u)
            page.goto(B + '/profile')
            page.click('form[action="/language/%s"] button' % lang)
            page.wait_for_timeout(500)
            page.goto(B + '/attendance?date=' + DAY.isoformat())
            page.wait_for_timeout(400)
            got = page.evaluate("""() => {
                const out = {bad: [], small: 0, side: document.documentElement.scrollWidth, n: 0};
                document.querySelectorAll('.ep-pill').forEach(b => {
                    const r = b.getBoundingClientRect(), s = b.querySelector('span');
                    out.n++;
                    if (r.height < 44 || r.width < 44) out.small++;
                    if (s.scrollWidth > b.clientWidth + 0.5) out.bad.push(s.textContent + ' ' + s.scrollWidth + '>' + b.clientWidth);
                }); return out; }""")
            check('%s, %d wide: five with names, big enough, none cut off' % (lang, width),
                  [got['n'], got['small'], sorted(set(got['bad'])), got['side']], [25, 0, [], width])
            if (lang, width) == ('hi', 360):
                roz = '.ep-row[data-worker="%d"] ' % IDS['Roz']
                page.tap(roz + '[data-status=half]')
                for _ in range(50):
                    if page.evaluate("s => document.querySelector(s).classList.contains('ep-pill-on')", roz + '[data-status=half]'):
                        break
                    page.wait_for_timeout(100)
                check('pressed: only it is lit', page.evaluate(
                    "s => [...document.querySelectorAll(s + '.ep-pill-on')].map(b => b.dataset.status)", roz), ['half'])
                check('  and it is written', row('Roz')[0], 'Half Day')
                page.reload()
                page.wait_for_timeout(500)
                check('  the same when the screen is opened again', page.evaluate(
                    "s => [...document.querySelectorAll(s + '.ep-pill-on')].map(b => b.dataset.status)", roz), ['half'])
                if len(sys.argv) > 1:
                    page.locator(roz).scroll_into_view_if_needed()
                    page.screenshot(path=sys.argv[1])
            ctx.close()
    browser.close()
server.shutdown()

print()
if fails:
    print('%d FAILED: %s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
