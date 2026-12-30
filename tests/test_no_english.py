"""On a Hindi screen the words are Hindi, the ones in question boxes too.

Fifty-one lines were still English: "daily wage" on every worker, "10 of 10",
"As at", "538m worked", and the questions a script asks - "Deactivate 3
workers?". Read off every screen here, boxes that are hidden until asked for
included, and out of the questions themselves. In English nothing is changed.

Runs on a database of its own, made here and thrown away.
"""
import json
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
import i18n  # noqa: E402
import models as m  # noqa: E402
import terms
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import now_ist, today_ist  # noqa: E402

logging.disable(logging.ERROR)
SHOTS, fails, T = sys.argv[1] if len(sys.argv) > 1 else None, [], today_ist()


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    # Whatever the business wrote itself is in Hindi here, so that any Latin
    # letter left is the application's.
    A = R.create_owner('मालिक', '9811101901', 'नमूना क्रशर', None, 'malik12345').account_id
    here, shut = m.Site(account_id=A, name='खदान'), m.Site(account_id=A, name='पुरानी खदान', status='archived')
    db.session.add_all([here, shut])
    db.session.flush()
    late = m.Project(account_id=A, name='सड़क', site_id=here.id, status='active', deadline=T - timedelta(days=4))
    db.session.add_all([late, m.Project(account_id=A, name='पुल', status='completed'), m.Project(account_id=A, name='नाला', status='archived'),
                        m.ClosureDay(account_id=A, date=T - timedelta(days=2), reason='दीवाली', type='holiday'),
                        m.ClosureDay(account_id=A, date=T + timedelta(days=5), reason='होली', type='holiday', allow_attendance=False)])
    db.session.flush()
    W = []
    for n, (kind, pay) in enumerate((('Full Time', dict(pay_type='monthly', monthly_salary=15000)), ('Daily Wage', dict(pay_type='daily', daily_rate=500, half_day_rate=225)),
                                     ('Contract', dict(pay_type='project', project_rate=40000)), ('Part Time', dict(pay_type='hourly', hourly_rate=70)))):
        w = m.Worker(account_id=A, worker_id='NE%d' % n, full_name='मज़दूर %d' % n, phone='981110055%d' % n, department='Maintenance',
                     position='हेल्पर', employee_type=kind, status='active', join_date=T - timedelta(days=70),
                     start_time=time(9), end_time=time(18), **pay)
        db.session.add(w)
        db.session.flush()
        W.append(w.id)
        for back in range(1, 8):
            day = T - timedelta(days=back)
            db.session.add(m.AttendanceRecord(
                account_id=A, worker_id=w.id, date=day, status=('present', 'absent', 'late', 'leave')[back % 4], late_minutes=20 if back % 4 == 2 else 0,
                check_in_time=datetime.combine(day, time(9, 5)) if back % 4 in (0, 2) else None,
                overtime_minutes=30 if back == 4 else 0,
                check_out_time=datetime.combine(day, time(13 if back == 2 else 17, 30)) if back % 4 in (0, 2) else None))
        db.session.add(m.WorkerTransaction(account_id=A, worker_id=w.id, txn_type='advance', amount=500, date=T))
        # Every kind of line the list of changes can hold.
        for kind, field, old, new, note in (
                ('salary_change', 'Daily Rate', '450.0', '500.0', 'Daily Rate changed'), ('promotion', 'Designation', 'बेलदार', 'हेल्पर', 'Promotion'),
                ('category_change', 'Pay Type', 'hourly', 'daily', 'Pay Type changed'), ('profile_edit', 'Start Time', '08:00:00', '09:00:00', 'Start Time changed'),
                ('attendance_edit', 'check_in', '09:10', '09:00', 'Attendance check_in edited for 2026-12-01'), ('bonus', 'Payment', None, '₹500.00', 'Bonus'),
                ('other', 'Project Delay Penalty', None, 'पुल', 'The penalty is for the days it is late, up to the price of the job.'),
                ('leave_grant', 'Leave Balance', None, '+2 day(s)', 'Manual leave balance adjustment'), ('other', 'Last Day', None, '05 Dec 2026', None)):
            db.session.add(m.WorkerModification(account_id=A, worker_id=w.id, mod_type=kind, field_name=field, old_value=old, new_value=new,
                                                description=note, effective_date=T - timedelta(days=20), created_at=datetime.combine(T, time(8))))
        if n == 1:
            db.session.add(m.WorkerTerms(account_id=A, worker_id=w.id, until=T - timedelta(days=4), created_at=datetime.combine(T, time(9)),
                                         terms=json.dumps(dict(terms.of(w), pay_type='daily', daily_rate=450, start_time='08:00'))))
    # Finished with no day written, and the penalty is above the price: the question at /payroll/late-jobs.
    bridge = m.Project(account_id=A, name='पुलिया', status='completed', deadline=T - timedelta(days=60), penalty_type='percent', penalty_value=5)
    db.session.add(bridge)
    db.session.flush()
    db.session.add_all([
        m.ProjectAssignment(account_id=A, worker_id=W[2], project_id=bridge.id, start_date=T - timedelta(days=70)),
        m.ProjectAssignment(account_id=A, worker_id=W[0], site_id=here.id, project_id=late.id, start_date=T - timedelta(days=30), status='active'),
        m.ProjectAssignment(account_id=A, worker_id=W[0], site_id=shut.id, start_date=T - timedelta(days=60), end_date=T - timedelta(days=31),
                            status='transferred'),
        m.PayrollRecord(account_id=A, worker_id=W[1], month=T.month, year=T.year, total_days=4, present_days=3, gross_pay=100,
                        deductions=0, net_pay=100, status='pending'),
        m.PayrollRecord(account_id=A, worker_id=W[0], month=T.month, year=T.year, total_days=4, present_days=3, gross_pay=15000,
                        deductions=0, net_pay=15000, paid_amount=15000, status='paid')])
    for title, body in (('4 workers — present', 'bulk'), ('Signed in on a new phone', 'मालिक · ' + now_ist().strftime('%d %b, %I:%M %p'))):
        db.session.add(m.Notification(account_id=A, title=title, body=body, category='attendance'))
    for name, phone, role, who in (('munshi', '9811101902', 'attendance', None), ('mazdoor', '9811101903', 'worker', W[0])):
        u = m.User(username=name, email=None if name == 'mazdoor' else 'm@x.test', phone=phone, full_name='मुंशी', role=role, account_id=A, worker_id=who)
        if not u.email:
            u.email = 'z@x.test'
        u.set_password('malik12345')
        db.session.add(u)
    db.session.commit()

