"""A worker can be added with no signal, and marked and paid the same morning.

The form said "not saved, do it again when the internet is back", so whoever
came to the site for the first time could not be marked that day. Now he stays
on the phone and is on its lists at once. When the signal is back he goes
first, and then what was marked and paid for him, under the number the server
gave him.

Checked in a browser with the service worker on: that the form opens though
nobody had opened it, what is kept and what is not (a whole Aadhaar number),
every screen he belongs on, that he is added once when the answer was lost,
what happens when the server does not accept him, that he can be put right or
removed with all that is his, and the day on a form kept since yesterday.

Runs on a database of its own, made here and thrown away.
"""
import io
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import timeutil  # noqa: E402

# It is eight in the morning. From ten past nine until ten somebody marked present
# off a list is written down as late, which is right, and this stopped every day
# at that hour.
AHEAD = timeutil.now_ist().replace(hour=8, minute=0) - timeutil.now_ist()


class Clock(datetime):
    @staticmethod
    def now(tz=None):
        return datetime.now(tz) + AHEAD


timeutil.datetime = Clock

import main  # noqa: E402,F401
import authguard  # noqa: E402
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from flask import request  # noqa: E402
from PIL import Image  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
OWNER, MUNSHI = '9811102911', '9811102912'
T = R.today_ist()
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    for n, name in enumerate(('रामू यादव', 'सलीम ख़ान', 'कमला देवी')):
        db.session.add(m.Worker(account_id=ACC, worker_id='CO00%d' % (n + 1), full_name=name, phone='981180010%d' % n, department='Construction', position='Helper',
                                employee_type='Daily Wage', status='active', join_date=T - timedelta(days=60), pay_type='daily', daily_rate=500))
    munshi = m.User(username=MUNSHI, email='mu@x.test', phone=MUNSHI, full_name='Mu', role='attendance', account_id=ACC)
    munshi.set_password('malik12345')
    db.session.add(munshi)
    db.session.commit()
    OLD = [w.id for w in m.Worker.query.filter_by(account_id=ACC).order_by(m.Worker.id)]

LOST = set()        # addresses whose answer does not arrive, though it was written
BUSY = set()        # addresses nobody answers at, and nothing is written
SLOW = []           # the form of a new worker is not answered for as many seconds
CAME = []           # what reached the server, in order


@app.before_request
def _slow():
    if SLOW and request.path == '/add_worker' and request.method == 'GET':
        time.sleep(SLOW[0])
    if request.method == 'POST' and request.path in BUSY:
        return 'busy', 503
    return None


@app.after_request
def _line(response):
    if request.method == 'POST' and 'X-Once' in request.headers:
        CAME.append(request.path)
        if request.path in LOST:
            response.status_code = 504
    return response


def man(name):
    """The new men of that name, and what is written for them."""
    with app.app_context():
        found = []
        for w in m.Worker.query.execution_options(include_all_tenants=True).filter_by(full_name=name):
            marks = [(r.date - T).days for r in m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=w.id)]
            kinds = [r.status for r in m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=w.id)]
            paid = [t.amount for t in m.WorkerTransaction.query.execution_options(include_all_tenants=True).filter_by(worker_id=w.id)]
            found.append(dict(id=w.id, code=w.worker_id, rate=w.daily_rate, card=w.aadhaar_number, photo=bool(w.profile_image), phone=w.phone,
                              since=(w.join_date - T).days, marks=list(zip(marks, kinds)), paid=paid))
        return found


def picture(name, size=(1800, 2400)):
    path = os.path.join(tempfile.gettempdir(), name)
    # Noise, so that it is as heavy as one off a camera.
    Image.frombytes('RGB', size, os.urandom(size[0] * size[1] * 3)).save(path, quality=80)
    return path


app.config['WTF_CSRF_ENABLED'] = True
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://localhost:%d' % server.server_port
KEPT = """() => new Promise((done) => { const q = indexedDB.open('smartworker-offline', 1);
    q.onsuccess = () => { q.result.transaction('sync-queue').objectStore('sync-queue').getAll().onsuccess = (e) => { q.result.close();
        done(e.target.result.map((one) => ({url: one.url, body: one.body, photo: one.photo ? one.photo.size : 0, refused: one.refused || ''}))); }; }; })"""
