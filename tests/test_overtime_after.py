"""Overtime begins after so many minutes, and then all of it counts.

Every minute over the hours of the shift was overtime: washing hands until 6:03
was three minutes of it, and so was coming ten minutes early. Now the owner says
after how many minutes (15 to start with). Up to that is nothing; longer is
counted whole, from the end of the shift by the clock.

Workers from before keep the old way until the owner puts them on the new one.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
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


with app.app_context():
    A = R.create_owner('Zz Malik', '9811102001', 'Zz', None, 'malik12345').account_id
owner = app.test_client()
owner.post('/login', data={'username': '9811102001', 'password': 'malik12345'})
with owner.session_transaction() as s:
    s['lang'] = 'en'
D, ID = date(2026, 12, 1), {}


def worker(name, days, **kw):
    """Sixty rupees an hour of overtime, so a minute is a rupee."""
    row = dict(account_id=A, worker_id='OA%d' % len(ID), full_name='Zz ' + name, phone='98111%05d' % len(ID),
               department='Crushing', position='Helper', employee_type='Daily Wage', status='active',
               join_date=date(2026, 11, 1), pay_type='daily', daily_rate=600, half_day_rate=300, start_time=time(9),
               end_time=time(18), overtime_enabled=True, overtime_rate=60, overtime_type='hour', no_work_no_pay=True)
    with app.app_context():
        w = m.Worker(**dict(row, **kw))
        db.session.add(w)
        db.session.flush()
        for n, (came, went) in enumerate(days):
            at = [datetime.combine(D + timedelta(days=n), time(*map(int, x.split(':')))) for x in (came, went)]
            rec = m.AttendanceRecord(account_id=A, worker_id=w.id, date=D + timedelta(days=n), status='present',
                                     check_in_time=at[0], check_out_time=at[1] + timedelta(days=at[1] <= at[0]))
            rec.overtime_minutes = R.calculate_overtime_minutes_for_record(w, rec)
            db.session.add(rec)
        db.session.commit()
        ID[name] = w.id


def minutes(name):
    with app.app_context():
        return [r.overtime_minutes for r in m.AttendanceRecord.query.execution_options(include_all_tenants=True)
                .filter_by(worker_id=ID[name]).order_by(m.AttendanceRecord.date)]


def owed(name):
    with app.test_request_context('/'):
        R.g.account_id = A
        return R.worker_ledger(db.session.get(m.Worker, ID[name]))['outstanding']


N = [0]


def over(came, went, **kw):
    N[0] += 1
    worker('x%d' % N[0], [(came, went)], **kw)
    return minutes('x%d' % N[0])[0]


AFTER = dict(overtime_after_minutes=15)
print('Nobody has said: every minute')
check('6:03, ten early, two hours', [over('9:00', '18:03'), over('8:50', '18:00'), over('9:00', '20:00')], [3, 10, 120])

print('After fifteen minutes')
check('6:03 and 6:15: none', [over('9:00', '18:03', **AFTER), over('9:00', '18:15', **AFTER)], [0, 0])
check('6:16: all sixteen, two hours: all of them', [over('9:00', '18:16', **AFTER), over('9:00', '20:00', **AFTER)], [16, 120])
check('coming early is not overtime', [over('8:20', '18:00', **AFTER), over('8:20', '18:30', **AFTER)], [0, 30])
check('an hour late and an hour on: made up, not overtime', over('10:00', '19:00', **AFTER), 0)
check('  an hour late, two on: one', over('10:00', '20:00', **AFTER), 60)
check('late inside what is forgiven takes nothing off it', over('9:08', '19:00', late_free_minutes=10, **AFTER), 60)
check('late and fined for it: the hour on is paid', over('10:00', '19:00', late_free_minutes=10, late_policy_enabled=True,
                                                       late_deduction_type='day', late_deduction_per_day=50, **AFTER), 60)
check('nought is a choice: every minute after the shift', over('9:00', '18:03', overtime_after_minutes=0), 3)
check('a night shift of his own', [over('20:00', '5:10', start_time=time(20), end_time=time(5), **AFTER),
                                   over('20:00', '6:00', start_time=time(20), end_time=time(5), **AFTER)], [0, 60])
check('a night by a day worker: over his nine hours', over('20:00', '7:00', **AFTER), 120)
check('no shift written: over the eight hours', [over('9:00', '17:10', start_time=None, end_time=None, **AFTER),
                                                 over('9:00', '18:00', start_time=None, end_time=None, **AFTER)], [0, 60])
check('overtime off: none', over('9:00', '20:00', overtime_enabled=False, **AFTER), 0)

print('At the gate')
worker('Gate', [], **AFTER)
with app.app_context():
    db.session.add(m.AttendanceRecord(account_id=A, worker_id=ID['Gate'], date=D, status='present',
                                      check_in_time=datetime.combine(D, time(9))))
    db.session.commit()
    w, rec = db.session.get(m.Worker, ID['Gate']), None
    rec = m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=ID['Gate']).one()
with app.test_request_context('/'):
    R.g.account_id = A
    w = db.session.get(m.Worker, ID['Gate'])
    rec = m.AttendanceRecord.query.filter_by(worker_id=w.id).one()
    rec.check_out_time = datetime.combine(D, time(18, 12))
    check('gone home at 6:12: none written', R.calculate_overtime_minutes_for_record(w, rec), 0)

print('Written once, and on the workers who are here')
page = owner.get('/settings/shift').get_data(as_text=True)
check('fifteen to start with', bool(re.search(r'name="over"[^>]*value="15"', page)))
worker('Purana', [('9:00', '18:03'), ('9:00', '18:03'), ('9:00', '20:00')])
worker('Doosra', [('9:00', '18:03')])
was = owed('Purana')
check('before: 6 minutes and 2 hours', was, 1800.0 + 126)
owner.post('/settings/shift', data=dict(start='09:00', end='18:00', free='10', fine_type='none', over='15'))
check('writing it moves nobody', [owed('Purana'), minutes('Purana')], [was, [3, 3, 120]])


def put(start, sure):
    return owner.post('/settings/shift/workers', data=dict(
        {'ids': str(ID['Purana']), 'parts': 'over', 'from': 'date', 'day': start}, **({'sure': '1'} if sure else {})),
        follow_redirects=True).get_data(as_text=True)


page = put('2026-12-02', False)
check('shown first, from the second of December', '₹1,926 &rarr;' in page and '₹1,923<' in page)
check('  and nothing is saved', [owed('Purana'), minutes('Purana')], [was, [3, 3, 120]])
put('2026-12-02', True)
check('then: the first as it was, the second none', [owed('Purana'), minutes('Purana')], [was - 3, [3, 0, 120]])
check('the one not chosen', minutes('Doosra'), [3])
owner.post('/settings/shift/undo')
check('put back', [owed('Purana'), minutes('Purana')], [was, [3, 3, 120]])

print('The form')
form = owner.get('/add_worker').get_data(as_text=True)
check('a new worker starts with fifteen', len(re.findall(r'name="overtime_after_minutes"[^>]*\s+value="15"', form)), 2)
form = owner.get('/edit_worker/%d' % ID['Purana']).get_data(as_text=True)
check('an old one: empty, and what that means', [len(re.findall(r'name="overtime_after_minutes"[^>]*\s+value=""', form)),
                                                 'every minute counts' in form], [2, True])

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