from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
exe = os.environ.get('UX_CHROME')
READ = r'''() => { const out = [], walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
    while ((n = walk.nextNode())) if (!n.parentElement.closest('script,style,noscript,template')) out.push(n.textContent);
    document.querySelectorAll('*').forEach((e) => { for (const a of ['placeholder', 'aria-label', 'title', 'alt', 'data-confirm', 'data-ms-confirm',
        'data-ms-noun', 'data-ms-plural']) if (e.hasAttribute(a)) out.push(e.getAttribute(a)); });
    return out.map((t) => t.replace(/\s+/g, ' ').trim()).filter((t) => /[A-Za-z]{2,}/.test(t)); }'''
# Names, marks and things typed as they are; and "English", on the button for it.
KEPT = re.compile(r'\b(SmartWorker|UPI|PDF|QR|IFSC|PAN|GST|CSV|PNG|JPG|WhatsApp|Android|ID|OTP|SMS|IST|AM|PM|English|UTR|Excel|ESI|EPF|PF|OK'
                  r'|Cancel|HDFC\d+|ABCDE1234F|CO001|NE\d\w*|X{4}(-X{4})+|name@[\w.]+|\S+@x\.test|malik\w*|munshi|mazdoor|Chrome|v[\d.]+)\b|%[ns]')


def english(texts):
    return sorted({t[:90] for t in texts if re.search('[A-Za-z]{2,}', KEPT.sub('', t))})


