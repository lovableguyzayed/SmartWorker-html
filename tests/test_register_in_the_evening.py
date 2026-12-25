"""A register filled in the evening does not say that everybody came in the evening.

The time a button was pressed was written as the time the man came. Filled at
five, a nine o'clock crew was 480 minutes late. Filled at half past six, after
the shift, they had come at half past six, and "Close shifts" a minute later
made it half a day's pay.

The clock is set by hand here, on a database made here and thrown away.
"""
import os
import sys
import tempfile
from datetime import datetime, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

import main  # noqa: F401
import bulk  # noqa: F401
import models as m
import routes as R
from app import app, db
from timeutil import today_ist

app.config['WTF_CSRF_ENABLED'] = False
TODAY = today_ist()
YESTERDAY = TODAY - timedelta(days=1)
OWNER, MUNSHI, MUKADAM = '9811101001', '9811101002', '9811101003'
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-62s %s' % (label, repr(got)[:36]))
    else:
        fails.append(label)
        print('  FAIL %-62s got=%r want=%r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    site = m.Site(account_id=ACC, name='Zz')
    db.session.add(site)
    db.session.flush()
    IDS = {}
    for name, start, end in (('Din', time(9), time(18)), ('Doosra', time(9), time(18)),
                             ('Raat', time(20), time(8)), ('Bina', None, None)):
        w = m.Worker(account_id=ACC, worker_id='ZZ' + name.upper(), full_name='Zz ' + name,
                     phone='9811101099', position='x', department='x', employee_type='Daily Wage',
                     pay_type='daily', daily_rate=800, half_day_rate=400, status='active',
                     join_date=TODAY - timedelta(days=30), start_time=start, end_time=end,
                     overtime_enabled=True, overtime_rate=60, late_policy_enabled=True,
                     late_deduction_per_day=50, late_deduction_type='hour')
        db.session.add(w)
        db.session.flush()
        IDS[name] = w.id
        db.session.add(m.ProjectAssignment(account_id=ACC, worker_id=w.id, site_id=site.id,
                                           start_date=TODAY - timedelta(days=30)))
    for u in (m.User(username='zzmunshi', email='mu@x.test', phone=MUNSHI, full_name='M',
                     role='attendance', account_id=ACC, assigned_site_ids=str(site.id)),
              m.User(username=MUKADAM, email='mk@x.test', phone=MUKADAM, full_name='K', role='worker',
                     account_id=ACC, worker_id=IDS['Doosra'], can_mark_attendance=True,
                     assigned_worker_ids=str(IDS['Din']))):
        u.set_password('malik12345')
        db.session.add(u)
    db.session.commit()

CLOCK = [None]
R.now_ist = lambda: CLOCK[0]


def at(hour, minute=0, day=TODAY):
    CLOCK[0] = datetime.combine(day, time(hour, minute))


def signed_in(who):
    c = app.test_client()
    c.post('/login', data={'username': who, 'password': 'malik12345'})
    with c.session_transaction() as s:
        s['lang'] = 'en'
    return c


def clear():
    with app.app_context():
        m.AttendanceRecord.query.delete()
        db.session.commit()


def day(name='Din', on=TODAY):
    """'status came-left late-minutes'"""
    with app.app_context():
        r = m.AttendanceRecord.query.filter_by(worker_id=IDS[name], date=on).first()
        if not r:
            return None
        t = lambda x: x.strftime('%H:%M') if x else ''
        return '%s %s-%s %d' % (r.status, t(r.check_in_time), t(r.check_out_time), r.late_minutes or 0)


def pay(name='Din', on=TODAY):
    """His wage, overtime and late fine for that one day."""
    with app.test_request_context('/'):
        R.g.account_id = ACC
        w = db.session.get(m.Worker, IDS[name])
        s = R.calculate_pay_summary(
            w, m.AttendanceRecord.query.filter_by(worker_id=w.id, date=on).all(), on, on)
        return s['base_pay'] + s['overtime_pay'], s['late_deductions']


def mark(c, status, name='Din', on=TODAY, via='manual', headers=None):
    a = c.post('/api/mark_attendance', data={'worker_id': IDS[name], 'date': on.isoformat(),
                                             'status': status, 'marked_via': via},
               headers=headers or {}).get_json()
    return ' '.join(x['text'] for x in a['messages'])


owner, munshi, mukadam = signed_in(OWNER), signed_in(MUNSHI), signed_in(MUKADAM)

print('In the morning, as they come')
for clock, want in (((8, 50), 'present 08:50- 0'), ((9, 5), 'present 09:05- 5'),
                    ((9, 40), 'late 09:40- 40'), ((10, 0), 'late 10:00- 60')):
    clear()
    at(*clock)
    mark(owner, 'present')
    check('marked at %d:%02d' % clock, day(), want)

print('The register, at five and at half past six')
clear()
at(17)
said = mark(owner, 'present')
check('at five: he came when his shift began', day(), 'present 09:00- 0')
check('  it says what it wrote', 'the start of the shift was written, 9:00 AM. If they came just now, press Late' in said, True)
at(18, 0)
mark(owner, 'gone')
check('  gone home at six: a full day', [day(), pay()], ['present 09:00-18:00 0', (800.0, 0.0)])
clear()
at(18, 30)
said = mark(munshi, 'present')
check('after the shift: the whole of it', day(), 'present 09:00-18:00 0')
check('  the munshi is told whom to tell', '9:00 AM to 6:00 PM. If that is not right, tell the Administrator' in said, True)
owner.post('/api/attendance/bulk', data={'date': TODAY.isoformat(), 'action': 'close'})
check('  "Close shifts" adds nothing', [day(), pay()], ['present 09:00-18:00 0', (800.0, 0.0)])

print('Late')
clear()
at(11, 30)
mark(owner, 'late')
check('pressed during the shift: he has just come', day(), 'late 11:30- 150')
clear()
at(11, 30)
mark(owner, 'present')
mark(owner, 'late')
check('present first, then late: the same', day(), 'late 11:30- 150')
clear()
at(18, 30)
said = mark(owner, 'late')
check('after the shift nobody knows when', [day(), pay()], ['late 09:00-18:00 0', (800.0, 0.0)])
check('  so it asks for the time', 'Write the time they came in Adjust times' in said, True)

print('A day gone by')
clear()
at(10, 15)
mark(owner, 'present', on=YESTERDAY)
check('yesterday, marked this morning: his whole shift', day(on=YESTERDAY), 'present 09:00-18:00 0')
mark(owner, 'present', 'Raat', on=YESTERDAY)
check('the night shift ends the next morning', [day('Raat', YESTERDAY), pay('Raat', YESTERDAY)[1]],
      ['present 20:00-08:00 0', 0.0])
clear()
at(14)
mark(owner, 'present', headers={'X-Waited': str(5 * 3600 - 300)})
check('pressed at 9:05 with no signal, sent at two', day(), 'present 09:05- 5')
clear()
at(7)
mark(owner, 'present', on=YESTERDAY, headers={'X-Waited': str(22 * 3600 - 300)})
check('pressed yesterday at 9:05, sent today', day(on=YESTERDAY), 'present 09:05- 5')

print('Where somebody stands and watches')
for via in ('qr', 'worker_id'):
    clear()
    at(13)
    mark(munshi, 'present', via=via)
    check('%s at one: he came at one' % via, day(), 'late 13:00- 240')

print('Whoever this is not about')
clear()
at(17)
mark(owner, 'present', 'Bina')
check('no shift written for him: the time now', day('Bina'), 'present 17:00- 0')
with app.app_context():
    db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=IDS['Din'], date=YESTERDAY, status='present',
                                      check_in_time=datetime.combine(YESTERDAY, time(20, 2))))
    db.session.commit()
