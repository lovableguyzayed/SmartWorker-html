"""What is waiting on the phone is in the lists and the totals, and says so.

An advance given with no signal was in the list behind the bar and nowhere
else. Transactions did not have it and the account still owed the whole sum,
so it was given, or typed, again.

Runs on a database of its own, made here and thrown away.
"""
import os
import random
import sys
import tempfile
import threading
import time
from datetime import timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import money  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import now_ist, today_ist  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, PASSWORD, TODAY = '9811101201', 'malik12345', today_ist()
WAITS, REACHED = 'On this phone, waiting to upload', 'On the server now'
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-60s %s' % (label, repr(got)[:30]))
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, PASSWORD).account_id
    W = []
    for n in range(5):
        w = m.Worker(account_id=ACC, worker_id='ZZ%d' % n, full_name='Zz M%d' % n,
                     phone='900000000%d' % n, department='Z', position='Z', pay_type='daily',
                     daily_rate=500, status='active', employee_type='Daily Wage',
                     overtime_enabled=False, join_date=TODAY)
        db.session.add(w)
        db.session.flush()
        W.append(w.id)
    # M0 worked today: 500 is his. M4 came too. M3 is absent.
    for n, status in ((0, 'present'), (4, 'present'), (3, 'absent')):
        db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=W[n], date=TODAY, status=status,
                                          check_in_time=now_ist() if status == 'present' else None))
    db.session.commit()

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://127.0.0.1:%d' % server.server_port
EXE = os.environ.get('UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
POST = """([path, fields]) => fetch(path, {method: 'POST',
    headers: {'Content-Type': 'application/x-www-form-urlencoded'},
    body: new URLSearchParams(fields).toString()}).then((r) => r.json())"""

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=EXE, args=['--no-sandbox'])
    ctx = br.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True)
    ctx.set_default_timeout(8000)
    pg = ctx.new_page()
    errors = []
    pg.on('pageerror', lambda e: errors.append(str(e)[:150]))
    pg.on('dialog', lambda d: d.accept())

    def until(found, seconds=8):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if found():
                    return True
            except Exception:
                pass
            pg.wait_for_timeout(50)
        return False

    def pay(n, kind, amount, **more):
        return pg.evaluate(POST, ['/api/worker_transaction', dict(
            {'worker_id': str(W[n]), 'txn_type': kind, 'amount': str(amount),
             'date': TODAY.isoformat()}, **more)])

    def mark(n, status):
        return pg.evaluate(POST, ['/api/mark_attendance', {
            'worker_id': str(W[n]), 'status': status, 'date': TODAY.isoformat(), 'marked_via': 'manual'}])

    def go(path):
        pg.goto(B + path)
        pg.wait_for_timeout(250)

    def tiles():
        return [pg.inner_text('[data-wait-sum=%s]' % k) for k in ('earning', 'deduction', 'settlement')]

    def home():
        left = pg.locator('#left-to-mark')
        return (pg.inner_text('[data-count=came]'), pg.inner_text('[data-rate-of]'),
                pg.inner_text('[data-count=away]'),
                left.inner_text().split()[-1] if left.is_visible() else None)

    def day():
        return [pg.inner_text('#ep-stat-' + k) for k in ('present', 'late', 'absent', 'unmarked', 'open')]

    pg.goto(B + '/login')
    pg.fill('input[name=username]', OWNER)
    pg.fill('input[name=password]', PASSWORD)
    pg.click('#signin-form button[type=submit]')
    pg.wait_for_url(lambda u: '/login' not in u)
    pg.wait_for_function('() => navigator.serviceWorker.controller')
    for path in ('/worker/%d/account' % W[0], '/worker/%d' % W[0], '/dues', '/payroll', '/scan',
                 '/transactions', '/attendance', '/dashboard'):
        go(path)

    print('== money is written the way the server writes it ==')
    sums = [0, 7, 999.5, 1000, 195438, 1234567.05, -1100, -0.004, 12.345] + [
        round(random.uniform(-3e6, 3e6), 2) for _ in range(40)]
    pg.evaluate("""(sums) => { document.body.insertAdjacentHTML('beforeend', sums.map((n, i) =>
        `<i class="zz" data-owed="z${i}" data-base="${n}"></i>`).join('')); }""", sums)
    pg.evaluate('() => paintWaiting()')
    pg.wait_for_timeout(200)
    wrong = [(n, a) for n, a in zip(sums, pg.locator('.zz').all_inner_texts()) if a != money.money(n)]
    check('fifty amounts', [w for w in wrong if w[0] != 12.345], [])
    pg.evaluate("() => document.querySelectorAll('.zz').forEach((e) => e.remove())")

    print('\n== an advance with no signal ==')
    ctx.set_offline(True)
    go('/transactions')
    check('before: nothing', tiles(), ['₹0', '₹0', '₹0'])
    pay(0, 'advance', 300, description='dawai')
    pay(0, 'wage_payment', 50)
    pay(1, 'bonus', 100.5)
    pg.wait_for_selector('#txn-waiting button')
    rows = pg.locator('#txn-waiting button').all_inner_texts()
    check('all three are in the list, newest first', [('₹100.50' in rows[0]), ('₹50' in rows[1]),
          ('₹300' in rows[2])], [True] * 3)
    check('with the name, the note, and that the server does not have it',
          [x in rows[2] for x in ('Zz M0', 'dawai', WAITS)], [True] * 3)
    check('they are in the totals', tiles(), ['₹101', '₹300', '₹50'])
    check('"no transactions" is not said over them', pg.locator('#txn-empty').is_visible(), False)
    if os.environ.get('SHOT'):
        pg.screenshot(path=os.environ['SHOT'] + '-txn.png')
    go('/worker/%d/account' % W[0])
    check('his account owes him that much less', pg.inner_text('[data-owed]'), '₹150')
    check('and says why', '₹300' in pg.inner_text('[data-owed-note]') and WAITS in pg.inner_text(
        '[data-owed-note]'), True)
    go('/dues')
    check('so does the list of dues, and its total', (pg.inner_text('[data-owed="%d"]' % W[0]),
          pg.inner_text('[data-owed-total]')), ('₹150', '₹650'))
    for path in ('/payroll', '/worker/%d' % W[0]):
        go(path)
        check('%s says what it does not have' % path.split('/')[1], pg.inner_text('#not-in-figures').split('.')[0],
              'Entries still on this phone: %d' % (3 if path == '/payroll' else 2))

    print('\n== attendance with no signal ==')
    go('/dashboard')
    check('Home before', home(), ('2', '40%', '1', '2'))
    go('/attendance')
    check('Attendance before', day(), ['2', '0', '1', '2', '2'])
    row = pg.locator('.ep-row[data-worker="%d"]' % W[1])
    row.locator('[data-status=present]').tap()
    check('the button stays pressed, and the row says it waits', until(lambda: row.locator(
        '.ep-pill-on').get_attribute('data-status') == 'present' and WAITS in row.inner_text()), True)
    mark(2, 'late')
    mark(0, 'gone')
    check('the counts follow', until(lambda: day() == ['3', '1', '1', '0', '3']) or day(), True)
    go('/scan')
    check('on the scanner as well', [pg.inner_text('#stat-' + k) for k in
          ('present', 'late', 'absent', 'open')], ['3', '1', '1', '3'])
    go('/dashboard')
    check('and on Home, with nobody left to mark', home(), ('4', '80%', '1', None))

    print('\n== one is taken off again ==')
    go('/attendance')
    pg.evaluate('() => showEntries()')
    pg.wait_for_selector('#entries-list >> text=Zz M1')
    box = pg.locator('#entries-list > div', has_text='Zz M1').filter(has_text='Present')
    box.locator('[data-act=removeEntry]').tap()
    check('the row and the counts go back', until(lambda: (day(), row.locator('.ep-pill-on').count(),
          WAITS in row.inner_text()) == (['2', '1', '1', '1', '2'], 0, False)) or day(), True)
    pg.evaluate('() => closeEntries()')

    print('\n== the signal is back ==')
    go('/transactions')
    ctx.set_offline(False)
    pg.evaluate("() => { window.dispatchEvent(new Event('online')); }")
    check('the list becomes the server\'s own, with nothing twice', until(lambda: (
        pg.locator('[data-ms-item]').count(), pg.locator('#txn-waiting button').count(), tiles())
        == (3, 0, ['₹101', '₹300', '₹50'])) or (pg.locator('[data-ms-item]').count(), tiles()), True)
    with app.app_context():
        check('and the server has each once', sorted(t.amount for t in m.WorkerTransaction.query.filter_by(
            account_id=ACC)), [50, 100.5, 300])
    pg.wait_for_timeout(700)
    go('/dashboard')
    check('Home', until(lambda: home() == ('3', '60%', '1', '1')) or home(), True)
    go('/worker/%d/account' % W[0])
    check('the account', until(lambda: pg.inner_text('[data-owed]') == '₹150'
          and not pg.locator('[data-owed-note]').is_visible()), True)
    go('/attendance')
    check('Attendance', until(lambda: day() == ['2', '1', '1', '1', '2']) or day(), True)

    print('\n== one the server will not have ==')
    ctx.set_offline(True)
    go('/transactions')
    pay(2, 'advance', 70, date=(TODAY + timedelta(days=1)).isoformat())
    pay(2, 'advance', 80)
    ctx.set_offline(False)
    pg.evaluate("() => { window.dispatchEvent(new Event('online')); }")
    same_month = (TODAY + timedelta(days=1)).month == TODAY.month
    check('is shown with the reason and is not in the total', until(lambda: (
        'future' in pg.inner_text('#txn-waiting') or not same_month) and tiles()[1] == '₹380'), True)
    check('no script failed', errors, [])
    br.close()
server.shutdown()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('ALL PASS')
