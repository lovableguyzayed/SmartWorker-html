"""A munshi adds a new worker at the gate, on the phone, with a signal and without.

The rules, the pay and what the owner is told are in test_munshi_adds.py. Here
it is the screens, pressed with a finger, with the service worker on: how many
presses it takes, that the form is on the phone though nobody has opened it,
that somebody added with no signal is on the day's list at once and is marked
there, that they arrive once and the mark is theirs, what is seen when the
owner has to be asked, and a form kept since yesterday. And that a worker added
so is the same as one the owner adds with only the boxes on top filled in.

Runs on a database of its own, made here and thrown away.
"""
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, time as clock, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import timeutil  # noqa: E402

# Eight in the morning: later, a mark off the list is the register being filled.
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
import terms  # noqa: E402
from app import app, db  # noqa: E402
from flask import request  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
OWNER, IMRAN, BOTH = '9811106101', '9811106102', '9811106103'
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
    A, B = [m.Site(account_id=ACC, name=name) for name in ('क्रशर प्लांट', 'खदान')]
    db.session.add_all([A, B])
    db.session.flush()
    for phone, name, sites in ((IMRAN, 'इमरान', None), (BOTH, 'दिनेश', '%d,%d' % (A.id, B.id))):
        user = m.User(username=phone, email=phone + '@x.test', phone=phone, full_name=name, role='attendance', account_id=ACC, can_add_workers=True, assigned_site_ids=sites)
        user.set_password('malik12345')
        db.session.add(user)
    for n, (name, status) in enumerate([('अशोक', 'active'), ('बबलू', 'active'), ('गोपाल', 'active'), ('हरीश', 'inactive')]):
        w = m.Worker(account_id=ACC, worker_id='CO00%d' % (n + 1), full_name=name, phone='981110620%d' % n, department='Construction', position='हेल्पर', employee_type='Daily Wage',
                     status=status, left_on=T - timedelta(days=9) if status == 'inactive' else None, join_date=T - timedelta(days=60), pay_type='daily', daily_rate=500,
                     start_time=clock(8), end_time=clock(17), late_free_minutes=10)
        db.session.add(w)
        db.session.flush()
        db.session.add(m.ProjectAssignment(account_id=ACC, worker_id=w.id, site_id=(A, B)[n % 2].id, start_date=T - timedelta(days=60)))
    # The hours of the business, a fine and the extra for a closed day.
    db.session.add(m.CompanySetting(account_id=ACC, name='Zz', shift_start=clock(8), shift_end=clock(17), late_free_minutes=15, late_fine_type='hour', late_fine=40,
                                    holiday_method='hourly_percent', holiday_percent=50))
    db.session.commit()

LOST = set()        # addresses whose answer does not arrive, though it was written
CAME = []           # what reached the server, in order
ASKED = set()       # the screens the munshi's phone has asked for


@app.after_request
def _line(response):
    if request.method == 'GET' and not request.path.startswith('/static/'):
        ASKED.add(request.path)
    if request.method == 'POST' and 'X-Once' in request.headers:
        CAME.append(request.path)
        if request.path in LOST:
            response.status_code = 504
    return response


def every(model, **by):
    return db.session.query(model).execution_options(include_all_tenants=True).filter_by(**by).all()


def man(name):
    with app.app_context():
        return [dict(id=w.id, code=w.worker_id, phone=w.phone, since=(w.join_date - T).days, at=[a.site_id for a in w.assignments],
                     marks=[((r.date - T).days, r.status) for r in every(m.AttendanceRecord, worker_id=w.id)]) for w in every(m.Worker, full_name=name)]


app.config['WTF_CSRF_ENABLED'] = True
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
KEPT = """() => new Promise((done) => { const q = indexedDB.open('smartworker-offline', 1);
    q.onsuccess = () => { q.result.transaction('sync-queue').objectStore('sync-queue').getAll().onsuccess = (e) => { q.result.close();
        done(e.target.result.map((one) => ({url: one.url, body: one.body, refused: one.refused || ''}))); }; }; })"""
