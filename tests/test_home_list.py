"""Today's attendance on Home: with big letters the name is whole, with the usual ones nothing moved.

The list has a name, two times and a status side by side. With the letters of the
phone made bigger the name was left with 60px of the 107 that "Dharmendra" takes,
and stood there as "Dharm / endr...", "Sures / h...". The owner was shown two ways
out of it and took this one: the status goes under the name, beside the number.

Home stays as its owner knows it, so with the usual letters nothing may move on a
phone of 360 and more: the list is laid beside the same list without the script
that decides it. It is decided by the size of the letters and not by the names of
the day, or the list would look different from one morning to the next.

Android makes the letters bigger and leaves the boxes as they are (tests/android/
english.py asks one), so that is what is done here.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..'), HERE]
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import full_business  # noqa: E402
import models as m  # noqa: E402
import routes as R  # noqa: E402
import timeutil  # noqa: E402
from app import app, db  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, MUNSHI, NEW = '9811106501', '9811106502', '9811106505'
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    full_business.make(m, R, db, timeutil.today_ist(), (OWNER, MUNSHI, '9811106503', '9811106504'))
    R.create_owner('Arun Mehta', NEW, 'Himalaya Stone Works', None, full_business.PASSWORD)
    db.session.commit()
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port

#: As people are called. The longest word of a usual name is Gyaneshwar.
USUAL = ['Ramswarup', 'Dharmendra Singh', 'Suresh Kumar', 'Gyaneshwar Yadav', 'Rajendra Prasad', 'Mohan Lal', 'रामस्वरूप']
NAMES = "(names) => document.querySelectorAll('.att-name').forEach((e, n) => { e.textContent = names[n % names.length]; })"
#: The letters of the phone, so many times as big, and the boxes as they are.
LETTERS = """(k) => { const still = new CSSStyleSheet(); still.replaceSync('* { transition: none !important; }'); document.adoptedStyleSheets = [still];
    for (const e of document.querySelectorAll('body, body *')) { e.was ??= [parseFloat(getComputedStyle(e).fontSize), parseFloat(getComputedStyle(e).lineHeight)]; }
    for (const e of document.querySelectorAll('body, body *')) { e.style.setProperty('font-size', e.was[0] * k + 'px', 'important'); if (e.was[1]) e.style.setProperty('line-height', e.was[1] * k + 'px', 'important'); }
    return new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(done)))); }"""
#: What the list says, row by row, and whatever is wrong with the way it lies.
READ = open(os.path.join(HERE, 'home_list.js'), encoding='utf-8').read()
#: Everything on the screen and where it is.
PLACES = "() => [...document.querySelectorAll('#mobile-app *')].filter((e) => e.tagName !== 'SCRIPT').map((e) => { const q = e.getBoundingClientRect(); return [e.tagName, q.left, q.top + scrollY, q.width, q.height].join(' '); })"


def phone(p, who, lang, **more):
    tab = p.chromium.launch(executable_path=os.environ.get('UX_CHROME') or None).new_context(
        viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, service_workers='block', **more).new_page()
    tab.errors = []
    tab.on('pageerror', lambda e: tab.errors.append(str(e)))
    tab.goto(BASE + '/login')
    tab.request.post(BASE + '/language/' + lang, form={'csrf_token': tab.evaluate("document.querySelector('meta[name=csrf-token]').content")})
    tab.fill('[name=username]', who)
    tab.fill('[name=password]', full_business.PASSWORD)
    tab.keyboard.press('Enter')
    tab.wait_for_url(lambda u: '/login' not in u)
    return tab


def home(tab, width, letters=1, names=None):
    tab.set_viewport_size({'width': width, 'height': 740})
    tab.goto(BASE + '/dashboard')
    tab.wait_for_timeout(80)
    if names:
        tab.evaluate(NAMES, names)
    if letters != 1:
        tab.evaluate(LETTERS, letters)
    return tab.evaluate(READ)


def usual(lang):
    """With the usual letters: the list as it is, and the same without the script."""
    got = {}
    with sync_playwright() as p:
        tab = phone(p, OWNER, lang, reduced_motion='reduce')
        for width in (360, 393, 412):
            seen, lies = home(tab, width), tab.evaluate(PLACES)
            tab.route('**/dashboard', lambda route: (lambda reply: route.fulfill(response=reply, body=re.sub(r'(?s)<script[^>]*>(?:(?!</script>).)*?att-near.*?</script>', '', reply.text())))(route.fetch()))
            without = home(tab, width)
            got[width] = [seen['near'], seen['heads'], 'att-near' in tab.content().split('</style>')[-1], seen == without, lies == tab.evaluate(PLACES), len(lies) > 100]
            tab.unroute('**/dashboard')
        return got, tab.errors


#: What is big for which phone. With the last there is room for the usual names, and no more.
BIG = ((360, 1.15), (360, 1.3), (393, 1.3), (412, 1.3), (320, 1), (320, 1.15), (360, 1.5))


def bigger(lang):
    """With bigger letters, and on the smallest phone: {(width, letters): what is wrong}, whether each row says what it always said, and how high the list is beside what it was."""
    wrong, same, high = {}, {}, {}
    with sync_playwright() as p:
        tab = phone(p, OWNER, lang)
        for own in (None, USUAL):
            told = home(tab, 412, 1, own)['says']
            for width, letters in BIG if own else BIG[:-1]:
                seen = home(tab, width, letters, own)
                wrong.setdefault((width, letters), []).extend(seen['wrong'] + ([] if seen['near'] and seen['heads'] == 3 else ['not in the new form']))
                same.setdefault((width, letters), []).append(seen['says'] == told and len(told) > 5)
                if own:
                    was = tab.evaluate("() => { const t = document.querySelector('.att-table'); t.classList.remove('att-near'); document.querySelectorAll('.att-status').forEach((s) => s.closest('.att-row').lastElementChild.append(s)); return t.offsetHeight; }")
                    high[width, letters] = seen['high'] < was
        return wrong, same, high, tab.errors


def odd():
    """What else can happen to it."""
    got = {}
    with sync_playwright() as p:
        tab = phone(p, OWNER, 'en')
        first = home(tab, 360, 1, USUAL)
        got['the letters change while it is open: there and back'] = [first['near']]
        for size in (1.3, 1):
            tab.evaluate(LETTERS, size)
            tab.wait_for_timeout(80)
            seen = tab.evaluate(READ)
            got['the letters change while it is open: there and back'] += [seen['near'], seen['wrong'], seen['says'] == first['says']]
        tab.set_viewport_size({'width': 320, 'height': 740})
        tab.wait_for_timeout(120)
        got['the phone is folded'] = [tab.evaluate(READ)[k] for k in ('near', 'wrong')]

        tab.goto(BASE + '/workers')
        tab.wait_for_timeout(200)
        tab.evaluate("() => { window.frames_ = []; const look = () => { const t = document.querySelector('.att-table'); if (t) frames_.push(t.classList.contains('att-near')); requestAnimationFrame(look); }; look(); }")
        tab.locator('.app-bottom-nav a[href="/dashboard"]').tap()
        tab.wait_for_selector('.att-table')
        tab.wait_for_timeout(300)
        frames = tab.evaluate('frames_')
        got['it comes in from another screen: in every frame'] = [len(frames) > 5, all(frames)]
        who = tab.evaluate("() => { const row = [...document.querySelectorAll('.att-row:not(.att-headrow)')][1]; row.scrollIntoView({ block: 'center' }); return row.querySelector('a').getAttribute('href'); }")
        tab.wait_for_timeout(100)
        try:
            tab.locator('.att-status').nth(1).tap(timeout=3000)
            tab.wait_for_url('**' + who, timeout=3000)
            got['a press on the status opens who it is about'] = True
        except Exception as error:
            got['a press on the status opens who it is about'] = str(error).split('\n')[0]

        long = home(tab, 360, 1.3, ['Raghuvendra' * 5])
        got['a name of one endless word'] = [x for x in long['wrong'] if not x.startswith(('broken', 'not all'))]
        tab.goto(BASE + '/dashboard')
        tab.evaluate("() => document.querySelectorAll('.att-id').forEach((e) => { e.textContent = 'HARIDWAR-2026-00' + e.textContent; })")
        tab.evaluate(LETTERS, 1.3)
        got['a long number'] = tab.evaluate(READ)['wrong']
        got['no error'] = tab.errors
        tab.context.browser.close()
        tab = phone(p, MUNSHI, 'hi')
        seen = home(tab, 360, 1.3)
        got["a munshi's Home"] = [seen['near'], seen['wrong'], tab.errors]
        tab.context.browser.close()
        tab = phone(p, NEW, 'hi')
        tab.goto(BASE + '/dashboard')
        got['a business with nobody marked'] = [tab.locator('.att-table').count(), tab.errors]
        tab.context.browser.close()
        tab = phone(p, OWNER, 'hi')
        tab.add_init_script('delete window.ResizeObserver;')
        seen = home(tab, 320)
        got['an old phone, which does not tell when a size changes'] = [seen['near'], seen['wrong'], tab.errors]
    return got


with ThreadPoolExecutor(3) as hands:                        # a browser for each
    said = {('usual', lang): hands.submit(usual, lang) for lang in ('en', 'hi')}
    said.update({('big', lang): hands.submit(bigger, lang) for lang in ('en', 'hi')})
    said['odd'] = hands.submit(odd)
    said = {which: one.result() for which, one in said.items()}

for lang in ('en', 'hi'):
    print('== %s ==' % lang)
    got, errors = said['usual', lang]
    for width, (near, heads, left, same, lies, much) in got.items():
        check('%dpx, the usual letters: the four columns, and all of Home where it was without the script' % width, [near, heads, left, same, lies, much], [False, 4, False, True, True, True])
    wrong, same, high, more = said['big', lang]
    for size in BIG:
        check('%dpx, letters x%s: every name whole, the status under it, the times in their columns' % size, wrong[size], [])
    check('  and every row says what it says with the usual letters, in the same colours', same, {**{size: [True, True] for size in BIG}, BIG[-1]: [True]})
    check('  and the list is shorter than it was, at x1.15 and x1.3 on a phone of 360', [high[360, 1.15], high[360, 1.3]], [True, True])
    check('  and nothing went wrong on the way', errors + more, [])

print('== what else can happen to it ==')
WANT = {'the letters change while it is open: there and back': [False, True, [], True, False, [], True], 'the phone is folded': [True, []],
        'it comes in from another screen: in every frame': [True, True], 'a press on the status opens who it is about': True,
        'a name of one endless word': [], 'a long number': [], 'no error': [], "a munshi's Home": [True, [], []],
        'a business with nobody marked': [0, []], 'an old phone, which does not tell when a size changes': [True, [], []]}
for what, want in WANT.items():
    check(what, said['odd'].get(what), want)

print('\n%d failed' % len(fails) if fails else '\nAll good')
sys.stdout.flush()
os._exit(1 if fails else 0)
