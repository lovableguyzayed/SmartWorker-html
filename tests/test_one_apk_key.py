"""No new APK went over an old one.

Every build signed its APK with a key it had just made up, and Android refuses
to put an app over one signed with another key: "App not installed". So a new
APK meant removing the app first, and whatever still waited on that phone went
with it.

Now one key signs them all (tools/sign_apk.py). The owner keeps it, GitHub holds
it as a secret, and this repository, which anybody can read, never has it. Asked
here: that a key a phone has bent out of shape is still read, that one it has
damaged is refused in words that repeat none of it, that no other key gets past
once there is an APK out, and that the build gives it to one step and publishes
nothing without it. Real APKs over real APKs: .github/workflows/apk-over-apk.yml.
"""
import base64
import contextlib
import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import throwaway_key
from tools import sign_apk as S

fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS %s' % label)
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


KEY, CERT = throwaway_key.halves('One')
LINE = throwaway_key.line(KEY, CERT)
KEY_2, CERT_2 = throwaway_key.halves('Two')
said = []


def read(text):
    """The two halves, or the words it is refused with."""
    try:
        return S.read_key(text)
    except S.BadKey as wrong:
        said.append(str(wrong))
        return str(wrong)


print('\n== a key a phone has bent out of shape ==')
OURS = (KEY, CERT)
check('as it is', read(LINE), OURS)
check('with room around it', read('\n  %s \r\n' % LINE), OURS)
check('broken into lines', read('\r\n'.join(LINE[i:i + 60] for i in range(0, len(LINE), 60))), OURS)
check('with marks in it that nobody sees', read('\ufeff' + '\u200b'.join(LINE[i:i + 900] for i in range(0, len(LINE), 900)) + '\u00a0'), OURS)
check('in the file it was saved in, words and all', read(
    'SmartWorker की चाबी 3F9A-12C7\nKisi ko mat bhejo.\n\n%s\n\nयह लाइन GitHub में डालनी है.\n' % LINE), OURS)
check('pasted twice', read(LINE + LINE), OURS)