Y, SHUT = (T - timedelta(days=4)).isoformat(), (T + timedelta(days=5)).isoformat()
SCREENS = {
    '9811101901': ['/dashboard', '/workers', '/attendance', '/attendance?date=' + Y, '/scan', '/payroll', '/dues', '/transactions', '/assignments',
                   '/assignments?search=zzz', '/closures', '/settings', '/settings/absence', '/settings/round', '/settings/late-fine', '/settings/departments', '/settings/departments/first', '/profile', '/notifications', '/reminders', '/add_worker',
                   '/worker/%d' % W[0], '/worker/%d' % W[1], '/edit_worker/%d' % W[0], '/worker_attendance/%d' % W[1], '/worker/%d/account' % W[0],
                   '/worker/%d/report' % W[0], '/payroll/slip/%d' % W[0], '/payroll/slip/%d' % W[1], '/payroll/preview', '/payroll/twice', '/payroll/old-rates', '/payroll/half-days', '/payroll/late-jobs',
                   '/payroll/slip/%d' % W[2],
                   '/id_card/%d' % W[0], '/settings/restore', '/account/delete', '/no-such-page'],
    '9811101902': ['/dashboard', '/attendance', '/workers', '/scan', '/settings', '/profile'],
    '9811101903': ['/me', '/me/payslip', '/profile'],
}


def sign_in(browser, who, lang):
    tab = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, service_workers='block',
                              device_scale_factor=2 if SHOTS else 1).new_page()
    tab.goto(BASE + '/login')
    tab.request.post(BASE + '/language/' + lang, form={'csrf_token': tab.evaluate("document.querySelector('meta[name=csrf-token]').content")})
    if who:
        tab.goto(BASE + '/login')
        tab.fill('[name=username]', who)
        tab.fill('[name=password]', 'malik12345')
        tab.keyboard.press('Enter')
        tab.wait_for_url(lambda url: '/login' not in url)
    return tab


