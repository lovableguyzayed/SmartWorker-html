"""On Attendance the names come first.

Measured on a 360 x 740 phone, as the owner: the first worker began at 697px,
behind the bar at the foot of the screen, so that the one screen that is opened
every morning to press "Present" had nobody on it. Above them stood tabs, a box
for an ID, three buttons for everybody at once, a hint and five counts.

  * Three men, whole, are on that phone now, and two on a shorter one.
  * What stood above them is below them, one press away, and still works.
  * Marking a man does not move the ones under him. "Gone home" used to open
    under his name, and the next press landed on somebody's name instead.
  * One "saved" at a time: five men in a row had five of them over the list.

And of the names, those nobody has marked (step 47). Those at work stood first,
so each time the screen was opened again the men still to come were further
down it. With more of them than a page holds, the next page steps over nobody,
and newer figures do not change the order while somebody is marking.

Runs on a database of its own, made here and thrown away.
"""
import os
import sys
import tempfile
import threading
from datetime import datetime, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import authguard  # noqa: E402
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
T = R.today_ist()
OWNER, MUNSHI = '9811102801', '9811102802'
NAMES = ['रामू यादव', 'सलीम ख़ान', 'Mohammad Imran Ansari', 'कमला देवी', 'Sunil Kumar Vishwakarma', 'बिरजू', 'गोपाल दास', 'राजेश', 'अब्दुल रहमान',
         'सुरेश पासवान', 'Dinesh', 'मुन्ना लाल', 'हरि ओम शर्मा', 'लक्ष्मण सिंह बिष्ट']
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


ID = {}
with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    site = m.Site(account_id=ACC, name='खदान 1')
    db.session.add(site)
    db.session.flush()
    for n, name in enumerate(NAMES):
        w = m.Worker(account_id=ACC, worker_id='NF%02d' % n, full_name=name, phone='98118000%02d' % n, department='Crushing', position='Helper',
                     employee_type='Daily Wage', status='active', join_date=T - timedelta(days=60), pay_type='daily', daily_rate=500,
                     start_time=time(0, 1), end_time=time(23, 58))
        db.session.add(w)
        db.session.flush()
        ID[n] = w.id
        db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=w.id, date=T - timedelta(days=1), status='absent'))
    munshi = m.User(username=MUNSHI, email='mu@x.test', phone=MUNSHI, full_name='मुंशी जी', role='attendance', account_id=ACC)
    munshi.set_password('malik12345')
    db.session.add_all([munshi, m.ClosureDay(account_id=ACC, date=T - timedelta(days=3), reason='मेला', type='holiday', scope='company', allow_attendance=False)])
    db.session.commit()
    MUNSHI_ID = munshi.id


def today():
    """{n: status} of whoever is marked today, + while he is at work."""
    with app.app_context():
        rows = m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(date=T).all()
        who = {v: k for k, v in ID.items()}
        return {who[r.worker_id]: r.status + ('+' if r.check_in_time and not r.check_out_time else '') for r in rows}


def nobody_marked():
    with app.app_context():
        m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(date=T).delete()
        db.session.commit()


#: Rows wholly between the top and the bar at the foot; names that can be read there; anything sideways.
SEEN = '''() => {
    const bar = [...document.querySelectorAll('nav')].find((n) => getComputedStyle(n).position === 'fixed' || getComputedStyle(n.parentElement).position === 'fixed');
    const foot = bar ? bar.getBoundingClientRect().top : innerHeight;
    const rows = [...document.querySelectorAll('.ep-row')].map((r) => r.getBoundingClientRect());
    return [rows.filter((r) => r.top >= 0 && r.bottom <= foot + 1).length, document.documentElement.scrollWidth - innerWidth]; }'''
AT = "(n) => Math.round(document.querySelectorAll('.ep-row')[n].querySelector('.ep-pill').getBoundingClientRect().top + scrollY)"

