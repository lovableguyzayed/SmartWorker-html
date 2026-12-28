"""Money that was on no screen, and money that was on the wrong side of a sum.

  * An advance given in the month before a man joined was saved ("Payroll
    updates automatically") and was in no account, no payslip and no list:
    he was still owed all of his wage.
  * Whoever had taken more than he earned was on no list either; it only made
    the sum owed to the others look smaller.
  * A joining date moved to a later day takes the days before it out of the
    pay, and nobody was told.
  * A fine by the minute could come to more than the day was worth.

Runs on a database of its own, made here and thrown away.
"""
import io
import os
import shutil
import sqlite3
import subprocess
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
import reminders  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
fails = []
TODAY = date(2026, 12, 16)
R.today_ist = reminders.today_ist = lambda: TODAY
DEC = date(2026, 12, 1)


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', '9811102201', 'Zz', None, 'malik12345').account_id
owner = app.test_client()
owner.post('/login', data={'username': '9811102201', 'password': 'malik12345'})
with owner.session_transaction() as s:
    s['lang'] = 'en'
ID = {}


def worker(name, days=10, joined=DEC, **kw):
    """Rs 500 a day, no shift written, present on so many days from the joining day."""
    row = dict(account_id=ACC, worker_id='MC%d' % len(ID), full_name='Zz ' + name, phone='9811300%03d' % len(ID), department='Crushing',
               position='Helper', employee_type='Daily Wage', status='active', join_date=joined, pay_type='daily', daily_rate=500)
    with app.app_context():
        w = m.Worker(**dict(row, **kw))
        db.session.add(w)
        db.session.flush()
        for d in range(days):
            db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=w.id, date=joined + timedelta(days=d), status='present'))
        db.session.commit()
        ID[name] = w.id


def give(name, sum_, day, kind='advance', **kw):
    return owner.post('/transactions/save', data=dict(worker_id=ID[name], txn_type=kind, amount=sum_, date=day.isoformat(), **kw),
                      follow_redirects=True).get_data(as_text=True)


def account(name):
    with app.test_request_context('/'):
        R.g.account_id = ACC
        s = R.worker_ledger(db.session.get(m.Worker, ID[name]))
        return s['outstanding'], [(r['label'][:3], r['earned'], r['drawn'], r['settled']) for r in s['rows']]


def payroll(name, month=12, year=2026):
    with app.test_request_context('/'):
        R.g.account_id = ACC
        rows, _, _ = R._build_payroll_rows(month, year)
        return next((r['net_pay'] for r in rows if r['worker'].id == ID[name]), None)


def slip(name, month=12):
    return owner.get('/payroll/slip/%d?month=%d&year=2026' % (ID[name], month)).get_data(as_text=True)


def dues():
    with app.test_request_context('/'):
        R.g.account_id = ACC
        d = R._company_dues()
        return {r['full_name'][3:]: r['outstanding'] for r in d['rows']}, d


print('== an advance from before he joined ==')
worker('Pehle')
said = give('Pehle', 3000, date(2026, 11, 27))
check('the screen says which month it counts in', 'joined on 01 December 2026, so this is counted in December 2026' in said)
check('his account: 5,000 earned, 3,000 taken', account('Pehle'), (2000.0, [('Dec', 5000.0, 3000.0, 0.0)]))
check('the payroll says the same', payroll('Pehle'), 2000.0)
check('and his payslip shows it', ('₹3,000' in slip('Pehle'), '27 Nov' in slip('Pehle')), (True, True))
check('and the wages owed', dues()[0]['Pehle'], 2000.0)
check('once only: he is not on the payroll of November, when he was not here', payroll('Pehle', 11), None)

worker('Do Baar')
give('Do Baar', 1000, date(2026, 10, 5))
give('Do Baar', 500, date(2026, 11, 30))
give('Do Baar', 700, date(2026, 12, 3))
check('two from before and one from after', (account('Do Baar')[0], payroll('Do Baar')), (2800.0, 2800.0))
give('Do Baar', 300, date(2026, 11, 20), 'bonus')
check('a bonus from before counts too', (account('Do Baar')[0], payroll('Do Baar')), (3100.0, 3100.0))

worker('Aane Wala', days=0, joined=date(2027, 1, 4))
give('Aane Wala', 2000, date(2026, 12, 10))
check('one who has not begun: what he was given is his to work off', account('Aane Wala')[0], -2000.0)

worker('Purana', joined=date(2024, 3, 1), days=0, account_from=DEC, opening_balance=800)
give('Purana', 900, date(2026, 11, 20))
check('before the day his account starts it is in the old balance already', account('Purana')[0], 800.0)

worker('Wage', days=10)
owner.post('/payroll/save', data=dict(month=12, year=2026))
give('Wage', 1500, date(2026, 11, 28), 'wage_payment')
with app.app_context():
    rec = m.PayrollRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=ID['Wage']).one().id
owner.post('/payroll/%d/toggle_paid' % rec, data={'to': 'paid'})
check('wages handed over before, then the month marked paid: counted once', account('Wage')[0], 0.0)

print('\n== who has taken more than he earned ==')
worker('Zyada', days=2)
give('Zyada', 4000, date(2026, 12, 5))
worker('Gaya', days=4, status='inactive', left_on=date(2026, 12, 4))
give('Gaya', 2500, date(2026, 12, 4))
owed, all_ = dues()
check('to be paid is the sum of the list, nobody taken off it', all_['total_to_pay'], round(sum(v for v in owed.values() if v > 0), 2))
check('those who took more are a list of their own, the most first', [(r['full_name'], r['outstanding']) for r in all_['took_more']],
      [('Zz Zyada', -3000.0), ('Zz Aane Wala', -2000.0), ('Zz Gaya', -500.0)])