print('\n== one it has damaged ==')
at = range(1, len(LINE), len(LINE) // 60)
check('cut short, at any of %d places' % len(at), [n for n in at if not isinstance(read(LINE[:n]), str)], [])
check('and even by its last letter', read(LINE[:-1]), 'The key in APK_KEY is cut short. Copy the whole line again.')
check('without its beginning', read(LINE[30:]), 'The secret APK_KEY is not the SmartWorker key. Copy the line that begins with SMARTWORKER-APK-KEY-1.')
check('one letter changed, at any of them', [n for n in at if not isinstance(read(
    LINE[:n] + ('A' if LINE[n] != 'A' else 'B') + LINE[n + 1:]), str)], [])
check('one letter lost, in the middle', read(LINE[:900] + LINE[901:]), 'The key in APK_KEY was changed on the way. Copy the whole line again.')
check('none at all: where it goes', [read(x) for x in (None, '', ' \n')], [
    "There is no key. Add the secret APK_KEY in the repository's Settings, under Secrets and variables, Actions."] * 3)
check('something else', [isinstance(read(x), str) for x in ('namuna12345', '-----BEGIN PRIVATE KEY-----', S.HEAD, S.HEAD + '...')], [True] * 4)
check('and no refusal repeats a piece of it', [w for w in said if any(LINE[n:n + 9] in w for n in range(len(S.HEAD), len(LINE) - 8))], [])
check('there were some', len(said) > 100)

print('\n== the one key, once there is an APK out ==')
room = tempfile.mkdtemp()
DIGEST, DIGEST_2 = (hashlib.sha256(c).hexdigest() for c in (CERT, CERT_2))


def the_one(text):
    path = os.path.join(room, 'apk-key.txt')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(text)
    try:
        return S.the_one_key(path)
    except S.BadKey as wrong:
        return str(wrong)


check('before the first one, any', S.the_one_key(os.path.join(room, 'not there')), None)
check('then that', the_one('# The key of 3 Jan\n%s\n' % DIGEST), DIGEST)
check('a file that does not say lets none past', [the_one(x) for x in ('', '# to be done\n', DIGEST[:-1], DIGEST + '\n' + DIGEST_2)],
      ['.github/apk-key.txt does not say which key is the one.'] * 4)
check('the one in the repository says, or is not there yet', bool(re.fullmatch('[0-9a-f]{64}', S.the_one_key() or '0' * 64)))
check('short enough to read out', S.code('3f9a12c7' + 'e' * 56), '3F9A-12C7')

print('\n== an APK ==')
# The smallest there is: a manifest and nothing else.
SMALL = os.path.join(room, 'small.apk')
with open(SMALL, 'wb') as fh:
    fh.write(base64.b64decode(
        'UEsDBBQAAgAIAAAAIQDQwiNBlwAAACwBAAATAAAAQW5kcm9pZE1hbmlmZXN0LnhtbG2OTQrCMBCFvySCBTciXbhwKa5K157DG0ipUvxpaQXx'
        'Jt5W34SIIp0wk5nvzQsJZBQOHCuewIRvFD/9QrlR7pRTOvZUnFSP1CIZF/VXGg6aB25iuTZa8VKzqb3oXaSXr1YtNTfyPLQ7k97pnEUq9aa0'
        '0sC7OVvsf/BK4eLreWQkbrePPyH45Fv/+ULyfSJoZzmyM8atfwNQSwECFwMUAAIACAAAACEA0MIjQZcAAAAsAQAAEwAAAAAAAAAAACAAtoEA'
        'AAAAQW5kcm9pZE1hbmlmZXN0LnhtbFBLBQYAAAAAAQABAEEAAADIAAAAAAA='))


def signed(text, one=None, name='signed.apk'):
    out = os.path.join(room, name)
    try:
        return S.sign(SMALL, out, text, one), os.path.exists(out)
    except S.BadKey as wrong:
        return str(wrong), os.path.exists(out)


def build(text, name, one=''):
    """What the build runs, in a repository whose one key is `one`: (went well,
    all it said, what it hands on, was there an APK, what is left lying about)."""
    here = os.path.join(room, name)
    for folder in ('tools', '.github', 'tmp'):
        os.makedirs(os.path.join(here, folder))
    script = shutil.copy(os.path.join(ROOT, 'tools', 'sign_apk.py'), os.path.join(here, 'tools'))
    if one:
        with open(os.path.join(here, '.github', 'apk-key.txt'), 'w') as fh:
            fh.write(one + '\n')
    out, hands_on = os.path.join(here, 'SmartWorker.apk'), os.path.join(here, 'out')
    ran = subprocess.run([sys.executable, script, SMALL, out], capture_output=True, text=True, env=dict(
        os.environ, APK_KEY=text, GITHUB_OUTPUT=hands_on, TMPDIR=os.path.join(here, 'tmp')))
    handed = open(hands_on).read() if os.path.exists(hands_on) else ''
    return ran.returncode == 0, ran.stdout + ran.stderr, handed, os.path.exists(out), os.listdir(os.path.join(here, 'tmp'))


for name, text, one, why in (('no key', '', '', 'There is no key.'), ('another key', throwaway_key.line(KEY_2, CERT_2), DIGEST, 'This is another key'),
                             ('half of it', LINE[:2000], '', 'The key in APK_KEY is cut short.'),
                             ('two halves', throwaway_key.line(KEY, CERT_2), '', 'The two halves')):
    went, words, handed, there, left = build(text, name, one)
    check('%s: no APK, and it says why' % name, (went, handed, there, left, '::error title=The APK is not signed::' + why in words),
          (False, '', False, [], True))
check('two halves that are not of one key', signed(throwaway_key.line(KEY, CERT_2), name='halves.apk'),
      ('The two halves of the key in APK_KEY do not belong together.', False))
check('another key than the one on the phones', signed(throwaway_key.line(KEY_2, CERT_2), DIGEST, 'another.apk'),
      ('This is another key (%s). The app on people\'s phones was signed with %s, and this APK would not go over it.' % (
          S.code(DIGEST_2), S.code(DIGEST)), False))
if shutil.which('apksigner') and shutil.which('zipalign'):
    check('signed with it', signed(LINE, DIGEST), (DIGEST, True))
    proof = subprocess.run(['apksigner', 'verify', '--print-certs', os.path.join(room, 'signed.apk')], capture_output=True, text=True)
    check('and Android\'s own tool finds its certificate there', (proof.returncode, DIGEST in proof.stdout, DIGEST_2 in proof.stdout), (0, True, False))
    for name, one in (('the first build', ''), ('and every one after it', DIGEST)):
        went, words, handed, there, left = build(LINE, name, one)
        check('%s: signed, and it says with which' % name, (went, there, handed, S.code(DIGEST) in words, DIGEST in words),
              (True, True, 'code=%s\n' % S.code(DIGEST), True, True))
        check('  nothing of the key in what it said, nor left lying on that machine', (
            [n for n in range(len(S.HEAD), len(LINE) - 11) if LINE[n:n + 12] in words], left), ([], []))
else:
    print('  not tried: apksigner and zipalign are not on this machine')

print('\n== the key as the owner\'s page makes it ==')
# It cannot be changed once an APK is out with it, so it has to be right the first time.
if shutil.which('node'):
    made = subprocess.run(['node', os.path.join(ROOT, 'tests', 'page_key.mjs')], capture_output=True, text=True)
    halves = read(made.stdout)
    check('the script that signs reads it', isinstance(halves, tuple))
    if isinstance(halves, tuple):
        digest = hashlib.sha256(halves[1]).hexdigest()
        check('the code on the page is the code here', made.stderr.strip(), S.code(digest))
        at = os.path.join(room, 'page.crt')
        with open(at, 'wb') as fh:
            fh.write(halves[1])
        about = subprocess.run(['openssl', 'x509', '-inform', 'DER', '-in', at, '-noout', '-text'], capture_output=True, text=True).stdout
        check('a certificate for SmartWorker, 4096 bits', ('Subject: CN = SmartWorker' in about or 'Subject: CN=SmartWorker' in about, '(4096 bit)' in about), (True, True))
        check('good for forty years, an app is updated for long', subprocess.run(
            ['openssl', 'x509', '-inform', 'DER', '-in', at, '-noout', '-checkend', str(39 * 365 * 86400)], capture_output=True).returncode, 0)
        pem = subprocess.run(['openssl', 'x509', '-inform', 'DER', '-in', at], capture_output=True).stdout
        with open(at, 'wb') as fh:
            fh.write(pem)
        check('and signed by itself', subprocess.run(['openssl', 'verify', '-CAfile', at, at], capture_output=True).returncode, 0)
        if shutil.which('apksigner') and shutil.which('zipalign'):
            check('an APK is signed with it', signed(made.stdout, digest, 'page.apk'), (digest, True))
else:
    print('  not tried: node is not on this machine')
with open(os.path.join(ROOT, 'tools', 'apk-ki-key.html'), encoding='utf-8') as fh:
    page = fh.read()
check('the page sends it nowhere and writes it down nowhere', re.findall(r'fetch\(|XMLHttpRequest|sendBeacon|WebSocket|sessionStorage|indexedDB|cookie', page) + [
    kept for kept in re.findall(r'localStorage\.setItem\(([^)]*\)?)\)', page) if kept != 'REMEMBER, JSON.stringify(was)'], [])
check('  but for its code and the day', 'was = { code: S.code, at: Date.now() };' in page)

print('\n== the build ==')
FLOWS = os.path.join(ROOT, '.github', 'workflows')
texts = {name: open(os.path.join(FLOWS, name), encoding='utf-8').read() for name in os.listdir(FLOWS)}
check('the secret is asked for once', {n: t.count('secrets.') for n, t in texts.items() if 'secrets.' in t}, {'build-apk.yml': 1})
check('and never all of them', [n for n, t in texts.items() if re.search(r'secrets: *inherit|toJSON\( *secrets|secrets\[', t)], [])
try:
    import yaml
except ImportError:
    yaml = None
    print('  not tried: PyYAML is not on this machine')
if yaml:
    jobs = yaml.safe_load(texts['build-apk.yml'])['jobs']
    steps = [(job, step) for job in jobs for step in jobs[job]['steps']]
    check('one step is given the key, and all it does is sign',
          [(job, step['run'], sorted(step['env'])) for job, step in steps if 'APK_KEY' in json.dumps(step)],
          [('sign', 'python3 tools/sign_apk.py unsigned.apk SmartWorker.apk', ['APK_KEY'])])
    check('no job, and not the whole build, is', [n for n in jobs if 'env' in jobs[n]] + ['all'] * ('\nenv:' in texts['build-apk.yml']), [])
    check('where it is, nothing runs but GitHub\'s own', {s['uses'].split('/')[0] for j, s in steps if j == 'sign' and 'uses' in s}, {'actions'})
    check('what others wrote runs where nothing can be written', jobs['build']['permissions'], {'contents': 'read'})
    order = [('sign' if 'sign_apk.py unsigned.apk' in s.get('run', '') else 'publish' if 'gh release create' in s.get('run', '') else '-') for j, s in steps if j == 'sign']
    check('published after it is signed', (order.count('sign'), order.count('publish'), order.index('sign') < order.index('publish')), (1, 1, True))
    check('and nowhere else', [j for j, s in steps if 'gh release' in s.get('run', '') and j != 'sign'], [])
    publish = next(s for j, s in steps if 'gh release create' in s.get('run', ''))
    check('from main only', publish.get('if'), "github.ref == 'refs/heads/main'")
    check('it waits for the build, and nothing goes on after a step that failed', (jobs['sign'].get('needs'), [
        s.get('name') for j, s in steps if 'continue-on-error' in s or re.search(r'always\(\)|failure\(\)|cancelled\(\)', str(s.get('if', '')))], [
        n for n in jobs if 'continue-on-error' in jobs[n] or 'if' in jobs[n]]), ('build', [], []))
    made = [s['run'] for j, s in steps if 'cordova build' in s.get('run', '')]
    check('a release build: a debug one lets whoever has a cable read the wages on the phone',
          (len(made), '--release' in made[0], '--debug' in made[0]), (1, True, False))

with open(os.path.join(ROOT, 'config.xml'), encoding='utf-8') as fh:
    CONFIG = fh.read()
told = re.search(r'<edit-config file="AndroidManifest.xml" target="/manifest/application" mode="merge">\s*<application ([^>]*)/>', CONFIG)
check('what the app keeps stays out of Android\'s own backup, which one key would put back into the next APK',
      bool(told) and 'android:allowBackup="false"' in told.group(1))
check('and the build looks whether that is really in it', 'grep -q \'android:allowBackup="false"\'' in texts['build-apk.yml'])
check('one number for the APK, in both places', re.search(r'<widget id="com\.smartworker\.app" version="([\d.]+)"', CONFIG).group(1),
      json.load(open(os.path.join(ROOT, 'package.json')))['version'])

print('\n== the repository, which anybody can read ==')
FAR = {'.git', 'node_modules', 'platforms', 'plugins', '__pycache__', '_printed', '.venv', 'venv', '.local'}
PICTURES = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.woff', '.woff2', '.ttf', '.pdf', '.ico', '.pyc')
KEPT = re.compile(rb'SMARTWORKER-APK-KEY-1\.[A-Za-z0-9+/]{40}|-----BEGIN [A-Z ]*PRIVATE KEY-----\s+[A-Za-z0-9+/]{40}')
found, looked = [], 0
for folder, inside, files in os.walk(ROOT):
    inside[:] = [d for d in inside if d not in FAR]
    for name in files:
        if name.lower().endswith(PICTURES):
            continue
        path = os.path.join(folder, name)
        with open(path, 'rb') as fh:
            looked += 1
            if name.lower().endswith(('.jks', '.keystore', '.p12', '.pfx', '.pk8')) or KEPT.search(fh.read()):
                found.append(os.path.relpath(path, ROOT))
check('there is no key in it (%d files)' % looked, (found, looked > 200), ([], True))
check('and this would see one', bool(KEPT.search(LINE.encode()) and KEPT.search(
    b'-----BEGIN PRIVATE KEY-----\n' + base64.encodebytes(KEY))))
ignored = [line.strip() for line in open(os.path.join(ROOT, '.gitignore'), encoding='utf-8') if line.strip() and line[0] != '#']
check('and one saved here would not go in with the rest', [n for n in ('smartworker-apk-key-3F9A-12C7.txt', 'my.jks', 'my.keystore', 'k.p12', 'k.pk8')
      if not any(fnmatch.fnmatch(n, line) for line in ignored)], [])

shutil.rmtree(room, ignore_errors=True)
print('\n%s' % ('%d FAILED: %s' % (len(fails), fails) if fails else 'All passed'))
sys.exit(1 if fails else 0)
