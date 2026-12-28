"""What a hand does all day: marking, paying, filling in a form, on a slow line.

  * "Paid" on a man far down the list came back at the top of the list.
  * The first payslip opened after the app was started had no PDF and nothing to
    share: its script ran before the PDF maker was there.
  * On a weak line nothing on the screen changed for eight seconds, so it was
    pressed again, or given up.
  * Why something was refused was on the screen for three to five seconds,
    whatever its length.
  * "All absent" took those who had already been marked present with it, times
    and all, and "close shifts" asked nothing.
  * The form of a worker had its Save at the top only, out of sight at its end,
    and its figures said 15000.0.
  * The owner's view of an account asked him to confirm that he had received
    the money, a balance below nothing was a minus sign, a payment of somebody
    who has left could not be put right, and a wage was worked out for the
    reminders after every single entry.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
import threading
import time as clock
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
from flask import request  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
fails = []
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
T = R.today_ist()
OWNER, WORKER = '9811102601', '9811102602'
# It is always twenty to twelve here. After six "Present" writes the whole day
# with going home in it, and then there is nobody at work to be asked about.
R.now_ist = lambda: datetime.combine(T, time(11, 40))
WAIT = {'s': 0, 'on': ''}


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


@app.before_request
def _a_weak_line():
    if WAIT['s'] and WAIT['on'] in request.path:
        clock.sleep(WAIT['s'])


ID = {}
with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    joined = T - timedelta(days=20)
    for n in range(36):
        more = {33: dict(full_name='Zz Mahina', pay_type='monthly', daily_rate=None, monthly_salary=15000, leave_deduction_per_day=500),
                34: dict(full_name='Zz Gaya', status='inactive', left_on=T - timedelta(days=2)), 35: dict(full_name='Zz Zyada')}.get(n, {})
        w = m.Worker(**dict(dict(account_id=ACC, worker_id='EH%02d' % n, full_name='Zz Mazdoor %02d' % n, phone='98117000%02d' % n, department='Crushing',
                                 position='Helper', employee_type='Daily Wage', status='active', join_date=joined, pay_type='daily', daily_rate=500,
                                 half_day_rate=250, start_time=time(9), end_time=time(18), overtime_enabled=False, no_work_no_pay=True), **more))
        db.session.add(w)
        db.session.flush()
        ID[n] = w.id
        for d in range(1, 6):
            day = T - timedelta(days=d + 2)
            db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=w.id, date=day, status='present', check_in_time=datetime.combine(day, time(9)),
                                              check_out_time=datetime.combine(day, time(18))))
    db.session.add(m.WorkerTransaction(account_id=ACC, worker_id=ID[35], txn_type='advance', amount=9000, date=T - timedelta(days=1)))
    db.session.add(m.WorkerTransaction(account_id=ACC, worker_id=ID[34], txn_type='advance', amount=700, date=T))
    db.session.add(m.WorkerTransaction(account_id=ACC, worker_id=ID[0], txn_type='advance', amount=400, date=T))
    u = m.User(username=WORKER, email='w@x.test', phone=WORKER, full_name='Zz Mazdoor 00', role='worker', account_id=ACC, worker_id=ID[0])
    u.set_password('malik12345')
    db.session.add(u)
    db.session.commit()


def day_of(n):
    with app.app_context():
        r = m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=ID[n], date=T).first()
        return r and r.status


server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://127.0.0.1:%d' % server.server_port
exe = os.environ.get('UX_CHROME')
with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    wrong = []

    def phone(who, lang='en'):
        c = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, service_workers='block',
                                device_scale_factor=2 if SHOTS else 1)
        tab = c.new_page()
        tab.set_default_timeout(8000)
        tab.asked, tab.answer = [], True
        tab.on('dialog', lambda d: (tab.asked.append(d.message), d.accept() if tab.answer else d.dismiss()))
        tab.on('pageerror', lambda e: wrong.append(str(e)[:200]))
        tab.goto(BASE + '/login')
        tab.request.post(BASE + '/language/' + lang, form={'csrf_token': tab.evaluate("document.querySelector('meta[name=csrf-token]').content")})
        tab.goto(BASE + '/login')
        tab.fill('[name=username]', who)
        tab.fill('[name=password]', 'malik12345')
        tab.keyboard.press('Enter')
        tab.wait_for_url(lambda url: '/login' not in url)
        return tab

    def shot(tab, name):
        if SHOTS:
            tab.screenshot(path=os.path.join(SHOTS, name + '.png'))

    tab = phone(OWNER)
    print('== paying, far down a list ==')
    tab.goto(BASE + '/payroll')
    tab.locator('form[action$="/payroll/save"] button').first.tap()
    tab.wait_for_timeout(900)
    button = tab.locator('form[action*=toggle_paid] button').nth(20)
    button.scroll_into_view_if_needed()
    tab.wait_for_timeout(200)
    card = "(id) => Math.round(document.querySelector('[data-ms-item=\"' + id + '\"]').getBoundingClientRect().top)"
    who = button.evaluate("b => b.closest('[data-ms-item]').dataset.msItem")
    was, scrolled = tab.evaluate(card, who), tab.evaluate('scrollY')
    button.tap()
    tab.wait_for_timeout(1200)
    check('the same man is where he was, and is paid', (abs(tab.evaluate(card, who) - was) < 3, scrolled > 1500, tab.locator(
        '[data-ms-item="%s"]' % who).inner_text().count('Paid') > 0), (True, True, True))

    print('\n== the first payslip after the app is opened ==')
    tab.goto(BASE + '/payroll')
    tab.locator('a[href*="/payroll/slip/"]').first.evaluate('e => e.click()')
    tab.wait_for_url('**/payroll/slip/**')
    tab.wait_for_timeout(300)
    try:
        with tab.expect_download(timeout=20000) as got:
            tab.evaluate('downloadPDF()')
        made = got.value.suggested_filename
    except Exception as why:
        made = 'no file: %s' % str(why)[:60]
    check('opened by a tap, not as a page of its own, it makes its PDF', made.endswith('.pdf'), True)
    tab.goto(BASE + '/payroll')

    print('\n== a weak line ==')
    WAIT.update(s=2.5, on='toggle_paid')
    button = tab.locator('form[action*=toggle_paid] button').nth(22)
    button.scroll_into_view_if_needed()
    button.tap()
    tab.wait_for_timeout(700)
    check('the button pressed shows at once that it was heard', button.get_attribute('aria-busy'), 'true')
    tab.wait_for_timeout(1000)
    check('and soon it is said in words', tab.locator('.wait-pill').all_inner_texts(), ['Saving…'])
    shot(tab, 'dheemi_line')
    tab.wait_for_timeout(2200)
    check('gone when it is done', (tab.locator('.wait-pill').count(), tab.locator('[aria-busy=true]').count()), (0, 0))
    WAIT.update(s=3, on='/closures')
    tab.evaluate("NativeShell.visit('/closures')")
    tab.wait_for_timeout(500)
    tab.evaluate("NativeShell.visit('/workers')")
    tab.wait_for_timeout(1500)
    here = tab.evaluate('location.pathname')
    tab.wait_for_timeout(2500)
    check('a second screen asked for meanwhile is the one that opens, and stays', (here, tab.evaluate('location.pathname')), ('/workers', '/workers'))
    WAIT.update(s=0)

    print('\n== the two buttons for everybody ==')
    WAIT.update(s=2, on='mark_attendance')
    tab.goto(BASE + '/attendance')
    pill = tab.locator('.ep-row[data-worker="%d"] [data-status=present]' % ID[6])
    pill.scroll_into_view_if_needed()
    pill.tap()
    tab.wait_for_timeout(400)
    lit = "(b) => getComputedStyle(b).opacity"
    check('one man, on a weak line: the mark that was pressed stays lit, the others dim', (pill.evaluate(lit), tab.locator(
        '.ep-row[data-worker="%d"] [data-status=absent]' % ID[6]).evaluate(lit)), ('1', '0.4'))
    tab.wait_for_timeout(2600)
    WAIT.update(s=0)
    with app.app_context():
        m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=ID[6], date=T).delete()
        db.session.commit()
    tab.goto(BASE + '/attendance')
    mark = "([id, s]) => document.querySelector(`.ep-row[data-worker='${id}'] [data-status=${s}]`).click()"
    tab.evaluate(mark, [ID[0], 'present'])
    tab.wait_for_timeout(500)
    tab.evaluate(mark, [ID[1], 'leave'])
    tab.wait_for_timeout(500)
    came = day_of(0)
    tab.asked.clear()
    tab.answer = False
    tab.locator('[data-act=bulkAction][data-act-args*=absent]').tap()
    tab.wait_for_timeout(400)
    check('it says how many, and that the marked stay', tab.asked, ['Mark the 33 not marked yet as absent? Whoever is marked already stays as they are.'])
    check('  no: nobody is marked', day_of(5), None)
    tab.answer = True
    tab.locator('[data-act=bulkAction][data-act-args*=absent]').tap()
    tab.wait_for_timeout(1500)
    check('  yes: the rest are absent, he who came and he who is on leave are not', (day_of(0), day_of(1), day_of(5)), (came, 'leave', 'absent'))
    tab.asked.clear()
    tab.locator('[data-act=bulkAction][data-act-args*=present]').tap()
    tab.wait_for_timeout(500)
    check('with nobody left it says so and asks nothing', (tab.asked, 'Everybody is marked already' in tab.inner_text('#ep-toasts')), ([], True))
    tab.answer = False
    tab.locator('[data-act=bulkAction][data-act-args*=close]').tap()
    tab.wait_for_timeout(300)
    check('"all gone home" asks first, with the number', tab.asked, ['At work now: 1. Has everybody gone home? The time now will be written.'])
    tab.answer = True

    print('\n== a screen kept open is renewed, the small forms of a day do not stop it ==')
    tab.goto(BASE + '/attendance')
    tab.wait_for_timeout(500)
    with app.app_context():
        db.session.get(m.Worker, ID[2], execution_options={'include_all_tenants': True}).full_name = 'Zz Naya Naam'
        db.session.commit()
    tab.evaluate('refreshScreen()')
    tab.wait_for_timeout(1500)
    check('the new name is there', 'Zz Naya Naam' in tab.inner_text('main'))

    print('\n== the form of a worker ==')
    tab.goto(BASE + '/edit_worker/%d' % ID[33])
    boxes = {n: tab.input_value('[name=%s]' % n) for n in ('monthly_salary', 'leave_deduction')}
    check('figures as a person writes them', boxes, {'monthly_salary': '15000', 'leave_deduction': '500'})
    tab.evaluate('window.scrollTo(0, 99999)')
    tab.wait_for_timeout(200)
    save = tab.locator('#save-worker')
    seen = save.evaluate("b => { const r = b.getBoundingClientRect(); return r.top > 0 && r.bottom < innerHeight && r.width > 250 && r.height >= 44; }")
    check('at the end of it there is a Save', seen)
    shot(tab, 'form_ke_neeche')
    save.tap()
    tab.wait_for_url(lambda u: '/edit_worker' not in u)
    with app.app_context():
        w = db.session.get(m.Worker, ID[33], execution_options={'include_all_tenants': True})
        kept = (w.monthly_salary, w.leave_deduction_per_day, m.WorkerTerms.query.execution_options(include_all_tenants=True).filter_by(worker_id=w.id).count())
    check('saved untouched, not a figure moved and no change was written', kept, (15000.0, 500.0, 0))

    print('\n== the account, to the owner and to the man ==')
    tab.goto(BASE + '/worker/%d/account' % ID[0])
    body = tab.inner_text('main')
    check('the owner writes that he handed it over', ('Write: handed over in person' in body, 'Confirm I received this' in body), (True, False))
    tab.goto(BASE + '/worker/%d/account' % ID[35])
    head = tab.inner_text('header')
    check('more taken than earned is said in words', ('TOOK MORE THAN EARNED' in head.upper(), 'STILL OWED' in head.upper(), '−₹' in head.split('\n')[-1]), (True, False, False))
    man = phone(WORKER)
    man.goto(BASE + '/me')
    check('his own first screen says what is still his, in all', re.search(r'Still owed, all months\s+₹[\d,]+', man.inner_text('main')) is not None)
    shot(man, 'mazdoor_ki_screen')
    man.goto(BASE + '/worker/%d/account' % ID[0])
    check('he is asked whether he received it', 'Confirm I received this' in man.inner_text('main'))
    man.locator('a:has-text("Open payslip")').first.tap()
    man.wait_for_timeout(800)
    check('and his payslip opens', (man.evaluate('location.pathname'), 'Zz Mazdoor 00' in man.inner_text('body')), ('/me/payslip', True))

    print('\n== who has taken more than he earned ==')
    tab.goto(BASE + '/dues')
    tab.locator('[data-act-target=took-more]').tap()
    tab.wait_for_timeout(700)
    check('the strip at the top leads down to their names', tab.evaluate(
        "(() => { const r = document.getElementById('took-more').getBoundingClientRect(); return r.top < innerHeight && r.bottom > 0; })()"))
    check('  and the name is there', 'Zz Zyada' in tab.inner_text('#took-more'))

    print('\n== money of somebody who has left ==')
    tab.goto(BASE + '/transactions')
    tab.locator('[data-ms-label="Zz Gaya"] [aria-label=Edit]').first.tap()
    check('his entry opens with his name in it', tab.evaluate("document.querySelector('#txn-worker').selectedOptions[0].textContent.trim()"), 'Zz Gaya (EH34) · Has left')
    with app.app_context():
        for n in range(130):
            db.session.add(m.WorkerTransaction(account_id=ACC, worker_id=ID[3], txn_type='advance', amount=1, date=T))
        db.session.commit()
    tab.goto(BASE + '/transactions')
    first = (tab.locator('[data-ms-item]').count(), tab.locator('main nav').inner_text().replace('\n', ' '))
    tab.locator('main nav a').tap()
    tab.wait_for_timeout(900)
    second = tab.locator('[data-ms-item]').count()
    with app.app_context():
        all_ = m.WorkerTransaction.query.execution_options(include_all_tenants=True).filter(m.WorkerTransaction.date >= T.replace(day=1)).count()
    check('a long month comes a hundred at a time, and nothing is missing', (first[0], '1–100 / %d' % all_ in first[1], second), (100, True, all_ - 100))

    print('\n== small things ==')
    tab.goto(BASE + '/id_card/%d' % ID[0])
    check('the card screen makes nothing up about the QR code', re.findall(r'\d+%', tab.inner_text('main')), [])
    tab.goto(BASE + '/payroll/slip/%d' % ID[33])
    check('a payslip has no 500.0000 and no 2.0', re.findall(r'\d\.\d{3,}|(?<![\d.])\d+\.0(?!\d)', tab.inner_text('main')), [])

    print('\n== a message stays as long as it takes to read ==')
    tab = phone(OWNER, 'hi')
    tab.clock.install()

    def message(path, **form):
        """Sends it, and the next screen has what the server said."""
        form['csrf_token'] = tab.evaluate("document.querySelector('meta[name=csrf-token]').content")
        tab.request.post(BASE + path, form=form, max_redirects=0)
        tab.goto(BASE + '/transactions')
        return len(tab.locator('#flash-messages .alert').inner_text().split())

    def there(ms):
        tab.clock.run_for(ms)
        return tab.locator('#flash-messages .alert').count()

    words = message('/settings/restore', action='load')
    check('why something was refused: still there after eight seconds, and then it goes', (words > 8, there(8000), there(words * 900 - 7000)), (True, 1, 0))
    message('/settings/restore', action='load')
    tab.locator('#flash-messages .alert span').tap()
    check('  a tap anywhere on it closes it', there(0), 0)
    message('/transactions/save', worker_id=ID[3], txn_type='advance', amount='100', date=T.isoformat())
    check('"saved" goes after five, as it always did', (there(4500), there(1500)), (1, 0))
    check('no script failed anywhere', wrong, [])

    print('\n== the reminders, in the app ==')
    c = browser.new_context(service_workers='block')
    app_page = c.new_page()
    asked = []

    def answer(route):
        url = route.request.url
        if '/api/reminders' in url:
            asked.append('fresh=1' in url)
            route.fulfill(json={'success': True, 'user': '7', 'on_phone': {'title': '%n', 'body': '%n', 'back': '', 'open': ''}, 'test': None})
        elif url.endswith('/save'):
            route.fulfill(json={'success': True})
        else:
            route.fulfill(content_type='text/html', body='''<div id="offline-indicator" data-user="7"></div><script>
                window.calls = []; window.cordova = {exec: (ok, no, s, a) => { calls.push(a); ok(a === 'remindState' ? {allowed: true} : null); }};
                localStorage.setItem('remind-on-7', '1'); window.entriesHere = async () => ({waiting: []});</script><script>'''
                          + open(os.path.join(ROOT, 'static/js/reminders.js'), encoding='utf-8').read() + '</script>')
    app_page.route('**/*', answer)
    app_page.clock.install()
    app_page.goto('http://x.test/')
    app_page.evaluate("document.dispatchEvent(new Event('deviceready'))")
    app_page.clock.run_for(2000)
    app_page.wait_for_timeout(150)
    asked.clear()
    app_page.evaluate('calls.length = 0')
    for _ in range(6):
        app_page.evaluate("fetch('/save', {method: 'POST'}).then(() => 1)")
        app_page.clock.run_for(3000)
        app_page.wait_for_timeout(40)
    check('while entries are being made the server is not asked', asked, [])
    check('  but what waits on this phone is told at once', app_page.evaluate("calls.filter((c) => c === 'remindWaiting').length") >= 6)
    app_page.clock.run_for(41000)
    app_page.wait_for_timeout(150)
    check('afterwards once, for a fresh answer', asked, [True])
    asked.clear()
    app_page.evaluate("fetch('/save', {method: 'POST'}).then(() => 1)")
    app_page.clock.run_for(500)
    app_page.wait_for_timeout(40)
    app_page.evaluate("document.dispatchEvent(new Event('pause'))")
    app_page.wait_for_timeout(150)
    app_page.clock.run_for(60000)
    app_page.wait_for_timeout(100)
    check('and when the app is left at once, not later as well', asked, [True])
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
