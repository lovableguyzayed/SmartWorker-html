"""The app in English on a real Android, and with the phone's own letters made bigger.

Android enlarges letters by itself (Settings, Display, Font size). What that does
to the app cannot be seen in a browser on a desk. Every screen is read off the
phone with tests/cut_words.js, the way tests/test_words_fit.py does it at a desk.

Run by .github/workflows/reminders.yml on an emulator of its own, beside run.py.
"""
import io

from PIL import Image, ImageChops
from phone import *  # noqa: F401,F403

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from full_business import PASSWORD, TYPED  # noqa: E402

READ, HOME_LIST = [open(os.path.join(HERE, '..', name), encoding='utf-8').read().strip().rstrip(';') for name in ('cut_words.js', 'home_list.js')]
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


#: Names whose end hangs lower than any Latin letter. As the app shows them; with the
#: rule it had before; and with nothing cut off, to lay the other two beside.
TAILS = """((css) => { const s = new CSSStyleSheet(); s.replaceSync('* { transition: none !important; animation: none !important; content-visibility: visible !important; }' + css); document.adoptedStyleSheets = [s];
    const all = [...document.querySelectorAll('.name-wrap')].filter((e) => e.offsetHeight); all.forEach((e, n) => { e.textContent = ['गुड्डू', 'बिट्टू', 'लट्टू'][n %% 3]; }); all[0].scrollIntoView({ block: 'center' }); return all.length; })('%s')"""
AS_BEFORE = '.name-wrap { overflow: hidden !important; } .att-name { line-height: 1.3 !important; }'


def glass(rule):
    """What is on the phone's screen under this rule. A screen that was kept is drawn a
    second time when the server has answered: then the names are the old ones again."""
    for _ in range(6):
        js(TAILS % rule)
        time.sleep(.7)
        seen = Image.open(io.BytesIO(subprocess.run(['adb', 'exec-out', 'screencap', '-p'], capture_output=True, timeout=60).stdout)).convert('RGB')
        if js("[...document.querySelectorAll('.name-wrap')].filter((e) => e.offsetHeight)[0].textContent") == 'गुड्डू':
            return seen
    raise RuntimeError('the names did not stay on ' + str(where()))


def tails(path, name):
    """How many px of a name are cut off at its foot: now, and with the rule as it was."""
    visit(path)
    ratio, cut = js('devicePixelRatio'), []
    for rule in ('', AS_BEFORE):
        shown = glass(rule)
        # Without the phone's own bars above and below.
        inside = (0, 200, shown.width, shown.height - 200)
        differ = ImageChops.difference(shown.crop(inside), glass(rule + ' .name-wrap { overflow: visible !important; }').crop(inside)).convert('L').point(lambda v: 255 if v > 70 else 0)
        rows = [differ.crop((0, y, differ.width, y + 1)).getbbox() is not None for y in range(differ.height)]
        most = run = 0
        for one in rows:
            run = run + 1 if one else 0
            most = max(most, run)
        cut.append(round(most / ratio, 1))
        if path == '/dashboard':
            shown.save(os.path.join(OUT, '07-names-%s-%s.png' % (name, 'before' if rule else 'now')))
    return cut


#: Home is pressed, and stopped as it comes in from the side: how far the bar at the foot has
#: sunk, how much wider than the phone the page is, and whether it was coming in at all. The
#: newer Home, from the server, waits as it does while somebody marks a list. What the next
#: finger meets is written down.
COMING = """(async () => { const bar = () => document.querySelector('.app-bottom-nav').getBoundingClientRect().bottom, was = bar(), wide = innerWidth;
    window.met = null; addEventListener('touchstart', (e) => { const a = e.target.closest('.app-bottom-nav a'); met = [a && a.getAttribute('href'), way() !== undefined]; }, { once: true, capture: true, passive: true });
    const way = () => document.getAnimations().find((a) => a.animationName === 'screenPush'), frame = () => new Promise(requestAnimationFrame), end = performance.now() + 9000;
    document.querySelector('.app-bottom-nav a[href="/dashboard"]').click();
    while (!way() && performance.now() < end) await frame();
    const it = way(); if (it) { it.pause(); it.currentTime = 5; markedAt = Date.now(); }
    for (let n = 0; n < 6; n++) await frame();
    return JSON.stringify([Math.round(bar() - was), innerWidth - wide, !!it]); })()"""
