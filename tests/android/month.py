"""Advances that together are more than the month's pay, on a real Android: the
question in the phone's own window, with internet and without, and the message to
the owner about what a mukadam wrote.

Run by .github/workflows/reminders.yml when it is asked for by name (only: month).
Its pictures are made small: the others weigh 24 MB each time they are taken.
"""
from PIL import Image

from phone import *  # noqa: F401,F403

BOX = "!document.getElementById('quick-money-modal').classList.contains('hidden')"
MONTH = {'en': datetime.now(IST).strftime('%B'), 'hi': 'जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर'.split()[datetime.now(IST).month - 1]}


def visit(path):
    js("location.href = '%s'" % path)
    there = until(lambda: js("document.readyState === 'complete' && location.pathname + location.search === '%s'" % path, 2), 40, .4)
    time.sleep(1)
    return bool(there)


def server(path):
    return json.load(urllib.request.urlopen('http://127.0.0.1:5000/_test/' + path, timeout=20))


def give(name, amount):
    """The box on somebody's card, the sum, and the button that writes it. The page
    does not answer while the phone's window is open, so the button is pressed later."""
    js("""(() => { const card = [...document.querySelectorAll('[data-ms-label="%s"]')][0]; card.scrollIntoView({ block: 'center' });
          card.querySelector('[data-act=quickMoney]').click(); const f = document.getElementById('quick-money');
          f.amount.value = '%s'; f.amount.dispatchEvent(new Event('input', { bubbles: true }));
          setTimeout(() => f.querySelector('[type=submit]').click(), 300); })()""" % (name, amount))


def asks(seconds=30):
    """What the phone's own window says."""
    def seen():
        sh('rm -f /sdcard/ui.xml; uiautomator dump /sdcard/ui.xml', ok=True)
        said = re.findall('text="([^"]*(?:Write it\\?|फिर भी लिखें)[^"]*)"', sh('cat /sdcard/ui.xml', ok=True))
        return html.unescape(said[0]) if said else None
    return until(seen, seconds)


no, yes = (lambda: tap('resource-id="android:id/button2"')), (lambda: tap('resource-id="android:id/button1"'))
written = lambda after: [row[3] for row in server('money/%d' % after)]
last = lambda: max([row[0] for row in server('money/0')] or [0])

sh('settings put global hide_error_dialogs 1')
in_india()
adb('reverse', 'tcp:5000', 'tcp:5000')
sh('pm grant %s android.permission.POST_NOTIFICATIONS' % PKG, ok=True)

print('== asked, in the phone\'s own window ==', flush=True)
settled()
if not check('the owner signs in', bool(sign_in('9811101501', 'namuna12345'))):
    raise SystemExit('Nobody is signed in. There is nothing to look at.')
visit('/workers')
start = last()
give('Suresh', 9000)
check('9,000 to somebody who earns 15,000 a month: written, and nothing asked', (until(lambda: written(start), 30), until(lambda: js(BOX) is False, 20)), ([9000], True))
visit('/workers')
give('Suresh', 8000)
check('8,000 more: it is asked', asks(), 'Suresh: with this, the advances of %s come to ₹17,000. That is more than one month of pay (₹15,000). Write it?' % MONTH['en'])
photo('10-month-asked')
no()
time.sleep(1.5)
check('no: nothing is written, and the box is as it was', [written(start), js(BOX), js("document.querySelector('#quick-money [name=amount]').value")], [[9000], True, '8000'])
js("setTimeout(() => document.querySelector('#quick-money [type=submit]').click(), 300)")
asks()
yes()
check('yes: it is, once', (bool(until(lambda: len(written(start)) == 2, 30)), written(start)), (True, [9000, 8000]))
visit('/workers')
give('Suresh', 200)
check('two hundred after that: written without a word', (bool(until(lambda: len(written(start)) == 3, 30)), asks(3)), (True, None))

print('\n== with no internet, in Hindi ==', flush=True)
js("fetch('/language/hi',{method:'POST',body:new URLSearchParams({csrf_token:document.querySelector('meta[name=csrf-token]').content})}).then(()=>0)")
visit('/workers')
time.sleep(3)
start = last()
internet(False)
js("location.href = '/workers'")
time.sleep(3)
give('Gopal Das', 9000)
check('9,000: it waits on the phone', until(lambda: js('getQueuedItems().then((all) => all.length)', 2) == 1, 30), True)
time.sleep(1)
give('Gopal Das', 8000)
check('8,000 more: the phone asks by itself', asks(), 'Gopal Das: इसे मिलाकर %s की पेशगी ₹17,000 हो जाएगी। यह एक महीने की कमाई (₹15,000) से ज़्यादा है। फिर भी लिखें?' % MONTH['hi'])
photo('10-month-asked-no-internet')
yes()
check('  yes: it waits as well', until(lambda: js('getQueuedItems().then((all) => all.length)', 2) == 2, 30), True)
internet(True)
check('  both go when there is some, once', (bool(until(lambda: len(written(start)) == 2, 90, 3)), sorted(written(start))), (True, [8000, 9000]))
time.sleep(3)
visit('/notifications')
check('  and the owner is told nothing they have said yes to', js("document.querySelectorAll('[data-over-the-month]').length"), 0)

print('\n== a mukadam writes it ==', flush=True)
js("location.href='/dashboard'")
if until(lambda: js("(() => { const c = document.getElementById('remind-card'); return !!c && !c.classList.contains('hidden'); })()", 3), 30):
    js("document.querySelector('#remind-card [data-act=remindTurnOn]').click()")
    time.sleep(3)
    tap('permission_allow_button"') if 'POST_NOTIFICATIONS: granted=true' not in sh('dumpsys package ' + PKG) else None
server('mukadam/Imtiyaz/14000')
server('mukadam/Imtiyaz/2500')
visit('/dashboard')
mine = lambda: [n[1:] for n in notes() if n[0].startswith('over_month')]
year = datetime.now(IST).year
check('the owner\'s phone says it', until(mine, 60, 3), [('पेशगी महीने की कमाई से ज़्यादा: Imtiyaz', '%s %d: पेशगी ₹16,500। महीने की कमाई: ₹15,000।' % (MONTH['hi'], year))])
shade('10-month-the-message')
sh('cmd statusbar collapse')
time.sleep(1)
visit('/notifications')
js("document.querySelector('[data-over-the-month]').scrollIntoView({ block: 'center' })")
time.sleep(1)
photo('10-month-behind-the-bell')
check('  and it is behind the bell', js("document.querySelector('[data-over-the-month] .font-semibold.break-words').textContent.trim()"), 'Imtiyaz')
js("document.querySelector('[data-over-the-month] form button').click()")
check('"That is right": it goes', until(lambda: js("document.readyState === 'complete' && location.pathname === '/notifications' && !document.querySelector('[data-over-the-month]')", 2), 30), True)
visit('/dashboard')
check('  and the message is taken off the phone', until(lambda: not mine(), 60, 3), True)

for name in os.listdir(OUT):
    if name.startswith('10-month') and name.endswith('.png'):
        shot = Image.open(os.path.join(OUT, name)).convert('RGB')
        shot.resize((540, round(shot.height * 540 / shot.width)), Image.LANCZOS).quantize(64).save(os.path.join(OUT, name), optimize=True)

good = sum(1 for _, ok in results if ok)
print('\n%d of %d passed' % (good, len(results)), flush=True)
sys.exit(0 if good == len(results) else 1)