YESTERDAY = """async (day) => { for (const k of await caches.keys()) { const c = await caches.open(k);
    for (const r of await c.keys()) { if (!r.url.endsWith('/add_worker')) continue;
        const res = await c.match(r); const h = new Headers(res.headers); h.set('X-Kept-At', String(Date.now() - day));
        let body = (await res.text()).replace(/data-drawn="(\\d+)"/, (_, n) => `data-drawn="${Number(n) - day}"`);
        for (const [a, b] of window.DAYS) body = body.split('value="' + a + '"').join('value="' + b + '"');
        await c.put(r, new Response(body, {status: 200, headers: h})); } } }"""
exe = os.environ.get('UX_CHROME')

with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    wrong = []

    def phone(who):
        authguard.reset_for_tests()
        c = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, device_scale_factor=2 if SHOTS else 1)
        tab = c.new_page()
        tab.set_default_timeout(9000)
        tab.asked = []
        tab.on('dialog', lambda d: (tab.asked.append(d.message), d.accept()))
        tab.on('pageerror', lambda e: wrong.append(str(e)[:200]))
        tab.goto(B + '/login')
        tab.evaluate("""() => fetch('/language/hi', {method: 'POST', headers: {'X-CSRFToken': document.querySelector('meta[name=csrf-token]').content}})
            .then(() => navigator.serviceWorker.ready).then(() => 0)""")
        tab.goto(B + '/login')
        tab.fill('[name=username]', who)
        tab.fill('[name=password]', 'malik12345')
        tab.keyboard.press('Enter')
        tab.wait_for_url(lambda u: '/login' not in u)
        tab.wait_for_function('() => navigator.serviceWorker.controller')
        return tab

    def until(found, seconds=12):
        end = time.time() + seconds
        while time.time() < end:
            if found():
                return True
            tab.wait_for_timeout(60)
        return False

    def shot(name):
        if SHOTS:
            tab.wait_for_timeout(600)
            tab.screenshot(path=os.path.join(SHOTS, name + '.png'))

    def go(path):
        tab.locator('.app-bottom-nav a[href="%s"]' % path).tap()
        tab.wait_for_url('**' + path)
        tab.wait_for_timeout(250)

    def add(name, mobile, rate='450', photo=None, **more):
        """From the list of workers, the way it is done."""
        go('/workers')
        tab.locator('header a[href="/add_worker"]').tap()
        tab.wait_for_selector('#worker-form [name=full_name]')
        tab.wait_for_timeout(150)
        for field, value in dict(full_name=name, phone=mobile, position='Helper').items():
            tab.fill('#worker-form [name=%s]' % field, value)
        tab.select_option('#worker-form [name=department]', 'Construction')
        tab.select_option('#worker-form [name=pay_type]', 'daily')
        tab.fill('#worker-form [name=daily_rate]', rate)
        if more:
            tab.evaluate("document.getElementById('more-details').open = true")
        for field, value in more.items():
            tab.fill('#worker-form [name=%s]' % field, value)
        if photo:
            tab.set_input_files('#worker-photo-input', photo)

    def save():
        tab.evaluate("document.activeElement.blur()")
        tab.locator('header button[form=worker-form]').tap()

    def text(where):
        return ' '.join(tab.inner_text(where).split())

    def first_row():
        """The new man's, once he is drawn."""
        tab.wait_for_selector('.ep-row[data-new-man]')
        return tab.locator('.ep-row').first

    tab = phone(OWNER)

    print('== with no signal ==')
    # The whole app comes to the phone by itself (wholeapp.js); not waited for here.
    until(lambda: tab.evaluate('!!window.wholeApp'))
    tab.evaluate('() => wholeApp()')
    check('the form is on the phone, though nobody has opened it', until(lambda: tab.evaluate(
          "async () => !!(await caches.match('/add_worker', {ignoreVary: true}))"), 30))
    until(lambda: tab.evaluate("async () => !!((await phoneKeep.get('whole-app')) || {}).whole"), 30)
    tab.context.set_offline(True)
    tab.wait_for_selector('#offline-indicator:not(.hidden)')
    add('सोनू मिस्त्री', '9811800200', photo=picture('sonu.jpg'), aadhaar_number='123456789012')
    check('it opens on today', tab.input_value('[name=join_date]'), T.isoformat())
    CAME.clear()
    save()
    save()              # pressed twice, while the photo is made small
    tab.wait_for_url('**/workers')
    tab.wait_for_selector('#men-waiting button')
    check('saved: on to the list, and he is at the top of it, waiting', text('#men-waiting button'), 'सोनू मिस्त्री Helper • निर्माण फ़ोन में सेव है, भेजना बाक़ी')
    check('it is said', until(lambda: 'नया मज़दूर इस फ़ोन में सेव हो गया. सिग्नल आते ही अपने आप जुड़ जाएगा।' in tab.inner_text('body'), 3))
    note = tab.locator('.sync-toast').bounding_box()
    check('  over the bar at the foot and not on it, two lines tall, and gone at a touch', (note['y'] + note['height'] < tab.locator('.app-bottom-nav').bounding_box()['y'],
          note['height'] < 80, tab.locator('.sync-toast').tap(), tab.locator('.sync-toast').count()), (True, True, None, 0))
    shot('mazdoor')
    kept = tab.evaluate(KEPT)
    check('on the phone: one entry, a small photo, four figures of the Aadhaar and no token',
          (len(kept), 5000 < kept[0]['photo'] < 400000, 'aadhaar_number=9012' in kept[0]['body'], '12345678' in str(kept), 'csrf' in kept[0]['body']),
          (1, True, True, False, False))

    go('/dashboard')
    until(lambda: tab.inner_text('[data-count=all]') == '4', 4)
    check('Home counts him: four, all of them left to mark', (tab.inner_text('[data-count=all]'), text('#left-to-mark')), ('4', 'बाक़ी: 4'))
    go('/attendance')
    first_row()
    check('Attendance has him first, not marked, and counts him', (text('.ep-row .ep-name >> nth=0'), text('.ep-row [data-role=meta] >> nth=0'), tab.inner_text('#ep-stat-unmarked'),
          first_row().locator('.ep-pill').count()), ('सोनू मिस्त्री', 'नया मज़दूर · नहीं लगी', '4', 5))
    shot('hazri')
    first_row().locator('[data-status=present]').tap()
    tab.wait_for_function("() => document.getElementById('ep-stat-unmarked').textContent === '3'")
    check('marked: lit, kept here, and he can be sent home', (first_row().locator('.ep-pill-on').get_attribute('data-status'), text('.ep-row [data-role=meta] >> nth=0'),
          first_row().locator('.ep-gone').is_visible()), ('present', 'फ़ोन में सेव है, भेजना बाक़ी', True))
    shot('hazri_lagi')
    tab.locator('.sync-toast', has_text='हाज़िरी इस फ़ोन में सेव हो गई').tap()
    tab.locator('.ep-row[data-worker="%d"] [data-status=absent]' % OLD[0]).tap()
    tab.wait_for_function("() => document.getElementById('ep-stat-unmarked').textContent === '2'")
    tab.wait_for_timeout(400)
    check('that is said in words once, and then by each row: no note over the names to come', (tab.locator('.sync-toast').count(),
          'फ़ोन में सेव है' in tab.inner_text('.ep-row[data-worker="%d"]' % OLD[0])), (0, True))

    tab.goto(B + '/transactions')
    tab.evaluate("document.getElementById('txn-modal').classList.remove('hidden')")
    tab.wait_for_selector('#txn-worker option[data-new-man]', state='attached')
    who = tab.locator('#txn-worker option').nth(1)
    check('and money can be given to him', who.inner_text().strip(), 'सोनू मिस्त्री (नया मज़दूर)')
    tab.select_option('#txn-worker', who.get_attribute('value'))
    tab.select_option('#txn-type', 'advance')
    tab.fill('#txn-amount', '20000')
    tab.locator('#txn-modal button[type=submit]').tap()
    tab.wait_for_selector('#txn-waiting button')
    check('a nought too many is asked about, against a month of his pay', '₹13,500' in tab.asked[-1])
    check('it is on the list under his name', text('#txn-waiting button').startswith('सोनू मिस्त्री'))
    check('nothing has reached the server', (CAME, man('सोनू मिस्त्री')), ([], []))
    tab.locator('#offline-indicator').tap()
    tab.wait_for_selector('#entries-list button')
    check('behind the bar are four, his first', (tab.locator('#entries-list > div').count(), text('#entries-list > div >> nth=0')[:24]), (4, 'सोनू मिस्त्री नया मज़दूर'))
    shot('patti')
    tab.locator('#entries-modal [data-act=closeEntries]').tap()

    print('\n== the signal is back ==')
    go('/attendance')
    tab.context.set_offline(False)
    check('all of it goes, he before what is his', (until(lambda: not tab.evaluate(KEPT)), CAME[:2], sorted(CAME[2:])),
          (True, ['/add_worker', '/api/mark_attendance'], ['/api/mark_attendance', '/transactions/save']))
    now = man('सोनू मिस्त्री')
    check('he is there once, as he was written', (len(now), {k: now[0][k] for k in ('code', 'rate', 'card', 'photo', 'since')}),
          (1, dict(code='CO004', rate=450, card='9012', photo=True, since=0)))
    check('and what was marked and paid is his', (now[0]['marks'], now[0]['paid']), ([(0, 'present')], [20000]))
    check('it is said, with his ID', until(lambda: 'CO004' in tab.inner_text('body'), 4))
    row = tab.locator('.ep-row[data-worker="%d"]' % now[0]['id'])
    check('on the open screen he is one of the others now', (row.count(), row.locator('.ep-pill-on').get_attribute('data-status'),
          row.locator('.ep-name').get_attribute('href'), tab.locator('[data-new-man]').count(), tab.inner_text('#ep-stat-unmarked')),
          (1, 'present', '/worker/%d' % now[0]['id'], 0, '2'))
    row.locator('[data-status=half]').tap()
    check('and a press goes straight to the server', until(lambda: CAME[-1] == '/api/mark_attendance' and len(CAME) == 5))
    go('/workers')
    check('the list has him as one of its own', (until(lambda: 'CO004' in tab.inner_text('main')), tab.locator('#men-waiting button').count()), (True, 0))

    print('\n== he was added, and the answer did not come ==')
    LOST.add('/add_worker')
    add('नन्हे', '9811800201', photo=picture('nanhe.jpg'))
    save()
    tab.wait_for_url('**/workers')
    check('he stays on the phone', until(lambda: len(tab.evaluate(KEPT)) == 1))
    go('/attendance')
    first_row().locator('[data-status=late]').tap()
    check('his mark waits behind him', until(lambda: [one['url'] for one in tab.evaluate(KEPT)] == ['/add_worker', '/api/mark_attendance']))
    check('  though he is in already, once', len(man('नन्हे')), 1)
    tab.locator('.ep-row[data-worker="%d"] [data-status=leave]' % OLD[1]).tap()
    check('another man\'s mark does not wait for a photo that does not get through', (until(lambda: [k for _, k in man('सलीम ख़ान')[0]['marks']] == ['leave'], 6),
          until(lambda: [one['url'] for one in tab.evaluate(KEPT)] == ['/add_worker', '/api/mark_attendance'], 6)), (True, True))
    LOST.clear()
    tab.evaluate('syncPendingItems()')
    check('sent again: he is not added twice, and the mark is his', (until(lambda: not tab.evaluate(KEPT)), [(x['marks'], x['code']) for x in man('नन्हे')]),
          (True, [([(0, 'late')], 'CO005')]))
    check('  and he is on the open screen once', (until(lambda: tab.locator('.ep-row', has_text='नन्हे').count() == 1, 3),
          tab.locator('.ep-row', has_text='नन्हे').locator('.ep-pill-on').get_attribute('data-status')), (True, 'late'))

    print('\n== the app is closed between him and his mark ==')
    tab.context.set_offline(True)
    add('बंटी', '9811800205')
    save()
    tab.wait_for_url('**/workers')
    go('/attendance')
    first_row().locator('[data-status=leave]').tap()
    tab.wait_for_selector('.ep-row[data-new-man] .ep-pill-on')
    BUSY.add('/api/mark_attendance')
    tab.context.set_offline(False)
    check('he is in, the mark is not', (until(lambda: [one['url'] for one in tab.evaluate(KEPT)] == ['/api/mark_attendance']), [x['marks'] for x in man('बंटी')]), (True, [[]]))
    tab.wait_for_timeout(300)
    tab.goto(B + '/dashboard')
    BUSY.clear()
    tab.evaluate('syncPendingItems()')
    check('opened again, it is still his', (until(lambda: not tab.evaluate(KEPT)), [x['marks'] for x in man('बंटी')]), (True, [[(0, 'leave')]]))

    print('\n== the server does not accept him ==')
    tab.context.set_offline(True)
    add('छोटू', '9811800202', rate='99999999')
    save()
    tab.wait_for_url('**/workers')
    go('/attendance')
    first_row().locator('[data-status=present]').tap()
    tab.wait_for_selector('.ep-row[data-new-man] .ep-pill-on')
    tab.context.set_offline(False)
    check('the open screen says so', until(lambda: tab.locator('.ep-row[data-new-man]').count() == 1 and 'यह रेट सही नहीं लगता' in tab.inner_text('body'), 5))
    check('he stays, with the reason, and his mark waits', (until(lambda: any(one['refused'] for one in tab.evaluate(KEPT))), [bool(one['refused']) for one in tab.evaluate(KEPT)],
          man('छोटू')), (True, [True, False], []))
    go('/workers')
    check('the reason is on his card', 'रेट' in text('#men-waiting button') or 'ग़लत' in text('#men-waiting button'))
    sent = len(CAME)
    tab.evaluate('syncPendingItems()')
    tab.wait_for_timeout(700)
    check('nothing is sent over and over', len(CAME), sent)
    tab.locator('#men-waiting button').tap()
    tab.locator('#entries-list button', has_text='ठीक करें').first.tap()
    tab.wait_for_selector('#worker-form[data-entry]')
    check('"Correct" opens the form as he was written, with the reason', [tab.input_value('#worker-form [name=%s]' % f) for f in ('full_name', 'phone', 'department', 'pay_type', 'daily_rate')]
          + [tab.locator('#worker-form > p').count()], ['छोटू', '9811800202', 'Construction', 'daily', '99999999', 1])
    shot('theek')
    tab.fill('#worker-form [name=daily_rate]', '400')
    LOST.add('/add_worker')
    save()
    until(lambda: man('छोटू'))
    LOST.clear()
    tab.evaluate('syncPendingItems()')
    check('put right he goes, and his mark after him', (until(lambda: not tab.evaluate(KEPT)), [(x['rate'], x['marks']) for x in man('छोटू')]), (True, [(400, [(0, 'present')])]))
    tab.wait_for_timeout(500)
    check('  and though that answer was lost, nobody says the change was', 'पहले ही जुड़ चुके थे' in tab.inner_text('body'), False)

    print('\n== put right while he waits ==')
    LOST.add('/add_worker')
    add('मुन्नी', '9811800203', rate='300')
    save()
    tab.wait_for_url('**/workers')
    until(lambda: len(tab.evaluate(KEPT)) == 1)
    tab.context.set_offline(True)
    LOST.clear()
    tab.locator('#men-waiting button').tap()
    tab.locator('#entries-list button', has_text='ठीक करें').tap()
    tab.wait_for_selector('#worker-form[data-entry]')
    tab.fill('#worker-form [name=daily_rate]', '350')
    save()
    tab.wait_for_url('**/workers')
    check('still one entry, with the new figure', [one['body'].count('daily_rate=350') for one in tab.evaluate(KEPT)], [1])
    tab.context.set_offline(False)
    until(lambda: not tab.evaluate(KEPT))
    until(lambda: 'मुन्नी इस बदलाव से पहले ही जुड़ चुके थे' in tab.inner_text('body'), 4)
    tab.wait_for_timeout(2500)          # meanwhile the list has come again, with him in it
    check('he had been saved before the change: that is said, long enough to be read', (len(man('मुन्नी')), man('मुन्नी')[0]['rate'],
          tab.locator('main h2', has_text='मुन्नी').count(), 'मुन्नी इस बदलाव से पहले ही जुड़ चुके थे' in tab.inner_text('body')), (1, 300, 1, True))

    print('\n== removed ==')
    go('/attendance')
    tab.wait_for_function("() => !document.querySelector('[data-new-man]')")
    before = tab.inner_text('#ep-stat-unmarked')
    tab.context.set_offline(True)
    tab.locator('.ep-now button', has_text='सब घर गए').tap()
    tab.wait_for_timeout(200)
    bad = os.path.join(tempfile.gettempdir(), 'heic.jpg')
    with open(bad, 'wb') as f:
        f.write(os.urandom(4000))
    add('गलत नाम', '9811800204', photo=bad)
    save()
    tab.wait_for_url('**/workers')
    check('a photo the phone cannot read does not stop him, and is not passed over', (until(lambda: 'फ़ोटो नहीं रखी जा सकी' in tab.inner_text('body'), 3),
          [one['photo'] for one in tab.evaluate(KEPT) if one['url'] == '/add_worker']), (True, [0]))
    go('/attendance')
    first_row()
    check('"all of them", pressed before he was added, is not about him', (text('.ep-row [data-role=meta] >> nth=0'), int(tab.inner_text('#ep-stat-unmarked')) - int(before)),
          ('नया मज़दूर · नहीं लगी', 1))
    first_row().locator('[data-status=present]').tap()
    tab.wait_for_selector('.ep-row[data-new-man] .ep-pill-on')
    tab.locator('#offline-indicator').tap()
    tab.locator('#entries-list > div', has_text='गलत नाम').first.locator('button', has_text='हटाएँ').tap()
    check('it is asked, with what goes along', until(lambda: 'गलत नाम को फ़ोन से हटाएँ? उनकी यहाँ लिखी हाज़िरी और पैसा भी हट जाएगा: 1।' in tab.asked, 3))
    check('he is gone with his mark, and the count is as before', (until(lambda: tab.locator('[data-new-man]').count() == 0, 4),
          sum('new-' in one['body'] or one['url'] == '/add_worker' for one in tab.evaluate(KEPT)), tab.inner_text('#ep-stat-unmarked')), (True, 0, before))
    tab.context.set_offline(False)
    until(lambda: not tab.evaluate(KEPT))
    check('  and nothing of him reached the server', man('गलत नाम'), [])

    print('\n== a form kept since yesterday ==')
    tab.goto(B + '/add_worker')
    tab.wait_for_timeout(400)
    day = T - timedelta(days=1)
    tab.evaluate('(days) => { window.DAYS = days; }', [[T.isoformat(), day.isoformat()], [T.replace(day=1).isoformat(), day.replace(day=1).isoformat()]])
    tab.context.set_offline(True)
    tab.evaluate(YESTERDAY, 86400 * 1000)
    tab.goto(B + '/add_worker')
    check('he joins today, not the day it was drawn', until(lambda: (tab.input_value('[name=join_date]'), tab.input_value('#account-from'))
          == (T.isoformat(), T.replace(day=1).isoformat()), 4))
    tab.context.set_offline(False)
    tab.goto(B + '/workers')
    SLOW.append(7)
    began = time.time()
    tab.locator('header a[href="/add_worker"]').tap()
    tab.wait_for_selector('#worker-form [name=full_name]')
    check('on a line that carries nothing it opens as well, in %.1f s' % (time.time() - began), time.time() - began < 6)
    SLOW.clear()
    check('no script failed', wrong, [])
    tab.context.close()

    print('\n== a munshi ==')
    tab = phone(MUNSHI)
    tab.goto(B + '/attendance')
    check('he has no such row: he may not add anybody', (tab.locator('.ep-row').count() > 0, tab.locator('#ep-new').count()), (True, 0))
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
