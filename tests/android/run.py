"""The app on a real Android, closed, and its reminders.

Run by .github/workflows/reminders.yml on an emulator, with serve.py behind it.
Every picture is what the emulator's screen showed. What cannot be looked at
is read from Android itself (dumpsys), never from the app.
"""
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import websocket

OUT = os.path.abspath(sys.argv[1])
os.makedirs(OUT, exist_ok=True)
PKG = 'com.smartworker.app'
IST = timezone(timedelta(hours=5, minutes=30))
results = []


def adb(*args, ok=False):
    run = subprocess.run(('adb',) + args, capture_output=True, text=True, timeout=90)
    if run.returncode and not ok:
        print('adb', args, run.stdout[-300:], run.stderr[-300:])
    return run.stdout


def sh(command, ok=False):
    return adb('shell', command, ok=ok)


def check(label, got, want=True):
    good = got == want
    results.append((label, good))
    print(('  PASS ' if good else '  FAIL ') + label + ('' if good else '   got=%r want=%r' % (got, want)), flush=True)
    return good


def photo(name):
    with open(os.path.join(OUT, name + '.png'), 'wb') as fh:
        fh.write(subprocess.run(['adb', 'exec-out', 'screencap', '-p'], capture_output=True, timeout=60).stdout)


def until(found, seconds=30, step=1.0):
    end = time.time() + seconds
    while time.time() < end:
        got = found()
        if got:
            return got
        time.sleep(step)
    return None


# ── The page inside the app ──────────────────────────────────────────────────

def pages():
    pid = sh('pidof ' + PKG).strip()
    if not pid:
        return []
    adb('forward', 'tcp:9222', 'localabstract:webview_devtools_remote_' + pid.split()[0])
    try:
        return [p for p in json.load(urllib.request.urlopen('http://127.0.0.1:9222/json', timeout=5)) if p['type'] == 'page']
    except Exception:
        return []


def js(code, wait=20):
    for _ in range(wait):
        for page in pages():
            try:
                line = websocket.create_connection(page['webSocketDebuggerUrl'], timeout=20, suppress_origin=True)
                line.send(json.dumps({'id': 1, 'method': 'Runtime.evaluate', 'params': {
                    'expression': code, 'awaitPromise': True, 'returnByValue': True}}))
                while True:
                    said = json.loads(line.recv())
                    if said.get('id') == 1:
                        line.close()
                        if 'exceptionDetails' in said.get('result', {}):
                            print('    page said:', code[:60], said['result']['exceptionDetails'].get('exception', {}).get('description', '')[:200])
                        return said['result']['result'].get('value')
            except (OSError, KeyError, ValueError, websocket.WebSocketException):
                pass
        time.sleep(1)
    return None


def why():
    """What there is to know when the page and the app do not talk."""
    print('    pages:', [(p['url'], p['title']) for p in pages()])
    print('    page:', js("""(async () => {
        const at = (p, ms) => Promise.race([p, new Promise((r) => setTimeout(() => r('no answer'), ms))]);
        const c = document.getElementById('remind-card'), ask = (a) => at(new Promise((r) =>
            window.cordova ? cordova.exec((x) => r(['ok', x]), (x) => r(['error', x]), 'RemoteBridge', a, []) : r('no cordova')), 4000);
        return JSON.stringify({ at: location.href, agent: navigator.userAgent, cordova: typeof window.cordova,
            scripts: [...document.scripts].map((s) => s.src).filter((s) => /cordova|remind/.test(s)),
            user: (document.getElementById('offline-indicator') || {dataset: {}}).dataset.user, card: c && c.className,
            kept: Object.keys(localStorage), worker: !!navigator.serviceWorker.controller,
            state: await ask('remindState') });
    })()"""))
    print(''.join('    ' + line + '\n' for line in sh('logcat -d -t 4000').splitlines()
                  if re.search(r'chromium|Cordova|PluginManager|RemoteBridge|AndroidRuntime|Reminder', line))[-6000:], flush=True)
    if os.path.exists('server.log'):
        print(open('server.log').read()[-2500:], flush=True)


