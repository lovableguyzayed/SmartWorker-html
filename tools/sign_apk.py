"""Sign the APK with the one key every SmartWorker APK is signed with.

    APK_KEY=... python3 tools/sign_apk.py unsigned.apk SmartWorker.apk
    python3 tools/sign_apk.py --tools           # is what it needs on this machine?

Android puts an app over the one on the phone only when both were signed with
the same key. Every build used to make up a key of its own, so no new APK went
over an old one: the old app had to be removed first, and the entries still
waiting on that phone went with it.

The key is one line of text, made on the owner's phone and kept by him:

    SMARTWORKER-APK-KEY-1.<private key>.<certificate>.<check>

It is in no file of this repository. GitHub holds it as the secret APK_KEY and
gives it to the one step that runs this. The certificate is not a secret, it is
inside every APK; the first letters of its SHA-256, like 3F9A-12C7, are how two
keys are told apart. .github/apk-key.txt holds all of that SHA-256 from the
first APK on, and nothing signed with another key gets past this.
"""
import base64
import binascii
import glob
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

HEAD = 'SMARTWORKER-APK-KEY-1'
ONE_KEY = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '.github', 'apk-key.txt')


class BadKey(ValueError):
    """The text is not the key. The message never repeats any of it."""


def read_key(text):
    """(private key, certificate), both DER, from the line or from the whole
    file it was saved in. A phone may break the line, put marks into it that
    nobody sees, or lose the end of it."""
    text = re.sub(r'[^!-~]+', '', text or '')
    if not text:
        raise BadKey('There is no key. Add the secret APK_KEY in the repository\'s Settings, under '
                     'Secrets and variables, Actions.')
    if HEAD not in text:
        raise BadKey('The secret APK_KEY is not the SmartWorker key. Copy the line that begins with %s.' % HEAD)
    found = re.search(re.escape(HEAD) + r'\.([A-Za-z0-9+/]+=*)\.([A-Za-z0-9+/]+=*)\.([0-9a-f]{8})(?![0-9a-f])', text)
    if not found:
        raise BadKey('The key in APK_KEY is cut short. Copy the whole line again.')
    key, cert, check = found.groups()
    if hashlib.sha256((key + '.' + cert).encode()).hexdigest()[:8] != check:
        raise BadKey('The key in APK_KEY was changed on the way. Copy the whole line again.')
    try:
        return base64.b64decode(key, validate=True), base64.b64decode(cert, validate=True)
    except binascii.Error:
        raise BadKey('The key in APK_KEY cannot be read. Copy the whole line again.')


def code(digest):
    """What the owner sees on the page, on the file he keeps, and here."""
    return '%s-%s' % (digest[:4].upper(), digest[4:8].upper())


def the_one_key(path=ONE_KEY):
    """SHA-256 of the certificate on people's phones, or None before the first
    APK. A file that does not say is no leave to use any key."""
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as fh:
        found = re.findall(r'(?m)^[0-9a-f]{64}$', fh.read())
    if len(found) != 1:
        raise BadKey('.github/apk-key.txt does not say which key is the one.')
    return found[0]


def tool(name):
    """From the newest build-tools of the Android SDK, or wherever it is."""
    for home in (os.environ.get('ANDROID_HOME'), os.environ.get('ANDROID_SDK_ROOT')):
        kept = {}
        for path in glob.glob(os.path.join(home, 'build-tools', '*', name)) if home else ():
            number = path.split(os.sep)[-2]
            if re.fullmatch(r'[0-9.]+', number):        # no "37.0.0-rc1"
                kept[tuple(int(n) for n in number.split('.') if n)] = path
        if kept:
            return kept[max(kept)]
    found = shutil.which(name)
    if not found:
        raise SystemExit('%s is not on this machine.' % name)
    return found


def run(*args):
    done = subprocess.run(args, capture_output=True)
    if done.returncode:
        raise SystemExit('%s failed: %s' % (os.path.basename(args[0]), done.stderr.decode('utf-8', 'replace')[-800:]))
    return done.stdout


def sign(unsigned, signed, text, one=None):
    """Write `signed`, and return the SHA-256 of the certificate on it."""
    key, cert = read_key(text)
    digest = hashlib.sha256(cert).hexdigest()
    if one and digest != one:
        raise BadKey('This is another key (%s). The app on people\'s phones was signed with %s, and this APK '
                     'would not go over it.' % (code(digest), code(one)))
    room = tempfile.mkdtemp()           # only this user can look into it
    try:
        at = {name: os.path.join(room, name) for name in ('key.pk8', 'cert.der', 'cert.pem', 'even.apk')}
        for name, data in (('key.pk8', key), ('cert.der', cert)):
            with open(at[name], 'wb') as fh:
                fh.write(data)
        run('openssl', 'x509', '-inform', 'DER', '-in', at['cert.der'], '-out', at['cert.pem'])
        if (run('openssl', 'pkey', '-inform', 'DER', '-in', at['key.pk8'], '-pubout')
                != run('openssl', 'x509', '-in', at['cert.pem'], '-pubkey', '-noout')):
            raise BadKey('The two halves of the key in APK_KEY do not belong together.')
        run(tool('zipalign'), '-p', '-f', '4', unsigned, at['even.apk'])
        run(tool('apksigner'), 'sign', '--key', at['key.pk8'], '--cert', at['cert.pem'], '--out', signed, at['even.apk'])
    finally:
        shutil.rmtree(room, ignore_errors=True)
    # Read back from the APK itself: this is what a phone will compare.
    said = run(tool('apksigner'), 'verify', '--print-certs', signed).decode()
    if set(re.findall(r'certificate SHA-256 digest: ([0-9a-f]{64})', said)) != {digest}:
        os.remove(signed)
        raise SystemExit('The APK does not carry the key it was signed with.')
    return digest


def main(args):
    if args == ['--tools']:
        print(tool('zipalign'), tool('apksigner'), shutil.which('openssl') or 'no openssl', sep='\n')
        return
    if len(args) != 2:
        raise SystemExit(__doc__)
    try:
        digest = sign(args[0], args[1], os.environ.get('APK_KEY', ''), the_one_key())
    except BadKey as wrong:
        # ::error:: is what GitHub shows at the top of the page of the run.
        raise SystemExit('::error title=The APK is not signed::%s Nothing was published; the APK people have '
                         'stays as it is.' % wrong)
    print('Signed with key %s\nSHA-256 of its certificate: %s' % (code(digest), digest))
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as fh:
            fh.write('code=%s\n' % code(digest))


if __name__ == '__main__':
    main(sys.argv[1:])
