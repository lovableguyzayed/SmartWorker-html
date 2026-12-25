"""The date of the last backup is the date of a file somebody has.

Profile showed today's date as "Last Backup", every day, to an owner who had
never taken one. Now it is written when the phone says the file is saved: not
when it is asked for, and not when an old app put it where nobody can find it.
the bell says so when a week has gone by.

Runs on a database of its own, that starts without the new column, made here
and thrown away.
"""
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
DB = os.path.join(tmp, 't.db')
os.environ['DATABASE_URL'] = 'sqlite:///' + DB
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

# A database from before this change: a business, and no such column.
subprocess.run([sys.executable, '-c', 'import main'], cwd=ROOT, check=True,
               capture_output=True)
with sqlite3.connect(DB) as old:
    old.execute('alter table accounts drop column last_backup_at')
    old.execute("insert into accounts (id, name, status) values (901, 'Zz Purana', 'active')")
old.close()

from datetime import timedelta  # noqa: E402

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from i18n import format_date  # noqa: E402
from timeutil import now_ist, today_ist  # noqa: E402

logging.disable(logging.ERROR)
OWNER, OTHER, MUNSHI = '9811100601', '9811100602', '9811100603'
PASSWORD = 'malik12345'
NONE = 'The app has no record of a backup.'
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-60s %s' % (label, repr(got)[:28]))
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


def signed_in(who):
    client = app.test_client()
    client.post('/login', data={'username': who, 'password': PASSWORD})
    with client.session_transaction() as s:
        s['lang'] = 'en'
    return client


def when(client, path):
    page = client.get(path).get_data(as_text=True)
    found = re.search(r'data-backup-when[^>]*>([^<]*)<', page)
    return found and found.group(1)


def bell(client):
    """What is said behind the bell about backups, or None."""
    page = client.get('/notifications').get_data(as_text=True)
    found = re.search(r'data-backup-due.*?<p[^>]*>([^<]*)</p>', page, re.S)
    return found and ' '.join(found.group(1).split()).replace(' It is the only copy if the server is lost.', '')


def last(account, *value):
    """Read the date, or set it."""
    with app.app_context():
        row = db.session.get(m.Account, account)
        if value:
            row.last_backup_at = value[0]
            db.session.commit()
        return row.last_backup_at


def days_ago(n):
    return now_ist() - timedelta(days=n)


print('== a database from before this ==')
with sqlite3.connect(DB) as now:
    check('the column is added, and the business is still there', now.execute(
        'select name, last_backup_at from accounts where id = 901').fetchall(),
        [('Zz Purana', None)])
now.close()

app.config['WTF_CSRF_ENABLED'] = False
with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, PASSWORD).account_id
    THEIRS = R.create_owner('Zz Doosra', OTHER, 'Zz2', None, PASSWORD).account_id
    munshi = m.User(username='zzmunshi6', email='zz6@x.test', phone=MUNSHI,
                    full_name='Zz Munshi', role='attendance', account_id=ACC)
    munshi.set_password(PASSWORD)
    db.session.add(munshi)
    db.session.commit()
owner, staff, other = signed_in(OWNER), signed_in(MUNSHI), signed_in(OTHER)

print('\n== nobody has taken one ==')
check('Profile does not make up a date', when(owner, '/profile'), 'No record')
check('nor does Settings', when(owner, '/settings'), 'No record')
check('a business made today is left alone', bell(owner), None)
with app.app_context():
    for account in (ACC, THEIRS):
        db.session.get(m.Account, account).created_at = days_ago(40)
    db.session.commit()
check('and an old one with no workers', bell(owner), None)
with app.app_context():
    for account in (ACC, THEIRS):
        db.session.add(m.Worker(
            account_id=account, worker_id='ZZ1', full_name='Zz Mazdoor', phone='9000000000',
            department='Zz', position='Zz', pay_type='daily', daily_rate=500, status='active',
            employee_type='Daily Wage', join_date=today_ist() - timedelta(days=30)))
    db.session.commit()
check('with workers, the bell says so', bell(owner), NONE)
with app.app_context():
    db.session.get(m.Account, ACC).created_at = None
    db.session.commit()
check('also when nobody knows how old the business is', bell(owner), NONE)
check('staff are not told, they cannot take one', (bell(staff), when(staff, '/profile')),
      (None, None))

print('\n== asking is not having ==')
check('the zip is sent', owner.get('/settings/backup').data[:2], b'PK')
check('and nothing is written yet', last(ACC), None)
check('opening the address does nothing', owner.get('/settings/backup/saved').status_code, 405)
staff.post('/settings/backup/saved')
app.test_client().post('/settings/backup/saved')
check('staff and strangers cannot say it is saved', last(ACC), None)

print('\n== the phone has it ==')
TODAY = format_date(today_ist(), '%d %b %Y', 'en')
got = owner.post('/settings/backup/saved')
check('the answer is the date', got.get_json(), {'success': True, 'when': TODAY})
check('Profile and Settings show it', (when(owner, '/profile'), when(owner, '/settings')),
      (TODAY, TODAY))
check('the bell is quiet', bell(owner), None)
check('the other business has none of it', (last(THEIRS), bell(other)), (None, NONE))

print('\n== the days go by ==')
last(ACC, days_ago(6))
check('six days: quiet', bell(owner), None)
last(ACC, days_ago(7))
check('seven: the bell says how old', bell(owner), 'The last backup is 7 days old.')
check('Profile shows that day and not today', when(owner, '/profile'),
      format_date(today_ist() - timedelta(days=7), '%d %b %Y', 'en'))
