"""A copy of the business on the owner's phone, one a day, the last three.

The database could be gone with the server, and the only copy was one the owner
had to remember to take. Now the phone fetches one by itself. Checked here in a
browser: that it is made, that a half-arrived one does no harm, that three days
are kept, that it is there with no signal and carries what had not been sent,
that nobody else sees it, that signing out removes it, and that it goes back
into a new account after the database is lost.

Runs on a database of its own, made here and thrown away.
"""
import io
import json
import logging
import os
import re
import sys
import tempfile
import threading
import zipfile
from datetime import timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import now_ist, today_ist  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, MUNSHI, PASSWORD = '9811102301', '9811102302', 'malik12345'
SHOTS = os.environ.get('SHOTS')
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


def business(mobile, workers):
    with app.app_context():
        acc = R.create_owner('Zz Malik', mobile, 'Zz Crusher', None, PASSWORD).account_id
        for n in range(workers):
            w = m.Worker(account_id=acc, worker_id='PC%d' % n, full_name='मज़दूर %d' % n, phone='98111%05d' % n,
                         department='Crushing', position='Helper', pay_type='daily', daily_rate=500, status='active',
                         employee_type='Daily Wage', join_date=today_ist() - timedelta(days=20))
            db.session.add(w)
            db.session.flush()
            for d in range(1, 11):
                db.session.add(m.AttendanceRecord(account_id=acc, worker_id=w.id, date=today_ist() - timedelta(days=d),
                                                  status='present'))
        db.session.commit()
        return acc


A = business(OWNER, 3)
with app.app_context():
    munshi = m.User(username='zzmunshi', email='mu@x.test', phone=MUNSHI, full_name='Mu', role='attendance', account_id=A)
    munshi.set_password(PASSWORD)
    db.session.add(munshi)
    db.session.commit()

MODE = {'cut': False, 'asked': 0}


@app.after_request
def cut_short(res):
    """The signal goes half way through the file."""
    if res.mimetype == 'application/zip':
        MODE['asked'] += 1
        if MODE['cut']:
            res.set_data(res.get_data()[:-400])
    return res


app.config['WTF_CSRF_ENABLED'] = True
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = 'http://localhost:%d' % server.server_port
KEPT = "() => phoneCopies().then((all) => all.map((one) => one.day))"
# As if the newest copy had been made so many days ago.
OLDER = """(days) => phoneCopies().then((all) => new Promise((done) => {
    const open = indexedDB.open('smartworker-backup', 1);
    open.onsuccess = () => { const tx = open.result.transaction('copies', 'readwrite'), box = tx.objectStore('copies');
        const one = all[0]; box.delete(one.key);
        const day = new Date(Date.parse(one.day) - days * 864e5).toISOString().slice(0, 10);
        box.put(Object.assign({}, one, {day, taken: day + one.taken.slice(10), key: one.mark + ':' + day}));
        tx.oncomplete = () => { open.result.close(); done(); }; }; }))"""