#: As the page told the phone before Step 64 (templates/base.html).
LINE_BEFORE = 'width=device-width, initial-scale=1.0, viewport-fit=cover'


sh('settings put global hide_error_dialogs 1')
sh('settings put system font_scale 1.0')
in_india()
adb('reverse', 'tcp:5000', 'tcp:5000')
sh('pm grant %s android.permission.CAMERA' % PKG, ok=True)

print('== the language is changed inside the app ==', flush=True)
settled()
if not check('the owner signs in', bool(sign_in(OWNER, PASSWORD))):
    raise SystemExit('Nobody is signed in. There is nothing to look at.')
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
           '/attendance', '/scan', '/payroll', '/payroll/preview', '/payroll/slip/%d' % FIRST, '/dues', '/transactions', '/transactions/twice', '/closures',
           '/assignments', '/notifications', '/settings', '/settings/shift', '/settings/departments', '/reminders', '/profile']
PRESS = "document.querySelectorAll('[data-act=%s]')[%d].click()"
SCREENS += [('/settings', 'projects', PRESS % ('showSection', 2) + "; document.getElementById('project-start').scrollIntoView({ block: 'center' })"),
            # The longest choice there is, made: it takes two lines of its box.
            ('/settings', 'pay', PRESS % ('showSection', 6) + "; (() => { const e = document.querySelector('[name=rounding_stage]'); e.selectedIndex = 1; e.scrollIntoView({ block: 'center' }); })()"),
            ('/workers', 'an advance', PRESS % ('quickMoney', 2) + "; document.querySelector('[data-sum=\"2000\"]').click()"),
            ('/worker/%d' % FIRST, 'a change', PRESS % ('showModifyModal', 0)), ('/transactions', 'money', PRESS % ('openTxnModal', 0)),
            ('/attendance', 'hours', PRESS % ('openAdjustModal', 0)), ('/add_worker', 'a department', PRESS % ('writeDepartment', 0)),
            ('/settings', 'departments', PRESS % ('showSection', 4))]
