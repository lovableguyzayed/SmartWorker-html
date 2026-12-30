"""The limit of the late fine, on a real Android: the card behind the bell, the days it
is about, the two answers and the phone's own list of months, pressed with a finger,
what would change, and what the payslip says afterwards.

Run by .github/workflows/reminders.yml when it is asked for by name (only: fine).
Its pictures are made small: the others weigh 24 MB each time they are taken.
"""
from PIL import Image

from phone import *  # noqa: F401,F403

NOW = datetime.now(IST)
MONTH = {'en': NOW.strftime('%B'), 'hi': 'जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर'.split()[NOW.month - 1]}
SAID = "document.querySelector('%s').innerText.replace(/\\s+/g, ' ').trim()"


def visit(path):
    js("location.href = '%s'" % path)
    there = until(lambda: js("document.readyState === 'complete' && location.pathname + location.search === '%s'" % path, 2), 40, .4)
    time.sleep(1)
    return bool(there)


def server(path):
    return json.load(urllib.request.urlopen('http://127.0.0.1:5000/_test/' + path, timeout=20))


def arrived(path):
    return bool(until(lambda: js("document.readyState === 'complete' && location.pathname === '%s'" % path, 2), 40, .4))


def lies():
    """Where the page lies on the glass: its heading is touched once, and it says where it felt it."""
    js("window.felt = null; addEventListener('touchstart', (e) => { felt = [e.touches[0].clientX, e.touches[0].clientY]; }, { once: true, capture: true, passive: true })")
    sh('input tap 400 200')
    return json.loads(until(lambda: js('felt && JSON.stringify([...felt, devicePixelRatio])', 2), 10))


def finger(sel):
    """Pressed where it is on the glass."""
    js("document.querySelector('%s').scrollIntoView({ block: 'center' })" % sel)
    time.sleep(.8)
    x, y, dots = GLASS
    left, top = json.loads(js("(() => { const e = document.querySelector('%s').getBoundingClientRect(); return JSON.stringify([e.left + e.width / 2, e.top + e.height / 2]); })()" % sel))
    sh('input tap %d %d' % (400 + (left - x) * dots, 200 + (top - y) * dots))
    time.sleep(1)


sh('settings put global hide_error_dialogs 1')
in_india()
adb('reverse', 'tcp:5000', 'tcp:5000')
sh('pm grant %s android.permission.POST_NOTIFICATIONS' % PKG, ok=True)

print('== told, looked, answered ==', flush=True)
settled()
if not check('the owner signs in', bool(sign_in('9811101501', 'namuna12345'))):
    raise SystemExit('Nobody is signed in. There is nothing to look at.')
visit('/notifications')
GLASS = lies()
check('nobody is fined: no card', js("document.querySelectorAll('[data-late-fine]').length"), 0)
server('late/Suresh/120')           # ₹500 a day, ₹5 a minute, two hours late on the first
visit('/notifications')
check('the card', js(SAID % '[data-late-fine] h2'), "Late fine above the day's pay: 1 worker")
js("document.querySelector('[data-late-fine]').scrollIntoView({ block: 'center' })")
time.sleep(1)
photo('10-fine-behind-the-bell')
finger('[data-late-fine] a')
check('pressed: the day it is about', (arrived('/settings/late-fine'), js(SAID % '#fined-above')), (True, "The fine was more than that day's pay Suresh 01 %s: pay ₹389, fine ₹600" % MONTH['en']))
finger('input[value=day]')
check('  an answer is ticked', js("document.querySelector('#fine-form').how.value"), 'day')
photo('10-fine-the-question')
finger('#start-from')
check('  the phone\'s own list of months', tap_text('Last month'))
check('  and what is chosen there is chosen', until(lambda: js("document.querySelector('#start-from').value", 2) == 'last', 10), True)
finger('#fine-form button[type=submit]')
check('what would change, before it is saved', (bool(until(lambda: js("!!document.querySelector('#fine-effect dl')", 2), 40)), js(SAID % '#fine-effect dl')), (True, 'Suresh ₹5,022 → ₹5,233'))      # with PF off it
photo('10-fine-what-changes')
finger('#fine-effect button[type=submit]')
check('saved', arrived('/payroll'))
visit('/payroll/slip/2?month=%d&year=%d' % (NOW.month, NOW.year))
check('the payslip: ₹389 for the two hours, and why', js("[/Late Deduction \\(120 min\\)\\s+−₹389/, /On 1 day the late fine was more than the day's pay, so only the day's pay was cut\\./].map((x) => x.test(document.body.innerText)).join()"), 'true,true')
visit('/notifications')
check('the card is gone', js("document.querySelectorAll('[data-late-fine]').length"), 0)

print('\n== in Hindi, with the phone\'s letters made bigger ==', flush=True)
js("fetch('/language/hi',{method:'POST',body:new URLSearchParams({csrf_token:document.querySelector('meta[name=csrf-token]').content})}).then(()=>0)")
sh('settings put system font_scale 1.3')
time.sleep(3)
launch()
visit('/settings/late-fine')
check('the same day, in Hindi', js(SAID % '#fined-above'), 'जुर्माना उस दिन की कमाई से ज़्यादा Suresh 01 %s: कमाई ₹389, जुर्माना ₹600' % MONTH['hi'])
check('  the answer that holds is ticked', js("document.querySelector('#fine-form').how.value + ' ' + document.querySelector('#start-from').value"), 'day last')
check('  nothing sticks out', js("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 0)
js("document.querySelector('#fine-form').scrollIntoView({ block: 'start' })")
time.sleep(1)
photo('10-fine-in-hindi')
sh('settings put system font_scale 1.0')

for name in os.listdir(OUT):
    if name.startswith('10-fine') and name.endswith('.png'):
        shot = Image.open(os.path.join(OUT, name)).convert('RGB')
        shot.resize((540, round(shot.height * 540 / shot.width)), Image.LANCZOS).quantize(64).save(os.path.join(OUT, name), optimize=True)

good = sum(1 for _, ok in results if ok)
print('\n%d of %d passed' % (good, len(results)), flush=True)
sys.exit(0 if good == len(results) else 1)
