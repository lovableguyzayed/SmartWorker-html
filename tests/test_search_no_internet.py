"""A name is found with no signal too, and however it is typed.

The server looks through the names. With no signal the answer was "this screen
is not on this phone", over a list that was on it. Now the phone looks through
the lists it keeps, and shows the rows it found: the server's own, to be opened
and marked like any other. (static/js/onphone.js)

With a signal, "ramu" did not find "Ramu" in the list of workers: the live
database tells capitals from small letters, and the one the tests run on does
not. Here it is told to.

Checked in a browser with the service worker on: that the phone finds whom the
server finds, on the second page of the list as well; that a man found can be
marked; a list kept since yesterday; a line that carries nothing; a munshi's
phone; and a man who is only on the phone so far.

Runs on a database of its own, made here and thrown away.
"""
import os
import sys
import tempfile
import threading
import time
from datetime import timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import authguard  # noqa: E402
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from flask import request  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from sqlalchemy import event  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, MUNSHI = '9811105011', '9811105012'
T = R.today_ist()
R.PHONE_WORKERS = 1             # their own screens are not what is looked at here
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    @event.listens_for(db.engine, 'connect')
    def as_live(connection, _record):
        connection.execute('PRAGMA case_sensitive_like = ON')

    db.engine.dispose()
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    # Fifty on a page: those with Hindi names, and Salim, come on the second.
    NAMES = ['Aa %02d' % n for n in range(1, 47)] + ['Ajay Ramu', 'RAMU SINGH', 'Ramu Kumar', 'Mohan 50%', 'Salim', 'सलीम ख़ान', 'सलीम अली', 'रामू यादव']
    for n, name in enumerate(NAMES):
        db.session.add(m.Worker(account_id=ACC, worker_id='CO%03d' % (n + 1), full_name=name, phone='98118001%02d' % n, department='Construction', position='Helper',
                                employee_type='Daily Wage', status='active', join_date=T - timedelta(days=60), pay_type='daily', daily_rate=500))
    munshi = m.User(username=MUNSHI, email='mu5@x.test', phone=MUNSHI, full_name='Mu', role='attendance', account_id=ACC)
    munshi.set_password('malik12345')
    db.session.add(munshi)
    db.session.commit()
    ID = {w.full_name: w.id for w in m.Worker.query.filter_by(account_id=ACC)}

SILENT = []                     # a search is answered after so many seconds
BROKEN = []                     # or with an error


@app.before_request
def _line():
    if request.args.get('search') and SILENT:
        time.sleep(SILENT[0])
    if request.args.get('search') and BROKEN:
        return 'asleep', 502
    return None


def write(name, status='present', hour=8, out=None):
    """Marked from somebody else's phone."""
    with app.app_context():
        at = R.now_ist().replace(hour=hour, minute=5, second=0, microsecond=0)
        db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=ID[name], date=T, status=status, check_in_time=at, check_out_time=out and at.replace(hour=out)))
        db.session.commit()


def written(name):
    with app.app_context():
        return [r.status for r in m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=ID[name], date=T)]


print('== with a signal, on a database that tells capitals from small letters ==')
app.config['WTF_CSRF_ENABLED'] = False
desk = app.test_client()
desk.post('/login', data={'username': OWNER, 'password': 'malik12345'})
for typed, who in (('ramu', ['Ajay Ramu', 'RAMU SINGH', 'Ramu Kumar']), ('RAMU ', ['Ajay Ramu', 'RAMU SINGH', 'Ramu Kumar']), ('co051', ['Salim']), ('9811800150', ['Salim']),
                   ('सलीम', ['सलीम अली', 'सलीम ख़ान']), ('50%', ['Mohan 50%']), ('a_0', [])):
    page = desk.get('/workers', query_string={'search': typed}).get_data(as_text=True)
    check('%r in the list of workers' % typed, sorted(n for n in NAMES if 'data-ms-label="%s"' % n in page), who)
app.config['WTF_CSRF_ENABLED'] = True

