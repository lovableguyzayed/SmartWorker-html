"""The language is changed inside the app, and the bar and every screen follow it.

The bar at the foot is kept from one screen to the next, so it stayed in Hindi
after English was chosen, until the app was closed. A worker had no button for
the language once he was signed in. And a munshi's phone asked, by itself, for
seven screens that only the owner may open: on the next screen he was told
"Access Restricted" for something he had not done.

Beside that, what was found on the same screens: two buttons called "Cancel" in
the bar for choosing several, "Privacy Policy" and "Delete this account for
good" on one line, the note about an empty password shown for somebody who is
only being added, and on paper the report as it always was.

Runs on a database of its own, made here and thrown away.
"""
import logging
import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..'), HERE]
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import authguard  # noqa: E402
import full_business  # noqa: E402
import models as m  # noqa: E402
import routes as R  # noqa: E402
import timeutil  # noqa: E402
from app import app, db  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, MUNSHI, WORKER, HEAD = '9811105401', '9811105402', '9811105403', '9811105404'
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    full_business.make(m, R, db, timeutil.today_ist(), (OWNER, MUNSHI, WORKER, HEAD))
    db.session.commit()
first = full_business.months(app, m, timeutil.today_ist(), OWNER)[0]
authguard.reset_for_tests()
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port

BAR = "() => [...document.querySelectorAll('nav.app-bottom-nav .app-nav-label')].map((e) => e.textContent.trim().replace(/\\u00ad/g, '')).join(' ')"
LIT = "() => [...document.querySelectorAll('nav.app-bottom-nav .app-nav-item-active .app-nav-label')].map((e) => e.textContent.trim().replace(/\\u00ad/g, '')).join(' ')"
SAYS = {'hi': 'होम मज़दूर स्कैन हाज़िरी वेतन', 'en': 'Home Workers Scan Attendance Payroll'}
TABS = {'hi': [('/workers', 'मज़दूर'), ('/attendance', 'हाज़िरी'), ('/payroll', 'वेतन')],
        'en': [('/workers', 'Workers'), ('/attendance', 'Attendance'), ('/payroll', 'Payroll')]}


#: What the page asks for by itself, and whether it was sent somewhere else.
ASKED = """window.asked = {}; const ask = window.fetch; window.fetch = function (what) {
    return ask.apply(this, arguments).then((r) => { window.asked[String(what && what.url || what)] = r.redirected ? r.url : r.status; return r; }); };"""


def phone(browser, who, lang, keeps='allow'):
    tab = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, service_workers=keeps).new_page()
    tab.add_init_script(ASKED)
    tab.said = []
    tab.on('dialog', lambda d: (tab.said.append(d.message), d.accept()))
    tab.goto(BASE + '/login')
    tab.request.post(BASE + '/language/' + lang, form={'csrf_token': tab.evaluate("document.querySelector('meta[name=csrf-token]').content")})
    tab.goto(BASE + '/login')
    tab.fill('[name=username]', who)
    tab.fill('[name=password]', full_business.PASSWORD)
    tab.keyboard.press('Enter')
    tab.wait_for_url(lambda u: '/login' not in u)
    tab.wait_for_load_state('load')
    return tab


