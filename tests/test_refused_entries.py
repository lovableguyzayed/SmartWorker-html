"""The phone says "uploaded" only of what the server has written.

An entry kept on the phone was called synced on any answer whatever, and then
deleted: a mark on a day that had been locked, a payment the server turned
down, a form redirected with an error, a page from the WiFi's own login. The
person was shown a green message and the entry existed nowhere.

A plain yes removes it now. A plain no keeps it, with the reason, until
somebody has looked. Anything else keeps it to be sent again.

Runs on a database of its own, made here and thrown away.
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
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
PORT = 5199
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
    db.session.add(u)
    db.session.add(m.ClosureDay(date=today_ist(), type='holiday', reason='Zz Diwali', scope='company',
                                allow_attendance=True, account_id=a.account_id))
    db.session.commit()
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


PRESENT = '.ep-row[data-worker="%d"] .ep-pill[data-status=present]'
META = '.ep-row[data-worker="%d"] [data-role=meta]'


def sign_in(pg, who):
    pg.goto(B + '/login')
    pg.fill('input[name=username]', who)
    pg.fill('input[name=password]', 'pehla12345')
    pg.click('#signin-form button[type=submit]')
    pg.wait_for_url(lambda u: '/login' not in u, timeout=20000)


def change(sql, *args):
    con = sqlite3.connect(DB, timeout=10)
    con.execute(sql, args)
    con.commit()
    con.close()


def lock(locked):
    change('update closure_days set allow_attendance = ?', 0 if locked else 1)


def answer_with(pg, status, kind, body):
    """Something other than the app answers every write."""
    def handler(route):
        if route.request.method != 'POST':
            return route.continue_()
        route.fulfill(status=status, content_type=kind, body=body)
    pg.route('**/*', handler)


def entries(pg):
    """(waiting, refused) on the phone, whoever they belong to."""
    return tuple(pg.evaluate("""async () => {
        const all = await getQueuedItems();
        return [all.filter((i) => !i.refused).length,
                all.filter((i) => i.refused).length];
    }"""))


def offline(ctx, pg):
    ctx.set_offline(True)
    pg.evaluate("() => window.dispatchEvent(new Event('offline'))")
    pg.wait_for_timeout(100)


def online(ctx, pg):
    ctx.set_offline(False)
    pg.wait_for_timeout(200)
    pg.evaluate('() => syncPendingItems()')
    pg.wait_for_timeout(1000)


def said(pg):
    return pg.inner_text('body')


PAY = """async (fields) => {
    const fd = new URLSearchParams(Object.assign({txn_type: 'advance',
        payment_mode: 'cash', csrf_token: document.querySelector(
            'meta[name=csrf-token]').content}, fields));
    await fetch('/api/worker_transaction', {method: 'POST', body: fd});
}"""
BAR = '#offline-indicator'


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

        pg.on('dialog', lambda d: d.accept())
        posts = []
        pg.on('request', lambda r: posts.append(r.url) if r.method == 'POST' else None)

        print('== a mark the server turns down ==')
        pg.goto(B + '/attendance')
        offline(ctx, pg)
        pg.click(PRESENT % 101)
        pg.wait_for_timeout(400)
        lock(True)          # the day is closed before the phone is back
        online(ctx, pg)
        check('the server wrote nothing', marks(101), [])
        check('the phone does not say it arrived', 'Uploaded' in said(pg), False)
        check('it says why, and who',
              'Zztest Mazdoor 1: Attendance is locked' in said(pg), True)
        check('the entry is still here', entries(pg), (0, 1))
        check('the bar says so', pg.inner_text(BAR).strip(), 'Not saved: 1. Press here.')
        check('and the row', pg.inner_text(META % 101),
              'Not saved. Press the bar at the top.')
        posts.clear()
        online(ctx, pg)
        check('it is not sent again unasked', posts, [])

        print('\n== the list behind the bar ==')
        pg.click(BAR)
        pg.wait_for_selector('#entries-list button')
        listed = pg.inner_text('#entries-list')
        check('names the man, the mark and the reason',
              all(x in listed for x in ('Zztest Mazdoor 1', 'Present', 'Zz Diwali')), True)
        pg.click('#entries-list button:has-text("Send again")')
        pg.wait_for_timeout(800)
        check('still locked, still here', (marks(101), entries(pg)), ([], (0, 1)))
        lock(False)
        pg.click('#entries-list button:has-text("Send again")')
        pg.wait_for_timeout(1000)
        check('unlocked, it is saved and not called a repeat',
              [m[1] for m in marks(101)], [1])
        check('and leaves the phone', (entries(pg), pg.is_visible(BAR)), ((0, 0), False))

        print('\n== one accepted, one refused, sent together ==')
        offline(ctx, pg)
        pg.evaluate(PAY, {'worker_id': '102', 'amount': '500'})
        pg.evaluate(PAY, {'worker_id': '102', 'amount': '600', 'date': '2099-01-01'})
        online(ctx, pg)
        check('each is told apart', ('Uploaded: 1' in said(pg),
                                     'That date is in the future' in said(pg)),
              (True, True))
        check('one paid, one kept', (paid(102), entries(pg)), (1, (0, 1)))
        pg.evaluate('() => showEntries()')
        pg.wait_for_selector('#entries-list button')
        check('the list shows the amount', '₹600' in pg.inner_text('#entries-list'), True)
        pg.click('#entries-list button:has-text("Remove")')
        pg.wait_for_timeout(500)
        check('removed when asked', (paid(102), entries(pg)), (1, (0, 0)))

        print('\n== answers that are not a yes and not a no ==')
        pg.goto(B + '/attendance')     # without the last message on it
        for what, answer in (
                ('a page from the WiFi, not the app',
                 (200, 'text/html', '<h1>Welcome to free WiFi</h1>')),
                ('the app crashed', (500, 'application/json', '{"success": false}')),
                ('the login ran out', (400, 'application/json',
                                       '{"success": false, "expired": true}'))):
            offline(ctx, pg)
            pg.evaluate(PAY, {'worker_id': '103', 'amount': '10'})
            answer_with(pg, *answer)
            online(ctx, pg)
            check(what + ': kept, to be sent', (entries(pg), 'Uploaded' in said(pg)),
                  ((1, 0), False))
            pg.unroute('**/*')
            online(ctx, pg)
            check('   and it arrives afterwards', entries(pg), (0, 0))
            pg.goto(B + '/attendance')
        check('three payments, three rows', paid(103), 3)

        print('\n== really signed out ==')
        offline(ctx, pg)
        pg.evaluate(PAY, {'worker_id': '104', 'amount': '10'})
        ctx.clear_cookies()
        online(ctx, pg)
        check('kept, and not called synced', (entries(pg), 'Uploaded' in said(pg)),
              ((1, 0), False))

        print('\n== a mukadam signs in on that phone, in Hindi ==')
        sign_in(pg, 'zzmukadam')
        pg.evaluate("""() => fetch('/language/hi', {method: 'POST',
            body: new URLSearchParams({csrf_token: document.querySelector(
                'meta[name=csrf-token]').content})}).then(() => 0)""")
        pg.goto(B + '/me/team')
        pg.wait_for_timeout(1000)
        check('the owner\'s entry is not sent by them', (paid(104), entries(pg)),
              (0, (1, 0)))
        pg.click(BAR)
        pg.wait_for_timeout(300)
        check('nor shown to them', 'Mazdoor 4' in said(pg) or '₹10' in said(pg), False)
        check('only counted', 'दूसरे लॉगिन की बाक़ी: 1' in pg.inner_text('#entries-list'),
              True)
        pg.evaluate('() => closeEntries()')

        def press(worker):
            pg.locator('form[action="/me/team/mark"]:has(input[name=worker_id]'
                       '[value="%d"]) button' % worker).first.click()
            pg.wait_for_timeout(400)
        offline(ctx, pg)
        press(107)
        change("update users set assigned_worker_ids = '108' where username = 'zzmukadam'")
        online(ctx, pg)
        check('a form that is refused is not "synced" either',
              (marks(107), entries(pg)), ([], (1, 1)))
        pg.click(BAR)
        pg.wait_for_selector('#entries-list button')
        listed = pg.inner_text('#entries-list')
        if os.environ.get('SHOT'):
            pg.screenshot(path=os.environ['SHOT'])
        check('named, with the reason in Hindi',
              ('Zztest Mazdoor 7' in listed, 'not on your list' in listed), (True, False))
        pg.evaluate('() => closeEntries()')
        offline(ctx, pg)
        press(108)
        change("update users set can_mark_attendance = 0 where username = 'zzmukadam'")
        online(ctx, pg)
        check('nor one turned away without a word', (marks(108), entries(pg)),
              ([], (1, 2)))
        change("update users set can_mark_attendance = 1 where username = 'zzmukadam'")
        pg.evaluate('() => showEntries()')
        pg.wait_for_selector('#entries-list button')
        pg.locator('#entries-list button', has_text='फिर भेजें').last.click()
        pg.wait_for_timeout(1000)
        check('and it is saved once allowed', [m[1] for m in marks(108)], [1])

        print('\n== the owner signs in again ==')
        ctx.clear_cookies()
        sign_in(pg, '9811100101')
        pg.goto(B + '/dashboard')
        pg.wait_for_timeout(1500)
        check('their entry goes, under their own name', paid(104), 1)
        br.close()
finally:
    server.terminate()
    log.close()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    print(open(log.name).read()[-1200:])
    sys.exit(1)
print('"uploaded" is said only of what the server has written')