def why_not():
    """No reminder came: what Android says about it."""
    def lines(command, want, most=60):
        got = [line for line in sh(command, ok=True).splitlines() if re.search(want, line) and 'AppsFilter' not in line]
        print('    == %s (%d)\n%s' % (command, len(got), '\n'.join('    ' + line[:260] for line in got[:most])), flush=True)
    print('    date:', sh('date').strip(), '| pid:', sh('pidof ' + PKG, ok=True).strip())
    print('    kept:', len(sh('run-as %s cat shared_prefs/reminders.xml' % PKG, ok=True)), 'letters')
    print('    cookies:', sh('run-as %s ls -l app_webview/Default' % PKG, ok=True))
    print('    asked:', [line[-90:] for line in open('server.log') if 'api/reminders' in line][-6:])
    out = sh('dumpsys notification --noredact')
    print('    raw:', [out[m.start():m.start() + 300] for m in re.finditer('NotificationRecord\\(', out) if PKG in out[m.start():m.start() + 200]][:4])
    lines('logcat -d', r'smartworker|AndroidRuntime|DEBUG   :|libc    :')
    print(sh('dumpsys activity exit-info ' + PKG)[:2500])
    lines('dumpsys activity broadcasts history', r'smartworker', 20)
    lines('dumpsys alarm', r'smartworker|reminders.due', 20)
    lines('dumpsys package ' + PKG, r'stopped=|ReminderReceiver|TIME_SET', 10)
    print(sh('su 0 am broadcast -n %s/com.smartworker.bridge.ReminderReceiver' % PKG))
    time.sleep(12)
    lines('logcat -d', r'smartworker|AndroidRuntime|DEBUG   :|libc    :')
    print('    notes now:', notes(), flush=True)


def where():
    return (js('location.pathname + location.search', 3) or '')


# ── Android itself ───────────────────────────────────────────────────────────

def notes():
    """[(id, title, text)] that Android is showing for the app."""
    out, found = sh('dumpsys notification --noredact'), []
    active = out.split('Notification List:')[-1].split('mSoundNotificationKey')[0]
    for part in active.split('NotificationRecord(')[1:]:
        if 'pkg=' + PKG not in part[:200]:
            continue
        tag = re.search(r'\btag=(\S+)', part)
        title = re.search(r'android\.title=\w+ \((.*?)\)\n', part)
        text = re.search(r'(?s)android\.bigText=\w+ \((.*?)\)\n\s+android\.', part) or re.search(
            r'android\.text=\w+ \((.*?)\)\n', part)
        key = tag.group(1) if tag else ''
        if key and key != 'null' and 'ranker' not in key and key not in [f[0] for f in found]:
            found.append((key, title.group(1) if title else '', text.group(1) if text else ''))
    return found


def kinds():
    return sorted({n[0].split(':')[0] for n in notes()})


def alarms():
    return len(re.findall(r'(?m)^\s+(?:RTC_WAKEUP|\S+).*' + re.escape(PKG), sh('dumpsys alarm').split('Past-due')[0]))


def clock(when):
    """Move the phone's clock. Android tells the app, as when a person does it."""
    sh('settings put global auto_time 0')
    sh('su 0 date @%d' % when.timestamp())
    sh('su 0 am broadcast -a android.intent.action.TIME_SET', ok=True)


def shade(name, open_first=True):
    sh('cmd statusbar expand-notifications')
    time.sleep(2.5)
    photo(name)
    return True


def closed():
    """Swiped away, not "force stopped": that would silence any app."""
    sh('input keyevent KEYCODE_HOME')
    time.sleep(1)
    sh('am kill ' + PKG)
    time.sleep(1)
    if sh('pidof ' + PKG).strip():
        sh('su 0 kill -9 ' + sh('pidof ' + PKG).strip())
    return until(lambda: not sh('pidof ' + PKG).strip(), 15) is not None


def cut_off():
    """Gone in the middle of what it was doing, with no time to write anything down."""
    sh('su 0 kill -9 ' + sh('pidof ' + PKG).strip())
    return until(lambda: not sh('pidof ' + PKG).strip(), 15) is not None


