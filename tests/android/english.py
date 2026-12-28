"""The app in English on a real Android, and with the phone's own letters made bigger.

Android enlarges letters by itself (Settings, Display, Font size). What that does
to the app cannot be seen in a browser on a desk. Every screen is read off the
phone with tests/cut_words.js, the way tests/test_words_fit.py does it at a desk.

Run by .github/workflows/reminders.yml on an emulator of its own, beside run.py.
"""
from phone import *  # noqa: F401,F403

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from full_business import PASSWORD, TYPED  # noqa: E402

READ = open(os.path.join(HERE, '..', 'cut_words.js'), encoding='utf-8').read().strip().rstrip(';')
OWNER, MUNSHI, WORKER, HEAD = '9811101511', '9811101512', '9811101513', '9811101514'
BAR = "[...document.querySelectorAll('nav.app-bottom-nav .app-nav-label')].map((e) => e.textContent.trim().replace(/\\u00ad/g, '')).join(' ')"
LETTERS = """(() => { const d = document.createElement('div'); d.style.cssText = 'position:absolute;width:10rem;font-size:1rem;line-height:1.5rem';
    d.innerHTML = '<span>Attendance Attendance</span>'; document.body.append(d); const s = d.firstChild.getBoundingClientRect();
    const r = { root: getComputedStyle(document.documentElement).fontSize, letters: getComputedStyle(d).fontSize, box: d.getBoundingClientRect().width,
                line: s.height, words: s.width, screen: innerWidth, agent: (navigator.userAgent.match(/Chrome.\\d+/) || [''])[0] };
    d.remove(); return JSON.stringify(r); })()"""


def visit(path):
    js("location.href = '%s'" % path)
    there = until(lambda: js("document.readyState === 'complete' && location.pathname + location.search === '%s'" % path, 2), 40, .4)
    time.sleep(.8)
    return bool(there)


def language(lang):
    """With the button on the screen, as a person does it."""
    js("document.querySelector('form[action*=\"/language/%s\"] button').click()" % lang)
    return bool(until(lambda: js("document.documentElement.lang === '%s'" % lang, 2), 30, .4))


def read(paths, shots, name):
    """{kind: [what, where]} over these screens. A path, or (path, what opens there, how)."""
    found = {}
    for path in paths:
        path, opened, press = path if isinstance(path, tuple) else (path, '', '')
        if not visit(path):
            check('%s opens' % path, where())
            continue
        if press:
            js(press)
            time.sleep(1)
            path = '%s, %s' % (path, opened)
        got = json.loads(js('JSON.stringify((%s)(%s))' % (READ, json.dumps(TYPED))) or '{}')
        for kind, items in got.items():
            for item in items:
                found.setdefault(kind, []).append('%s: %s' % (path, item))
        if path in shots:
            photo('%s-%s' % (name, shots[path]))
    return found


sh('settings put global hide_error_dialogs 1')
sh('settings put system font_scale 1.0')
in_india()
adb('reverse', 'tcp:5000', 'tcp:5000')
sh('pm grant %s android.permission.CAMERA' % PKG, ok=True)

print('== the language is changed inside the app ==', flush=True)
launch()
check('the owner signs in', bool(sign_in(OWNER, PASSWORD)))
visit('/profile')
language('hi')
js("location.href = '/dashboard'")
time.sleep(3)
visit('/profile')
check('to English, with the button on the Profile screen', language('en'))
time.sleep(1)
check('the bar at the foot says it in English at once', js(BAR), 'Home Workers Scan Attendance Payroll')
js("document.querySelector('nav.app-bottom-nav a[href=\"/workers\"]').click()")
until(lambda: where().startswith('/workers'), 20)
time.sleep(1.5)
photo('01-changed-to-english')
check('and on the next screen', js(BAR), 'Home Workers Scan Attendance Payroll')

FIRST = js("fetch('/workers').then((r) => r.text()).then((t) => (t.match(/href=\"\\/worker\\/(\\d+)\"/g) || []).map((x) => +x.match(/\\d+/)[0]).sort((a, b) => a - b)[0])") or 1
SCREENS = ['/dashboard', '/workers', '/add_worker', '/worker/%d' % FIRST, '/worker/%d' % (FIRST + 3), '/worker/%d/account' % FIRST,
           '/worker/%d/report' % FIRST, '/worker_attendance/%d' % FIRST, '/id_card/%d' % FIRST, '/edit_worker/%d' % (FIRST + 3),
           '/attendance', '/scan', '/payroll', '/payroll/preview', '/payroll/slip/%d' % FIRST, '/dues', '/transactions', '/closures',
           '/assignments', '/notifications', '/settings', '/settings/shift', '/reminders', '/profile']