YESTERDAY = """async ([day, now, was]) => { for (const k of await caches.keys()) { const c = await caches.open(k);
    for (const r of await c.keys()) { if (!r.url.endsWith('/add_worker')) continue;
        const res = await c.match(r); const h = new Headers(res.headers); h.set('X-Kept-At', String(Date.now() - day));
        const body = (await res.text()).replace(/data-drawn="(\\d+)"/, (_, n) => `data-drawn="${Number(n) - day}"`).split('value="' + now + '"').join('value="' + was + '"');
        await c.put(r, new Response(body, {status: 200, headers: h})); } } }"""
exe = os.environ.get('UX_CHROME')

with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    wrong = []

    def phone(who, lang='hi', width=360, letters=1):
        authguard.reset_for_tests()
        c = browser.new_context(viewport={'width': width, 'height': 740}, is_mobile=True, has_touch=True, device_scale_factor=2 if SHOTS else 1)
        tab = c.new_page()
        tab.set_default_timeout(9000)
        tab.asked = []
        tab.on('dialog', lambda d: (tab.asked.append(d.message), d.accept()))
        tab.on('pageerror', lambda e: wrong.append(str(e)[:200]))
        tab.goto(BASE + '/login')
        tab.evaluate("""(lang) => fetch('/language/' + lang, {method: 'POST', headers: {'X-CSRFToken': document.querySelector('meta[name=csrf-token]').content}})
            .then(() => navigator.serviceWorker.ready).then(() => 0)""", lang)
        tab.goto(BASE + '/login')
        tab.fill('[name=username]', who)
        tab.fill('[name=password]', 'malik12345')
        tab.keyboard.press('Enter')
        tab.wait_for_url(lambda u: '/login' not in u)
        tab.wait_for_function('() => navigator.serviceWorker.controller')
        if letters != 1:
            tab.add_init_script("document.addEventListener('DOMContentLoaded', () => { document.documentElement.style.fontSize = '%dpx'; })" % (16 * letters))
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

    def add(name, mobile, place=None):
        """From the day's list, with a finger. How many presses that took."""
        tab.locator('.ep-now a[href="/add_worker"]').tap()
        tab.wait_for_selector('#new-man-name')
        tab.locator('#new-man-name').tap()
        tab.keyboard.type(name)
        tab.locator('#new-man-phone').tap()
        tab.keyboard.type(mobile)
        if place:
            tab.select_option('[name=place]', label=place)
        tab.locator('#save-worker').tap()
        tab.wait_for_url('**/attendance')
        return 4

    def text(where):
        return ' '.join(tab.inner_text(where).split())

    tab = phone(IMRAN)
    check('the form is on the phone, though nobody has opened it',
          until(lambda: tab.evaluate("async () => !!(await caches.match('/add_worker', {ignoreVary: true}))"), 20))

    print('== with a signal ==')
    go('/attendance')
    shot('1-hazri')
    presses = add('राजू', '9811106301')
    tab.wait_for_selector('.ep-row >> text=राजू')
    tab.goto(BASE + '/add_worker')
    check('the bar at the foot says that this is part of Attendance', tab.locator('.app-bottom-nav .app-nav-item-active').get_attribute('href'), '/attendance')
    go('/attendance')
    check('back on the day\'s list, and they are first on it', (text('.ep-row .ep-name >> nth=0'), text('.ep-row [data-role=meta] >> nth=0'), tab.inner_text('#ep-stat-unmarked')),
          ('राजू', 'CO005 · नहीं लगी', '4'))
    shot('2-jud-gaya')
    tab.locator('.ep-row [data-status=present]').first.tap()
    check('marked with one more press: five in all, and the name and the number typed', (until(lambda: man('राजू')[0]['marks'] == [(0, 'present')]), presses + 1), (True, 5))

    print('\n== with none ==')
    # The list with that mark in it comes to the phone when the munshi pauses (onphone.js).
    until(lambda: tab.evaluate("async () => (await (await caches.match('/attendance', {ignoreVary: true})).text()).includes('data-count=\"unmarked\" data-base=\"3\"')"), 10)
    tab.context.set_offline(True)
    tab.wait_for_selector('#offline-indicator:not(.hidden)')
    CAME.clear()
    add('सोनू', '9811106302')
    tab.wait_for_selector('.ep-row[data-new-man]')
    check('the form opens, and they are first on the list all the same', (text('.ep-row .ep-name >> nth=0'), text('.ep-row [data-role=meta] >> nth=0'), tab.inner_text('#ep-stat-unmarked')),
          ('सोनू', 'नया मज़दूर · नहीं लगी', '4'))
    check('it is said where they are', until(lambda: 'नया मज़दूर इस फ़ोन में सेव हो गया' in tab.inner_text('body'), 3))
    row = tab.locator('.ep-row[data-new-man]')
    check('with the two marks a munshi has', row.locator('.ep-pill').count(), 2)
    shot('3-bina-internet')
    row.locator('[data-status=present]').tap()
    tab.wait_for_function("() => document.getElementById('ep-stat-unmarked').textContent === '3'")
    check('both are on the phone, and nothing has reached the server', ([one['url'] for one in tab.evaluate(KEPT)], CAME, man('सोनू')), (['/add_worker', '/api/mark_attendance'], [], []))
    check('of them only the name, the number and the day are kept', sorted(part.split('=')[0] for part in tab.evaluate(KEPT)[0]['body'].split('&')), ['full_name', 'join_date', 'phone'])
    go('/dashboard')
    check('Home counts them', until(lambda: int(tab.inner_text('[data-count=all]')) == int(tab.locator('[data-count=all]').get_attribute('data-base')) + 1, 4))
    go('/attendance')
    tab.context.set_offline(False)
    check('the signal is back: they go first, then the mark, and it is theirs', (until(lambda: not tab.evaluate(KEPT)), CAME[:2], man('सोनू')),
          (True, ['/add_worker', '/api/mark_attendance'], [dict(id=man('सोनू')[0]['id'], code='CO006', phone='9811106302', since=0, at=[], marks=[(0, 'present')])]))
    check('on the open screen they are one of the others', until(lambda: tab.locator('[data-new-man]').count() == 0 and tab.locator('.ep-row', has_text='सोनू').count() == 1, 5))

    print('\n== they were added, and the answer did not come ==')
    LOST.add('/add_worker')
    add('नन्हे', '9811106303')
    check('they wait on the phone', until(lambda: len(tab.evaluate(KEPT)) == 1))
    tab.locator('.ep-row[data-new-man] [data-status=late]').tap()
    LOST.clear()
    tab.evaluate('syncPendingItems()')
    check('sent again: there once, and the mark is theirs', (until(lambda: not tab.evaluate(KEPT)), [x['marks'] for x in man('नन्हे')]), (True, [[(0, 'late')]]))

    print('\n== added by somebody else meanwhile ==')
    tab.context.set_offline(True)
    add('पप्पू', '9811106304')
    tab.locator('.ep-row[data-new-man] [data-status=present]').tap()
    until(lambda: len(tab.evaluate(KEPT)) == 2)
    with app.app_context():
        db.session.add(m.Worker(account_id=ACC, worker_id='CO050', full_name='पप्पू', phone='9811106304', department='Construction', position='x', employee_type='Daily Wage',
                                status='active', join_date=T, pay_type='daily', daily_rate=500))
        db.session.commit()
    tab.context.set_offline(False)
    check('not there twice, and what was marked here is theirs', (until(lambda: not tab.evaluate(KEPT)), [(x['code'], x['marks']) for x in man('पप्पू')]), (True, [('CO050', [(0, 'present')])]))
    check('  and that is said', until(lambda: 'पप्पू पहले से सूची में हैं, आईडी: CO050' in tab.inner_text('body'), 4))

    print('\n== somebody who had left ==')
    tab.context.set_offline(True)
    add('हरीश', '9811106203')
    tab.locator('.ep-row[data-new-man] [data-status=present]').tap()
    until(lambda: len(tab.evaluate(KEPT)) == 2)
    tab.context.set_offline(False)
    check('not accepted: the row says so, and why', (until(lambda: any(one['refused'] for one in tab.evaluate(KEPT))), until(lambda: 'मालिक से कहें कि इन्हें वापस ले लें' in tab.inner_text('body'), 4),
          len(man('हरीश'))), (True, True, 1))
    shot('4-chhod-gaye-the')
    tab.locator('#offline-indicator').tap()
    tab.locator('#entries-list button', has_text='ठीक करें').first.tap()
    tab.wait_for_selector('#worker-form[data-entry]')
    check('"Correct" opens the munshi\'s form as it was, with the reason', (tab.input_value('#new-man-name'), tab.input_value('#new-man-phone'), 'छोड़ चुके हैं' in text('#worker-form')), ('हरीश', '9811106203', True))
    shot('5-theek-karein')
    with app.app_context():
        gone = every(m.Worker, full_name='हरीश')[0]
        gone.status, gone.left_on = 'active', None
        db.session.commit()
    tab.locator('#save-worker').tap()
    tab.wait_for_url('**/attendance')
    check('the owner has taken them back, it is pressed again: it is them, with their mark', (until(lambda: not tab.evaluate(KEPT)), [(x['code'], x['marks']) for x in man('हरीश')]),
          (True, [('CO004', [(0, 'present')])]))

    print('\n== a name that is looked for and is not here ==')
    tab.goto(BASE + '/attendance?search=%E0%A4%9B%E0%A5%8B%E0%A4%9F%E0%A5%82')
    check('the way to add them is under it', tab.locator('main a[href="/add_worker"]', has_text='नया मज़दूर').count(), 1)
    shot('6-khoja-nahi-mila')
    tab.context.set_offline(True)
    go('/attendance')
    tab.fill('input[name=search]', 'कोई नहीं')
    tab.keyboard.press('Enter')
    check('  and when the phone looks by itself', until(lambda: tab.locator('main a[href="/add_worker"]', has_text='नया मज़दूर').count() == 1 and tab.locator('.ep-now').count() == 0, 8))
    tab.context.set_offline(False)

    print('\n== a form kept since yesterday ==')
    tab.goto(BASE + '/add_worker')
    tab.wait_for_timeout(400)
    tab.context.set_offline(True)
    tab.evaluate(YESTERDAY, [86400 * 1000, T.isoformat(), (T - timedelta(days=1)).isoformat()])
    tab.goto(BASE + '/add_worker')
    check('it is for today, not for the day it was drawn', until(lambda: tab.input_value('[name=join_date]') == T.isoformat(), 4))
    tab.context.set_offline(False)
    # On a slow line "Access restricted" lay over whatever was opened next, for
    # Transactions, which the phone had asked for by itself.
    check('and in all this the phone has asked for no screen of the owner\'s', ASKED & {'/transactions', '/payroll', '/dues', '/notifications', '/settings', '/assignments', '/closures'}, set())
    tab.context.close()

    print('\n== two places ==')
    tab = phone(BOTH)
    until(lambda: tab.evaluate("async () => !!(await caches.match('/add_worker', {ignoreVary: true}))"), 20)
    go('/attendance')
    tab.context.set_offline(True)
    add('मुन्ना', '9811106305', place='खदान')
    check('which one is on the phone as well', 'place=site-' in tab.evaluate(KEPT)[0]['body'])
    tab.goto(BASE + '/workers')
    check('  and is on their card in the list of workers', until(lambda: 'मुन्ना खदान' in text('#men-waiting'), 4))
    shot('7-do-jagah')
    tab.context.set_offline(False)
    until(lambda: not tab.evaluate(KEPT))
    with app.app_context():
        there = every(m.Site, name='खदान')[0].id
    check('and they are put there', [x['at'] for x in man('मुन्ना')], [[there]])
    tab.context.close()

    print('\n== the same as one of the owner\'s ==')
    tab = phone(OWNER)
    tab.goto(BASE + '/add_worker')
    for field, value in dict(full_name='मालिक का', phone='9811106306', position='मज़दूर').items():
        tab.fill('#worker-form [name=%s]' % field, value)
    tab.select_option('#worker-form [name=department]', 'Construction')
    tab.select_option('#worker-form [name=pay_type]', 'daily')
    tab.locator('#save-worker').tap()
    tab.wait_for_url('**/workers')
    with app.app_context():
        mine, theirs = [every(m.Worker, full_name=name)[0] for name in ('मालिक का', 'सोनू')]
        check('paid by the same rules, but for the rate: hours, fine, closed days', terms.of(theirs), terms.of(mine))
        check('  and there is something to compare', (theirs.late_deduction_per_day, theirs.closure_extra_percentage, theirs.start_time, theirs.late_free_minutes), (40.0, 50.0, clock(8), 15))
        plain = [c.name for c in m.Worker.__table__.columns if c.name not in ('id', 'worker_id', 'full_name', 'phone', 'qr_code', 'created_at', 'updated_at', 'account_from')]
        check('and nothing else about them differs', [name for name in plain if getattr(mine, name) != getattr(theirs, name)], [])
        check('  the first day of their pay too', theirs.pay_start, mine.pay_start)

    tab.goto(BASE + '/notifications')
    shot('8-ghanti')
    tab.locator('[data-new-men] a').first.tap()
    tab.wait_for_url('**/edit_worker/*')
    check('one press behind the bell, and the owner is on the form', tab.locator('#rate-wanted').count(), 1)
    shot('9-rate')
    with app.app_context():
        w = every(m.Worker, full_name='सोनू')[0]
        w.join_date = T - timedelta(days=2)
        db.session.commit()
        sonu = w.id
    tab.goto(BASE + '/edit_worker/%d' % sonu)
    tab.fill('[name=daily_rate]', '600')
    tab.locator('#save-worker').tap()
    tab.wait_for_selector('#terms-modal:not(.hidden)')
    check('asked from which day, with the first day chosen', tab.locator('#terms-choices [name=terms_from]:checked').get_attribute('value'), 'start')
    shot('10-kis-din-se')
    tab.locator('#terms-choices button[type=submit]').tap()
    tab.wait_for_url('**/worker/%d' % sonu)
    with app.app_context():
        w = db.session.get(m.Worker, sonu)
        check('saved, and half a day with it', (w.daily_rate, w.half_day_rate, every(m.WorkerTerms, worker_id=sonu)), (600.0, 300.0, []))
    tab.goto(BASE + '/settings?tab=users')
    tab.locator('[data-may-add]').first.scroll_into_view_if_needed()
    shot('11-chalu-band')
    before = tab.locator('[data-may-add="yes"]').count()
    tab.locator('[data-may-add] button').first.tap()
    check('the switch, with one press', until(lambda: tab.locator('[data-may-add="yes"]').count() == before - 1, 5))
    tab.locator('[data-may-add="no"] button').first.tap()
    until(lambda: tab.locator('[data-may-add="yes"]').count() == before, 5)
    tab.context.close()

    print('\n== small phones, big letters, both languages ==')
    READ = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cut_words.js'), encoding='utf-8').read()
    for lang, width, letters in (('en', 320, 1.3), ('hi', 320, 1.3), ('en', 360, 1), ('hi', 360, 1)):
        tab = phone(BOTH, lang, width, letters)
        tab.goto(BASE + '/attendance')
        tab.wait_for_timeout(300)
        found = tab.evaluate("""() => { const row = document.querySelector('.ep-now'), box = row.getBoundingClientRect(), add = row.querySelector('.ep-add').getBoundingClientRect();
            return {side: document.documentElement.scrollWidth <= innerWidth, tall: add.height >= 44, inside: add.left >= 0 && add.right <= innerWidth + 0.5, first: document.querySelector('.ep-row').getBoundingClientRect().top < innerHeight}; }""")
        check('%s, %dpx, letters x%s: the button is whole, and a name still under it' % (lang, width, letters), found, dict(side=True, tall=True, inside=True, first=True))
        shot('12-%s-%d-%s' % (lang, width, letters))
        tab.goto(BASE + '/add_worker')
        tab.wait_for_timeout(300)
        check('  the form fits', tab.evaluate("() => document.documentElement.scrollWidth <= innerWidth && [...document.querySelectorAll('#worker-form input:not([type=hidden]), #worker-form select, #save-worker')].every((e) => { const r = e.getBoundingClientRect(); return r.height >= 44 && r.left >= 0 && r.right <= innerWidth; })"))
        shot('13-%s-%d-%s' % (lang, width, letters))
        tab.context.close()
    check('no script failed', wrong, [])
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
