"""A popup opens where the person is looking.

"+ Assign" dimmed the screen and nothing else happened. The form had opened
700px below the bottom of the phone, under the last worker in the list: a
finished entrance animation left a transform on the page, and inside a
transformed element `position: fixed` is measured from the page and not from
the screen. On a screen scrolled down it went the other way, off the top.

Put right, a second fault showed: on a short phone the tab bar lay over the
popup's own buttons, and a press on Save opened Workers.

So every popup in the app is opened here with its screen scrolled to the end,
on a tall phone and a short one, and every button in it is touched.
"""
import os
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
PORT = 5211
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
    db.session.add(m.Site(name='Zz Site', status='active', account_id=a.account_id))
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


def sign_in(pg, who):
    pg.goto(B + '/login')
    pg.fill('input[name=username]', who)
    pg.fill('input[name=password]', 'pehla12345')
    pg.click('#signin-form button[type=submit]')
    pg.wait_for_url(lambda u: '/login' not in u, timeout=20000)


OPEN = """(id) => {
    const m = document.getElementById(id);
    m.hidden = false;
    m.classList.remove('hidden');
    if (m.classList.contains('items-end')) m.classList.add('flex');
    m.querySelectorAll('.hidden').forEach((e) => { if (e.tagName === 'FORM') e.classList.remove('hidden'); });
    const r = m.getBoundingClientRect();
    return [Math.round(r.top), Math.round(r.height) === innerHeight];
}"""
# Each button, brought into view inside the popup only, then asked what a
# finger put on the middle of it would touch.
REACH = """(id) => {
    const m = document.getElementById(id);
    const page = scrollY;
    const missed = [];
    for (const b of m.querySelectorAll('button, a[href], input[type=submit]')) {
        if (!b.offsetParent && getComputedStyle(b).position !== 'fixed') continue;
        b.scrollIntoView({block: 'nearest'});
        const r = b.getBoundingClientRect();
        if (!r.width) continue;
        const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        if (!hit || !(b.contains(hit) || hit.contains(b) && hit.closest('button, a') === b))
            missed.push((b.innerText || b.getAttribute('aria-label') || '?').trim().slice(0, 20)
                + ' <- ' + (hit ? hit.className.toString().slice(0, 30) : 'off the screen'));
    }
    m.hidden = true;
    m.classList.add('hidden');
    m.classList.remove('flex');
    return [missed, scrollY === page];
}"""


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

        # Long enough to scroll, on every screen.
        found = 0
        for height in (740, 560):
            pg.set_viewport_size({'width': 360, 'height': height})
            for path in ('/dashboard', '/assignments', '/attendance', '/payroll',
                         '/profile', '/transactions', '/worker/101', '/worker_attendance/101',
                         '/id_card/101', '/settings'):
                # A wrong address has no popups to fail on, and passes.
                check('%s opens' % path, pg.goto(B + path).status, 200)
                pg.wait_for_timeout(350)      # past the entrance animation
                ids = pg.evaluate("""() => [...document.querySelectorAll('.fixed.inset-0[id]')]
                    .filter((m) => m.querySelector('button')).map((m) => m.id)""")
                for one in ids:
                    pg.evaluate('() => window.scrollTo(0, document.body.scrollHeight)')
                    at = pg.evaluate(OPEN, one)
                    missed, still = pg.evaluate(REACH, one)
                    found += 1
                    check('%s %s at %d' % (path, one, height), (at, missed, still),
                          ([0, True], [], True))
        check('popups were found to open', found > 20, True)
        pg.set_viewport_size({'width': 360, 'height': 740})

        print('\n== the button that was reported, pressed ==')
        for way in ('opened', 'reached from another screen'):
            pg.goto(B + ('/assignments' if way == 'opened' else '/workers'))
            pg.wait_for_timeout(300)
            if way != 'opened':
                pg.evaluate("NativeShell.visit('/assignments')")
                pg.wait_for_timeout(900)
            pg.evaluate('() => window.scrollTo(0, 300)')
            pg.locator('main [data-act=openAssignModal]').nth(3).click()
            pg.wait_for_timeout(300)
            box = pg.locator('#assign-form button[type=submit]').bounding_box()
            check('the Save button is on the screen (%s)' % way,
                  0 < box['y'] and box['y'] + box['height'] <= 740, True)
        pg.select_option('#assign-site', index=1)
        pg.click('#assign-form button[type=submit]')
        pg.wait_for_timeout(1000)
        check('and it saves', 'assigned to site Zz Site' in pg.inner_text('body'), True)
        br.close()
finally:
    server.terminate()
    log.close()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    print(open(log.name).read()[-1200:])
    sys.exit(1)
print('every popup opens in front of the person')
