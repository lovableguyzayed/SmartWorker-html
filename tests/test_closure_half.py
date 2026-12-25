"""Half a day worked on a closure earns half of the extra.

The form says it, and the hours and minutes ways did it. The fixed percentage
paid a monthly worker the whole day's extra for half a day: Rs 500 where 250
was meant. A month already paid stays as it was paid, however it was paid.

Runs on a database of its own, made here and thrown away.
"""
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime, time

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


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


DAY, SHUT_AT_NOON, PLAIN = date(2026, 11, 10), date(2026, 11, 12), date(2026, 11, 17)
S, E = date(2026, 11, 1), date(2026, 11, 30)
ID = {}
with app.app_context():
    A = R.create_owner('Zz Malik', '9811101701', 'Zz Crusher', None, 'malik12345').account_id
    db.session.add(m.ClosureDay(account_id=A, date=DAY, reason='Diwali', type='holiday'))
    db.session.add(m.ClosureDay(account_id=A, date=SHUT_AT_NOON, reason='Safai', type='holiday', half_day=True))

    def worker(name, method='daily_percent', out=13, half=False, day=DAY, **kw):
        row = dict(account_id=A, worker_id='CH%d' % len(ID), full_name='Zz ' + name, phone='9811100555', department='Crushing',
                   position='Helper', employee_type='Full Time', status='active', join_date=date(2026, 11, 1), pay_type='monthly',
                   monthly_salary=15000, monthly_working_days=30, standard_working_hours=8, start_time=time(9), end_time=time(18),
                   overtime_enabled=False, leave_policy_enabled=False, closure_extra_pay_enabled=True, closure_extra_percentage=100,
                   closure_calculation_method=method)
        w = m.Worker(**dict(row, **kw))
        db.session.add(w)
        db.session.flush()
        ID[name] = w.id
        db.session.add(m.AttendanceRecord(
            account_id=A, worker_id=w.id, date=day, status='present', leave_type='half' if half else None,
            check_in_time=out and datetime.combine(day, time(9)), check_out_time=out and datetime.combine(day, time(out))))

    worker('whole', out=18)
    worker('no times', out=None)
    worker('six hours', out=15)
    worker('four hours')
    worker('marked', out=None, half=True)
    worker('no shift', start_time=None, end_time=None)
    worker('ten percent', closure_extra_percentage=10)
    worker('hours', 'hourly_percent')
    worker('minutes', 'minute_percent')
    worker('hours, marked', 'hourly_percent', out=None, half=True)
    worker('hours, no times', 'hourly_percent', out=None)
    worker('office shut at noon', day=SHUT_AT_NOON)
    worker('plain day', day=PLAIN)
    worker('switched off', closure_extra_pay_enabled=False)
    worker('daily', pay_type='daily', monthly_salary=None, daily_rate=500, half_day_rate=250)
    for name in ('paid long ago', 'paid, no rules kept', 'one', 'many'):
        worker(name)
    # Two months settled before this, at the whole extra. One kept a copy of
    # its rules, which knew nothing of half days, and one did not.
    for name, kept in (('paid long ago', json.dumps({'salary_basis': 'fixed', 'basis_days': 30, 'part_month': 'share'})),
                       ('paid, no rules kept', None)):
        db.session.add(m.PayrollRecord(account_id=A, worker_id=ID[name], month=11, year=2026, total_days=1, present_days=1,
                                       gross_pay=15500, deductions=0, net_pay=15500, paid_amount=15500, status='paid', policy_json=kept))
    db.session.commit()


def row(name):
    with app.test_request_context('/'):
        R.g.account_id = A
        w = db.session.get(m.Worker, ID[name])
        return R.calculate_pay_summary(w, m.AttendanceRecord.query.filter_by(worker_id=w.id).all(), S, E)


def owed(name):
    with app.test_request_context('/'):
        R.g.account_id = A
        return R.worker_ledger(db.session.get(m.Worker, ID[name]), upto=E)['outstanding']


if not os.environ.get('OLD'):
    print('== the extra ==')
    for name, want in (('whole', 500), ('no times', 500), ('six hours', 500), ('four hours', 250), ('marked', 250), ('no shift', 500),
                       ('ten percent', 25), ('hours', 250), ('minutes', 250), ('hours, marked', 250), ('hours, no times', 500),
                       ('office shut at noon', 500), ('plain day', 0), ('switched off', 0), ('daily', 250)):
        check('%s: %d' % (name, want), row(name)['closure_extra_pay'], float(want))
    check('the salary itself is not touched', row('four hours')['estimated_pay'], 15250.0)

    print('\n== a month that is paid ==')
    for name in ('paid long ago', 'paid, no rules kept'):
        check('%s: as it was paid, and nothing owed' % name, (row(name)['closure_extra_pay'], owed(name)), (500.0, 0.0))

print('\n== a month paid from now on ==')
owner = app.test_client()
owner.post('/login', data={'username': '9811101701', 'password': 'malik12345'})
# Everybody absent is cut from November: the other rule a month is paid by.
with app.app_context():
    company = m.CompanySetting.query.execution_options(include_all_tenants=True).filter_by(account_id=A).first()
    if not company:
        company = m.CompanySetting(account_id=A)
        db.session.add(company)
    company.absence_rule, company.absence_from, company.absence_free_days = 'cut', S, 0
    for name in ('one', 'many'):
        for day in range(20, 24):
            db.session.add(m.AttendanceRecord(account_id=A, worker_id=ID[name], date=date(2026, 11, day), status='absent'))
    db.session.commit()
WANT = 13250.0 if not os.environ.get('OLD') else 13500.0
check('four days cut, half the extra', row('many')['estimated_pay'], WANT)


def bulk_do(action, name):
    return owner.post('/api/bulk/payroll', data={'action': action, 'ids': str(ID[name]), 'month': 11, 'year': 2026}).get_json()


for step in ('generate', 'paid'):
    check('chosen from the list: ' + step, bool((bulk_do(step, 'many') or {}).get('success')))
with app.app_context():
    r = m.PayrollRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=ID['many']).first()
    check('  paid what it came to', (r.net_pay, r.paid_amount), (WANT, WANT))
check('  and it still comes to that', row('many')['estimated_pay'], WANT)
check('  so nothing is owed for it', owed('many'), 0.0)

if not os.environ.get('OLD'):
    owner.post('/payroll/save', data={'month': 11, 'year': 2026})
    with app.app_context():
        r = m.PayrollRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=ID['one']).first()
        check('from the button: the rules are kept', 'closure_half' in (r and r.policy_json or ''))
    bulk_do('paid', 'one')
    check('  and paid, it comes to the same', row('one')['estimated_pay'], WANT)
    check('a month paid before is not written over', row('paid long ago')['closure_extra_pay'], 500.0)

    print('\n== what is written ==')
    owner.post('/language/hi')
    for name, half in (('four hours', True), ('whole', False)):
        for where in ('/worker_attendance/%d?month=11&year=2026', '/payroll/slip/%d?month=11&year=2026'):
            page = owner.get(where % ID[name])
            text = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', page.get_data(as_text=True)))
            check('%s, %s: %s' % (name, where.split('%')[0], 'half a day' if half else 'nothing more'),
                  (page.status_code, 'Diwali · आधा दिन' in text), (200, half))

print()
if fails:
    print('%d FAILED: %s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
