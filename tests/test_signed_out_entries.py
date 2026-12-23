"""A login that ran out must not strand what is on the phone.

A man marks attendance with no signal; by the time there is one his login has
ended. The entry was turned away on every attempt from then on, the bar said
"syncing", and nothing told him that signing in was all it needed. The same
end met an entry sent with a signal from a screen drawn yesterday: "Could not
save (400)", and it was gone.

Now a stale screen gets itself a working token, a login that has really ended
is asked for in words, signing in sends what was kept, and signing out says
what would be left behind.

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
PORT = 5202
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


def bad_line(pg):
    pg.route('**/*', lambda r: r.abort() if r.request.method == 'POST'
             and '/logout' not in r.request.url and '/login' not in r.request.url
             else r.continue_())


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

        answer = [True]
        asked = []

        def dialog(d):
            asked.append(d.message)
            d.accept() if answer[0] else d.dismiss()
        pg.on('dialog', dialog)

        def forget(*names):
            """The cookies go, the way they do when a login ends."""
            kept = [c for c in ctx.cookies() if names and c['name'] not in names]
            ctx.clear_cookies()
            if kept:
                ctx.add_cookies(kept)

        print('== yesterday\'s screen, still signed in ==')
        pg.goto(B + '/attendance')
        forget('session')       # the token went with it; the login did not
        pg.click(PRESENT % 101)
        pg.wait_for_timeout(1500)
        check('the mark is saved without being pressed again',
              ([m[1] for m in marks(101)], entries(pg)), ([1], (0, 0)))
        offline(ctx, pg)
        pg.click(PRESENT % 102)
        pg.wait_for_timeout(300)
        forget('session')
        online(ctx, pg)
        check('one kept without signal, the same', len(marks(102)), 1)

        print('\n== the login has ended ==')
        pg.goto(B + '/attendance')
        offline(ctx, pg)
        pg.click(PRESENT % 103)
        pg.wait_for_timeout(300)
        forget()
        online(ctx, pg)
        check('nothing written, nothing lost', (marks(103), entries(pg)), ([], (1, 0)))
        check('it asks for a login', pg.inner_text(BAR).strip(),
              'Log in again to upload: 1. Press here.')
        pg.click(PRESENT % 104)
        pg.wait_for_timeout(1500)
        check('a mark made now is kept too', entries(pg), (2, 0))
        pg.click(BAR)
        pg.wait_for_url('**/login?next=*')
        pg.wait_for_timeout(500)
        check('one press leads to the login, which says why',
              pg.inner_text(BAR).strip(),
              'Not uploaded yet: 2. They will go after you log in.')
        pg.fill('input[name=username]', '9811100101')
        pg.fill('input[name=password]', 'pehla12345')
        pg.click('#signin-form button[type=submit]')
        pg.wait_for_timeout(2500)
        check('signing in is enough: both arrive',
              (len(marks(103)), len(marks(104)), entries(pg)), (1, 1, (0, 0)))
        check('and he is back where he was', pg.url.endswith('/attendance'), True)
        check('the bar is gone', pg.is_visible(BAR), False)

        print('\n== with a signal, the first attempt finds the login ended ==')
        forget()
        pg.click(PRESENT % 105)
        pg.wait_for_timeout(1500)
        check('kept, not "could not save"',
              (entries(pg), 'Could not save' in said(pg)), ((1, 0), False))
        sign_in(pg, '9811100101')
        pg.goto(B + '/transactions')
        pg.wait_for_timeout(1000)
        check('and sent after signing in', (len(marks(105)), entries(pg)), (1, (0, 0)))
        forget()
        pg.evaluate("document.getElementById('txn-modal').classList.remove('hidden')")
        pg.select_option('#txn-worker', '106')
        pg.select_option('#txn-type', 'advance')
        pg.fill('#txn-amount', '700')
        pg.click('#txn-modal form button[type=submit]')
        pg.wait_for_timeout(1500)
        check('the Transactions form too', (entries(pg), paid(106)), ((1, 0), 0))
        sign_in(pg, '9811100101')
        pg.wait_for_timeout(1500)
        check('one advance arrives', (paid(106), entries(pg)), (1, (0, 0)))

        print('\n== signing out with something still here ==')
        pg.goto(B + '/attendance')
        bad_line(pg)
        pg.click(PRESENT % 106)
        pg.wait_for_timeout(500)
        pg.goto(B + '/profile')
        pg.wait_for_timeout(500)
        answer[0] = False
        asked.clear()
        pg.evaluate('() => confirmLogout()')
        pg.wait_for_timeout(500)
        check('it says what would be left', 'Not uploaded yet: 1' in ''.join(asked), True)
        check('and "no" stays signed in', '/profile' in pg.url, True)
        answer[0] = True
        pg.evaluate('() => { confirmLogout(); }')
        pg.wait_for_url('**/login*')
        pg.unroute('**/*')

        print('\n== somebody else signs in, on another screen ==')
        sign_in(pg, 'zzmukadam')
        pg.wait_for_timeout(1000)
        check('not sent under their name', (marks(106), entries(pg)), ([], (1, 0)))
        sign_in_cookies = ctx.cookies()
        ctx.clear_cookies()
        sign_in(pg, '9811100101')
        pg.wait_for_timeout(1500)
        check('sent under his own', len(marks(106)), 1)
        pg.goto(B + '/attendance')
        offline(ctx, pg)
        pg.click(PRESENT % 107)
        pg.wait_for_timeout(300)
        ctx.clear_cookies()
        ctx.add_cookies(sign_in_cookies)    # his screen, the other's login
        online(ctx, pg)
        check('his screen does not send as them', (marks(107), entries(pg)),
              ([], (1, 0)))
        ctx.close()

        print('\n== the kept sign-in screen, after its session is gone ==')
        ctx = br.new_context(viewport={'width': 360, 'height': 740},
                             is_mobile=True, has_touch=True)
        pg = ctx.new_page()
        pg.goto(B + '/login')
        pg.wait_for_function('() => navigator.serviceWorker.controller')
        pg.goto(B + '/login')
        pg.wait_for_timeout(500)
        ctx.clear_cookies()
        pg.goto(B + '/login')
        pg.fill('input[name=username]', '9811100101')
        pg.fill('input[name=password]', 'pehla12345')
        pg.click('#signin-form button[type=submit]')
        pg.wait_for_timeout(1500)
        check('the right password works the first time', '/login' in pg.url, False)
        kept = pg.evaluate("""async () => {
            await fetch('/api/session');
            for (const k of await caches.keys())
                if (await (await caches.open(k)).match('/api/session')) return true;
            return false;
        }""")
        check('who is signed in is never kept', kept, False)
        br.close()
finally:
    server.terminate()
    log.close()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    print(open(log.name).read()[-1200:])
    sys.exit(1)
print('signing in is all it takes')
