"""Overtime is paid when the owner says so, at the rate the owner wrote.

The form for a new worker came with overtime switched on and 100 rupees an
hour filled in. Somebody who only typed a name and a wage had agreed to it
without reading it, and it was paid on every shift that ran late.

Walked in a real browser, on a database of its own: what the form sends when
nobody touches the overtime box is the whole question.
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
EXE = os.environ.get('UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
OWNER, TODAY = '9811100801', today_ist()
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-62s %s' % (label, repr(got)[:28]))
    else:
        fails.append(label)
        print('  FAIL %-62s got=%r want=%r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id

    def old(name, enabled, rate):
        w = m.Worker(account_id=ACC, worker_id='OLD-' + name, full_name='Zz ' + name,
                     phone='9811100899', position='x', department='Construction',
                     employee_type='Daily Wage', pay_type='daily', daily_rate=800,
                     join_date=TODAY - timedelta(days=9), status='active', start_time=time(9),
                     end_time=time(17), overtime_enabled=enabled, overtime_rate=rate)
        db.session.add(w)
        db.session.commit()
        return w.id

    PAID, UNPRICED, OFF = old('Paid', True, 100.0), old('Unpriced', True, None), old('Off', False, None)


def saved(**by):
    with app.app_context():
        w = m.Worker.query.filter_by(**by).first()
        return w and (bool(w.overtime_enabled), w.overtime_rate)


def ten_hours(**by):
    """His pay for one day of ten hours. The form's own shift is nine to six."""
    with app.test_request_context('/'):
        R.g.account_id = ACC
        w = m.Worker.query.filter_by(**by).first()
        r = m.AttendanceRecord(account_id=ACC, worker_id=w.id, date=TODAY, status='present',
                               check_in_time=datetime.combine(TODAY, time(9)),
                               check_out_time=datetime.combine(TODAY, time(19)))
        r.overtime_minutes = R.calculate_overtime_minutes_for_record(w, r)
        db.session.add(r)
        db.session.commit()
        return R.worker_ledger(w)['outstanding']


server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://127.0.0.1:%d' % server.server_port

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=EXE)
    page = browser.new_context(viewport={'width': 360, 'height': 740},
                               service_workers='block').new_page()
    page.goto(B + '/login')
    page.fill('[name=username]', OWNER)
    page.fill('[name=password]', 'malik12345')
    page.keyboard.press('Enter')
    page.wait_for_url('**/dashboard')

    def add(name, pay, rate_field, rate, overtime=None):
        page.goto(B + '/add_worker')
        page.click('#more-details > summary')
        page.fill('[name=full_name]', name)
        page.fill('[name=phone]', '9811100898')
        for field, value in (('position', 'Helper'), ('department', None),
                             ('employee_type', None), ('join_date', TODAY.isoformat())):
            box = page.locator('[name=%s]' % field).first
            if box.evaluate('e => e.tagName') == 'SELECT':
                if not box.input_value():
                    box.select_option(index=1)
            elif value and not box.input_value():
                box.fill(value)
        page.select_option('[name=pay_type]', pay)
        page.fill('[name=%s]' % rate_field, rate)
        toggle = 'overtime-enabled-toggle' if pay == 'daily' else 'monthly-overtime-toggle'
        fields = '#overtime-settings-fields' if pay == 'daily' else '#monthly-overtime-fields'
        seen = page.evaluate('id => document.getElementById(id).checked', toggle)
        if overtime is not None:
            page.evaluate('id => document.getElementById(id).click()', toggle)
            check('  switched on: no rate is filled in', page.input_value(fields + ' [name=overtime_rate]'), '')
            page.fill(fields + ' [name=overtime_rate]', overtime)
        page.click('button[form=worker-form]')
        page.wait_for_timeout(1500)
        return seen

    print('A new worker, the overtime box not touched')
    for pay, field, rate in (('daily', 'daily_rate', '800'), ('monthly', 'monthly_salary', '15000')):
        name = 'Zz Naya ' + pay
        check('%s: the box starts off' % pay, add(name, pay, field, rate), False)
        check('%s: saved without overtime' % pay, saved(full_name=name), (False, None))
    check('an hour past the shift pays the day, no more',
          ten_hours(full_name='Zz Naya daily'), 800.0)

    print('Switched on')
    add('Zz Khali Rate', 'daily', 'daily_rate', '800', overtime='')
    check('without a rate it is not saved', saved(full_name='Zz Khali Rate'), None)
    for pay, field, rate in (('daily', 'daily_rate', '800'), ('monthly', 'monthly_salary', '15000')):
        name = 'Zz Overtime ' + pay
        add(name, pay, field, rate, overtime='60')
        check('%s: saved at the rate written' % pay, saved(full_name=name), (True, 60.0))
    check('an hour past the shift pays 60 more', ten_hours(full_name='Zz Overtime daily'), 860.0)

    print('Workers who were here before')

    def edit(worker_id):
        page.goto(B + '/edit_worker/%d' % worker_id)
        state = page.evaluate("""() => [document.getElementById('overtime-enabled-toggle').checked,
            document.querySelector('#overtime-settings-fields [name=overtime_rate]').value]""")
        page.fill('[name=phone]', '9811100897')
        page.click('button[form=worker-form]')
        page.wait_for_timeout(1500)
        return state

    check('overtime at 100: shown as it is', edit(PAID), [True, '100.0'])
    check('  and still so after another change', saved(id=PAID), (True, 100.0))
    check('on without a rate: no 100 is put in', edit(UNPRICED), [True, ''])
    check('  the form asks for one instead', page.evaluate(
        "() => [...document.querySelectorAll('#worker-form :invalid')].map(e => e.name)"),
        ['overtime_rate'])
    check('  and nothing is saved', saved(id=UNPRICED), (True, None))
    check('off: stays off', edit(OFF), [False, ''])
    check('  after another change too', saved(id=OFF), (False, None))
    with app.app_context():
        check('  and that change was saved', db.session.get(m.Worker, OFF).phone, '9811100897')
    page.goto(B + '/add_worker')
    page.click('#more-details > summary')
    page.select_option('[name=pay_type]', 'daily')
    page.locator('#overtime-enabled-toggle').scroll_into_view_if_needed()
    if len(sys.argv) > 1:
        page.screenshot(path=sys.argv[1])
    check('nothing runs off the side', page.evaluate('document.documentElement.scrollWidth'), 360)
    browser.close()
server.shutdown()

print()
if fails:
    print('%d FAILED: %s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