def day(n):
    return (today_ist() - timedelta(days=n)).isoformat()


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get(
        'UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'))
    ctx = browser.new_context(viewport={'width': 360, 'height': 760}, accept_downloads=True,
                              device_scale_factor=2 if SHOTS else 1)
    page, wrong = ctx.new_page(), []
    page.on('pageerror', lambda e: wrong.append(str(e)))

    def sign_in(who):
        page.goto(URL + '/login')
        page.fill('[name=username]', who)
        page.fill('[name=password]', PASSWORD)
        page.keyboard.press('Enter')
        page.wait_for_url(re.compile('/(dashboard|attendance|setup|me)'))
        page.wait_for_function('() => !!window.phoneCopies')

    def until(script, seconds=40):
        for _ in range(seconds * 4):
            if page.evaluate(script):
                return True
            page.wait_for_timeout(250)
        return False

    def shot(name):
        if SHOTS:
            page.wait_for_timeout(400)
            page.screenshot(path=os.path.join(SHOTS, name + '.png'))

    print('Made by itself')
    sign_in(OWNER)
    page.evaluate("""() => fetch('/language/hi', {method: 'POST', headers: {
        'X-CSRFToken': document.querySelector('meta[name=csrf-token]').content}})""")
    page.goto(URL + '/dashboard')
    check('none yet', page.evaluate(KEPT), [])
    MODE['cut'] = True
    check('half a file is not kept', [page.evaluate('() => takePhoneCopy()'), page.evaluate(KEPT)], [False, []])
    MODE['cut'] = False
    page.goto(URL + '/dashboard')
    until('() => phoneCopies().then((all) => all.length === 1)')
    check('a while after opening, there is one, of today', page.evaluate(KEPT), [day(0)])
    asked = MODE['asked']
    check('and no second one the same day', [page.evaluate('() => takePhoneCopy()'), MODE['asked']], [False, asked])

    print('Three days')
    for back in (3, 2, 1):
        page.evaluate(OLDER, back)
        page.goto(URL + '/dashboard')
        page.wait_for_function('() => !!window.takePhoneCopy')
        if back > 1:
            page.evaluate('() => takePhoneCopy()')
    check('three, and today not yet', page.evaluate(KEPT), [day(1), day(2), day(3)])
    MODE['cut'] = True
    page.evaluate('() => takePhoneCopy()')
    check('a half one takes nothing away', page.evaluate(KEPT), [day(1), day(2), day(3)])
    MODE['cut'] = False
    page.goto(URL + '/settings')
    page.wait_for_function('() => !!window.takePhoneCopy')
    page.evaluate('() => takePhoneCopy()')
    check('a whole one: the oldest goes', page.evaluate(KEPT), [day(0), day(1), day(2)])

    print('On the screen')
    page.wait_for_selector('[data-copy]')
    check('three lines in Settings', page.locator('[data-copy]').count(), 3)
    check('  with no English', re.findall('[A-Za-z]{3,}', page.inner_text('[data-phone-copies]')), [])
    page.locator('[data-phone-copies]').scroll_into_view_if_needed()
    shot('copy')
    with page.expect_download() as got:
        page.locator('[data-copy] [data-copy-do=save]').nth(1).click()
    first = zipfile.ZipFile(got.value.path())
    check('downloaded whole', [first.testzip(), 'workers.csv' in first.namelist()], [None, True])
    page.wait_for_timeout(700)
    with app.app_context():
        when = db.session.get(m.Account, A).last_backup_at
    check('the backup is of that day, not of today', when and when.date().isoformat(), day(1))

    print('With no signal')
    page.goto(URL + '/attendance')
    page.wait_for_selector('.ep-row [data-status=present]')
    page.wait_for_timeout(800)
    page.goto(URL + '/settings')
    page.wait_for_timeout(800)
    page.goto(URL + '/attendance')
    page.wait_for_selector('.ep-row [data-status=present]')
    ctx.set_offline(True)
    page.locator('.ep-row [data-status=present]').first.click()
    until('() => entriesHere().then((h) => h.waiting.length === 1)')
    page.goto(URL + '/settings')
    page.wait_for_selector('[data-copy]')
    with page.expect_download() as got:
        page.locator('#section-company [data-export-url="/settings/backup"]').click()
    saved = open(got.value.path(), 'rb').read()
    last = zipfile.ZipFile(io.BytesIO(saved))
    check('the button gives the copy on the phone', [last.testzip(), got.value.suggested_filename],
          [None, 'smartworker-backup-%s.zip' % day(0)])
    page.wait_for_timeout(300)
    check('  and says it is a copy', 'की कॉपी है' in page.inner_text('body'))
    left = json.loads(last.read('not_on_the_server_yet.json'))
    check('with what had not been sent', [len(left), left[0]['entry'].get('status')], [1, 'present'])
    check('  and no token in it', re.findall('(?i)csrf|token|password', json.dumps(left)), [])
    check('no password in the whole of it', [n for n in last.namelist() if b'password_hash' in last.read(n)], [])
    ctx.set_offline(False)
    until('() => entriesHere().then((h) => h.waiting.length === 0)')

    print('Nobody else')
    LEFT = """new Promise((done) => { const open = indexedDB.open('smartworker-backup', 1);
        open.onupgradeneeded = () => open.result.createObjectStore('copies', {keyPath: 'key'});
        open.onsuccess = () => { const all = open.result.transaction('copies').objectStore('copies').getAll();
            all.onsuccess = () => { open.result.close(); done(all.result.length); }; }; })"""
    check('it goes with signing out, a copy on its way at that moment too', page.evaluate("""async () => {
        const token = document.querySelector('meta[name=csrf-token]').content;
        await %s; await new Promise((r) => { const d = indexedDB.deleteDatabase('smartworker-backup'); d.onsuccess = d.onerror = r; });
        const coming = takePhoneCopy();
        await fetch('/logout', {method: 'POST', headers: {'X-CSRFToken': token}});
        await coming; await new Promise((r) => setTimeout(r, 300));
        return %s; }""" % (LEFT, LEFT)), 0)
    sign_in(MUNSHI)
    asked = MODE['asked']
    check('a munshi: none, and none asked for', [page.evaluate(KEPT), page.evaluate('() => takePhoneCopy()'), MODE['asked']],
          [[], False, asked])
    page.evaluate("""() => fetch('/logout', {method: 'POST', headers: {
        'X-CSRFToken': document.querySelector('meta[name=csrf-token]').content}})""")

    print('The server has lost everything')
    sign_in(OWNER)
    page.evaluate('() => takePhoneCopy()')
    check('a copy is there', page.evaluate(KEPT), [day(0)])
    with app.app_context():
        for t in reversed(db.metadata.sorted_tables):
            db.session.execute(t.delete())
        db.session.commit()
    page.goto(URL + '/dashboard')
    page.wait_for_timeout(1500)
    page.goto(URL + '/dashboard')
    page.wait_for_url('**/login*')
    B = business('9811102309', 0)
    sign_in('9811102309')
    page.goto(URL + '/settings/restore')
    page.wait_for_timeout(500)
    check('somebody else on this phone is not offered it', page.is_visible('[data-phone-copies]'), False)
    page.goto(URL + '/dashboard')
    page.wait_for_timeout(500)
    check('  nor told of it on Home', [page.locator('#first-worker').count(), page.is_visible('[data-old-business]')], [1, False])
    ctx.clear_cookies()
    C = business(OWNER, 0)
    sign_in(OWNER)
    page.evaluate("""() => fetch('/language/hi', {method: 'POST', headers: {
        'X-CSRFToken': document.querySelector('meta[name=csrf-token]').content}})""")
    page.goto(URL + '/dashboard')
    page.wait_for_selector('[data-old-business]', state='visible')
    said = page.inner_text('[data-old-business]')
    check('Home, with nobody in it, says that the business is on this phone, and of which day',
          ['आपका पुराना हिसाब इस फ़ोन में है' in said, str(today_ist().day) in said, bool(re.search('[A-Za-z]{3}', said))], [True, True, False])
    shot('ghar')
    page.click('[data-old-business] a')
    page.wait_for_selector('[data-copy]')
    check('an empty account does not write over it', [page.evaluate('() => takePhoneCopy()'), page.evaluate(KEPT)],
          [False, [day(0)]])
    shot('wapas')
    page.click('[data-copy] [data-copy-do=load]')
    page.wait_for_selector('text=हाँ')
    page.locator('form', has=page.locator('[value=load]')).locator('button').click()
    page.wait_for_timeout(2500)
    with app.app_context():
        q = lambda model: model.query.execution_options(include_all_tenants=True).filter_by(account_id=C).count()  # noqa: E731
        check('the same owner in a new account: all of it is back', [q(m.Worker), q(m.AttendanceRecord)], [3, 31])
    page.goto(URL + '/dashboard')
    check('and Home is what it always was', page.locator('[data-old-business], #first-worker').count(), 0)
    check('no error on the pages', wrong, [])
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
