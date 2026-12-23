"""One bar that carries nothing must not lose a man's day.

An entry used to be kept on the phone only when the phone itself said it was
offline. With a weak signal, or a server still waking up, the phone says it is
online, the request dies, and the mark was gone: the screen said "not saved"
and nobody goes round the gate a second time.

Here the browser stays online throughout -- navigator.onLine is never false --
and the requests are made to fail the ways a bad line makes them fail: refused,
never answered, and answered by the host for an app that is not awake.

Runs on a database of its own, made here and thrown away.
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
DB = os.path.join(tmp, 't.db')
os.environ['DATABASE_URL'] = 'sqlite:///' + DB
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

from playwright.sync_api import sync_playwright

from timeutil import now_ist

EXE = os.environ.get('UX_CHROME',
                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
PORT = 5196
B = 'http://127.0.0.1:%d' % PORT
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-58s %s' % (label, repr(got)[:30]))
    else:
        fails.append(label)
        print('  FAIL %-58s got=%r want=%r' % (label, got, want))


SEED = '''
import sys
sys.path.insert(0, %r)
from app import app, db
import routes, bulk, models as m
from timeutil import today_ist
from datetime import timedelta
with app.app_context():
    a = routes.create_owner('Zztest Malik', '9811100101', 'Zztest', None, 'pehla12345')
    for n in range(1, 9):
        db.session.add(m.Worker(
            id=100 + n, full_name='Zztest Mazdoor %%d' %% n, worker_id='ZZ00%%d' %% n,
            phone='981110019%%d' %% n, position='Helper', department='Site',
            employee_type='Daily Wage', pay_type='daily', daily_rate=500,
            join_date=today_ist() - timedelta(days=30), status='active',
            account_id=a.account_id))
    db.session.flush()
    u = m.User(username='zzmukadam', email='zz@x.test', phone='9811100191',
               full_name='Zztest Mukadam', role='worker', account_id=a.account_id,
               worker_id=101, can_mark_attendance=True, can_record_transactions=True,
               assigned_worker_ids='107,108')
    u.set_password('pehla12345')
    db.session.add(u); db.session.commit()
''' % ROOT
log = open(os.path.join(tmp, 'server.log'), 'w')
server = subprocess.Popen(
    [sys.executable, '-c',
     SEED + "app.run(host='127.0.0.1', port=%d, threaded=True)" % PORT],
    cwd=ROOT, stdout=log, stderr=log)


def ask(sql, *args):
    con = sqlite3.connect(DB, timeout=10)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def marks(worker):
    return ask('select status, check_out_time is null from attendance_records '
               'where worker_id = ?', worker)


def paid(worker):
    return ask('select count(*) from worker_transactions where worker_id = ?',
               worker)[0][0]


QUEUE = 'async () => (await getQueuedItems()).length'
EMPTY = 'async () => (await getQueuedItems()).length === 0'
PRESENT = '.ep-row[data-worker="%d"] .ep-pill[data-status=present]'
META = '.ep-row[data-worker="%d"] [data-role=meta]'


def until(pg, script, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if pg.evaluate(script):
                return True
        except Exception:
            pass
        pg.wait_for_timeout(50)
    return False


def sign_in(pg, who):
    pg.goto(B + '/login')
    pg.fill('input[name=username]', who)
    pg.fill('input[name=password]', 'pehla12345')
    pg.click('#signin-form button[type=submit]')
    pg.wait_for_url(lambda u: '/login' not in u, timeout=20000)


def bad_line(pg, how):
    def handler(route):
        if route.request.method != 'POST':
            return route.continue_()
        if how == 'refused':
            route.abort()
        elif how == 'asleep':
            route.fulfill(status=502, content_type='text/html', body='Bad Gateway')
        # 'silent': no answer at all, ever
    pg.route('**/*', handler)


def good_line(pg):
    pg.unroute('**/*')


def send_now(pg):
    pg.evaluate('() => syncPendingItems()')
    return until(pg, EMPTY)


try:
    for _ in range(60):
        try:
            urllib.request.urlopen(B + '/login', timeout=1)
            break
        except Exception:
            time.sleep(0.5)
    else:
        print(open(log.name).read()[-2000:])
        sys.exit('could not start a server on %s' % B)

    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=EXE, args=['--no-sandbox'])
        ctx = br.new_context(viewport={'width': 360, 'height': 740},
                             is_mobile=True, has_touch=True,
                             service_workers='block')
        pg = ctx.new_page()
        sign_in(pg, '9811100101')

        print('== a good line is as it was ==')
        pg.goto(B + '/attendance')
        pg.click(PRESENT % 101)
        pg.wait_for_timeout(800)
        check('marked straight away', (len(marks(101)), pg.evaluate(QUEUE)), (1, 0))

        print('\n== the attendance list, requests refused ==')
        bad_line(pg, 'refused')
        pg.click(PRESENT % 102)
        pg.wait_for_timeout(800)
        check('the phone says it is online', pg.evaluate('navigator.onLine'), True)
        check('the mark is on the phone', pg.evaluate(QUEUE), 1)
        text = pg.inner_text('body')
        check('and it says so', 'Attendance saved on this phone' in text, True)
        check('and does not say it was lost', 'was not saved' in text, False)
        check('the row says it is waiting',
              pg.inner_text(META % 102), 'On this phone, waiting to upload')
        pg.click(PRESENT % 102)
        pg.wait_for_timeout(500)
        check('pressing again is the same mark', pg.evaluate(QUEUE), 1)
        pg.evaluate("NativeShell.visit('/attendance')")
        pg.wait_for_timeout(1200)
        check('leaving the screen and coming back, still waiting',
              pg.inner_text(META % 102), 'On this phone, waiting to upload')
        check('nothing on the server yet', marks(102), [])
        good_line(pg)
        # Nobody presses anything here and the phone raises no event.
        check('it goes by itself once the line works', until(pg, EMPTY, 40), True)
        check('one mark, not signed out', [m[1] for m in marks(102)], [1])
        pg.wait_for_timeout(300)
        check('and the row is brought up to date',
              'waiting' in pg.inner_text(META % 102), False)

        print('\n== no answer at all, and a server that is asleep ==')
        bad_line(pg, 'silent')
        t = time.time()
        pg.click(PRESENT % 103)
        until(pg, 'async () => (await getQueuedItems()).length === 1', 20)
        first = time.time() - t
        check('kept after about ten seconds', 8 < first < 13, True)
        t = time.time()
        pg.click(PRESENT % 104)
        until(pg, 'async () => (await getQueuedItems()).length === 2', 20)
        check('the next man does not wait', time.time() - t < 1.5, True)
        good_line(pg)
        pg.reload()     # the hanging request goes with the page
        check('both arrive', until(pg, EMPTY, 40), True)
        check('once each', (len(marks(103)), len(marks(104))), (1, 1))
        bad_line(pg, 'asleep')
        pg.click(PRESENT % 105)
        pg.wait_for_timeout(800)
        check('a 502 is no answer either', pg.evaluate(QUEUE), 1)

        print('\n== he came when the button was pressed ==')
        pg.evaluate("""async () => {
            const db = await openSyncDB();
            const [item] = await getQueuedItems();
            item.timestamp -= 3 * 3600 * 1000;
            await new Promise((done) => {
                const tx = db.transaction(SW_STORE, 'readwrite');
                tx.objectStore(SW_STORE).put(item); tx.oncomplete = done;
            });
        }""")
        good_line(pg)
        check('sent three hours later', send_now(pg), True)
        at = datetime.fromisoformat(ask('select check_in_time from attendance_records '
                                        'where worker_id = 105')[0][0])
        want = now_ist().replace(tzinfo=None) - timedelta(hours=3)
        off = abs((at - want).total_seconds()) % 86400
        check('written down as three hours ago', min(off, 86400 - off) < 60, True)

        print('\n== two marks for one man keep their order ==')
        pg.goto(B + '/attendance')
        bad_line(pg, 'refused')
        pg.click(PRESENT % 106)
        pg.wait_for_timeout(500)
        pg.click((PRESENT % 106).replace('present', 'absent'))
        pg.wait_for_timeout(500)
        good_line(pg)
        send_now(pg)
        check('the later one stands', [m[0] for m in marks(106)], ['absent'])

        print('\n== the scanner ==')
        pg.goto(B + '/scan')
        pg.evaluate("() => lookupWorker('ZZ001', 'worker_id')")
        pg.wait_for_timeout(800)
        bad_line(pg, 'refused')
        pg.evaluate("""() => {
            document.getElementById('pay-amount').value = '250';
            return recordPayment();
        }""")
        text = pg.inner_text('body')
        check('the payment is on the phone', pg.evaluate(QUEUE), 1)
        check('and it says so', 'Payment saved on this phone' in text, True)
        check('the amount is cleared, so it is not pressed twice',
              pg.evaluate("document.getElementById('pay-amount').value"), '')
        pg.evaluate("() => markAttendance('present')")
        check('attendance too', pg.evaluate(QUEUE), 2)
        check('and never "was not saved"', 'was not saved' in pg.inner_text('body'),
              False)
        good_line(pg)
        send_now(pg)
        check('one payment arrives', paid(101), 1)

        print('\n== the Transactions form ==')
        pg.goto(B + '/transactions')
        bad_line(pg, 'refused')
        pg.evaluate("document.getElementById('txn-modal').classList.remove('hidden')")
        pg.select_option('#txn-worker', '102')
        pg.select_option('#txn-type', 'advance')
        pg.fill('#txn-amount', '700')
        pg.click('#txn-modal form button[type=submit]')
        pg.wait_for_timeout(800)
        check('kept, and the form is closed',
              (pg.evaluate(QUEUE), pg.is_visible('#txn-modal')), (1, False))
        good_line(pg)
        send_now(pg)
        check('one advance arrives', paid(102), 1)
        ctx.close()

        print('\n== a mukadam, in Hindi ==')
        ctx = br.new_context(viewport={'width': 360, 'height': 740},
                             is_mobile=True, has_touch=True,
                             service_workers='block')
        pg = ctx.new_page()
        sign_in(pg, 'zzmukadam')
        pg.evaluate("""() => fetch('/language/hi', {method: 'POST',
            body: new URLSearchParams({csrf_token: document.querySelector(
                'meta[name=csrf-token]').content})}).then(() => 0)""")
        pg.goto(B + '/me/team')
        bad_line(pg, 'refused')
        mark = 'form[action="/me/team/mark"]:has(input[name=worker_id][value="107"]) button'
        pg.locator(mark).first.click()
        pg.wait_for_timeout(800)
        pg.locator(mark).first.click()
        pg.wait_for_timeout(500)
        check('one mark on the phone', pg.evaluate(QUEUE), 1)
        check('said in Hindi', 'हाज़िरी इस फ़ोन में सेव हो गई' in pg.inner_text('body'),
              True)
        good_line(pg)
        send_now(pg)
        check('it arrives, not signed out', [m[1] for m in marks(107)], [1])
        br.close()
finally:
    server.terminate()
    log.close()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    print(open(log.name).read()[-1200:])
    sys.exit(1)
print('a bad line delays an entry and does not lose it')
