"""A new APK over the one on the phone: what goes in, what does not, and what stays.

Run by .github/workflows/apk-over-apk.yml on an emulator, with serve.py behind
it and four APKs beside it:

    old.apk     1.4.2, signed as every APK was until now
    first.apk   1.5.0, the one key
    next.apk    1.5.1, the one key
    other.apk   1.5.1 to the letter, somebody else's key
"""
from phone import *  # noqa: F401,F403

NO = 'INSTALL_FAILED_UPDATE_INCOMPATIBLE'
WAITS = "(window.entriesHere ? entriesHere() : Promise.reject('not yet')).then((h) => h.waiting.length)"
HERE = "location.port === '5000' && document.readyState === 'complete' && (document.querySelector('[name=password]') ? 'sign in' : location.pathname)"
said = []


def put(apk):
    """What Android answers when the APK is put on the phone, over what is there."""
    ran = subprocess.run(['adb', 'install', '-r', apk], capture_output=True, text=True, timeout=180)
    words = ' '.join((ran.stdout + ran.stderr).replace('Performing Streamed Install', '').split())
    said.append('%s: %s' % (apk, words))
    print('    ' + said[-1], flush=True)
    return 'Success' if 'Success' in words else (re.search(r'INSTALL_\w+', words) or [words[-80:]])[0]


def version():
    return (re.search(r'versionName=(\S+)', sh('dumpsys package ' + PKG)) or [0, None])[1]


def marks():
    """At the business, not on the phone: how often each worker is marked today."""
    return json.load(urllib.request.urlopen('http://127.0.0.1:5000/_test/marks'))


sh('settings put global hide_error_dialogs 1')
in_india()
adb('reverse', 'tcp:5000', 'tcp:5000')

print('== until now: every APK with a key of its own ==', flush=True)
check('the old one goes on', put('old.apk'), 'Success')
check('and a new one does not go over it', put('first.apk'), NO)
check('  the old one is as it was', version(), '1.4.2')
adb('uninstall', PKG)

print('\n== the first with the one key ==', flush=True)
check('it goes on', (put('first.apk'), version()), ('Success', '1.5.0'))
launch()
if not check('it opens, and he signs in', bool(sign_in('9811101501', 'namuna12345'))):
    why()
    photo('00-what-is-there')
time.sleep(4)
js("location.href='/attendance'")
until(lambda: js("location.pathname === '/attendance' && !!document.querySelector('.ep-row') && !!window.entriesHere", 2), 40)
time.sleep(6)
internet(False)
js("document.querySelectorAll('.ep-row [data-status=present]').forEach((b, i) => i < 3 && setTimeout(() => b.click(), i * 700))")
check('three marks wait on the phone, with no internet', bool(until(lambda: js(WAITS, 3) == 3, 40)))
check('  and the business knows nothing of them', marks(), {})
time.sleep(2)
photo('01-three-wait')

print('\n== a newer one over it, a moment later ==', flush=True)
sh('input keyevent KEYCODE_HOME')           # to the list of downloads, as a person goes
check('it goes over', (put('next.apk'), version()), ('Success', '1.5.1'))
launch()
check('he is signed in still, with no internet', until(lambda: js(HERE, 2), 60), '/dashboard')
check('and the three marks are there', until(lambda: js(WAITS, 3), 40), 3)
time.sleep(3)
photo('02-after-the-new-one')
internet(True)
check('with internet they go', bool(until(lambda: js("(window.entriesHere ? entriesHere() : Promise.reject('not yet')).then((h) => h.waiting.length === 0)", 2), 90)))
time.sleep(3)
check('and the business has each of them once', sorted(marks().values()), [1, 1, 1])

print('\n== the reminders, over a new APK that nobody has opened ==', flush=True)
sh('pm grant %s android.permission.POST_NOTIFICATIONS' % PKG)
# Found and pressed in one breath: the page may be on its way to another.
check('turned on, from the card on Home', bool(until(lambda: js("""(() => {
    const card = document.getElementById('remind-card');
    const button = card && !card.classList.contains('hidden') && card.querySelector('[data-act=remindTurnOn]');
    if (button) button.click();
    return !!button; })()""", 2), 40)))
check('  an alarm is set', bool(until(lambda: alarms() > 0, 40)))
time.sleep(3)
closed()
check('the APK goes over', put('next.apk'), 'Success')
check('the alarm is there', bool(until(lambda: alarms() > 0, 40)))
check('  though the app is not on the screen', PKG in sh('dumpsys window | grep mCurrentFocus'), False)
sh('logcat -G 16M')
clock((datetime.now(IST) + timedelta(days=1)).replace(hour=11, minute=5))
came = until(lambda: any(n[0].startswith('attendance') for n in notes()), 60)
if not check('and the next morning it reminds', bool(came)):
    why_not()
shade('03-reminds-after-the-new-one')
sh('cmd statusbar collapse')

print('\n== the same APK, with somebody else\'s key ==', flush=True)
check('it does not go over ours', put('other.apk'), NO)
check('  and ours is as it was', version(), '1.5.1')
ran = subprocess.run(['adb', 'shell', 'run-as', PKG, 'ls'], capture_output=True, text=True, timeout=30)
said.append('run-as: ' + ' '.join((ran.stdout + ran.stderr).split()))
check('and nobody with a cable reads what the app keeps', 'not debuggable' in said[-1])

print('\n== removed, and put on again: what Android\'s own backup brings back ==', flush=True)
# Not a check: with one key Android can do this from one APK to another, and it
# is worth knowing what it does. The backup is on this emulator only.
launch()
until(lambda: js(HERE, 2) == '/dashboard', 60)
time.sleep(35)                      # until who is signed in has been written down
sh('input keyevent KEYCODE_HOME')
for command in ('bmgr enable true', 'bmgr transport com.android.localtransport/.LocalTransport', 'bmgr backupnow ' + PKG):
    said.append('%s: %s' % (command, ' '.join(sh(command, ok=True).split())[-200:]))
adb('uninstall', PKG)
put('next.apk')
time.sleep(5)
launch()
said.append('opened after that: %s' % until(lambda: js(HERE, 2), 60))
print('    ' + '\n    '.join(said[-5:]), flush=True)
photo('04-removed-and-put-on-again')

bad = [label for label, good in results if not good]
with open(os.path.join(OUT, 'RESULT.txt'), 'w', encoding='utf-8') as fh:
    fh.write('\n'.join(('PASS ' if good else 'FAIL ') + label for label, good in results))
    fh.write('\n\nWhat Android said:\n' + '\n'.join(said) + '\n')
print('\n%d of %d passed' % (len(results) - len(bad), len(results)))
sys.exit(1 if bad else 0)
