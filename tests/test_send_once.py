"""One payment is one row, however many times the phone has to send it.

The server saves a payment and the answer never reaches the phone: the signal
went, or the app was reopened in that second. To the phone this looks exactly
like a payment that never arrived, so it is sent again -- and it was recorded
again. Measured before the fix, reopening the app after an offline payment
wrote it twice on six openings out of twenty.

Every entry now carries a number made on the phone, and the server writes each
number once. What has to hold is both halves: a repeat is never a second row,
and a real second payment of the same amount is never swallowed. That one is
asked about since Step 66 (test_money_twice.py), and here the answer is yes.

Runs on a database of its own, made here and thrown away.
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
DB = os.path.join(tmp, 't.db')
os.environ['DATABASE_URL'] = 'sqlite:///' + DB
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

from playwright.sync_api import sync_playwright

EXE = os.environ.get('UX_CHROME',
                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
PORT = 5193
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
    for n in (1, 2):
        a = routes.create_owner('Zztest Malik', '981110010%%d' %% n, 'Zztest %%d' %% n,
                                None, 'pehla12345')
        db.session.add(m.Worker(
            id=100 + n, full_name='Zztest Mazdoor %%d' %% n, worker_id='ZZ001',
            phone='981110019%%d' %% n, position='Helper', department='Site',
            employee_type='Daily Wage', pay_type='daily', daily_rate=500,
            join_date=today_ist() - timedelta(days=30), status='active',
            account_id=a.account_id))
    db.session.commit()
''' % ROOT
log = open(os.path.join(tmp, 'server.log'), 'w')
server = subprocess.Popen(
    [sys.executable, '-c',
     SEED + "app.run(host='127.0.0.1', port=%d, threaded=True)" % PORT],
    cwd=ROOT, stdout=log, stderr=log)


def rows(note):
    con = sqlite3.connect(DB, timeout=10)
    try:
        return con.execute('select count(*) from worker_transactions '
                           'where description = ?', (note,)).fetchone()[0]
    finally:
        con.close()


PAY = """async ([note, amount, ref]) => {
    const fd = new URLSearchParams();
    fd.set('worker_id', '101'); fd.set('txn_type', 'wage_payment');
    fd.set('amount', amount); fd.set('description', note);
    fd.set('payment_mode', 'cash');
    fd.set('csrf_token', document.querySelector('meta[name=csrf-token]').content);
    try {
        const r = await fetch('/api/worker_transaction', {
            method: 'POST', body: fd, headers: ref ? {'X-Once': ref} : {}});
        const b = await r.json();
        return [r.status, !!b.success, !!b.duplicate];
    } catch (e) { return ['no answer']; }
}"""
QUEUE = 'async () => (await getQueuedItems()).length'
EMPTY = 'async () => (await getQueuedItems()).length === 0'


def sign_in(pg, mobile):
    pg.goto(B + '/login')
    pg.fill('input[name=username]', mobile)
    pg.fill('input[name=password]', 'pehla12345')
    pg.click('#signin-form button[type=submit]')
    pg.wait_for_selector('nav.app-bottom-nav', timeout=20000)


def until(pg, script, seconds=10):
    """wait_for_function needs eval, which the app's own policy forbids."""
    end = time.time() + seconds
    while time.time() < end:
        try:
            if pg.evaluate(script):
                return True
        except Exception:
            pass    # the page is changing under us
        pg.wait_for_timeout(50)
    return False