def launch():
    sh('monkey -p %s -c android.intent.category.LAUNCHER 1' % PKG)


def internet(on):
    if on:
        adb('reverse', 'tcp:5000', 'tcp:5000')
    sh('svc wifi ' + ('enable' if on else 'disable'))
    sh('svc data ' + ('enable' if on else 'disable'))
    if not on:
        adb('reverse', '--remove-all')
    time.sleep(4)


def sign_in(mobile, password):
    until(lambda: '/login' in where() or js("!!document.querySelector('#signin-form')", 2), 60)
    js("location.pathname === '/login' || (location.href = '/login')")
    until(lambda: js("!!document.querySelector('#signin-form')", 2), 30)
    js("""(() => { const f = document.querySelector('#signin-form'); f.querySelector('[name=username]').value = '%s';
          f.querySelector('[name=password]').value = '%s'; f.requestSubmit(); })()""" % (mobile, password))
    return until(lambda: '/login' not in where() and where() != '', 40)


def tap(pattern):
    """Press what matches on the phone's own screen."""
    for _ in range(12):
        sh('rm -f /sdcard/ui.xml; uiautomator dump /sdcard/ui.xml', ok=True)
        ui = sh('cat /sdcard/ui.xml', ok=True)
        slow = 'aerr_wait' in ui        # "Pixel Launcher isn't responding", on top of everything
        m = re.search((r'aerr_wait"' if slow else pattern) + r'[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', ui)
        if m:
            x1, y1, x2, y2 = map(int, m.groups())
            sh('input tap %d %d' % ((x1 + x2) // 2, (y1 + y2) // 2))
            if not slow:
                return True
        time.sleep(1)
    return False


def tap_text(text):
    return tap('text="%s[^"]*"' % re.escape(html.escape(text)))


def in_india():
    sh('settings put global auto_time_zone 0')
    sh('service call alarm 3 s16 Asia/Kolkata', ok=True)
    sh('su 0 setprop persist.sys.timezone Asia/Kolkata')
    sh('cmd alarm set-timezone Asia/Kolkata', ok=True)
    print('    phone says', sh('date').strip(), flush=True)


real = datetime.now(IST)
# The emulator's own launcher is slow, and says so on top of everything.
sh('settings put global hide_error_dialogs 1')
in_india()
adb('reverse', 'tcp:5000', 'tcp:5000')
morning = real.replace(hour=9, minute=0, second=0, microsecond=0)

print('== a munshi, the first day on this phone, and the internet goes ==', flush=True)
launch()
check('he signs in', bool(sign_in('9811101504', 'doosra12345')))
time.sleep(4)
internet(False)
closed()
launch()
ASKS = "location.port === '5000' && document.readyState === 'complete' && (document.querySelector('[name=password]') ? 'sign in' : location.pathname)"
WHO = "fetch('/api/session', {cache: 'no-store'}).then((r) => r.json()).then((j) => j.user ? 'somebody' : 'nobody')"
check('closed, and opened with no internet: it is Home, and he is not asked to sign in', until(lambda: js(ASKS, 2), 60), '/dashboard')
time.sleep(3)
photo('00-first-day-no-internet')
js("document.querySelector('.app-bottom-nav a[href=\"/attendance\"]').click()")
check('and the list is there to be marked', until(lambda: js("location.pathname === '/attendance' && document.querySelectorAll('.ep-row').length", 2), 30), 2)
internet(True)
check('signed in still, though the app was closed a few seconds after', until(lambda: js(WHO, 2), 40), 'somebody')

print('\n== he signs out ==', flush=True)


def signs_out():
    js("location.href='/profile'")
    until(lambda: js("!!document.getElementById('logout-form')", 2), 40)
    js("document.getElementById('logout-form').submit()")
    return until(lambda: js("!!document.querySelector('[name=password]') && 'sign in'", 2), 40)


js("location.href='/profile'")
until(lambda: js("!!document.getElementById('logout-form')", 2), 40)
time.sleep(3)
internet(False)
js("document.getElementById('logout-form').submit()")
check('with no internet: the sign-in screen, and no error', until(lambda: js("!!document.querySelector('[name=password]') && 'sign in'", 2), 40), 'sign in')
time.sleep(1.5)
photo('00-signed-out-no-internet')
closed()
internet(True)
launch()
until(lambda: js("location.port === '5000' && document.readyState === 'complete'", 2), 60)
check('and it holds when the internet is back', until(lambda: js(WHO, 2), 40), 'nobody')
check('he signs in again', bool(sign_in('9811101504', 'doosra12345')))
time.sleep(35)                      # until it has been written down
check('and out', signs_out(), 'sign in')
time.sleep(1.5)
cut_off()
launch()
until(lambda: js("location.port === '5000' && document.readyState === 'complete'", 2), 60)
check('the app is cut off at once, before the phone has written it down: it holds', until(lambda: js(WHO, 2), 40), 'nobody')
photo('00-signed-out-cut-off')

print('\n== turned on ==', flush=True)
check('signed in', bool(sign_in('9811101501', 'namuna12345')))
js("fetch('/language/hi',{method:'POST',body:new URLSearchParams({csrf_token:document.querySelector('meta[name=csrf-token]').content})}).then(()=>0)")
js("location.href='/dashboard'")
if not check('Home asks, with a card', bool(until(lambda: js(
        "(() => { const c = document.getElementById('remind-card'); return !!c && !c.classList.contains('hidden'); })()", 3), 40))):
    photo('01-no-card')
    why()
    sys.exit('nothing after this can work without it')
check('and the phone has not been asked anything yet', 'granted=true' in re.sub(
    r'(?s).*?(POST_NOTIFICATIONS: granted=\w+).*', r'\1', sh('dumpsys package ' + PKG)), False)
until(lambda: js("(() => { const c = document.getElementById('remind-card'); c && c.scrollIntoView({block: 'center'}); return !!c; })()", 2), 20)
time.sleep(1.5)
photo('01-home-card')
# Two real fingers on the glass, written to the touch screen itself. A pinch
# sent through the page's debugger goes round the shell, and worked even when
# the shell let nobody zoom.
def pinch(start, end, steps=12):
    # The emulator has a touch screen for each of eleven displays. Ours is 1.
    glass = sorted((int((re.search(r'name:.*?(\d+)"', block) or [0, 99])[1]), block.split('\n')[0].split()[-1])
                   for block in sh('su 0 getevent -lp').split('add device') if 'ABS_MT_SLOT' in block)
    glass = glass and glass[0][1]
    if not glass:
        print('    no touch screen found', flush=True)
        return None
    wide = 32767
    lines = []

    def put(kind, code, value):
        lines.append('sendevent %s %d %d %d' % (glass, kind, code, value))
    for step in range(steps + 1):
        apart = start + (end - start) * step / steps
        for finger, side in ((0, -1), (1, 1)):
            put(3, 47, finger)                                  # which finger
            if not step:
                put(3, 57, 700 + finger)                        # it comes down
                put(1, 330, 1)
            put(3, 53, wide // 2)
            put(3, 54, int(wide * (0.45 + side * apart / 2)))
            put(3, 58, 100)
        put(0, 0, 0)
    for finger in (0, 1):
        put(3, 47, finger)
        put(3, 57, -1)                                  # and goes up
    put(1, 330, 0)
    put(0, 0, 0)
    with open('/tmp/pinch.sh', 'w') as fh:
        fh.write('\n'.join(lines) + '\n')
    adb('push', '/tmp/pinch.sh', '/data/local/tmp/pinch.sh')
    js("window.fingers = 0, addEventListener('touchmove', (e) => { fingers = Math.max(fingers, e.touches.length); }, {passive: true})")
    sh('su 0 sh /data/local/tmp/pinch.sh')
    time.sleep(1.5)
    return js('visualViewport.scale')


big = pinch(0.12, 0.45)
photo('01-two-fingers')
check('two fingers reach the page', js('window.fingers'), 2)
check('  and make it bigger', (big or 0) > 1.4)
print('    scale', big, '->', pinch(0.5, 0.08), flush=True)
js("document.getElementById('remind-card').scrollIntoView({block: 'center'})")

js("document.querySelector('#remind-card [data-act=remindTurnOn]').click()")
time.sleep(3)
photo('02-android-asks')
button = tap('permission_allow_button"')
if not check('then Android asks, and it is allowed', button and bool(until(
        lambda: 'POST_NOTIFICATIONS: granted=true' in sh('dumpsys package ' + PKG), 15))):
    photo('02-stuck')
    why()
    sys.exit('nothing after this can work without it')
check('an alarm is set', bool(until(lambda: alarms() > 0, 40)))
js("location.href='/reminders'")
time.sleep(4)
photo('03-switches')
js("document.querySelector('[data-act=remindShowOne]').click()")
check('"show one now" shows one', bool(until(lambda: 'test' in kinds(), 20)))
shade('04-show-one')
sh('cmd statusbar collapse')
js("location.href='/dashboard'")
until(lambda: where() == '/dashboard', 20)
sh('cmd statusbar expand-notifications')
time.sleep(2)
hit = tap_text('याद दिलाने वाला')
check('  pressed: /reminders', (hit, bool(until(lambda: where() == '/reminders', 30))), (True, True))
sh('cmd statusbar collapse')

print('\n== the app is closed, and the clock goes on ==', flush=True)
day = morning + timedelta(days=1)
out = sh('dumpsys alarm')
print('    alarms set before:', len(re.findall(r'(?s)(RTC\w* #\d+: Alarm\{[^}]*' + re.escape(PKG) + r'\}.{0,400})', out)), flush=True)
check('the app is closed', closed())
sh('logcat -G 16M')
sh('logcat -c')
seen = {n[0]: n for n in notes()}
for label, when in (('05-next-morning', day.replace(hour=11, minute=5)), ('06-evening', day.replace(hour=18, minute=45)),
                    ('07-day-after', (day + timedelta(days=1)).replace(hour=10, minute=35))):
    clock(when)
    until(lambda: any(n[0] not in seen for n in notes()), 45)
    time.sleep(3)
    for n in notes():
        seen.setdefault(n[0], n)
    print('   ', when.strftime('%d %b %H:%M'), [(n[0], n[1]) for n in notes()], flush=True)
    shade(label)
    if not {k for k in seen if not k.startswith('test')}:
        why_not()
        sys.exit('no reminder came by itself')
    sh('cmd statusbar collapse')
got = {k.split(':')[0] for k in seen}
check('attendance came by itself', 'attendance' in got)
check('the backup too', 'backup' in got)
check('and the project', 'projects' in got)
check('the closed day', 'holidays' in got)
check('in Hindi', any('हाज़िरी' in n[1] for n in seen.values()))

print('\n== a real alarm, not a moved clock ==', flush=True)
sh('cmd statusbar collapse')
clock((day + timedelta(days=1)).replace(hour=17, minute=58, second=30))
time.sleep(4)
before = {n[0] for n in notes()}
came = until(lambda: {n[0] for n in notes()} - before, 420, 5)
check('at six the phone wakes the app by itself', any(x.endswith(':pm') for x in came or ()))
print('   ', came, flush=True)

print('\n== each is on its own, and opens its own screen ==', flush=True)
ours = [part[:600] for part in sh('dumpsys notification --noredact').split('NotificationRecord(')[1:]
        if 'pkg=' + PKG in part[:200]]
print('    showing:', [n[0] for n in notes()], flush=True)
check('several are up, and Android has not bundled them',
      (len(notes()) > 1, any('ranker' in part.split('\n')[0] for part in ours)), (True, False))
want = {'attendance': '/attendance', 'backup': '/notifications', 'projects': '/settings', 'holidays': '/closures'}
for kind, path in want.items():
    here = [n for n in notes() if n[0].startswith(kind)]
    if not here:
        print('    (%s is not up just now)' % kind)
        continue
    closed()
    sh('cmd statusbar expand-notifications')
    time.sleep(2)
    hit = tap_text(here[0][1][:18])
    landed = until(lambda: path in where(), 45)
    check('%s, pressed with the app closed: %s' % (kind, path), (hit, bool(landed)), (True, True))
    time.sleep(4)
    photo('08-opens-' + kind)

print('\n== not twice, and gone when it is done ==', flush=True)
sh('input keyevent KEYCODE_HOME')
gone = {n[0] for n in notes()}
clock((day + timedelta(days=1)).replace(hour=18, minute=20))
time.sleep(8)
again = [n[0] for n in notes() if n[0] in seen and n[0] not in gone]
check('nothing pressed or past comes back', (bool(seen), again), (True, []))

print('\n== the phone is restarted ==', flush=True)
closed()
adb('reboot')
adb('wait-for-device')
until(lambda: sh('getprop sys.boot_completed', ok=True).strip() == '1', 240, 3)
time.sleep(25)
sh('input keyevent 82')
adb('root', ok=True)
time.sleep(5)
adb('reverse', 'tcp:5000', 'tcp:5000')
in_india()
check('the alarm is set again without the app being opened', bool(until(lambda: alarms() > 0, 90, 3)))
next_day = (day + timedelta(days=2)).replace(hour=11, minute=5)
known = {n[0] for n in notes()}
clock(next_day)
check('and the next morning it reminds', bool(until(lambda: any(
    n[0].startswith('attendance') and n[0] not in known for n in notes()), 60)))
shade('09-after-restart')
sh('cmd statusbar collapse')

print('\n== on a locked phone ==', flush=True)
sh('locksettings set-pin 1234')
sh('settings put secure lock_screen_show_notifications 1')
sh('settings put secure lock_screen_allow_private_notifications 0')
sh('input keyevent KEYCODE_SLEEP')
time.sleep(2)
sh('input keyevent KEYCODE_WAKEUP')
time.sleep(3)
photo('10-locked')
sh('uiautomator dump /sdcard/ui.xml', ok=True)
locked = sh('cat /sdcard/ui.xml')
titles = [n[1] for n in notes() if n[1]]
check('messages are there, with no name and no sum on it', (bool(titles), [t for t in titles if t in locked]), (True, []))
print('    it says:', re.findall(r'text="([^"]+)"', locked), flush=True)
sh('locksettings clear --old 1234')
sh('input keyevent 82')
time.sleep(2)

print('\n== entries on this phone, and the internet ==', flush=True)
noon = datetime.now(IST).replace(hour=12, minute=0)
clock(noon)
launch()
until(lambda: js("location.port === '5000' && !!window.entriesHere", 2), 60)
js("location.href='/attendance'")
until(lambda: js("location.pathname === '/attendance' && !!document.querySelector('.ep-row') && !!window.entriesHere", 2), 40)
time.sleep(4)
sh('svc wifi disable')
sh('svc data disable')
adb('reverse', '--remove-all')
time.sleep(5)
print('    online as the page sees it:', js('navigator.onLine'), flush=True)
js("document.querySelectorAll('.ep-row [data-status=present]').forEach((b, i) => i < 3 && setTimeout(() => b.click(), i * 700))")
check('three marks wait on the phone', bool(until(lambda: js("(window.entriesHere ? entriesHere() : Promise.reject('not yet')).then((h) => h.waiting.length)", 3) == 3, 40)))
time.sleep(3)
UNDER_THE_BAR = """(() => { const bar = document.getElementById('offline-indicator').getBoundingClientRect();
    return bar.height < 1 ? 'no bar' : [document.querySelector('h1'), ...document.querySelectorAll('header a, header button')]
        .filter((e) => e && e.offsetParent && e.getBoundingClientRect().top < bar.bottom - 1).length; })()"""
check('nothing at the top of Attendance is under the red bar', js(UNDER_THE_BAR), 0)
js("(() => { const box = document.querySelector('header [name=search]'); box.value = 'imtiyaz'; box.form.requestSubmit(); })()")
FOUND = "/search=/.test(location.search) ? [...document.querySelectorAll('.ep-row .ep-name')].map((e) => e.textContent.trim()).join() : 'not yet'"
until(lambda: js(FOUND, 3) not in ('not yet', None), 30)
check('a name is found with no internet', js(FOUND, 3), 'Imtiyaz')
time.sleep(2)
photo('11-found-without-internet')
js("location.href='/dashboard'")
time.sleep(6)
photo('11-no-internet')
check('nor of Home', js(UNDER_THE_BAR), 0)
check('the app opens with no internet and says what waits', bool(js("document.getElementById('offline-status-text').textContent")))
closed()
clock(noon.replace(hour=13, minute=12))
check('with the app closed it says so', bool(until(lambda: 'on_phone' in kinds(), 60)))
shade('12-waiting-entries')
sh('cmd statusbar collapse')
adb('reverse', 'tcp:5000', 'tcp:5000')
sh('svc wifi enable')
sh('svc data enable')
back = until(lambda: any(n[0] == 'on_phone:back' for n in notes()), 180, 3)
check('and at once when the internet is back', bool(back))
check('in place of the other one', [n[0] for n in notes() if n[0].startswith('on_phone')], ['on_phone:back'])
shade('13-internet-back')
hit = tap_text('इंटरनेट आ गया')
check('  pressed: the list of what waits', (hit, bool(until(lambda: '/dashboard' in where(), 45))), (True, True))
time.sleep(3)
photo('13-opens-entries')
sh('cmd statusbar collapse')
check('opened, they go', bool(until(lambda: js("(window.entriesHere ? entriesHere() : Promise.reject('not yet')).then((h) => h.waiting.length === 0)", 2), 60)))
check('and that message goes too', bool(until(lambda: 'on_phone' not in kinds(), 30)))

print('\n== every kind there is, each at its time ==', flush=True)


def both(when):
    """The phone's clock and the server's."""
    urllib.request.urlopen('http://127.0.0.1:5000/_test/clock/%d' % (when - datetime.now(IST)).total_seconds()).read()
    clock(when)


def first(start, fits):
    return next(start + timedelta(days=n) for n in range(400) if fits(start + timedelta(days=n)))


base = morning + timedelta(days=6)
later = morning + timedelta(days=14)
last_month = morning.replace(day=1) - timedelta(days=1)
tour = sorted([
    (morning + timedelta(days=3, hours=9, minutes=42), 'holidays', '/closures'),
    (morning + timedelta(days=5, hours=11, minutes=12), 'still_here', '/attendance'),
    (morning + timedelta(days=5, hours=12, minutes=12), 'day_account', '/dashboard'),
    (first(base, lambda d: d.weekday() == 6) + timedelta(hours=10, minutes=12), 'week_account', '/transactions'),
    (first(base, lambda d: d.weekday() == 0) + timedelta(minutes=42), 'all_dues', '/dues'),
    (first(base, lambda d: d.weekday() == 2) + timedelta(hours=1, minutes=12), 'stuck_work', '/profile'),
    (morning + timedelta(days=13, minutes=12), 'postings', '/assignments'),
    (first(later, lambda d: d.day in (12, 14, 15)) + timedelta(hours=1, minutes=12), 'deposits', '/payroll'),
    (first(later, lambda d: d.day == 1) + timedelta(hours=1, minutes=12), 'last_month_pay', '/payroll'),
    # Past the days the clock has been to above: what was shown then does not
    # come a second time, and on 27 December that was this one.
    (first(morning + timedelta(days=4), lambda d: (d.date() - last_month.date()).days in (30, 45, 60))
     + timedelta(hours=1, minutes=42), 'old_dues', '/dues'),
    (first(later, lambda d: (d.day, d.month) in ((1, 4), (1, 10))) + timedelta(hours=1, minutes=42), 'wage_floor',
     '/settings'),
])
# Somebody signs in as the owner from another phone.
other = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
form = other.open('http://127.0.0.1:5000/login').read().decode()
token = re.search(r'name="csrf_token"[^>]*value="([^"]+)', form).group(1)
other.open('http://127.0.0.1:5000/login', urllib.parse.urlencode(
    {'csrf_token': token, 'username': '9811101501', 'password': 'namuna12345'}).encode())
tour.insert(1, (tour[0][0], 'security', '/notifications'))
for when, kind, path in tour:
    closed()
    both(when)
    here = until(lambda: [n for n in notes() if n[0].startswith(kind + ':')], 60)
    check('%s, %s' % (kind, when.strftime('%d %b %H:%M')), bool(here))
    if not here:
        continue
    seen.setdefault(here[0][0], here[0])
    print('    %s | %s' % (here[0][1], here[0][2].replace('\n', ' / ')), flush=True)
    shade('20-' + kind)
    hit = tap_text(here[0][1][:18])
    landed = until(lambda: path in where(), 45)
    check('  pressed: %s' % path, (hit, bool(landed)), (True, True))
    if not landed:
        print('    it is at', where())
    sh('cmd statusbar collapse')
both(datetime.now(IST))
launch()
time.sleep(8)

print('\n== signing out ==', flush=True)
js("location.href='/profile'")
until(lambda: js("!!document.getElementById('logout-form')", 2), 30)
js("remindSigningOut(); document.getElementById('logout-form').submit()")
check('the page after it really is the sign-in page', bool(until(lambda: where().startswith('/login'), 40)))
print('    address:', js('location.href'), flush=True)
time.sleep(4)
check('every message is gone', notes(), [])
check('and every alarm', alarms(), 0)
photo('14-signed-out')

print('\n== somebody else on the same phone ==', flush=True)
check('a worker signs in', bool(sign_in('9811101503', 'namuna12345')))
until(lambda: js("!!document.getElementById('remind-card')", 2), 30)
check('nothing of the owner is there', kinds(), [])
# What was written today is told at once, by a phone whose clock is past it, in the day.
clock((real + timedelta(days=1)).replace(hour=10, minute=0))
js("remindTurnOn()")
check('his own money comes', bool(until(lambda: 'money_for_me' in kinds(), 60)))
shade('15-worker')
check('and only his own', kinds(), ['money_for_me'])
his = next((n[1] for n in notes() if n[0].startswith('money_for_me')), 'no message')
print('   ', his, flush=True)
closed()
sh('cmd statusbar expand-notifications')
time.sleep(3)
hit = tap_text(his[:18])
if not hit:
    photo('15-stuck')
    print('    on the screen:', re.findall(r'text="([^"]+)"', sh('cat /sdcard/ui.xml', ok=True)), flush=True)
check('  pressed: his own account', (hit, bool(until(lambda: '/worker/1/account' in where(), 45))), (True, True))
time.sleep(3)
photo('15-opens-worker')
clock((real + timedelta(days=1)).replace(hour=11, minute=10))
time.sleep(12)
check('still only his own the next morning', [k for k in kinds() if k != 'money_for_me'], [])

print('\n== the phone has said no ==', flush=True)
sh('pm revoke %s android.permission.POST_NOTIFICATIONS' % PKG)
time.sleep(2)
launch()
until(lambda: js("location.port === '5000' && !!window.remindTurnOn", 2), 60)
js("location.href='/reminders'")
shown = "(() => { const b = document.querySelector('[data-remind=blocked]'); return !!b && !b.classList.contains('hidden'); })()"
check('the screen says so', bool(until(lambda: js(shown, 2), 40)))
time.sleep(2)
photo('16-phone-said-no')
js("document.querySelector('[data-act=remindPhoneSettings]').click()")
check('and opens the phone\'s own settings', bool(until(
    lambda: 'com.android.settings' in sh("dumpsys activity activities | grep -m1 ResumedActivity"), 20)))
time.sleep(3)
photo('17-phone-settings')

check('all of them in Hindi, months later too', [n[1] for n in seen.values() if not re.search('[\u0900-\u097f]', n[1])], [])

bad = [label for label, good in results if not good]
with open(os.path.join(OUT, 'RESULT.txt'), 'w', encoding='utf-8') as fh:
    fh.write('\n'.join(('PASS ' if good else 'FAIL ') + label for label, good in results))
    fh.write('\n\nShown while the app was closed:\n' + '\n'.join('%s | %s | %s' % (a, b, c.replace('\n', ' / ')) for a, b, c in seen.values()))
print('\n%d of %d passed' % (len(results) - len(bad), len(results)))
sys.exit(1 if bad else 0)