SHOTS = {'/settings, projects': 'projects', '/settings, pay': 'pay', '/worker/%d, a change' % FIRST: 'change', '/transactions, money': 'money', '/workers, an advance': 'advance',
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
    for kind in ('broken', 'out', 'over', 'under', 'cut', 'half', 'aside'):
        items = found.get(kind, [])
        check('%s letters, %d screens: nothing %s' % (name, len(SCREENS), kind), len(items), 0)
        for item in items[:30]:
            print('      ', item[:200], flush=True)
    visit('/dashboard')
    day = json.loads(js('JSON.stringify((%s)())' % HOME_LIST))
    check('%s letters: on Home every name of the day is whole, and the status %s' % (name, 'under it' if name == 'bigger' else 'in its column'),
          [len(day['says']) > 5, day['near'], day['heads'], day['wrong']], [True, name == 'bigger', 3 if name == 'bigger' else 4, []])
    js("document.querySelector('.att-slide').scrollIntoView({ block: 'center' })")
    time.sleep(.7)
    photo('%02d-%s-home-list' % (number, name))
    visit('/profile')
    language('hi')
    cut = {path: tails(path, name) for path in ('/dashboard', '/payroll', '/assignments', '/transactions')}
    print('    of a name in Hindi, px cut off at the foot, now and before:', cut, flush=True)
    check('%s letters: a name in Hindi is whole on Home, Payroll, Assignments and Transactions' % name, [path for path, (now, _) in cut.items() if now > .5], [])
    visit('/payroll')
    photo('%02d-%s-payroll-hindi' % (number, name))
    visit('/assignments')
    photo('%02d-%s-assignments-hindi' % (number, name))
    visit('/profile')
    language('en')
sh('settings put system font_scale 1.0')


def animations(on):
    """The emulator has them off; a phone has them on."""
    for scale in ('window_animation_scale', 'transition_animation_scale', 'animator_duration_scale'):
        sh('settings put global %s %d' % (scale, on))
    closed()
    launch()
    until(lambda: js("location.port === '5000' && document.readyState === 'complete'", 2), 60)


def lies():
    """Where the page lies on the glass: it is touched once, and says where it felt it."""
    js("window.felt = null; addEventListener('touchstart', (e) => { felt = [e.touches[0].clientX, e.touches[0].clientY]; }, { once: true, capture: true, passive: true })")
    sh('input tap 400 200')
    felt = json.loads(until(lambda: js('felt && JSON.stringify([...felt, devicePixelRatio])', 2), 10) or '[0, 0, 0]')
    print('    the page lies at', felt, flush=True)
    return (400 / felt[2] - felt[0], 200 / felt[2] - felt[1]) if felt[2] else (0, 0)


def spot(sel, n=0, down=.5):
    """Where it is on the phone's own screen: its middle, and so far down it."""
    at = json.loads(js("(() => { const e = document.querySelectorAll('%s')[%d].getBoundingClientRect(); return JSON.stringify([e.left + e.width / 2, e.top + e.height * %s, devicePixelRatio]); })()" % (sel, n, down)))
    return (at[0] + LIES[0]) * at[2], (at[1] + LIES[1]) * at[2]


def finger(sel, n=0):
    """Press it there."""
    sh('input tap %d %d' % spot(sel, n))
    time.sleep(.7)


def press_as_it_comes(line=''):
    """The picture of Attendance is pressed, where it always is, while Home is still on its way in."""
    visit('/workers')
    if line:
        js("document.querySelector('meta[name=viewport]').content = '%s'" % line)
    time.sleep(2)
    picture = spot('.app-bottom-nav a[href="/attendance"]', 0, .2)
    seen = json.loads(js(COMING))
    time.sleep(1.5)     # the glass is a moment behind the page
    photo('08-coming-in-' + ('before' if line else 'now'))
    print('    a finger at %d, %d' % picture, flush=True)
    sh('input tap %d %d' % picture)
    met = json.loads(until(lambda: js('met && JSON.stringify(met)', 2), 10) or 'null')
    return seen, met, bool(until(lambda: where() == '/attendance', 8))


print('\n== the bar at the foot, while a screen comes in ==', flush=True)
animations(True)
visit('/workers')
LIES = lies()
now, before = press_as_it_comes(), press_as_it_comes(LINE_BEFORE)
print('    [sunk by, wider by, coming in], [the finger met, still coming in], opened. Now: %s. As it was: %s' % (now, before), flush=True)
check('it stays in its place, and the page is as wide as the phone', now[0], [0, 0, True])
check('a press on the picture of Attendance just then opens Attendance', now[1:], (['/attendance', True], True))
check('this phone can show the fault: with the line as it was, the bar sinks and the press is lost', [before[0][0] > 5, before[0][1] > 5, before[1:]], [True, True, ([None, True], False)])
animations(False)

print('\n== an advance, with a finger on the glass ==', flush=True)


def money(after=0):
    return json.load(urllib.request.urlopen('http://127.0.0.1:5000/_test/money/%d' % after, timeout=20))


BOX = "!document.getElementById('quick-money-modal').classList.contains('hidden')"
visit('/workers')
last, today = max([row[0] for row in money()] or [0]), js("document.querySelector('#quick-money [name=date]').value")
who = js("(() => { const b = document.querySelectorAll('[data-act=quickMoney]')[2]; b.scrollIntoView({ block: 'center' }); return +b.closest('[data-ms-item]').dataset.msItem; })()")
time.sleep(1)
finger('[data-act=quickMoney]', 2)
check('the box opens under a finger', js(BOX), True)
finger('[data-sum="500"]')
photo('05-advance-500')
finger('#quick-money [type=submit]')
until(lambda: js(BOX) is False, 20)
check('a sum and the last button: it is written, once', [row[1:] for row in money(last)], [[who, 'advance', 500, today]])
photo('05-advance-written')

finger('[data-act=quickMoney]', 2)
finger('#quick-money [name=amount]')
time.sleep(2)
sh('input text 750')
time.sleep(1.5)
photo('05-advance-keyboard')
check('with the phone\'s keyboard up, the sum and the button are in sight', js("JSON.stringify(['[name=amount]', '[type=submit]'].map((s) => { const r = document.querySelector('#quick-money ' + s).getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }))"), '[true,true]')
last = max(row[0] for row in money())
finger('#quick-money [type=submit]')
until(lambda: js(BOX) is False, 20)
check('a sum that was typed', [row[1:] for row in money(last)], [[who, 'advance', 750, today]])
sh('input keyevent KEYCODE_ESCAPE', ok=True)



def asks():
    """What the phone's own window says. While it is open the page does not answer."""
    sh('rm -f /sdcard/ui.xml; uiautomator dump /sdcard/ui.xml', ok=True)
    said = re.findall('text="([^"]*(?:Write it again|दोबारा लिखें)[^"]*)"', sh('cat /sdcard/ui.xml', ok=True))
    return re.sub(r'\d+:\d\d [AP]M', 'TIME', html.unescape(said[0])) if said else None


last = max(row[0] for row in money())
finger('[data-act=quickMoney]', 2)
name = js("document.getElementById('quick-money-who').textContent.trim()")
finger('[data-sum="500"]')
finger('#quick-money [type=submit]')
check('the same 500 once more: it is asked, in the phone\'s own window', until(asks, 30),
      '%s: ₹500, Advance Salary. The same is already written for today (by you, TIME). Write it again?' % name)
photo('05-advance-again')
tap('resource-id="android:id/button2"')
time.sleep(1.5)
check('no: nothing is written, and the box is as it was', [money(last), js(BOX), js("document.querySelector('#quick-money [name=amount]').value")], [[], True, '500'])
finger('#quick-money [type=submit]')
until(asks, 30)
tap('resource-id="android:id/button1"')
until(lambda: js(BOX) is False, 20)
check('yes: it is written, once', [row[1:] for row in money(last)], [[who, 'advance', 500, today]])

last = max(row[0] for row in money())
visit('/profile')
language('hi')
visit('/workers')
js("document.querySelectorAll('[data-act=quickMoney]')[2].scrollIntoView({ block: 'center' })")
time.sleep(1)
finger('[data-act=quickMoney]', 2)
finger('[data-sum="500"]')
finger('#quick-money [type=submit]')
check('in Hindi too', until(asks, 30), '%s: ₹500, पेशगी तनख़्वाह। यही आज पहले से लिखा है (आपने, TIME)। दोबारा लिखें?' % name)
photo('05-advance-again-hindi')
tap('resource-id="android:id/button2"')
time.sleep(1.5)
check('  and a no is a no', money(last), [])
visit('/profile')
language('en')

last = max(row[0] for row in money())
visit('/workers')
time.sleep(3)
internet(False)
js("location.href = '/workers'")
time.sleep(3)
js("document.querySelectorAll('[data-act=quickMoney]')[2].scrollIntoView({ block: 'center' })")
time.sleep(1)
finger('[data-act=quickMoney]', 2)
finger('[data-sum="200"]')
finger('#quick-money [type=submit]')
until(lambda: js(BOX) is False, 30)
check('with no internet it is on the phone', js('getQueuedItems().then((all) => all.map((one) => new URLSearchParams(one.body).get("amount")).join())'), '200')
photo('05-advance-no-internet')
internet(True)
got = until(lambda: money(last), 90, 3)
time.sleep(4)
check('and goes by itself when there is some, once', [row[1:] for row in money(last)], [[who, 'advance', 200, today]])
finger('[data-act=quickMoney]', 2)
sh('input keyevent KEYCODE_BACK')
time.sleep(1.5)
check('Back puts the box away, and not the screen', [js(BOX), where().split('?')[0]], [False, '/workers'])

print('\n== money written twice, from before the app asked ==', flush=True)
visit('/profile')
language('hi')
visit('/notifications')
js("document.querySelector('[data-written-twice]').scrollIntoView({ block: 'start' })")
time.sleep(1)
photo('09-twice-behind-the-bell-hindi')
visit('/transactions/twice')
photo('09-twice-the-screen-hindi')
visit('/profile')
language('en')
visit('/notifications')
js("document.querySelector('[data-written-before]').scrollIntoView({ block: 'center' })")
time.sleep(1)
finger('[data-written-before] a')
check('from the bell to the screen', bool(until(lambda: where() == '/transactions/twice', 20)))
time.sleep(1)
buttons = js("[...document.querySelectorAll('[data-twice] button')].map((b) => b.innerText.replace(/\\s+/g, ' ').trim()).join(' | ')")
print('    the buttons say:', buttons, flush=True)
js("document.querySelector('[data-twice] button[value=one]').scrollIntoView({ block: 'center' })")
time.sleep(1)
photo('09-twice-the-screen')
rows = money()
finger('[data-twice] button[value=one]')
check('one of the two is cancelled with a finger, and it says what is owed then', bool(until(
    lambda: ('one entry of ₹12,500 is cancelled. ' + buttons.split(' | ')[0].split('cancel one ')[-1]) in (js('document.body.innerText', 2) or ''), 20)))
check('nothing new is written, and nothing is asked any more', [len(money()) - len(rows), js("!!document.querySelector('[data-written-before], [data-twice]')")], [0, False])

print('\n== a munshi, who adds somebody at the gate ==', flush=True)
until(lambda: js("location.port === '5000' && document.readyState === 'complete'", 2), 60)


def men(after=0):
    return json.load(urllib.request.urlopen('http://127.0.0.1:5000/_test/men/%d' % after, timeout=20))


SWITCH = "(() => { const e = document.querySelector('[data-may-add]'); return e && e.dataset.mayAdd; })()"
visit('/settings?tab=users')
js("document.querySelector('[data-may-add]').parentNode.scrollIntoView({ block: 'center' })")
time.sleep(1)
check('nobody may, until the owner says so', js(SWITCH), 'no')
finger('[data-may-add] button')
check('the owner turns it on with one press', until(lambda: js(SWITCH, 2) == 'yes', 20), True)
visit('/settings?tab=users')
js("document.querySelector('[data-may-add]').parentNode.scrollIntoView({ block: 'center' })")
photo('06-switch')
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


def newcomer(name, mobile, shot=''):
    """From the list of the day, with a finger and the phone's own keyboard."""
    finger('.ep-add')
    until(lambda: where() == '/add_worker', 20)
    time.sleep(1)
    finger('#new-man-name')
    time.sleep(1.5)
    sh('input text %s' % name)
    finger('#new-man-phone')
    time.sleep(1)
    sh('input text %s' % mobile)
    time.sleep(1)
    if shot:
        photo(shot)
        check('with the keyboard up, both boxes and the button are in sight', js(
            "JSON.stringify(['#new-man-name', '#new-man-phone', '#save-worker'].map((s) => { const r = document.querySelector(s).getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }))"), '[true,true,true]')
    finger('#save-worker')
    until(lambda: where() == '/attendance', 30)
    time.sleep(1.5)


NAME = "document.querySelector('.ep-row .ep-name').textContent.trim()"
visit('/attendance')
last = max(row[0] for row in men())
newcomer('Raju', '9822200001', '06-new-worker')
check('added, with no rate, and first on the list of the day', [[row[1:] for row in men(last)], js(NAME)], [[['Raju', '9822200001', 0, 0]], 'Raju'])
photo('06-first-on-the-list')
finger('.ep-row [data-status=present]')
check('marked with one more press', until(lambda: [row[4] for row in men(last)] == [1], 20), True)

last = max(row[0] for row in men())
visit('/attendance')
time.sleep(4)
internet(False)
js("location.href = '/attendance'")
time.sleep(3)
newcomer('Sonu', '9822200002')
check('with no internet: first on the list too', [js(NAME), men(last)], ['Sonu', []])
finger('.ep-row [data-status=present]')
time.sleep(1)
check('they and their mark are on the phone', js('getQueuedItems().then((all) => all.map((one) => one.url).join())'), '/add_worker,/api/mark_attendance')
photo('06-no-internet')
internet(True)
check('and go by themselves when there is some, once', until(lambda: [row[1:] for row in men(last)] == [['Sonu', '9822200002', 0, 1]], 90, 3), True)
time.sleep(4)
js("document.querySelector('nav.app-bottom-nav a[href=\"/dashboard\"]').click()")
time.sleep(2)
check('and still the munshi is not told off', js("!!document.getElementById('restricted-modal')", 3), False)

print('\n== a worker ==', flush=True)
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

print('\n== a new business, and which departments it has ==', flush=True)
CHOSEN = "[...document.querySelectorAll('#picks input:checked')].map((e) => e.value).join()"
SEEN = "JSON.stringify([%s].map((s) => { const r = document.querySelector(s).getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }))"


def departments():
    return json.load(urllib.request.urlopen('http://127.0.0.1:5000/_test/departments/9822200009', timeout=20))


js("document.querySelector('form[action$=\"/logout\"]').submit()")     # on the worker's own screen, which has no Profile
until(lambda: js("!!document.querySelector('[name=password]')", 2), 40)
visit('/register')
js("(() => { for (const [name, said] of [['full_name', 'Naya Malik'], ['mobile', '9822200009'], ['password', 'naya12345']]) "
   "document.querySelector('[name=' + name + ']').value = said; document.getElementById('register-btn').click(); })()")
check('right after signing up it asks for them', bool(until(lambda: where() == '/settings/departments/first', 40)))
time.sleep(1.5)
finger('#picks label', 1)
finger('#picks label', 2)
finger('#one-more')
time.sleep(2)
sh('input text Kitchen')
time.sleep(1)
photo('10-departments-keyboard')
check('with the keyboard up, the box and its button are in sight', js(SEEN % "'#one-more', '[data-act=pickOneMore]'"), '[true,true]')
sh('input keyevent KEYCODE_ENTER')
time.sleep(1)
check('two pressed, and Enter makes a third of what was written', js(CHOSEN), 'Security,Maintenance,Kitchen')
sh('input keyevent KEYCODE_ESCAPE', ok=True)
time.sleep(1)
photo('10-departments')
js("document.querySelector('#first-departments [type=submit]').scrollIntoView({ block: 'center' })")
time.sleep(1)
finger('#first-departments [type=submit]')
check('saved, and on to Home', bool(until(lambda: where() == '/dashboard', 30)))
check('  those three and no others', departments(), [['Security', 'Maintenance', 'Kitchen'], False, []])
visit('/add_worker')
js("document.querySelector('[data-act=writeDepartment]').scrollIntoView({ block: 'center' })")
time.sleep(1)
finger('[data-act=writeDepartment]')
time.sleep(2)
sh('input text Welding')
time.sleep(1)
photo('10-department-written')
check('on the worker form another is written, in a box that is ready for it and in sight', [js("document.getElementById('department-written').value"), js(SEEN % "'#department-written'")], ['Welding', '[true]'])
js("(() => { const f = document.getElementById('worker-form'); for (const [name, said] of [['full_name', 'Karim'], ['phone', '9822200010'], ['position', 'Welder'], ['pay_type', 'daily'], ['daily_rate', '500']]) "
   "{ const e = f.querySelector('[name=' + name + ']'); e.value = said; e.dispatchEvent(new Event('change', { bubbles: true })); } document.querySelector('header button[form=worker-form]').click(); })()")
until(lambda: where() == '/workers', 30)
check('  the worker is in it, and it is in the list', departments(), [['Security', 'Maintenance', 'Kitchen', 'Welding'], False, ['Welding']])
visit('/profile')
js("document.querySelector('main a[href=\"/settings/departments\"]').scrollIntoView({ block: 'center' })")
time.sleep(1)
finger('main a[href="/settings/departments"]')
check('from Profile to the list', bool(until(lambda: where() == '/settings/departments', 20)))
time.sleep(1)
js("document.querySelector('[data-usual-names] button').scrollIntoView({ block: 'center' })")
time.sleep(1)
finger('[data-usual-names] button')
check('the usual names beside them with one press', until(lambda: js("!!document.querySelector('[data-usual-names] [aria-checked=true]')", 2), 20), True)
time.sleep(1)
photo('10-departments-list')

bad = [label for label, good in results if not good]
with open(os.path.join(OUT, 'RESULT.txt'), 'w', encoding='utf-8') as fh:
    fh.write('\n'.join(('PASS ' if good else 'FAIL ') + label for label, good in results))
print('\n%d of %d passed' % (len(results) - len(bad), len(results)))
sys.exit(1 if bad else 0)