app.config['WTF_CSRF_ENABLED'] = True
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://127.0.0.1:%d' % server.server_port
exe = os.environ.get('UX_CHROME')
with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    wrong = []

    def phone(who, w=360, h=740, lang='hi'):
        authguard.reset_for_tests()
        c = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, service_workers='block', device_scale_factor=2 if SHOTS else 1)
        tab = c.new_page()
        tab.set_default_timeout(8000)
        tab.asked = []
        tab.on('dialog', lambda d: (tab.asked.append(d.message), d.accept()))
        tab.on('pageerror', lambda e: wrong.append(str(e)[:200]))
        tab.goto(BASE + '/login')
        tab.request.post(BASE + '/language/' + lang, form={'csrf_token': tab.evaluate("document.querySelector('meta[name=csrf-token]').content")})
        tab.goto(BASE + '/login')
        tab.fill('[name=username]', who)
        tab.fill('[name=password]', 'malik12345')
        tab.keyboard.press('Enter')
        tab.wait_for_url(lambda url: '/login' not in url)
        tab.goto(BASE + '/attendance')
        tab.evaluate('document.fonts.ready')
        tab.wait_for_timeout(150)
        return tab

    def shot(tab, name):
        if SHOTS:
            tab.wait_for_timeout(500)
            tab.screenshot(path=os.path.join(SHOTS, name + '.png'))

    print('== how many are on the screen when it opens ==')
    for who, name in ((OWNER, 'the owner'), (MUNSHI, 'a munshi')):
        got = {}
        for w, h in ((360, 740), (360, 640), (412, 915), (320, 568)):
            tab = phone(who, w, h)
            got[(w, h)] = tuple(tab.evaluate(SEEN))
            shot(tab, '%s_%d' % ('malik' if who == OWNER else 'munshi', h))
            tab.context.close()
        check('%s: whole rows on four phones, and nothing sideways' % name, [n >= least and not over for (n, over), least in zip(got.values(), (3, 2, 4, 1))], [True] * 4)
        print('       ', got)

    print('\n== marking them, one after the other ==')
    tab = phone(OWNER)
    was = [tab.evaluate(AT, n) for n in range(14)]
    order = [int(x) for x in tab.evaluate("[...document.querySelectorAll('.ep-row')].map((r) => r.dataset.worker)")]
    place = {v: k for k, v in ID.items()}
    for n, status in enumerate(('present', 'late', 'absent', 'leave', 'half', 'present')):
        tab.locator('.ep-row').nth(n).locator('[data-status=%s]' % status).tap()
        tab.wait_for_function('(n) => document.querySelectorAll(".ep-row")[n].querySelector(".ep-pill-on")', arg=n)
    tab.wait_for_timeout(300)
    moved = [abs(tab.evaluate(AT, n) - was[n]) for n in range(14)]
    check('nobody below moves', max(moved) <= 1)
    now = today()
    check('each is what was pressed', [now[place[order[n]]].rstrip('+') for n in range(6)], ['present', 'late', 'absent', 'leave', 'present', 'present'])
    check('"14 left" is 8 left', tab.inner_text('#ep-box-unmarked').split(), ['8', 'बाक़ी'])
    check('one notice, not six, and in Hindi', (tab.locator('.ep-toast').count(), any('A' <= c.lower() <= 'z' for c in tab.inner_text('.ep-toast').replace('AM', '').replace('PM', '')
          if c.isascii() and c.isalpha())), (1, False))
    check('who is at work can be sent home from beside his name', tab.locator('.ep-row').nth(0).locator('.ep-top .ep-gone').is_visible())
    shot(tab, 'lagate_hue')
    tab.goto(BASE + '/attendance')
    LIT = "[...document.querySelectorAll('.ep-row')].map((r) => (r.querySelector('.ep-pill-on') || {dataset: {status: ''}}).dataset.status)"
    lit = tab.evaluate(LIT)
    check('opened again: the eight nobody has marked come first, right under the count of them', (lit[:8], tab.evaluate(
          "document.querySelector('[data-ms-scope]').firstElementChild.className")), ([''] * 8, 'ep-row'))
    check('then who is at work, then the rest, each under its name', ([' '.join(h.split()) for h in tab.locator('.ep-group').all_inner_texts()], lit[8:11], sorted(lit[11:])),
          (['अभी काम पर · 3', 'लग चुकी · 3'], ['present', 'late', 'present'], ['absent', 'half', 'leave']))
    shot(tab, 'dobara')

    print('\n== newer figures while he is marking ==')
    first = "document.querySelector('.ep-row').dataset.worker"
    who, held = tab.evaluate(first), []
    tab.route('**/api/mark_attendance', lambda route: held.append(route))
    tab.locator('.ep-row').nth(0).locator('[data-status=present]').tap()
    tab.evaluate('refreshScreen()')
    tab.wait_for_timeout(3500)
    check('they wait while the server has not answered', tab.locator('.ep-pressed').count(), 1)
    held[0].continue_()
    tab.unroute('**/api/mark_attendance')
    tab.wait_for_function("() => document.getElementById('ep-stat-unmarked').textContent === '7'")
    tab.evaluate('refreshScreen()')
    tab.wait_for_timeout(3500)
    check('and when it has: the list is as it was', tab.evaluate(first), who)
    tab.evaluate('window.markedAt = Date.now() - 61000')
    tab.wait_for_function('(id) => document.querySelector(".ep-row").dataset.worker !== id', arg=who)
    lit = tab.evaluate(LIT)
    check('a minute after the last press they come, and he has moved down', (lit[:7], lit[7]), ([''] * 7, 'present'))
    tab.locator('.ep-row').nth(0).locator('[data-status=present]').tap()
    tab.wait_for_function("() => document.getElementById('ep-stat-unmarked').textContent === '6'")
    for screen in ('/dashboard', '/attendance'):
        tab.locator('.app-bottom-nav a[href="%s"]' % screen).tap()
        tab.wait_for_url('**' + screen)
    with app.app_context():                     # on another phone
        db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=int(tab.evaluate(first)), date=T, status='present'))
        db.session.commit()
    tab.evaluate('refreshScreen()')
    tab.wait_for_timeout(3500)
    check('away and back again: they do not wait for a press on the screen before', tab.inner_text('#ep-stat-unmarked'), '5')

    print('\n== everybody at once ==')
    tab.locator('.ep-now button', has_text='बाक़ी सब हाज़िर').tap()
    tab.wait_for_function("() => document.getElementById('ep-stat-unmarked').textContent === '0'")
    now = today()
    check('the rest: present, and those marked stay', (len(now), sum(s.startswith('present') for s in now.values()), 'absent' in now.values(), '5' in tab.asked[-1]), (14, 11, True, True))
    tab.locator('.ep-now button', has_text='सब घर गए').tap()
    tab.wait_for_function("() => document.getElementById('ep-stat-open').textContent === '0'")
    check('all gone home', [s for s in today().values() if s.endswith('+')], [])
    nobody_marked()
    tab.goto(BASE + '/attendance')
    check('nobody at work: one group, and no heading over it', tab.locator('.ep-group').count(), 0)
    tab.locator('.ep-now .ep-jump').tap()
    tab.wait_for_timeout(500)
    box = tab.locator('#ep-quick-id').bounding_box()
    check('"More" leads down to the ID box', 0 < box['y'] < 640)
    shot(tab, 'aur_kaam')
    tab.fill('#ep-quick-id', 'NF07')
    tab.locator('#ep-quick-btn').tap()
    tab.wait_for_function("() => document.getElementById('ep-stat-unmarked').textContent === '13'")
    check('and an ID typed there marks him', today(), {7: 'late+'})
    tab.locator('#ep-more .ep-bulk button').tap()
    tab.wait_for_function("() => document.getElementById('ep-stat-unmarked').textContent === '0'")
    check('the rest: absent, from below', sorted(today().values()), ['absent'] * 13 + ['late+'])
    check('money and a new worker are two links there', [a.get_attribute('href') for a in tab.locator('#ep-more .ep-tab').all()], ['/transactions', '/add_worker'])

    print('\n== whose marks ==')
    with app.app_context():
        for r in m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter(m.AttendanceRecord.worker_id.in_([ID[0], ID[1]]), m.AttendanceRecord.date == T):
            r.marked_by = MUNSHI_ID
        db.session.commit()
    tab.goto(BASE + '/attendance')
    check('not in the header, where it took a row', tab.locator('header [name=marked_by]').count(), 0)
    tab.select_option('#ep-marked-by', str(MUNSHI_ID))
    tab.wait_for_url(lambda url: 'marked_by=%d' % MUNSHI_ID in url)
    tab.wait_for_timeout(300)
    check('chosen: only those, and the header says so', (tab.locator('.ep-row').count(), tab.locator('header [name=marked_by]').input_value(), tab.locator('#ep-marked-by').count()),
          (2, str(MUNSHI_ID), 0))
    tab.select_option('header [name=marked_by]', '0')
    tab.wait_for_url(lambda url: 'marked_by=0' in url)
    tab.wait_for_timeout(300)
    check('all of them again', tab.locator('.ep-row').count(), 14)

    print('\n== other days, and nobody found ==')
    tab.goto(BASE + '/attendance')
    check('today is said by the date above', tab.locator('#ep-date-label').count(), 0)
    tab.goto(BASE + '/attendance?date=' + (T - timedelta(days=1)).isoformat())
    check('another day is said over the names', 'हाज़िरी लगाएँ' in tab.inner_text('#ep-date-label'))
    tab.goto(BASE + '/attendance?date=' + (T - timedelta(days=3)).isoformat())
    check('a closed day: the reason and the names, and nothing to press', (tab.locator('.ep-closed').count(), tab.locator('.ep-row').count(), tab.locator(
          '.ep-now, .ep-pill, #ep-quick-id, .ep-bulk').count()), (1, 14, 0))
    tab.goto(BASE + '/attendance?search=koinahi')
    check('a name nobody has: says so, and leads back to all', ('Add First' in tab.content(), 'पहला मज़दूर' in tab.inner_text('main'), tab.locator('main a', has_text='सब दिखाएँ').count()),
          (False, False, 1))
    tab.locator('main a', has_text='सब दिखाएँ').tap()
    tab.wait_for_function("() => document.querySelectorAll('.ep-row').length === 14")

    print('\n== more of them than a page holds ==')
    nobody_marked()
    R.ATTENDANCE_PER_PAGE = 5
    tab.goto(BASE + '/attendance')
    NAMES_HERE = "[...document.querySelectorAll('.ep-row')].map((r) => r.dataset.worker)"
    seen, pages = set(), 0
    while True:
        here = tab.evaluate(NAMES_HERE)
        todo = tab.locator('.ep-row[data-left]').count()
        seen |= set(here[:todo])
        for n in range(min(todo, 3)):
            tab.locator('.ep-row').nth(n).locator('[data-status=%s]' % ('present', 'absent', 'leave')[n]).tap()
            tab.wait_for_function('(n) => document.querySelectorAll(".ep-row")[n].querySelector(".ep-pill-on")', arg=n)
        pages += 1
        tab.wait_for_timeout(200)
        if not tab.locator('#ep-next').count() or pages > 8:
            break
        tab.locator('#ep-next').tap()
        tab.wait_for_function('(was) => JSON.stringify(%s) !== JSON.stringify(was)' % NAMES_HERE, arg=here)
    check('three marked on every page, and "Next" steps over nobody', len(seen), 14)
    NEXT = "(document.getElementById('ep-next').dispatchEvent(new Event('touchstart')), document.getElementById('ep-next').getAttribute('href').replace(location.origin, ''))"
    nobody_marked()
    tab.goto(BASE + '/attendance')
    tab.locator('.ep-row').nth(0).locator('[data-status=absent]').tap()
    tab.wait_for_selector('.ep-row .ep-pill-on')
    tab.wait_for_timeout(200)
    says = [tab.evaluate(NEXT)]
    tab.context.set_offline(True)
    says.append(tab.evaluate(NEXT))
    tab.context.set_offline(False)
    tab.goto(BASE + '/attendance?date=' + (T - timedelta(days=1)).isoformat())
    says.append(tab.evaluate(NEXT))
    check('with no signal it leads to the page that is on the phone; only another day is named', says,
          ['/attendance?start=4', '/attendance?start=5', '/attendance?start=5&date=' + (T - timedelta(days=1)).isoformat()])
    tab.goto(BASE + '/attendance?start=999')
    check('a page that is not there is the first one', tab.locator('.ep-row').count(), 5)
    tab.goto(BASE + '/attendance?page=2')
    check('an address of before still opens', tab.locator('.ep-row').count(), 5)
    R.ATTENDANCE_PER_PAGE = 50

    print('\n== a munshi, and big letters ==')
    nobody_marked()
    tab.context.close()
    tab = phone(MUNSHI)
    check('he is offered only what he may do', (tab.locator('.ep-now button').all_inner_texts(), tab.locator('.ep-row').nth(0).locator('.ep-pill').count(),
          tab.locator('#ep-more .ep-bulk, #ep-more .ep-tabs, [name=marked_by]').count()), (['सब घर गए', 'और'], 2, 0))
    tab.context.close()
    tab = phone(OWNER)
    tab.add_style_tag(content='html{font-size:21px !important}')
    tab.wait_for_timeout(200)
    shot(tab, 'bade_akshar')
    check('a third bigger: nothing sideways, and the first name on the screen', (tab.evaluate(SEEN)[1], tab.locator('.ep-name').first.bounding_box()['y'] < 560), (0, True))
    check('no script failed anywhere', wrong, [])
    browser.close()
server.shutdown()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