PRESS = "document.querySelectorAll('[data-act=%s]')[%d].click()"
SCREENS += [('/settings', 'projects', PRESS % ('showSection', 2) + "; document.getElementById('project-start').scrollIntoView({ block: 'center' })"),
            # The longest choice there is, made: it takes two lines of its box.
            ('/settings', 'pay', PRESS % ('showSection', 6) + "; (() => { const e = document.querySelector('[name=rounding_stage]'); e.selectedIndex = 1; e.scrollIntoView({ block: 'center' }); })()"),
            ('/worker/%d' % FIRST, 'a change', PRESS % ('showModifyModal', 0)), ('/transactions', 'money', PRESS % ('openTxnModal', 0)),
            ('/attendance', 'hours', PRESS % ('openAdjustModal', 0))]
SHOTS = {'/settings, projects': 'projects', '/settings, pay': 'pay', '/worker/%d, a change' % FIRST: 'change', '/transactions, money': 'money',
         '/attendance, hours': 'hours', '/settings/shift': 'shift', '/edit_worker/%d' % (FIRST + 3): 'form',
         '/dashboard': 'home', '/workers': 'workers', '/worker/%d' % FIRST: 'worker', '/worker/%d/report' % FIRST: 'report', '/attendance': 'attendance',
         '/scan': 'scan', '/transactions': 'transactions', '/profile': 'profile'}
for number, (scale, name) in enumerate(((1.0, 'usual'), (1.3, 'bigger')), 2):
    print('\n== the phone\'s letters: %s ==' % name, flush=True)
    sh('settings put system font_scale %s' % scale)
    closed()
    launch()
    until(lambda: js("location.port === '5000' && document.readyState === 'complete'", 2), 60)
    print('    letters and boxes:', js(LETTERS), flush=True)
    found = read(SCREENS, SHOTS, '%02d-%s' % (number, name))
    for kind in ('broken', 'out', 'over', 'cut', 'half', 'aside'):
        items = found.get(kind, [])
        check('%s letters, %d screens: nothing %s' % (name, len(SCREENS), kind), len(items), 0)
        for item in items[:30]:
            print('      ', item[:200], flush=True)
sh('settings put system font_scale 1.0')
closed()
launch()

print('\n== a munshi, and a worker ==', flush=True)
until(lambda: js("location.port === '5000' && document.readyState === 'complete'", 2), 60)
visit('/profile')
js("document.getElementById('logout-form').submit()")
until(lambda: js("!!document.querySelector('[name=password]')", 2), 40)
check('the munshi signs in', bool(sign_in(MUNSHI, PASSWORD)))
told = []
for _ in range(4):
    time.sleep(3)
    js("document.querySelector('nav.app-bottom-nav a[href=\"/attendance\"]').click()")
    time.sleep(2)
    told.append(bool(js("!!document.getElementById('restricted-modal')", 3)))
    js("document.querySelector('nav.app-bottom-nav a[href=\"/dashboard\"]').click()")
check('he is not told off for what he did not do', told, [False] * 4)
visit('/profile')
js("document.getElementById('logout-form').submit()")
until(lambda: js("!!document.querySelector('[name=password]')", 2), 40)
check('the worker signs in', bool(sign_in(WORKER, PASSWORD)))
time.sleep(1.5)
photo('04-worker')
if check('he can change the language on his own screen', js("!!document.querySelector('form[action*=\"/language/hi\"] button')", 3)):
    check('to Hindi', language('hi'))
    time.sleep(1)
    photo('04-worker-hindi')

bad = [label for label, good in results if not good]
with open(os.path.join(OUT, 'RESULT.txt'), 'w', encoding='utf-8') as fh:
    fh.write('\n'.join(('PASS ' if good else 'FAIL ') + label for label, good in results))
print('\n%d of %d passed' % (len(results) - len(bad), len(results)))
sys.exit(1 if bad else 0)
