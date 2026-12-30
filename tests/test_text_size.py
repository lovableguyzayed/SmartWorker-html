"""Nothing on the screen is smaller than 14px, and two fingers make it bigger.

Two thirds of the words were under 14px, some under 10, and the page forbade
zooming. Read here off every screen, for the owner, the munshi and a worker,
with the boxes that are hidden until they are asked for. What goes on paper
(a print, the saved PDF, the ID card) keeps its sizes: it has a page to fill.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
import threading
from datetime import datetime, time, timedelta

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
fails, T = [], today_ist()


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    A = R.create_owner('Zz Malik', '9811101801', 'Zz Crusher', None, 'malik12345').account_id
    site = m.Site(account_id=A, name='Khadan')
    db.session.add_all([site, m.ClosureDay(account_id=A, date=T - timedelta(days=2), reason='Diwali', type='holiday')])
    for n, pay in enumerate((dict(pay_type='monthly', monthly_salary=15000), dict(pay_type='daily', daily_rate=500, half_day_rate=225))):
        w = m.Worker(account_id=A, worker_id='TS%d' % n, full_name='Zz Mazdoor %d' % n, phone='981110055%d' % n, department='Crushing',
                     position='Helper', employee_type='Full Time', status='active', join_date=T - timedelta(days=70), **pay)
        db.session.add(w)
        db.session.flush()
        W = w.id if not n else W
        for back in range(1, 5):
            day = T - timedelta(days=back)
            db.session.add(m.AttendanceRecord(account_id=A, worker_id=w.id, date=day, status='absent' if back == 3 else 'present',
                                              check_in_time=datetime.combine(day, time(9)), check_out_time=datetime.combine(day, time(18))))
        db.session.add(m.WorkerTransaction(account_id=A, worker_id=w.id, txn_type='advance', amount=500, date=T))
    # The question at /payroll/late-jobs.
    late = m.Project(account_id=A, name='Zz Deewar', status='completed', deadline=T - timedelta(days=60), penalty_type='fixed', penalty_value=1000)
    mistri = m.Worker(account_id=A, worker_id='TS9', full_name='Zz Mistri', phone='9811100559', department='Civil', position='Mistri', employee_type='Contract', status='active',
                      join_date=T - timedelta(days=70), pay_type='project', project_rate=20000)
    db.session.add_all([late, mistri])
    db.session.flush()
    db.session.add_all([
        m.ProjectAssignment(account_id=A, worker_id=mistri.id, project_id=late.id, start_date=T - timedelta(days=70)),
        m.ProjectAssignment(account_id=A, worker_id=W, site_id=site.id, start_date=T - timedelta(days=30), status='active'),
        m.WorkerModification(account_id=A, worker_id=W, mod_type='salary_change', field_name='Monthly Salary', old_value='1', new_value='2'),
        m.WorkerModification(account_id=A, worker_id=w.id, mod_type='salary_change', field_name='Daily Rate', old_value='450.0', new_value='500.0'),
        m.PayrollRecord(account_id=A, worker_id=W, month=T.month, year=T.year, total_days=4, present_days=3, gross_pay=15000,
                        deductions=500, net_pay=14500, status='pending')])
    for name, phone, role, who in (('munshi', '9811101802', 'attendance', None), ('mazdoor', '9811101803', 'worker', W)):
        u = m.User(username=name, email=name + '@x.test', phone=phone, full_name='Zz ' + name, role=role, account_id=A, worker_id=who)
        u.set_password('malik12345')
        db.session.add(u)
    db.session.commit()

from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
exe = os.environ.get('UX_CHROME')
# Hidden ones too: a size is known before a box is opened. The tab names and
# the card that is printed are the exceptions; what is only on paper is not
# read off a phone.
SMALL = """() => [...document.querySelectorAll('body *')].filter((e) => !['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE'].includes(e.tagName)
    && [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())
    && !e.closest('.app-nav-label, #employee-id-card, .print-running-header, #pdf-chrome-src, svg')
    && parseFloat(getComputedStyle(e).fontSize) < 13.9)
    .map((e) => getComputedStyle(e).fontSize + ' ' + e.className + ' ' + e.textContent.trim().slice(0, 30))"""
SCREENS = {
    '9811101801': ['/dashboard', '/workers', '/attendance', '/attendance?date=%s' % (T - timedelta(days=1)), '/scan', '/payroll', '/dues',
                   '/transactions', '/assignments', '/closures', '/settings', '/settings/absence', '/settings/round', '/settings/late-fine', '/settings/departments', '/settings/departments/first', '/profile', '/notifications', '/reminders',
                   '/add_worker', '/worker/%d' % W, '/edit_worker/%d' % W, '/worker_attendance/%d' % W, '/worker/%d/account' % W,
                   '/worker/%d/report' % W, '/payroll/slip/%d' % W, '/payroll/preview', '/payroll/twice', '/payroll/half-days', '/payroll/late-jobs', '/id_card/%d' % W, '/no-such-page'],
    '9811101802': ['/dashboard', '/attendance', '/scan', '/workers', '/profile', '/notifications'],
    '9811101803': ['/me', '/me/payslip', '/profile', '/notifications'],
}

with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))

    def phone():
        return browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, service_workers='block').new_page()

    tab = phone()
    for path in ('/', '/login', '/register', '/forgot-password', '/privacy'):
        tab.goto(BASE + path)
        check('nobody, ' + path, tab.evaluate(SMALL), [])
    for who, paths in SCREENS.items():
        tab = phone()
        tab.goto(BASE + '/login')
        tab.fill('[name=username]', who)
        tab.fill('[name=password]', 'malik12345')
        tab.keyboard.press('Enter')
        tab.wait_for_url(lambda url: '/login' not in url)
        for path in paths:
            tab.goto(BASE + path)
            check('%s, %s' % (who[-1], re.sub(r'\d{4}-.*', '...', path)), (tab.evaluate(SMALL), tab.evaluate(
                'document.documentElement.scrollWidth <= innerWidth')), ([], True))
        if who.endswith('1'):
            owner = tab

    print('\n== two fingers ==')
    owner.goto(BASE + '/payroll')
    owner.wait_for_timeout(300)
    owner.context.new_cdp_session(owner).send('Input.synthesizePinchGesture', {'x': 180, 'y': 300, 'scaleFactor': 2})
    check('the page grows', owner.evaluate('visualViewport.scale') > 1.5)

    print('\n== paper ==')
    size = "(s) => { const e = document.querySelector(s); return e && getComputedStyle(e).fontSize; }"
    slip, report = '#payroll-slip-content .text-xs', '.report-page .report-table'
    owner.goto(BASE + '/payroll/slip/%d' % W)
    check('the payslip on the screen', owner.evaluate(size, slip), '14px')
    owner.evaluate("document.getElementById('payroll-slip-content').classList.add('pdf-capturing')")
    check('  in the saved PDF as it was', owner.evaluate(size, slip), '12px')
    check('  its calendar too', owner.evaluate(size, '#payroll-slip-content .cal-cell:not(.header)'), '11.52px')
    owner.reload()
    owner.emulate_media(media='print')
    check('  printed as it was', owner.evaluate(size, slip), '12px')
    owner.emulate_media(media='screen')
    owner.goto(BASE + '/worker/%d/report' % W)
    owner.emulate_media(media='print')
    check('the report, printed as it was', owner.evaluate(size, report), '11.2px')
    owner.emulate_media(media='screen')
    check('  on the screen', owner.evaluate(size, report), '14px')
    owner.goto(BASE + '/id_card/%d' % W)
    check('the ID card as it was', owner.evaluate(size, '#employee-id-card .text-xs'), '12px')
    browser.close()
server.shutdown()

print()
if fails:
    print('%d FAILED: %s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
