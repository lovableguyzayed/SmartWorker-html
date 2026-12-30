"""What the checks on a real Android have in common: the phone, and the page inside the app."""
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
    pid = sh('pidof ' + PKG, ok=True).strip()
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
    """An emulator that has only just been turned on may need minutes for it. Twice it did
    not open the app at all, and every screen was then waited for in vain, half an hour long."""
    for n in range(20):
        said = sh('monkey -p %s -c android.intent.category.LAUNCHER 1' % PKG, ok=True)
        if until(lambda: sh('pidof ' + PKG, ok=True).strip(), 15):
            return
        print('    not open yet, %d: %s' % (n + 1, ' '.join(said.split())[-160:]), flush=True)
    raise SystemExit('The app does not open on this emulator. Nothing was looked at.')


def settled(quiet=60, most=300):
    """The app open, on a phone that has come to rest.

    An emulator that has only just been turned on takes the app away in its first two
    minutes, some days: before the first sign-in, or right after it, and then everything
    that follows is "not signed in". What Android says of it is written down, and the
    checks begin once the app has stood open for a minute."""
    launch()
    end, since, pid = time.time() + most, time.time(), sh('pidof ' + PKG, ok=True).strip()
    while time.time() < end and time.time() - since < quiet:
        time.sleep(3)
        now = sh('pidof ' + PKG, ok=True).strip()
        if now == pid:
            continue
        print('    the app was taken away after %d seconds: %s' % (
            time.time() - since, ' '.join(sh('dumpsys activity exit-info ' + PKG, ok=True).split())[:700]), flush=True)
        if not now:
            launch()
            now = sh('pidof ' + PKG, ok=True).strip()
        since, pid = time.time(), now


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