with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    print('== every screen, hidden boxes too ==')
    tab = sign_in(browser, None, 'hi')
    for path in ('/login', '/register', '/forgot-password', '/reset-password'):
        tab.goto(BASE + path)
        check('nobody, ' + path, english(tab.evaluate(READ)), [])
    for who, paths in SCREENS.items():
        tab = sign_in(browser, who, 'hi')
        for path in paths:
            tab.goto(BASE + path)
            if 'date=' in path:
                tab.wait_for_timeout(500)
            check('%s, %s' % (who[-1], re.sub(r'\d{4}-.*', '...', path)), english(tab.evaluate(READ)), [])
        if who.endswith('1'):
            owner = tab
    asked = []
    answers = []
    owner.on('dialog', lambda d: (asked.append(d.message), d.accept(answers.pop(0)) if answers and d.type == 'prompt' else d.dismiss()))

    print('\n== choosing several ==')
    for path, scope, press, bar in (('/workers', 'workers', 'deactivate', 'चुना गया: 2 मज़दूर'), ('/transactions', 'transactions', 'cancel', 'चुना गया: 2 लेन-देन'),
                                    ('/closures', 'closures', 'lock', None), ('/payroll', 'payroll', 'paid', None), ('/assignments', 'assignments', 'end', None),
                                    ('/notifications', 'notifications', 'delete', None)):
        owner.goto(BASE + path)
        owner.evaluate('''(s) => { MultiSelect.enter(s); MultiSelect.items(s).slice(0, 2).forEach((e) => { MultiSelect.selected.add(e.getAttribute('data-ms-item'));
            e.classList.add('ms-picked'); }); MultiSelect.refresh(); }''', scope)
        said = owner.locator('.ms-bar:not([hidden])').inner_text()
        check('%s: the bar' % scope, (english([said]), bar is None or bar in said), ([], True))
        asked.clear()
        owner.locator('.ms-bar:not([hidden]) [data-ms-action=%s]' % press).click()
        check('  and its question', (len(asked), english(asked), '%' in ''.join(asked)), (1, [], False))
        if SHOTS and scope == 'workers':
            owner.screenshot(path=os.path.join(SHOTS, 'bar.png'))

    print('\n== from the day ==')
    owner.goto(BASE + '/attendance?date=' + Y)
    owner.wait_for_selector('[data-act=dvAddTxn]')
    asked.clear()

    def last_money():
        with app.app_context():
            t = m.WorkerTransaction.query.execution_options(include_all_tenants=True).order_by(m.WorkerTransaction.id.desc()).first()
            return t.txn_type, t.amount, t.date.isoformat(), t.description
    before = last_money()
    owner.locator('[data-act=dvAddTxn]').click()
    form = owner.locator('#dv-txn')
    names = [o for o in form.locator('#dv-txn-worker option').all_inner_texts()[1:]]
    seen = form.inner_text()
    for name in names:
        seen = seen.replace(name, '')
    check('a small form of its own, in Hindi, asking nothing in a box', (form.is_visible(), len(names) > 1, english([seen]), asked), (True, True, [], []))
    owner.locator('[data-act=dvSaveTxn]').click()
    owner.wait_for_timeout(300)
    check('  with nobody chosen nothing is saved', (last_money() == before, form.is_visible()), (True, True))
    owner.select_option('#dv-txn-worker', index=1)
    owner.select_option('#dv-txn-type', 'bonus')
    owner.fill('#dv-txn-amount', '250')
    if SHOTS:
        owner.screenshot(path=os.path.join(SHOTS, 'din_form.png'))
    owner.locator('[data-act=dvSaveTxn]').click()
    owner.wait_for_timeout(700)
    check('  filled in, it is saved on that day, with no English note', last_money(), ('bonus', 250.0, Y, None))
    check('  the form is gone and the day shows it', (form.is_visible(), i18n.translate('Bonus', 'hi') in owner.inner_text('#day-panel-body')), (False, True))
    owner.locator('[data-act=dvAddClosure]').click()
    form = owner.locator('#dv-closed')
    check('why it was shut, half or whole, may they be marked', (form.is_visible(), english([form.inner_text()]), asked), (True, [], []))
    owner.fill('#dv-closed-reason', 'मरम्मत')
    owner.locator('[data-act=dvSaveClosure]').click()
    owner.wait_for_timeout(500)
    banner = owner.locator('#day-panel-body .dv-banner').first.inner_text()
    check('  and the day says so, in Hindi', ('मरम्मत' in banner, english([banner])), (True, []))
    with app.app_context():
        shut = m.ClosureDay.query.execution_options(include_all_tenants=True).filter_by(reason='मरम्मत').all()
        check('  one company closure, attendance allowed', [(c.date.isoformat(), c.scope, c.half_day, c.allow_attendance) for c in shut],
              [(Y, 'company', False, True)])

    print('\n== the department button ==')
    for lang, width in (('hi', 360), ('hi', 320), ('en', 360), ('en', 320)):
        tab = owner if lang == 'hi' else sign_in(browser, '9811101901', 'en')
        tab.set_viewport_size({'width': width, 'height': 740})
        tab.goto(BASE + '/settings')
        tab.locator('[data-tab=departments]').click()
        add = tab.locator('#section-departments form[action$="department/save"] button')
        inside = add.evaluate('(b) => b.getBoundingClientRect().right <= b.closest(".rounded-3xl").getBoundingClientRect().right - 12')
        check('%s, %d wide: inside its card' % (lang, width), (inside, add.bounding_box()['height'] >= 44), (True, True))
        if SHOTS and lang == 'hi' and width == 360:
            tab.wait_for_timeout(300)
            tab.screenshot(path=os.path.join(SHOTS, 'vibhag.png'))

    print('\n== in English, as it was ==')
    tab = sign_in(browser, '9811101901', 'en')
    tab.goto(BASE + '/dues')
    text = re.sub(r'\s+', ' ', tab.inner_text('body'))
    # Not the fourth: the penalty of their job is above its price.
    check('the wages owed', ('As at ' in text, '3 of 4 workers waiting' in text), (True, True))
    tab.goto(BASE + '/workers')
    tab.evaluate("() => { MultiSelect.enter('workers'); MultiSelect.selectAll(); }")
    said = tab.locator('.ms-bar:not([hidden])').inner_text()
    check('the bar', ('4 workers selected' in said, 'Clear all' in said), (True, True))
    browser.close()
server.shutdown()

print('\n== what the server says ==')
for text in ('Please fill in the name, phone.', 'Attendance unlocked for this closed day.'):
    check(text, english([i18n.translate_flash(text, 'hi')]), [])
for note in ('Pro-rata minute-based daily wage applied for 3 day(s) after grace window.',
             'Half-day rate applied for 2 day(s) (half-shift + 20 min grace window).'):
    check(note[:40], english([i18n.translate_note(note, 'hi')]), [])

print()
if fails:
    print('%d FAILED: %s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