write('Aa 03')
write('Ramu Kumar', out=17)
write('सलीम अली')
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://localhost:%d' % server.server_port
SEEN = """() => ({names: [...document.querySelectorAll('main [data-kept-list] [data-find-text], main .ep-row[data-new-man], #men-waiting button')].filter((e) => e.offsetParent)
        .map((e) => e.querySelector('.ep-name, h2, a.font-semibold, .text-lg').textContent.trim()),
    heads: [...document.querySelectorAll('.ep-group')].filter((e) => e.offsetParent).map((e) => e.textContent.replace(/\\s+/g, ' ').trim()),
    chips: [...document.querySelectorAll('header [data-kept-count]')].map((e) => e.textContent),
    box: document.querySelector('header [name=search]').value.toLowerCase(), pages: !!document.querySelector('[data-kept-pager]'), none: /नहीं मिला|नहीं मिले|मेल नहीं/.test(document.querySelector('main').innerText)})"""
KEPT = "async (what) => (await Promise.all((await caches.keys()).map(async (n) => (await (await caches.open(n)).keys()).map((r) => r.url)))).flat().some((u) => u.endsWith(what))"
FORGET = """async (what) => { for (const n of await caches.keys()) { const c = await caches.open(n);
    for (const r of await c.keys()) if (new RegExp(what).test(r.url)) await c.delete(r); } }"""
# What is kept, as if it had been kept so long ago; and drawn on another day if it was one.
OLDER = """async ([ms, days, only]) => { for (const k of await caches.keys()) { const c = await caches.open(k);
    for (const r of await c.keys()) { const res = await c.match(r); const h = new Headers(res.headers); if (!h.get('X-Kept-At') || (only && !r.url.endsWith(only))) continue;
        h.set('X-Kept-At', String(Date.now() - ms)); let body = (await res.text()).replace(/data-drawn="(\\d+)"/, (_, n) => `data-drawn="${Number(n) - ms}"`);
        if (days) body = body.split(days[0]).join(days[1]);
        await c.put(r, new Response(body, {status: 200, headers: h})); } } }"""
INSTEAD = """async ([a, b]) => { for (const k of await caches.keys()) { const c = await caches.open(k), res = await c.match(a, {ignoreVary: true});
    if (res) await c.put(b, new Response(await res.blob(), {status: 200, headers: res.headers})); } }"""
HAS_HIM = """async ([page, id]) => { const kept = await caches.match(page, {ignoreVary: true}); if (!kept) return false;
    return !!new DOMParser().parseFromString(await kept.text(), 'text/html').querySelector('.ep-row[data-worker="' + id + '"] .ep-pill-on'); }"""
PUT_TOGETHER = "document.getElementById('offline-indicator').dataset.keptAt || ''"
exe = os.environ.get('UX_CHROME')