def lose_the_answer(pg, path, times=1):
    """The server gets the request and saves it; the phone hears nothing."""
    left = [times]

    def handler(route):
        if route.request.method != 'POST' or not left[0]:
            return route.continue_()
        left[0] -= 1
        route.fetch(max_redirects=0)
        route.abort()
    pg.route('**' + path, handler)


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
        asked = []
        pg.on('dialog', lambda d: (asked.append(d.message), d.accept()))
        sign_in(pg, '9811100101')

        print('== the server ==')
        ref = 'zz-test-ref-0001'
        check('the first copy is saved', pg.evaluate(PAY, ['a', '500', ref]),
              [200, True, False])
        check('the second is told it was already saved',
              pg.evaluate(PAY, ['a', '500', ref]), [200, True, True])
        check('one row', rows('a'), 1)
        pg.evaluate(PAY, ['a', '500', 'zz-test-ref-0002'])
        check('the same amount with its own number is a new payment', rows('a'), 2)
        check('a refused entry', pg.evaluate(PAY, ['b', '0', 'zz-test-ref-0003'])[1],
              False)
        check('does not use its number up',
              pg.evaluate(PAY, ['b', '500', 'zz-test-ref-0003']), [200, True, False])
        ctx2 = br.new_context(service_workers='block')
        pg2 = ctx2.new_page()
        sign_in(pg2, '9811100102')
        check('another business is not affected by the number',
              pg2.evaluate(PAY.replace("'101'", "'102'"), ['c', '500', ref]),
              [200, True, False])
        ctx2.close()

        # Eight at once. Each has to be told something true.
        cookies = '; '.join('%s=%s' % (c['name'], c['value']) for c in ctx.cookies())
        token = pg.evaluate('document.querySelector("meta[name=csrf-token]").content')
        said = []

        def send():
            from urllib.parse import urlencode
            req = urllib.request.Request(
                B + '/api/worker_transaction',
                urlencode({'worker_id': 101, 'txn_type': 'advance', 'amount': 5,
                           'description': 'd', 'payment_mode': 'cash',
                           'csrf_token': token}).encode(),
                {'Cookie': cookies, 'X-Once': 'zz-test-ref-0004'})
            try:
                said.append(urllib.request.urlopen(req, timeout=30).status)
            except Exception as e:
                said.append(str(e))
        threads = [threading.Thread(target=send) for _ in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        check('eight copies at the same moment are one row', rows('d'), 1)
        check('and none of them fails', set(said), {200})

        print('\n== with a signal, and the answer is lost ==')
        lose_the_answer(pg, '/api/worker_transaction')
        check('the payment is kept on the phone', pg.evaluate(PAY, ['e', '500', None])[0],
              202)
        check('and sent again by itself', until(pg, EMPTY), True)
        check('the server had it already: one row', rows('e'), 1)
        pg.evaluate(PAY, ['e', '500', None])
        until(pg, EMPTY)
        check('a second, meant payment is a new row', rows('e'), 2)
        pg.unroute('**/api/worker_transaction')

        print('\n== the Transactions form ==')

        def fill():
            pg.evaluate("document.getElementById('txn-modal').classList.remove('hidden')")
            pg.select_option('#txn-worker', '101')
            pg.select_option('#txn-type', 'advance')
            pg.fill('#txn-amount', '700')
            pg.fill('#txn-description', 'f')

        pg.goto(B + '/transactions')
        lose_the_answer(pg, '/transactions/save')
        fill()
        save = '#txn-modal form button[type=submit]'
        pg.click(save)
        pg.wait_for_timeout(1500)
        check('saved, sent again, one row', (rows('f'), pg.evaluate(QUEUE)), (1, 0))
        check('the form is closed, so it is not pressed again', pg.is_visible(save),
              False)
        fill()
        pg.click(save)
        pg.wait_for_timeout(1500)
        check('the same advance given again is a new row', rows('f'), 2)

        print('\n== a form that is not kept: the person presses again ==')
        pg.goto(B + '/settings')
        lose_the_answer(pg, '/settings/site/save')
        press = """() => {
            const fd = new FormData();
            fd.set('csrf_token', document.querySelector('meta[name=csrf-token]').content);
            fd.set('name', 'Zz site');
            return NativeShell.visit('/settings/site/save', {method: 'POST', body: fd});
        }"""

        def sites():
            con = sqlite3.connect(DB)
            n = con.execute("select count(*) from sites where name='Zz site'").fetchone()[0]
            con.close()
            return n
        pg.evaluate(press)
        check('they are told there was no answer',
              'No answer from the server' in pg.inner_text('body'), True)
        check('though it was saved', sites(), 1)
        pg.evaluate(press)
        check('the second press says it was already saved',
              until(pg, "() => document.body.innerText.includes('already saved')"),
              True)
        check('one row', sites(), 1)

        pg.evaluate("""() => fetch('/language/hi', {method: 'POST',
            body: new URLSearchParams({csrf_token: document.querySelector(
                'meta[name=csrf-token]').content})}).then(() => 0)""")
        said = pg.evaluate("""async (ref) => {
            const fd = new URLSearchParams({csrf_token: document.querySelector(
                'meta[name=csrf-token]').content});
            const r = await fetch('/api/worker_transaction', {method: 'POST',
                body: fd, headers: {'X-Once': ref}});
            return (await r.json()).messages[0].text;
        }""", ref)
        check('in Hindi it is said in Hindi',
              any('ऀ' <= ch <= 'ॿ' for ch in said), True)

        print('\n== without a signal, from the queue ==')
        ctx.set_offline(True)
        pg.evaluate(PAY, ['g', '500', None])
        pg.evaluate(PAY, ['g', '500', None])
        check('two payments are two entries', pg.evaluate(QUEUE), 2)
        lose_the_answer(pg, '/api/worker_transaction')
        ctx.set_offline(False)
        pg.wait_for_timeout(1500)
        pg.evaluate('() => syncPendingItems()')
        check('the queue empties', until(pg, EMPTY), True)
        check('sent with one answer lost, still two rows', rows('g'), 2)
        pg.unroute('**/api/worker_transaction')

        # Put there by the version before this one, so it has no number.
        ctx.set_offline(True)
        pg.evaluate("""async () => {
            const db = await openSyncDB();
            await new Promise((done) => {
                const tx = db.transaction(SW_STORE, 'readwrite');
                tx.objectStore(SW_STORE).add({
                    url: '/api/worker_transaction', method: 'POST',
                    body: 'worker_id=101&txn_type=advance&amount=9&description=h'
                        + '&payment_mode=cash',
                    description: 'x', timestamp: Date.now()});
                tx.oncomplete = done;
            });
        }""")
        lose_the_answer(pg, '/api/worker_transaction')
        ctx.set_offline(False)
        pg.wait_for_timeout(1000)
        pg.evaluate('() => syncPendingItems()')
        check('the queue empties', until(pg, EMPTY), True)
        check('an entry from before the update is one row too', rows('h'), 1)
        pg.unroute('**/api/worker_transaction')

        # The server takes a repeat for what it is; the phone sends it once.
        ctx.set_offline(True)
        from timeutil import today_ist
        pg.evaluate("""async (day) => {
            const fd = new URLSearchParams();
            fd.set('worker_id', '101'); fd.set('status', 'present');
            fd.set('date', day);
            await fetch('/api/mark_attendance', {method: 'POST', body: fd});
        }""", today_ist().isoformat())
        lose_the_answer(pg, '/api/mark_attendance')
        ctx.set_offline(False)
        pg.wait_for_timeout(1000)
        pg.evaluate('() => syncPendingItems()')
        check('the queue empties', until(pg, EMPTY), True)
        con = sqlite3.connect(DB)
        got = con.execute('select check_in_time is not null, check_out_time is null '
                          'from attendance_records where worker_id = 101').fetchall()
        con.close()
        check('attendance sent twice does not send him home', got, [(1, 1)])

        print('\n== the app is reopened while it is sending, twenty times ==')
        for _ in range(20):
            ctx.set_offline(True)
            pg.evaluate("() => window.dispatchEvent(new Event('offline'))")
            pg.evaluate(PAY, ['i', '500', None])
            ctx.set_offline(False)
            pg.goto(B + '/dashboard', wait_until='domcontentloaded')
            until(pg, "() => !/native code/.test(window.fetch.toString())")
            until(pg, EMPTY)
        check('twenty payments, twenty rows', rows('i'), 20)
        br.close()
finally:
    server.terminate()
    log.close()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    print(open(log.name).read()[-1500:])
    sys.exit(1)
print('a payment is written once, and a second payment is still a payment')
