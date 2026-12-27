"""Adding a worker asks for seven things; the rest is under "More details".

The form was four to five phone screens with the pay near the end. The names of
the boxes and what they save are as they were: a worker added from the short
form is the same row the long one made, and an old worker opened and saved
comes out as he went in.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
import threading
from datetime import time, timedelta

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
from timeutil import today_ist  # noqa: E402

logging.disable(logging.ERROR)
SHOTS, fails, TODAY = sys.argv[1] if len(sys.argv) > 1 else None, [], today_ist()


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


BASIC = dict(phone='9811100555', department='Crushing', position='Helper', employee_type='Daily Wage',
             status='active', join_date=TODAY - timedelta(days=400), overtime_enabled=False, leave_policy_enabled=False,
             break_duration=0)
# A daily worker and a monthly one with nothing but what the form fills by
# itself, and then the same two with one thing each that somebody chose.
PLAIN_DAY = dict(BASIC, pay_type='daily', daily_rate=600.0, half_day_rate=300.0, start_time=time(9), end_time=time(18),
                 no_work_no_pay=True, half_day_grace_minutes=20, account_from=TODAY.replace(day=1))
PLAIN_MONTH = dict(BASIC, employee_type='Full Time', pay_type='monthly', monthly_salary=15000.0, start_time=time(9),
                   end_time=time(18), no_work_no_pay=True, half_day_grace_minutes=20, allowed_leaves_per_month=2,
                   leave_deduction_per_day=500.0, leave_policy_enabled=True, monthly_working_days=30,
                   standard_working_hours=8, closure_calculation_method='daily_percent', closure_extra_percentage=0.0)
OLD = {
    'plain day': (PLAIN_DAY, False),
    'plain month': (PLAIN_MONTH, False),
    'plain hour': (dict(BASIC, pay_type='hourly', hourly_rate=70.0), False),
    'upi': (dict(PLAIN_DAY, upi_id='ram@upi'), True),
    'bank': (dict(PLAIN_DAY, bank_account_name='Ram', bank_account_number='123456789012', bank_ifsc='HDFC0001234'), True),
    'aadhaar': (dict(PLAIN_DAY, aadhaar_number='1234'), True),
    'address': (dict(PLAIN_DAY, address='Vikasnagar'), True),
    'email': (dict(PLAIN_DAY, email='ram@x.test'), True),
    'old balance': (dict(PLAIN_DAY, opening_balance=-1200.0), True),
    'overtime': (dict(PLAIN_DAY, overtime_enabled=True, overtime_rate=90.0, overtime_type='hour'), True),
    'late fine': (dict(PLAIN_DAY, late_policy_enabled=True, late_deduction_per_day=40.0, late_deduction_type='hour'), True),
    # The hours are in the first card, not under the fold.
    'night shift': (dict(PLAIN_DAY, start_time=time(20), end_time=time(5)), False),
    'half day': (dict(PLAIN_DAY, half_day_rate=350.0), True),
    'paid when absent': (dict(PLAIN_DAY, no_work_no_pay=False), True),
    'contract': (dict(PLAIN_DAY, employee_type='Contract'), True),
    'leaves': (dict(PLAIN_MONTH, allowed_leaves_per_month=4), True),
    'leave cut': (dict(PLAIN_MONTH, leave_deduction_per_day=650.0), True),
    'closure': (dict(PLAIN_MONTH, closure_extra_pay_enabled=True, closure_extra_percentage=10.0), True),
    'hours': (dict(PLAIN_MONTH, standard_working_hours=12), True),
}
with app.app_context():
    A = R.create_owner('Zz Malik', '9811101501', 'Zz Crusher', None, 'malik12345').account_id
    ID = {}
    for n, (name, (row, _)) in enumerate(OLD.items()):
        w = m.Worker(account_id=A, worker_id='SF%d' % n, full_name='Zz ' + name, **row)
        db.session.add(w)
        db.session.flush()
        ID[name] = w.id
    db.session.commit()

FORGET = {'id', 'account_id', 'worker_id', 'qr_code', 'created_at', 'updated_at', 'full_name', 'phone'}


def row(**by):
    with app.app_context():
        w = m.Worker.query.execution_options(include_all_tenants=True).filter_by(**by).first()
        return w and {c.name: getattr(w, c.name) for c in m.Worker.__table__.columns if c.name not in FORGET}


def filled(**by):
    """The columns that hold something, as text: what the old form saved."""
    return {k: str(v) for k, v in sorted((row(**by) or {}).items()) if v not in (None, False, '')}


from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
exe = os.environ.get('UX_CHROME')
# A box in a closed fold still has a size of its own, so the browser is asked.
SEEN = """() => [...document.querySelectorAll('#worker-form input, #worker-form select, #worker-form textarea')]
    .filter((e) => e.checkVisibility() && e.type !== 'hidden' && e.type !== 'file').map((e) => e.name)"""
SHORT = ['full_name', 'phone', 'position', 'department', 'pay_type', 'RATE', 'join_date']
# Paid by the clock: the hours are asked for as well.
CLOCK = ['start_time', 'end_time', 'late_free_minutes']
# What the long form saved for the same answers, read off it before it was
# taken apart (26 December 2026).
SAME = {
    'closure_calculation_method': 'daily_percent', 'late_grace_minutes': '10',
    'department': 'Crushing', 'half_day_grace_minutes': '20', 'join_date': str(TODAY), 'position': 'Helper', 'status': 'active',
    'account_from': str(TODAY.replace(day=1)), 'allowed_leaves_per_month': '2', 'late_deduction_type': 'day',
    'monthly_working_days': '30', 'no_work_no_pay': 'True', 'overtime_type': 'hour', 'standard_working_hours': '8',
}
NINE_TO_SIX = {'start_time': '09:00:00', 'end_time': '18:00:00', 'late_free_minutes': '10'}
ADDED = {
    'daily': ('daily_rate', '600', dict(SAME, **NINE_TO_SIX, pay_type='daily', daily_rate='600.0', half_day_rate='300.0',
                                        employee_type='Daily Wage')),
    'monthly': ('monthly_salary', '15000', dict(SAME, **NINE_TO_SIX, pay_type='monthly', monthly_salary='15000.0',
                                                leave_deduction_per_day='500.0', leave_policy_enabled='True',
                                                employee_type='Full Time')),
    'hourly': ('hourly_rate', '70', dict(SAME, pay_type='hourly', hourly_rate='70.0', employee_type='Full Time')),
    'project': ('project_rate', '40000', dict(SAME, pay_type='project', project_rate='40000.0', employee_type='Contract')),
}

def shot(tab, name, full=False):
    if SHOTS:
        tab.wait_for_timeout(400)
        tab.screenshot(path=os.path.join(SHOTS, name + '.png'), full_page=full)


with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    tab = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True,
                              device_scale_factor=2 if SHOTS else 1, service_workers='block').new_page()
    broken = []
    tab.on('pageerror', lambda e: broken.append(str(e)))
    tab.goto(BASE + '/login')
    tab.fill('[name=username]', '9811101501')
    tab.fill('[name=password]', 'malik12345')
    tab.keyboard.press('Enter')
    tab.wait_for_url('**/dashboard')

    def save():
        tab.locator('header button[form=worker-form]').click()
        tab.wait_for_timeout(900)

    def is_open():
        return tab.evaluate("document.getElementById('more-details').open")

    def answer(name, pay, rate_box, rate):
        tab.goto(BASE + '/add_worker')
        tab.fill('[name=full_name]', name)
        tab.fill('[name=phone]', '9811100777')
        tab.fill('[name=position]', 'Helper')
        tab.select_option('[name=department]', 'Crushing')
        tab.select_option('[name=pay_type]', pay)
        tab.fill('[name=%s]' % rate_box, rate)

    if os.environ.get('DUMP'):  # on the long form, to write ADDED down
        for pay, (box, rate, want) in ADDED.items():
            answer('Zz Naya ' + pay, pay, box, rate)
            tab.fill('[name=join_date]', TODAY.isoformat())
            tab.select_option('[name=employee_type]', want['employee_type'])
            print(pay, tab.evaluate(SEEN), tab.evaluate('document.documentElement.scrollHeight'))
            save()
            check('the long form saved ' + pay, filled(full_name='Zz Naya ' + pay), want)
        sys.exit(len(fails))

    print('== a new worker ==')
    tab.goto(BASE + '/add_worker')
    check('six boxes before the way of paying is chosen', tab.evaluate(SEEN), [n for n in SHORT if n != 'RATE'])
    check('the day is today', tab.input_value('[name=join_date]'), TODAY.isoformat())
    check('the rest is folded, with one line of what it is', (is_open(), 'Aadhaar' in tab.inner_text('#more-details summary')),
          (False, True))
    for pay, (box, rate, want) in ADDED.items():
        answer('Zz Naya ' + pay, pay, box, rate)
        check('%s: seven boxes, and the hours if the clock pays' % pay, tab.evaluate(SEEN),
              [box if n == 'RATE' else n for n in SHORT[:-1]] + (CLOCK if pay in ('daily', 'monthly') else []) + SHORT[-1:])
        shot(tab, 'short-' + pay, True)
        save()
        check('%s: the same row the long form made' % pay, filled(full_name='Zz Naya ' + pay), want)

    print('\n== more details ==')
    everything = {}
    for pay in ADDED:
        tab.goto(BASE + '/add_worker')
        tab.select_option('[name=pay_type]', pay)
        tab.locator('#more-details > summary').tap()
        everything[pay] = tab.evaluate(SEEN)
        check('%s: nothing runs off the side' % pay, tab.evaluate('document.documentElement.scrollWidth'), 360)
        check('%s: no empty card' % pay, tab.evaluate("""() => [...document.querySelectorAll('#worker-form section')]
            .filter((e) => e.checkVisibility() && ![...e.querySelectorAll('input,select')].some((i) => i.checkVisibility())).length"""), 0)
        shot(tab, 'more-' + pay, True)
    want = ['bank_account_name', 'bank_account_number', 'bank_ifsc', 'upi_id', 'aadhaar_number', 'pan_number',
            'employee_type', 'account_from', 'opening_amount', 'opening_side', 'email', 'address']
    for pay in ADDED:
        check('%s: the papers, the address and the old balance are there' % pay, [n for n in want if n not in everything[pay]], [])
    check('daily: and its rules', [n for n in ('start_time', 'end_time', 'no_work_no_pay', 'half_day_rate', 'overtime_enabled',
                                               'late_policy_enabled') if n not in everything['daily']], [])
    check('monthly: and its rules', [n for n in ('monthly_working_days', 'standard_working_hours', 'closure_extra_pay_enabled',
          'allowed_leaves', 'leave_deduction', 'leave_policy_enabled', 'start_time', 'overtime_enabled', 'late_policy_enabled')
          if n not in everything['monthly']], [])

    answer('Zz Chuna', 'daily', 'daily_rate', '500')
    tab.locator('#more-details > summary').tap()
    tab.select_option('[name=employee_type]', 'Temporary')
    tab.select_option('[name=pay_type]', 'monthly')
    check('a kind that was chosen is not changed back', tab.input_value('[name=employee_type]'), 'Temporary')
    tab.select_option('[name=pay_type]', 'daily')
    tab.fill('[name=upi_id]', 'chuna@upi')
    tab.fill('[name=opening_amount]', '900')
    tab.locator('#more-details > summary').tap()
    check('folded again', is_open(), False)
    save()
    got = row(full_name='Zz Chuna') or {}
    check('  what was written in it is saved', (got.get('employee_type'), got.get('upi_id'), got.get('opening_balance')),
          ('Temporary', 'chuna@upi', 900.0))

    print('\n== a box that must be filled, folded away ==')
    answer('Zz Khali', 'daily', 'daily_rate', '500')
    tab.locator('#more-details > summary').tap()
    tab.evaluate("document.getElementById('overtime-enabled-toggle').click()")
    tab.locator('#more-details > summary').tap()
    save()
    check('it is not saved', row(full_name='Zz Khali'), None)
    check('  and the fold opens on that box', (is_open(), tab.evaluate('document.activeElement.name')), (True, 'overtime_rate'))
    box = tab.locator('#overtime-settings-fields [name=overtime_rate]').bounding_box()
    check('  which is on the screen', 0 <= box['y'] <= 700)

    print('\n== workers who are here already ==')
    for name, (_, wide) in OLD.items():
        before = row(id=ID[name])
        tab.goto(BASE + '/edit_worker/%d' % ID[name])
        check('%s: %s' % (name, 'open' if wide else 'folded'), is_open(), wide)
        if name == 'upi':
            shot(tab, 'edit-upi', True)
        tab.fill('[name=position]', 'Loader')
        save()
        after = row(id=ID[name])
        moved = {k: (v, after[k]) for k, v in before.items() if after[k] != v}
        moved = {k: v for k, v in moved.items() if v[0] is not None or k == 'position'}  # empty, and filled by the form as before
        check('  saved: only what was changed', moved, {'position': ('Helper', 'Loader')})

    print('\n== in Hindi ==')
    token = tab.evaluate("document.querySelector('meta[name=csrf-token]').content")
    tab.request.post(BASE + '/language/hi', form={'csrf_token': token})
    tab.goto(BASE + '/add_worker')
    tab.select_option('[name=pay_type]', 'project')
    text = tab.inner_text('#worker-form')
    check('no English left', re.findall('[A-Za-z]{2,}', text.replace('UPI', '').replace('Crushing', '')), [])  # his own department
    check('the old balance is pointed to where it is', 'नीचे “और जानकारी” के पुराने बाक़ी में' in text)
    shot(tab, 'hindi-project', True)
    tab.goto(BASE + '/add_worker')
    tab.select_option('[name=pay_type]', 'daily')
    shot(tab, 'hindi-daily', True)
    check('nothing broke', broken, [])
    browser.close()
server.shutdown()

print()
if fails:
    print('%d FAILED: %s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
