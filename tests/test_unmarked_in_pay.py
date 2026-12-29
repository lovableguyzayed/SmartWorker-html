"""Payroll said that days nobody marked were being paid, when they were not.

An owner can have a part month paid by the days marked ("Actual attendance since
joining"). A worker on ₹15,000 leaves on the 14th with three days marked and gets
₹1,500 for them. Beside the name, in yellow, stood

    11 unmarked days being paid

and at the top of the screen "1 worker has left, but 11 unmarked days are still
being paid ... pay a part amount when you hand the money over". Not a rupee of it
was for those days, and an owner who took the advice took it out of the three.

Whether such a day is in the pay is not argued here but tried: it is marked
present, and if the pay goes up it was not in it. That is asked of a worker who
came, one who left and one whose account begins in the middle of the month, and
of one who was here all of it, under each setting, and Payroll has to say the
same. A month that has been paid goes by what it was paid by.

And the other way about: with such days counted as absences, and absences that
cost nothing, the English payslip still said "charged as absent". The days are
counted. Whether they are charged is what the sum beside it says.
"""
import itertools
import os
import re
import sys
import tempfile
from datetime import date

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging

import timeutil
import main  # noqa: F401
import bulk
import ledger
import models as m
import routes as R
import salary
from app import app, db

TODAY = date(2026, 12, 23)
for module in (timeutil, R, ledger, bulk):
    if hasattr(module, 'today_ist'):
        module.today_ist = lambda: TODAY

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS %s' % label)
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


# Each has the 10th, 11th and 12th marked, and the 13th not.
WHO = {'Aaya': dict(join_date=date(2026, 12, 10), status='active'),
       'Gaya': dict(join_date=date(2026, 9, 1), left_on=date(2026, 12, 14), status='inactive'),
       'Khaata': dict(join_date=date(2026, 9, 1), account_from=date(2026, 12, 9), status='active'),
       'Poora': dict(join_date=date(2026, 9, 1), status='active')}
#: Days of December up to today with nobody's mark on them.
GAPS = {'Aaya': 11, 'Gaya': 11, 'Khaata': 12, 'Poora': 20}
IDS = {}
with app.app_context():
    A = R.create_owner('Zz Malik', '9811100201', 'Zz Crusher', None, 'pehla12345').account_id
    for n, (name, more) in enumerate(WHO.items()):
        w = m.Worker(account_id=A, worker_id='CO%d' % n, full_name=name, phone='900000000%d' % n, department='Z', position='Z', employee_type='Regular',
                     overtime_enabled=False, pay_type='monthly', monthly_salary=15000, **more)
        db.session.add(w)
        db.session.flush()
        IDS[name] = w.id
        for d in (10, 11, 12):
            db.session.add(m.AttendanceRecord(account_id=A, worker_id=w.id, date=date(2026, 12, d), status='present'))
    db.session.commit()

owner = app.test_client()
owner.post('/login', data={'username': '9811100201', 'password': 'pehla12345'})
app._got_first_request = False


def rows():
    """{name: (the pay, how many unmarked days Payroll says are in it, the row)}"""
    found = {}

    def view():
        found['is'] = {r['worker'].full_name: (r['net_pay'], r['unmarked_paid_days'], r) for r in R._build_payroll_rows(12, 2026)[0]}
        return ''
    name = '_t%d' % len(app.view_functions)
    app.view_functions[name] = view
    app.url_map.add(app.url_rule_class('/' + name, endpoint=name))
    owner.get('/' + name)
    return found['is']


def setting(joining, unmarked='paid', cut=True):
    data = {'joining_mode': joining, 'unmarked_days': unmarked}
    if cut:
        data['absence_deduction_enabled'] = 'on'
    owner.post('/settings/salary-policy', data=data)


def with_the_13th():
    """What each would be paid with one of those days marked present."""
    with app.app_context():
        extra = [m.AttendanceRecord(account_id=A, worker_id=i, date=date(2026, 12, 13), status='present') for i in IDS.values()]
        db.session.add_all(extra)
        db.session.commit()
        marked = [r.id for r in extra]
    paid = {name: row[0] for name, row in rows().items()}
    with app.app_context():
        m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter(m.AttendanceRecord.id.in_(marked)).delete(synchronize_session=False)
        db.session.commit()
    return paid


