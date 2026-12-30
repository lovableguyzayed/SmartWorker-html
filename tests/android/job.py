"""The penalty of a late job, on a real Android: the card behind the bell, the jobs with
what is owed either way, both answers pressed with a finger, and the day a job was
finished, written with the phone's own calendar.

Run by .github/workflows/reminders.yml when it is asked for by name (only: job), but not on
the last day of a month: the whole month is then what the days come to, and nothing is asked.
"""
from PIL import Image

from phone import *  # noqa: F401,F403

NOW = datetime.now(IST)
SAID = "document.querySelector('%s').innerText.replace(/\\s+/g, ' ').trim()"
MONEY = lambda text: float(re.sub('[₹,]', '', text).replace('−', '-'))


def visit(path):
    js("location.href = '%s'" % path)
    there = until(lambda: js("document.readyState === 'complete' && location.pathname + location.search === '%s'" % path, 2), 40, .4)
    time.sleep(1)
    return bool(there)


def server(path):
    return json.load(urllib.request.urlopen('http://127.0.0.1:5000/_test/' + urllib.parse.quote(path), timeout=20))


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


def way(job, answer):
    """What a button says is owed."""
    return MONEY(re.search(r'Still owed: (\S+)', js(SAID % ('[data-late-job="%d"] button[value=%s]' % (job, answer)))).group(1))


def owed(worker):
    visit('/worker/%d/account' % worker)
    return float(js("document.querySelector('[data-owed]').dataset.base"))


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
check('no job is late: no card', js("document.querySelectorAll('[data-late-jobs]').length"), 0)
(mistri, wall), (raju, shed) = server('job/Salim Mistri/60/1000'), server('job/Raju Mistri/45/100')
visit('/notifications')
check('the card', js(SAID % '[data-late-jobs] h2'), 'Delay penalty: 2 projects')
js("document.querySelector('[data-late-jobs]').scrollIntoView({ block: 'center' })")
time.sleep(1)
photo('10-job-behind-the-bell')
finger('[data-late-jobs] a')
check('pressed: the jobs it is about', (arrived('/payroll/late-jobs'), js("[...document.querySelectorAll('[data-late-job] h2')].map((h) => h.innerText).join()")), (True, 'Raju Mistri ka kaam,Salim Mistri ka kaam'))
# PF is on in this business: ₹2,400 is off the price as well.
check('  sixty days at ₹1,000 are not more than the price of ₹20,000', (way(wall, 'stop'), way(wall, 'keep') < -40000), (-2400.0, True))
photo('10-job-the-question')
finger('[data-late-job="%d"] button[value=stop]' % wall)
check('answered with a finger: one is left', bool(until(lambda: js("document.querySelectorAll('[data-late-job]').length", 2) == 1, 40)))
check('  and it says what was chosen', until(lambda: js("/Salim Mistri ka kaam: The penalty is for the days it is late, up to the price of the job\\./.test(document.body.innerText)", 2), 10), True)
check('  that is what is owed', owed(mistri), -2400.0)

print('\n== the day it was finished ==', flush=True)
visit('/payroll/late-jobs')
check('called finished, and nobody wrote on which day', js("/It is marked finished, but not on which day\\./.test(document.body.innerText)"), True)
finger('[data-late-job="%d"] a' % shed)
check('pressed: its own form, at that day', (arrived('/settings'), until(lambda: js("document.activeElement.id", 2) == 'project-completion', 20), js("document.getElementById('project-name').value")), (True, True, 'Raju Mistri ka kaam'))
check('  the box is empty: it has not been asked yet', js("document.getElementById('project-penalty-stops').checked"), False)
finger('#project-completion')
time.sleep(2)
photo('10-job-the-calendar')
check('  the phone\'s own calendar', tap(r'text="(?:SET|Set|OK|Ok)"'))
check('  and its day is in the box', until(lambda: js("document.getElementById('project-completion').value", 2) == NOW.strftime('%Y-%m-%d'), 10), True)
finger('#project-penalty-stops')
finger('#section-projects form[action="/settings/project/save"] button[type=submit]')
check('saved', bool(until(lambda: js("/Project saved successfully/.test(document.body.innerText)", 2), 40)))
check('  45 days at ₹100', owed(raju), 13100.0)
visit('/payroll/slip/%d?month=%d&year=%d' % (raju, NOW.month, NOW.year))
check('the payslip: the days of this month, at how much', js("/Project Delay Penalty \\(%d days? × ₹100\\)/.test(document.body.innerText)" % NOW.day), True)
visit('/notifications')
check('the card is gone', js("document.querySelectorAll('[data-late-jobs]').length"), 0)

print('\n== in Hindi, with the phone\'s letters made bigger ==', flush=True)
server('job/Mohammad Imran Ansari/33/333')
js("fetch('/language/hi',{method:'POST',body:new URLSearchParams({csrf_token:document.querySelector('meta[name=csrf-token]').content})}).then(()=>0)")
sh('settings put system font_scale 1.3')
time.sleep(3)
launch()
visit('/payroll/late-jobs')
check('both answers, in Hindi', js("[...document.querySelectorAll('[data-late-job] button > span:first-child')].map((b) => b.innerText).join('|')"), 'सिर्फ़ देर के दिन, और ठेके की रक़म से ज़्यादा नहीं|जैसा है वैसा रहने दें')
check('  33 days at ₹333, and the whole month is more', js("[...document.querySelectorAll('[data-late-job] button')].map((b) => /₹6,611/.test(b.innerText)).join()"), 'true,false')
check('  nothing sticks out', js("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 0)
photo('10-job-in-hindi')
sh('settings put system font_scale 1.0')

for name in os.listdir(OUT):
    if name.startswith('10-job') and name.endswith('.png'):
        shot = Image.open(os.path.join(OUT, name)).convert('RGB')
        shot.resize((540, round(shot.height * 540 / shot.width)), Image.LANCZOS).quantize(64).save(os.path.join(OUT, name), optimize=True)

good = sum(1 for _, ok in results if ok)
print('\n%d of %d passed' % (good, len(results)), flush=True)
sys.exit(0 if good == len(results) else 1)
