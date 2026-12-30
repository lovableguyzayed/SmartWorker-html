"""A new APK over the one on the phone: what goes in, what does not, and what stays.

Run by .github/workflows/apk-over-apk.yml on an emulator, with serve.py behind
it and six APKs beside it:

    old.apk     1.4.2, a debug build, signed as every APK was until now
    first.apk   1.5.0, the one key
    next.apk    1.5.1, the one key
    other.apk   1.5.1 to the letter, somebody else's key
    old-false.apk, new-false.apk    a debug and a release build whose server is
                the false one at the end of this file
"""
import http.server
import ssl
import threading

from phone import *  # noqa: F401,F403

NO = 'INSTALL_FAILED_UPDATE_INCOMPATIBLE'
WAITS = "(window.entriesHere ? entriesHere() : Promise.reject('not yet')).then((h) => h.waiting.length)"
HERE = "location.port === '5000' && document.readyState === 'complete' && (document.querySelector('[name=password]') ? 'sign in' : location.pathname)"
WHO = "fetch('/api/session', {cache: 'no-store'}).then((r) => r.json()).then((j) => j.user ? 'somebody' : 'nobody')"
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
settled()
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

print('\n== removed, and put on again ==', flush=True)
# With one key Android could put back, from its own backup of the phone, what the
# app kept: it did, and the app opened without a password. The backup is on this
# emulator only.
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
check('it opens on "Welcome", and no login has come back from Android\'s backup', (until(lambda: js(HERE, 2), 60), js(WHO, 3)), ('/', 'nobody'))
print('    ' + '\n    '.join(said[-4:]), flush=True)
photo('04-removed-and-put-on-again')

print('\n== put on where there is no internet ==', flush=True)
SAYS = "[...document.querySelectorAll('.error')].filter((e) => getComputedStyle(e).display === 'block').map((e) => e.id).join()"
adb('uninstall', PKG)
put('next.apk')
internet(False)
launch()
check('it says what it needs', until(lambda: js(SAYS, 2), 40), 'err-msg')
photo('05-no-internet-yet')
internet(True)
check('and opens by itself when the internet comes', until(lambda: js(HERE, 2), 60), '/')

print('\n== a server that only says it is ours ==', flush=True)
# The right name, and a certificate nobody vouches for: what stands between the
# phone and the real one on a stranger's Wi-Fi.
asked = []


class Stranger(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        asked.append(self.path)
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.end_headers()
        self.wfile.write(b'<title>stranger</title><body style="font-size:60px">Give me your password')

    def log_message(self, *args):
        pass


subprocess.run('openssl req -x509 -newkey rsa:2048 -nodes -keyout false.pem -out false.crt -days 30 -subj /CN=localhost '
               '-addext subjectAltName=DNS:localhost', shell=True, check=True, capture_output=True)
server = http.server.ThreadingHTTPServer(('127.0.0.1', 5443), Stranger)
papers = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
papers.load_cert_chain('false.crt', 'false.pem')
server.socket = papers.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
server.handle_error = lambda *args: None        # a phone that hangs up is no error here
threading.Thread(target=server.serve_forever, daemon=True).start()
clock(datetime.now(IST))                # today again, or no certificate of today is good
adb('reverse', 'tcp:5443', 'tcp:5443')
for apk, let_in, words in (('old-false.apk', True, 'every APK until now took it for ours'), ('new-false.apk', False, 'the new one does not')):
    adb('uninstall', PKG, ok=True)
    asked.clear()
    if put(apk) != 'Success':
        check(apk + ' goes on', False)
    launch()
    until(lambda: asked, 30)
    time.sleep(3)
    check(words, bool(asked), let_in)
    if not let_in:
        check('  and says what to look at', until(lambda: js(SAYS, 2), 30), 'refused-msg')
    said.append('%s: asked the stranger for %s, and shows %r' % (apk, asked, js('document.title + " | " + document.body.innerText.slice(0, 160)', 4)))
    print('    ' + said[-1], flush=True)
    photo('06-' + apk[:-4])

bad = [label for label, good in results if not good]
with open(os.path.join(OUT, 'RESULT.txt'), 'w', encoding='utf-8') as fh:
    fh.write('\n'.join(('PASS ' if good else 'FAIL ') + label for label, good in results))
    fh.write('\n\nWhat Android said:\n' + '\n'.join(said) + '\n')
print('\n%d of %d passed' % (len(results) - len(bad), len(results)))
sys.exit(1 if bad else 0)
