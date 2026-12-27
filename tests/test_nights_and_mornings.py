"""A shift past midnight is one day, and "gone home" says when he went home.

Three nights from eight to eight, scanned in and out, stood in the register as
four days with the hours the man was at home: Rs 1,993 instead of 1,500 a day,
Rs 1,430 instead of 2,175 by the hour. And "gone home" pressed at half past nine
for the day before wrote half past nine of that day, half an hour after he came:
half a day's pay for a whole one.

Runs on a database of its own, made here and thrown away.
"""
import os
import sys
import tempfile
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

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
fails = []
CLOCK = [datetime(2026, 12, 7, 12)]
R.now_ist = lambda: CLOCK[0]
R.today_ist = lambda: CLOCK[0].date()


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


def at(day, hour, minute=0):
    CLOCK[0] = datetime(2026, 12, day, hour, minute)


with app.app_context():
    ACC = R.create_owner('Zz Malik', '9811102301', 'Zz', None, 'malik12345').account_id


def sign_in(mobile):
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': 'malik12345'})
    with c.session_transaction() as s:
        s['lang'] = 'en'
    return c


owner = sign_in('9811102301')
ID, CODE = {}, {}


def worker(name, **kw):
    row = dict(account_id=ACC, worker_id='NM%d' % len(ID), full_name='Zz ' + name, phone='9811400%03d' % len(ID), department='Crushing',
               position='Helper', employee_type='Daily Wage', status='active', join_date=date(2026, 11, 1), pay_type='daily', daily_rate=500,
               start_time=time(9), end_time=time(18))
    with app.app_context():
        w = m.Worker(**dict(row, **kw))
        db.session.add(w)
        db.session.commit()
        ID[name], CODE[name] = w.id, w.worker_id


def register(name):
    with app.app_context():
        rows = m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=ID[name]).order_by(m.AttendanceRecord.date).all()
        return [(r.date.day, r.status, r.check_in_time and r.check_in_time.strftime('%d %H:%M'),
                 r.check_out_time and r.check_out_time.strftime('%d %H:%M'), r.overtime_minutes or 0) for r in rows]


def scan(name, who=owner):
    """What the scanner does: look him up, send what the card offers."""
    card = who.get('/api/worker_lookup?code=' + CODE[name]).get_json()
    press = 'gone' if card['attendance']['can_check_out'] else 'present'
    who.post('/api/mark_attendance', data=dict(worker_id=ID[name], date=card['worker'].get('date') or CLOCK[0].date().isoformat(),
                                               status=press, marked_via='qr'))
    return press


def mark(name, status, day, who=owner):
    return who.post('/api/mark_attendance', data=dict(worker_id=ID[name], date='2026-12-%02d' % day, status=status)).get_json()['messages'][0]['text']


def pay(name):
    with app.test_request_context('/'):
        R.g.account_id = ACC
        return R.worker_ledger(db.session.get(m.Worker, ID[name]))['outstanding']


print('== three nights at the gate ==')
worker('Raat', start_time=time(20), end_time=time(8), overtime_enabled=True, overtime_rate=60, overtime_after_minutes=0)
worker('Ghanta', pay_type='hourly', daily_rate=None, hourly_rate=60, start_time=None, end_time=None)
worker('Din Wala')                          # his own hours are nine to six
pressed = []
for night in (1, 2, 3):
    at(night, 20)
    pressed.append([scan(n) for n in ('Raat', 'Ghanta', 'Din Wala')])
    at(night + 1, 8, 5)
    pressed.append([scan(n) for n in ('Raat', 'Ghanta', 'Din Wala')])
check('in, home, in, home, in, home', pressed, [['present'] * 3, ['gone'] * 3] * 3)
nights = [(n, 'present', '%02d 20:00' % n, '%02d 08:05' % (n + 1)) for n in (1, 2, 3)]
check('three days in the register, each to the next morning', [r[:4] for r in register('Raat')], nights)
check('by the hour the same', [r[:4] for r in register('Ghanta')], nights)
check('and for a day man who came for nights', [r[:4] for r in register('Din Wala')], nights)
check('five minutes over each', [r[4] for r in register('Raat')], [5, 5, 5])
at(7, 12)
check('three days at 500, and 15 minutes of overtime', pay('Raat'), 1515.0)
check('36 hours and a quarter at 60', pay('Ghanta'), 2175.0)

print('\n== the list on the morning after ==')
at(8, 20)
scan('Raat')
at(9, 7)
page = owner.get('/attendance').get_data(as_text=True)
check('the owner sees he is still at work since last evening', 'At work since last evening' in page)
check('"gone home" for that night', mark('Raat', 'gone', 8).startswith('Shift closed'))
check('  goes on that night', register('Raat')[-1][:4], (8, 'present', '08 20:00', '09 07:00'))
at(9, 20)
check('and in the evening he comes in anew', (scan('Raat'), register('Raat')[-1][:3]), ('present', (9, 'present', '09 20:00')))

print('\n== "gone home" the next morning, for the day before ==')
for name in ('Kal Ek', 'Kal Do', 'Kal Teen'):
    worker(name)
at(10, 9)
for name in ('Kal Ek', 'Kal Do', 'Kal Teen'):
    mark(name, 'present', 10)
at(11, 9, 30)
said = mark('Kal Ek', 'gone', 10)
check('it writes the end of his shift, and says so', (said, register('Kal Ek')[0][3]),
      ('Zz Kal Ek: the end of the shift was written, 6:00 PM. If that is not right, use Adjust times.', '10 18:00'))
check('  a whole day', pay('Kal Ek'), 500.0)
got = owner.post('/api/attendance/bulk', data=dict(date='2026-12-10', action='close')).get_json()
check('everybody at once: the same, and said', ([register(n)[0][3] for n in ('Kal Do', 'Kal Teen')],
                                                 any('the end of each shift was written' in x['text'] for x in got['messages'])), (['10 18:00'] * 2, True))
worker('Der Se')
at(12, 19)
with app.app_context():                     # came after his shift was over, and it is long past now
    db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=ID['Der Se'], date=date(2026, 12, 12), status='present', check_in_time=datetime(2026, 12, 12, 19)))
    db.session.commit()
at(14, 11)
check('where nobody can know, nothing is made up', ('nobody knows any more when they left' in mark('Der Se', 'gone', 12), register('Der Se')[0][3]), (True, None))

print('\n== hours that cannot be one shift ==')
at(15, 20)
worker('Ulta')
at(15, 9)
mark('Ulta', 'present', 15)
at(15, 19)


def times(came, left):
    got = owner.post('/api/attendance/times', data=dict(worker_id=ID['Ulta'], date='2026-12-15', check_in=came, check_out=left)).get_json()
    return got['messages'][0]['text'] if got.get('messages') else ''


said = times('09:00', '06:00')
check('six typed for eighteen is refused', ('is 21 hours of work. Check the times.' in said, register('Ulta')[0][3]), (True, None))
times('20:00', '08:00')
check('eight to eight is a night, not a mistake', register('Ulta')[0][2:4], ('15 20:00', '16 08:00'))
rec = None
with app.app_context():
    rec = m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=ID['Ulta']).one().id
got = owner.post('/attendance/%d/adjust' % rec, data=dict(status='present', check_in_time='09:00', check_out_time='06:00'), follow_redirects=True).get_data(as_text=True)
check('the other box for it says the same', ('hours of work. Check the times.' in got, register('Ulta')[0][2:4]), (True, ('15 20:00', '16 08:00')))

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