def screen():
    owner.post('/language/en')
    html = owner.get('/payroll?month=12&year=2026').get_data(as_text=True)
    text = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', re.sub(r'(?s)<(script|style).*?</\1>|<!--.*?-->', ' ', html)))
    return re.findall(r'\d+ workers? ha(?:s|ve) left, but \d+', text), re.findall(r'(\d+) unmarked days? being paid', text)


print('\n== what is said against what is paid ==')
for joining, unmarked, cut in itertools.product(('calendar', 'attendance'), ('paid', 'absent'), (True, False)):
    setting(joining, unmarked, cut)
    now, then = rows(), with_the_13th()
    in_it = {name: GAPS[name] if then[name] <= now[name][0] + 0.5 else 0 for name in WHO}
    if unmarked == 'absent' and not cut:
        # The owner has said that such a day is an absence, and that an absence
        # costs nothing. So it is paid by the owner's word, and no news.
        in_it = dict.fromkeys(WHO, 0)
    check('part month by %s, unmarked days %s, absences %s' % (joining, unmarked, 'cut' if cut else 'not cut'), {name: now[name][1] for name in WHO}, in_it)
    if (joining, unmarked, cut) == ('attendance', 'paid', True):
        check('  three are paid for their three days, and the fourth for the month', [now[n][0] for n in WHO], [1500.0, 1500.0, 1500.0, 15000.0])
        check('  so it is said of that one alone', in_it, {'Aaya': 0, 'Gaya': 0, 'Khaata': 0, 'Poora': 20})

print('\n== the screen ==')
setting('attendance')
check('nothing at the top about the one who left, and one yellow note below', screen(), ([], ['20']))
setting('calendar')
check('where the days are paid it says so, as it did', screen(), (['1 worker has left, but 11'], ['11', '12', '20', '11']))

print('\n== counted as absent, charged or not ==')
for cut, pay in ((True, 5000.0), (False, 15000.0)):
    setting('calendar', 'absent', cut)
    check('%s for the month' % pay, rows()['Poora'][0], pay)
    for path in ('/payroll?month=12&year=2026', '/payroll/slip/%d?month=12&year=2026' % IDS['Poora'], '/payroll/preview?month=12&year=2026'):
        found = []
        for lang in ('en', 'hi'):
            owner.post('/language/' + lang)
            found.append(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', re.sub(r'(?s)<(script|style).*?</\1>|<!--.*?-->', ' ', owner.get(path).get_data(as_text=True)))))
        check('  ' + path.split('?')[0].replace(str(IDS['Poora']), ''),
              ['20 days of this month never marked, counted as absent.' in found[0], 'charged' in found[0], 'इस महीने 20 दिन हाज़िरी नहीं लगी। वे ग़ैरहाज़िर गिने गए।' in found[1]], [True, False, True])

print('\n== a month that has been paid ==')
setting('attendance')
owner.post('/payroll/save', data={'month': '12', 'year': '2026'})
owner.post('/payroll/%d/toggle_paid' % rows()['Gaya'][2]['record_id'])
gone = rows()['Gaya']
check('paid by the days marked, and still so', (gone[2]['frozen'], gone[0], gone[1]), (True, 1500.0, 0))
setting('calendar')
gone = rows()['Gaya']
check('the setting is changed afterwards: that month was paid as it was', (gone[2]['frozen'], gone[0], gone[1]), (True, 1500.0, 0))
owner.post('/payroll/save', data={'month': '12', 'year': '2026'})
owner.post('/payroll/%d/toggle_paid' % rows()['Aaya'][2]['record_id'])
setting('attendance')
came = rows()['Aaya']
check('and one paid with those days in it goes on saying so', (came[2]['frozen'], came[0], came[1]), (True, 11000.0, 11))
check('what was kept before any of this was written down', [salary.unmarked_in_pay(x) for x in ({}, {'unmarked_days': 5}, {'unmarked_days': 5, 'charged_unmarked_days': 5}, {'unmarked_days': 3, 'policy': None})],
      [0, 5, 0, 3])

print('\n%s' % ('%d FAILED: %s' % (len(fails), fails) if fails else 'ALL PASS'))
sys.exit(1 if fails else 0)