app.config['WTF_CSRF_ENABLED'] = True
check('without this page\'s token it is refused',
      owner.post('/settings/backup/saved').status_code in (302, 400), True)
check('and the date stays', (now_ist() - last(ACC)).days, 7)

# --- the phone's own side -------------------------------------------------
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://127.0.0.1:%d' % server.server_port
EXE = os.environ.get('UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
CHROME = 'Mozilla/5.0 (Linux; Android 14; Pixel) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36'
APP = CHROME.replace('Pixel', 'Pixel; wv') + ' SmartWorkerApp/1'
# The app as its page sees it (test_downloads.py keeps the same one).
with open(os.path.join(ROOT, 'tests', 'test_downloads.py'), encoding='utf-8') as fh:
    SHELL = re.search(r'SHELL = """(.*?)"""', fh.read(), re.S).group(1)
BANNER = '[data-backup-due]'
PRESS = BANNER + ' button'


def fresh(ago=12):
    last(ACC, days_ago(ago))


def age():
    return (now_ist() - last(ACC)).days


with sync_playwright() as p:
    br = p.chromium.launch(executable_path=EXE, args=['--no-sandbox'])

    def phone(ua, bridge=None, worker='block'):
        fresh()
        ctx = br.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True,
                             has_touch=True, service_workers=worker, user_agent=ua)
        pg = ctx.new_page()
        pg.goto(B + '/login')
        pg.fill('input[name=username]', OWNER)
        pg.fill('input[name=password]', PASSWORD)
        pg.click('#signin-form button[type=submit]')
        pg.wait_for_url(lambda u: '/login' not in u)
        pg.evaluate("""() => fetch('/language/hi', {method: 'POST',
            body: new URLSearchParams({csrf_token: document.querySelector(
                'meta[name=csrf-token]').content})}).then(() => 0)""")
        pg.goto(B + '/notifications')
        pg.wait_for_selector(PRESS)
        if bridge is not None:
            pg.evaluate(SHELL, bridge)
        return ctx, pg

    print('\n== pressed, in a browser ==')
    ctx, pg = phone(CHROME, worker='allow')
    pg.wait_for_function('() => navigator.serviceWorker.controller')
    for path in ('/profile', '/settings', '/notifications'):       # kept on the phone, old
        pg.goto(B + path)
    box = pg.locator(PRESS).bounding_box()
    check('the words are Hindi', 'पिछला बैकअप 12 दिन पुराना है।' in pg.inner_text(BANNER), True)
    check('the button is big enough and on the screen',
          (box['height'] >= 44, box['x'] + box['width'] <= 360), (True, True))
    check('nothing runs off the side', pg.evaluate(
        '() => document.documentElement.scrollWidth <= innerWidth'), True)
    if os.environ.get('SHOT'):
        pg.screenshot(path=os.environ['SHOT'])
    with pg.expect_download() as file:
        pg.tap(PRESS)
    check('a zip arrives', file.value.suggested_filename.endswith('.zip'), True)
    pg.wait_for_selector(BANNER, state='detached')
    check('the date is written and the banner goes', age(), 0)
    pg.wait_for_timeout(16000)          # past the time in which pages are asked for afresh
    pg.goto(B + '/notifications')
    check('it does not come back from the kept page', pg.locator(BANNER).count(), 0)
    pg.goto(B + '/profile')
    check('nor does the old date on Profile', pg.inner_text('[data-backup-when]'),
          format_date(today_ist(), '%d %b %Y', 'hi'))
    ctx.close()

    print('\n== in the app ==')
    ctx, pg = phone(APP, True)
    pg.tap(PRESS)
    pg.wait_for_selector(BANNER, state='detached')
    check('in Downloads: written', age(), 0)
    ctx.close()

    ctx, pg = phone(APP, False)
    pg.tap(PRESS)
    pg.wait_for_selector('#ms-toasts .ms-toast')
    pg.wait_for_timeout(700)
    check('an old app that hides the file: not written, still told',
          (age(), pg.locator(BANNER).count()), (12, 1))
    ctx.close()

    print('\n== the signal goes ==')
    ctx, pg = phone(CHROME)
    pg.route('**/settings/backup', lambda r: r.abort())
    pg.tap(PRESS)
    pg.wait_for_selector('#ms-toasts .ms-toast')
    pg.wait_for_timeout(500)
    check('no file: not written, still told', (age(), pg.locator(BANNER).count()), (12, 1))
    pg.unroute('**/settings/backup')
    pg.route('**/settings/backup/saved', lambda r: r.abort())
    with pg.expect_download():
        pg.tap(PRESS)
    pg.wait_for_timeout(700)
    check('file saved, answer lost: the old date stays', (age(), pg.locator(BANNER).count()),
          (12, 1))
    ctx.close()

    print('\n== from Settings ==')
    ctx, pg = phone(CHROME)
    pg.goto(B + '/settings')
    with pg.expect_download():
        pg.evaluate("() => document.querySelector('[data-export-url*=backup]').click()")
    today = format_date(today_ist(), '%d %b %Y', 'hi')
    pg.wait_for_function('(d) => document.querySelector("[data-backup-when]").textContent === d',
                         arg=today)
    check('the date changes on the screen', age(), 0)
    br.close()
server.shutdown()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('ALL PASS')