with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    wrong = []

    def phone(who):
        authguard.reset_for_tests()
        c = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True)
        tab = c.new_page()
        tab.set_default_timeout(9000)
        tab.on('dialog', lambda d: d.accept())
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

    def go(path):
        tab.locator('.app-bottom-nav a[href="%s"]' % path).tap()
        tab.wait_for_url('**' + path)
        tab.wait_for_timeout(300)

    def look(typed, path=None, wait=300):
        """As it is done: the name, and the key that says search."""
        if path and tab.evaluate('location.pathname') != path:
            tab.goto(B + path)
            tab.wait_for_timeout(300)
        was = tab.url
        tab.fill('header [name=search]', typed)
        tab.keyboard.press('Enter')
        until(lambda: tab.url != was and not tab.evaluate('NativeShell.navigating'), 9)
        tab.wait_for_timeout(wait)
        return tab.evaluate(SEEN)

    def bar():
        return ' '.join(tab.inner_text('#offline-status-text').split())

    tab = phone(OWNER)
    net = tab.context
    tab.evaluate('() => wholeApp()')
    check('both pages of the lists come to the phone', until(lambda: tab.evaluate(KEPT, '/attendance?start=50') and tab.evaluate(KEPT, '/workers?page=2&search=&department=')
                                                            and tab.evaluate(KEPT, '/assignments'), 20))

    tab.evaluate("(id) => fetch('/worker/' + id, {headers: {Accept: 'text/html', 'X-For-Phone': '1'}}).then((r) => r.text()).then(() => 0)", ID['Salim'])

    print('\n== whom the server finds, the phone finds ==')
    ASKED = [('/attendance', w) for w in ('ramu', 'सलीम', 'CO051', 'aa', 'nobody')] + [('/workers', w) for w in ('Ramu ', 'सलीम', '9811800152', 'nobody')] \
        + [('/assignments', w) for w in ('ramu', 'co00', 'nobody')]
    by_server = [look(typed, path) for path, typed in ASKED]
    tab.evaluate(FORGET, '[?&]search=[^&]')
    net.set_offline(True)
    tab.goto(B + '/attendance')
    tab.wait_for_timeout(400)
    for (path, typed), want in zip(ASKED, by_server):
        check('%s %s' % (path, typed), look(typed, path), want)
    check('and there were some to find, on the first page and on the second', [by_server[0]['names'], by_server[1]['names'], len(by_server[3]['names']), by_server[4]['none']],
          [['Ajay Ramu', 'RAMU SINGH', 'Ramu Kumar'], ['सलीम ख़ान', 'सलीम अली'], 46, True])
    check('with how many are at work, and are marked, among those found', by_server[0]['heads'] + by_server[1]['heads'], ['लग चुकी · 1', 'अभी काम पर · 1'])

    print('\n== back to all of them ==')
    look('nobody', '/attendance')
    tab.locator('main a[href="/attendance"]').tap()
    check('"show all"', until(lambda: tab.locator('.ep-row').count() == 50))
    look('ramu')
    check('the word rubbed out', len(look('')['names']), 50)

    print('\n== he is marked where he was found ==')
    look('salim')
    row = tab.locator('.ep-row[data-worker="%d"]' % ID['Salim'])
    row.locator('[data-status=present]').tap()
    check('it is on him, and waits', until(lambda: row.locator('.ep-pill-on').count() == 1 and '1' in bar()), True)
    row.locator('.ep-name').tap()
    tab.wait_for_url('**/worker/%d' % ID['Salim'])
    tab.wait_for_timeout(300)
    tab.go_back()
    tab.wait_for_timeout(500)
    check('and is found and marked still, when his own screen has been looked at', (tab.evaluate(SEEN)['names'], row.locator('.ep-pill-on').count()), (['Salim'], 1))
    look('ajay')
    tab.go_back()
    tab.wait_for_timeout(500)
    check('Back to what was looked for before', tab.evaluate(SEEN)['names'], ['Salim'])
    net.set_offline(False)
    check('with a signal it goes to the server', until(lambda: written('Salim') == ['present']))
    tab.wait_for_timeout(600)
    tab.evaluate('window.markedAt = 0')         # not while he is marking: a minute goes by first
    check('and the screen is the server\'s own again', until(lambda: not tab.evaluate(PUT_TOGETHER)))
    check('with him alone on it', tab.evaluate(SEEN)['names'], ['Salim'])

    print('\n== which copy is shown ==')
    look('aa 04', '/attendance')                # kept, as every screen that was opened
    write('Aa 04')
    tab.goto(B + '/attendance')
    until(lambda: tab.locator('.ep-row[data-worker="%d"] .ep-pill-on' % ID['Aa 04']).count() == 1)
    tab.wait_for_timeout(300)
    net.set_offline(True)
    look('aa 04')
    check('the newer list, not the same search from before he was marked', tab.locator('.ep-pill-on').count(), 1)
    check('nothing is said of its age, it is new', ':' in bar(), False)
    tab.evaluate(OLDER, [40 * 60 * 1000, None, '/attendance?start=50'])
    look('aa 05')
    check('as old as the oldest part of it, and that is said', ':' in bar())
    tab.evaluate(INSTEAD, ['/attendance', '/attendance?start=50'])
    check('nobody twice, if he was on two pages of it', look('aa 06')['names'], ['Aa 06'])
    check('and if somebody was on none, that is said', '50 नामों' in tab.inner_text('main'))
    net.set_offline(False)
    day = (T - timedelta(days=1)).isoformat()
    tab.goto(B + '/attendance?date=' + day)
    tab.wait_for_timeout(300)
    tab.locator('.ep-row[data-worker="%d"] [data-status=present]' % ID['Aa 07']).tap()
    until(lambda: tab.evaluate(HAS_HIM, ['/attendance?start=50&date=' + day, ID['Aa 07']]), 15)     # the only one marked: last on the list
    net.set_offline(True)
    tab.goto(B + '/attendance?date=' + day)
    tab.wait_for_timeout(300)
    check('what was marked on another day is on that day\'s list on the phone', (look('aa 07')['names'], tab.locator('.ep-pill-on').count(), tab.evaluate('EP_DATE')), (['Aa 07'], 1, day))
    net.set_offline(False)

    print('\n== a list kept since yesterday ==')
    tab.goto(B + '/attendance')
    tab.wait_for_timeout(500)
    tab.evaluate(FORGET, '[?&](search|date)=')
    net.set_offline(True)
    tab.evaluate(OLDER, [86400 * 1000, [T.isoformat(), (T - timedelta(days=1)).isoformat()]])
    tab.goto(B + '/attendance')
    tab.wait_for_timeout(400)
    found = look('aa 0')
    check('found, and whoever was marked yesterday is not marked today', (len(found['names']), tab.locator('.ep-pill-on').count(), found['heads']), (9, 0, []))
    check('it is today that is marked', (tab.evaluate('EP_DATE'), tab.input_value('header [name=date]')), (T.isoformat(), T.isoformat()))
    net.set_offline(False)

    print('\n== a line that carries nothing, and says it is there ==')
    tab.goto(B + '/attendance')
    tab.wait_for_timeout(700)
    tab.evaluate(FORGET, '[?&]search=')
    SILENT.append(6.5)
    began = time.time()
    names = look('अली')['names']
    took = time.time() - began
    check('found on the phone after a few seconds, not after half a minute', (names, 3.5 < took < 6), (['सलीम अली'], True))
    write('सलीम ख़ान')
    check('and the server\'s own comes in its place when it comes', until(lambda: not tab.evaluate(PUT_TOGETHER), 14))
    SILENT.clear()
    BROKEN.append(1)
    check('nor is an error shown in its place', look('ajay')['names'], ['Ajay Ramu'])
    BROKEN.clear()

    print('\n== who is only on this phone so far ==')
    net.set_offline(True)
    tab.goto(B + '/add_worker')
    tab.wait_for_selector('#worker-form [name=full_name]')
    for field, value in dict(full_name='Zz Naya Ramu', phone='9811800199', position='Helper').items():
        tab.fill('#worker-form [name=%s]' % field, value)
    tab.select_option('#worker-form [name=department]', 'Construction')
    tab.select_option('#worker-form [name=pay_type]', 'daily')
    tab.fill('#worker-form [name=daily_rate]', '450')
    tab.evaluate('document.activeElement.blur()')
    tab.locator('header button[form=worker-form]').tap()
    tab.wait_for_url('**/workers')
    tab.wait_for_timeout(500)
    check('is found among the workers', look('ramu')['names'], ['Zz Naya Ramu', 'Ajay Ramu', 'RAMU SINGH', 'Ramu Kumar'])
    check('alone, if nobody else has that name', look('naya')['names'], ['Zz Naya Ramu'])
    check('on Attendance as well', look('naya', '/attendance')['names'], ['Zz Naya Ramu'])
    check('and is not there for another name', 'Zz Naya Ramu' in look('mohan')['names'], False)
    net.close()

    print('\n== a munshi, at the gate ==')
    tab = phone(MUNSHI)
    net = tab.context
    go('/dashboard')
    go('/attendance')
    check('the rest of the list comes behind the first page', until(lambda: tab.evaluate(KEPT, '/attendance?start=50')))
    row = tab.locator('.ep-row[data-worker="%d"]' % ID['Aa 01'])
    row.locator('[data-status=present]').tap()
    until(lambda: tab.evaluate(HAS_HIM, ['/attendance', ID['Aa 01']]), 15)
    net.set_offline(True)
    go('/dashboard')
    go('/attendance')
    check('whom he marked with a signal is marked, when it has gone', (row.locator('.ep-pill-on').count(), look('aa 01')['names'], row.locator('.ep-pill-on').count()), (1, ['Aa 01'], 1))
    check('whoever is on the second page is found', sorted(look('सलीम')['names']), ['सलीम अली', 'सलीम ख़ान'])
    check('and all of them were looked through', '50 नामों' in tab.inner_text('main'), False)
    check('nothing about pay with him', '₹' in tab.inner_text('main'), False)
    tab.evaluate(FORGET, 'start=50')
    look('सलीम')
    check('without the second page: said, and how many were looked through', '50 नामों' in tab.inner_text('main'))
    look('aa 01')
    check('also under somebody who was found', (tab.evaluate(SEEN)['names'], '50 नामों' in tab.inner_text('main')), (['Aa 01'], True))
    check('nothing went wrong in the page', wrong, [])
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