def choose(tab, lang):
    tab.click('form[action$="/language/%s"] button' % lang)
    tab.wait_for_function('(l) => document.documentElement.lang === l', arg=lang)
    tab.wait_for_timeout(150)


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('UX_CHROME') or None)

    print('== the owner, from Hindi to English and back ==')
    tab = phone(browser, OWNER, 'hi')
    tab.evaluate("NativeShell.visit('/profile')")
    tab.wait_for_url('**/profile')
    check('in Hindi', tab.evaluate(BAR), SAYS['hi'])
    for lang in ('en', 'hi'):
        choose(tab, lang)
        check('to %s: the bar at once' % lang, tab.evaluate(BAR), SAYS[lang])
        tab.evaluate("() => { document.querySelector('nav.app-bottom-nav').dataset.mine = 'yes'; }")
        for path, name in TABS[lang]:
            tab.click('nav.app-bottom-nav a[href="%s"]' % path)
            tab.wait_for_url('**' + path)
            tab.wait_for_timeout(120)
            check('  %s: its name, the bar, and the tab that is lit' % path, [tab.inner_text('h1').strip(), tab.evaluate(BAR), tab.evaluate(LIT)], [name, SAYS[lang], name])
        check('  it is the same bar all the while, not made again on each screen', tab.evaluate("document.querySelector('nav.app-bottom-nav').dataset.mine"), 'yes')
        tab.evaluate("NativeShell.visit('/profile')")
        tab.wait_for_url('**/profile')

    print('\n== what stood crookedly ==')
    choose(tab, 'en')
    rows = tab.evaluate("""() => ['/privacy', '/account/delete'].map((h) => { const e = document.querySelector('main a[href^="' + h + '"]'), r = e.getBoundingClientRect(),
        text = document.createRange(); text.selectNodeContents(e); const t = text.getBoundingClientRect(), s = e.parentElement.getBoundingClientRect();
        return [Math.round(r.top), Math.round(r.bottom), Math.abs((t.left + t.right) / 2 - (s.left + s.right) / 2) < 1.5]; })""")
    check('Privacy Policy, and under it Delete this account, each in the middle', [rows[0][1] <= rows[1][0], rows[0][2], rows[1][2]], [True, True, True])
    for lang in ('en', 'hi'):
        choose(tab, lang)
        for path, scope in (('/workers', 'workers'), ('/transactions', 'transactions'), ('/attendance', 'attendance'), ('/closures', 'closures')):
            tab.goto(BASE + path)
            tab.wait_for_timeout(200)
            tab.evaluate("(s) => window.MultiSelect.enter(s)", scope)
            tab.wait_for_timeout(200)
            names = [n for n in tab.evaluate("() => [...document.querySelectorAll('.ms-bar button')].filter((e) => e.offsetParent).map((e) => e.innerText.trim())") if n]
            check('%s, choosing several on %s: no two buttons with one name' % (lang, path), [len(names) > 2, len(names) - len(set(names))], [True, 0])
            tab.evaluate("window.MultiSelect.exit()")
        tab.goto(BASE + '/profile')
    choose(tab, 'en')
    tab.goto(BASE + '/settings?tab=users')
    tab.wait_for_timeout(200)
    note = lambda: tab.is_visible('text=Leave it empty to keep the old one.')
    before = note()
    tab.click('[data-act=editAttendanceUser]')
    check('an empty password keeps the old one: said for a user who has one, not for a new one', [before, note()], [False, True])

    print('\n== paid at the gate, in Hindi ==')
    # Without the whole app being fetched at the same time.
    tab.context.close()
    tab = phone(browser, OWNER, 'hi', 'block')
    tab.goto(BASE + '/scan')
    tab.evaluate("lookupWorker('HS002', 'worker_id')")
    tab.wait_for_selector('#result-pay:not(.hidden)')
    # On a crowded machine the server may not hear of it within the twelve
    # seconds a press waits. The phone keeps it then and asks nothing, which is
    # right (test_weak_signal.py), and is not what is looked at here: once more.
    for press in (1, 2):
        tab.fill('#pay-amount', '750')
        tab.click('#btn-pay')
        try:
            tab.wait_for_selector('#pay-ack:not(.hidden)', timeout=15000)
            break
        except Exception:
            print('       no question after press %d. On the screen:' % press, tab.evaluate("async () => [location.pathname, document.getElementById('pay-amount').value, document.getElementById('scan-toasts').innerText, document.getElementById('btn-pay').disabled, 'kept on the phone: ' + (await entriesHere()).waiting.length]"), tab.said)
    check('the worker is asked in Hindi whether he has it', tab.inner_text('#pay-ack-text'), 'मज़दूरी दी गई: ₹750 दर्ज हो गया। फ़ोन मज़दूर को दें — क्या पैसा मिल गया?')
    told = tab.inner_text('#scan-toasts')
    check('  and what was written is said in Hindi too', [told != '', [w for w in told.replace('Mohammad Shahnawaz Ansari', '').split() if w.isascii() and w.isalpha()]], [True, []])
    tab.goto(BASE + '/profile')
    choose(tab, 'en')

    print('\n== the report: read on a phone, and on paper as it was ==')
    tab.goto(BASE + '/worker/%d/report' % first)
    tab.wait_for_timeout(200)
    TABLES = """() => [...document.querySelectorAll('.report-wide')].map((e) => { const net = [...e.querySelectorAll('.r-sum')], r = net.map((n) => n.getBoundingClientRect());
        return [net.length > 0, r.every((q) => q.left >= 0 && q.right <= innerWidth), getComputedStyle(e.querySelector('thead')).display !== 'none', getComputedStyle(e.querySelector('td')).display]; })"""
    seen = tab.evaluate(TABLES)
    check('what each line comes to is on the screen, on every one of the five', [len(seen), all(s[0] and s[1] for s in seen)], [5, True])
    tab.emulate_media(media='print')
    check('on paper: columns with their names over them', [s[2:] for s in tab.evaluate(TABLES)], [[True, 'table-cell']] * 5)
    tab.emulate_media(media='screen')
    tab.evaluate("document.querySelector('.report-page').classList.add('pdf-capturing')")
    check('  and in the saved PDF', [s[2:] for s in tab.evaluate(TABLES)], [[True, 'table-cell']] * 5)

    print('\n== what is fetched ahead ==')
    for who, name, own in ((OWNER, 'the owner', 12), (MUNSHI, 'the munshi', 5)):
        tab.context.close()
        tab = phone(browser, who, 'en')
        screens = [s for s in tab.get_attribute('nav.app-bottom-nav', 'data-ahead').split(' ') if s]
        check('%s: %d screens, his own' % (name, own), len(screens), own)
        rest = [s for s in screens if s != '/dashboard']
        try:
            tab.wait_for_function('(rest) => rest.every((s) => window.asked[s])', arg=rest, polling=200, timeout=15000)
        except Exception:
            pass
        got = tab.evaluate('window.asked')
        check('  each of them came', [s for s in rest if got.get(s) != 200], [])
        check('  and nothing was asked for that is not his', [u for u, s in got.items() if s != 200 and not u.endswith('/login')], [])
        tab.click('nav.app-bottom-nav a[href="/attendance"]')
        tab.wait_for_url('**/attendance')
        tab.wait_for_timeout(200)
        check('  and he is not told off for what he did not do', tab.locator('#restricted-modal').count(), 0)
    tab.goto(BASE + '/payroll')
    check('a screen of the owner, opened by the munshi himself: that is said', [tab.url.replace(BASE, ''), tab.locator('#restricted-modal').count()], ['/attendance', 1])

    print('\n== a worker, and the head of a gang ==')
    for who, path in ((WORKER, '/me'), (HEAD, '/me'), (HEAD, '/me/team')):
        tab.context.close()
        tab = phone(browser, who, 'en')
        tab.goto(BASE + path)
        check('%s %s: both languages, and nothing about the office' % (who[-1], path), [tab.locator('main form[action*="/language/"] button').all_inner_texts(),
              tab.locator('text=so a site phone can be in Hindi').count()], [['English', 'हिन्दी'], 0])
        title = tab.inner_text('main form[action*="/language/"] >> xpath=ancestor::section >> h2')
        choose(tab, 'hi')
        after = tab.inner_text('main form[action*="/language/"] >> xpath=ancestor::section >> h2')
        tab.goto(BASE + path)
        check('  to Hindi, there and when it is opened again', [tab.url.replace(BASE, ''), title, after, tab.evaluate('document.documentElement.lang')], [path, 'Language', 'भाषा', 'hi'])
    browser.close()
server.shutdown()

print('\n%d failed' % len(fails) if fails else '\nAll good')
sys.exit(1 if fails else 0)