at(20, 5)
mark(owner, 'present')
check('on nights since yesterday: the time now', day(), 'present 20:05- 0')

print('Many at once')
for what, send in (
        ('"All present"', lambda c: c.post('/api/attendance/bulk', data={
            'date': TODAY.isoformat(), 'action': 'present', 'bulk_action': 'true', 'status': 'present'})),
        ('chosen from the list', lambda c: c.post('/api/bulk/attendance', data={
            'date': TODAY.isoformat(), 'action': 'present', 'ids': [IDS['Din'], IDS['Doosra']]}))):
    clear()
    at(18, 30)
    text = send(owner).get_data(as_text=True)
    check('%s in the evening' % what, [day(), day('Doosra')], ['present 09:00-18:00 0'] * 2)
    check('  it says so, once', text.count('the hours of each shift were written'), 1)
    clear()
    at(9, 5)
    text = send(owner).get_data(as_text=True)
    check('%s in the morning' % what, day()[:14], 'present 09:05-')
    check('  nothing to say', 'hours of each shift' in text, False)
clear()
at(18, 30)
page = mukadam.post('/me/team/mark', data={'worker_id': IDS['Din'], 'status': 'present',
                                           'date': TODAY.isoformat()}, follow_redirects=True)
check('the mukadam in the evening', day(), 'present 09:00-18:00 0')
check('  is told', 'the whole shift was written' in page.get_data(as_text=True), True)
with owner.session_transaction() as s:
    s['lang'] = 'hi'
clear()
check('and in Hindi', 'पूरी शिफ़्ट लिखी गई, 9:00 AM से 6:00 PM' in mark(owner, 'present'), True)

print()
if fails:
    print('%d FAILED: %s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