page = owner.get('/dues').get_data(as_text=True)
check('  on the screen too', ('took more than they earned' in page, 'Zz Gaya' in page, '₹3,000' in page), (True, True, True))
book = load_workbook(io.BytesIO(owner.get('/dues/export.xlsx').data))
check('  and on a sheet of its own', (book.sheetnames[1:], [c.value for c in book.worksheets[1]['B'][5:8]]),
      (['Took more'], ['Zz Zyada', 'Zz Aane Wala', 'Zz Gaya']))
kept = R.DUES_WORKER_CAP
R.DUES_WORKER_CAP = 6
with app.app_context():
    here = m.Worker.query.execution_options(include_all_tenants=True).filter_by(account_id=ACC, status='active').count()
for n in range(5):
    worker('Chala%d' % n, joined=date(2020, 1, 1), days=0, status='inactive', left_on=date(2021, 1, 1))
owed, all_ = dues()
check('whoever left years ago does not push out those at work', (here, all_['capped'], 'Zyada' in owed), (6, False, True))
with app.test_request_context('/'):
    R.g.account_id = ACC
    people, _ = R.workers_with_accounts()
    check('  the last to leave first', [w.full_name for w in people if w.status == 'inactive'][0], 'Zz Gaya')
R.DUES_WORKER_CAP = kept

print('\n== a joining date moved to a later day ==')
worker('Tareekh', days=10)
form = dict(full_name='Zz Tareekh', phone='9811300999', position='Helper', department='Crushing', employee_type='Daily Wage', pay_type='daily',
            daily_rate='500', no_work_no_pay='on')
said = owner.post('/edit_worker/%d' % ID['Tareekh'], data=dict(form, join_date='2026-12-06'), follow_redirects=True).get_data(as_text=True)
check('it says how many days fell out', 'was marked present on 5 days before 06 December 2026. No pay is added for that now.' in said)
said = owner.post('/edit_worker/%d' % ID['Tareekh'], data=dict(form, join_date='2026-12-01'), follow_redirects=True).get_data(as_text=True)
check('put back: they are in again, and nothing is said', ('Those days add no pay' in said, account('Tareekh')[0]), (False, 5000.0))

print('\n== a fine and the day it is taken from ==')
FINE = dict(start_time=time(9), end_time=time(18), late_free_minutes=15, late_policy_enabled=True, late_deduction_type='minute', late_deduction_per_day=5)


def late_day(name, **kw):
    worker(name, days=0, **dict(FINE, **kw))
    with app.app_context():
        db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=ID[name], date=DEC, status='late', check_in_time=datetime.combine(DEC, time(12)),
                                          check_out_time=datetime.combine(DEC, time(18))))
        db.session.commit()
    with app.test_request_context('/'):
        R.g.account_id = ACC
        w = db.session.get(m.Worker, ID[name])
        days = m.AttendanceRecord.query.filter_by(worker_id=w.id).all()
        return R.calculate_pay_summary(w, days, DEC, date(2026, 12, 31))['late_deductions']


check('a daily man: not more than the day', late_day('Rozana') <= 500, True)
check('a monthly man: not more than a day of his salary', late_day('Mahina', pay_type='monthly', daily_rate=None, monthly_salary=15000), 500.0)

print('\n== a contract, and the man has left ==')
worker('Theka', days=0, joined=date(2026, 11, 3), pay_type='project', daily_rate=None, project_rate=9000, status='inactive', left_on=date(2026, 11, 20))
check('the payroll of the month it began shows him', payroll('Theka', 11), 9000.0)
check('and his account says the same', account('Theka')[0], 9000.0)

print('\n== the owner is told whose figures moved, once ==')
# The database as the version before left it: without the new column.
old = os.environ['DATABASE_URL'][len('sqlite:///'):] + '.old'
shutil.copy(os.environ['DATABASE_URL'][len('sqlite:///'):], old)
with sqlite3.connect(old) as box:
    box.execute('alter table users drop column session_key')
    box.execute('delete from notifications')
START = ("import main, models as m\nfrom app import app\n"
         "with app.app_context(): print('|'.join('%s: %s' % (n.title, n.body) for n in m.Notification.query.filter_by(category='system').all()))")
told = []
for _ in range(2):
    run = subprocess.run([sys.executable, '-c', START], cwd=ROOT, env=dict(os.environ, DATABASE_URL='sqlite:///' + old), capture_output=True, text=True)
    told.append(run.stdout.strip().split('\n')[-1])
check('by name and sum, and the same line after the next start', told, [
    'Money given before joining counts now: Zz Aane Wala ₹2,000 · Zz Do Baar ₹1,200 · Zz Pehle ₹3,000 · Zz Wage ₹1,500'
    ' · It was in no account until now. See Wages Owed.'] * 2)
with app.test_request_context('/'):
    R.session['lang'] = 'hi'
    check('in Hindi on a Hindi phone', (R._lntitle('Money given before joining counts now'), R._lparts('Zz Pehle ₹3,000 · It was in no account until now. See Wages Owed.')),
          ('भर्ती से पहले दिया पैसा अब हिसाब में है', 'Zz Pehle ₹3,000 · पहले यह किसी हिसाब में नहीं था। “बाक़ी मज़दूरी” देखें।'))

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
