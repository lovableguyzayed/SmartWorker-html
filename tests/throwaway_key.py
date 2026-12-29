"""A key that signs a trial APK and is then forgotten, in the shape tools/sign_apk.py reads.

    python3 tests/throwaway_key.py > a.key
    python3 tests/throwaway_key.py a.key unsigned.apk signed.apk

The real one is made on the owner's phone and is in no repository, and
tools/sign_apk.py by itself signs with no other.
"""
import base64
import hashlib
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))


def halves(name='Throwaway'):
    """(private key, certificate), both DER."""
    with tempfile.TemporaryDirectory() as room:
        key, cert = os.path.join(room, 'k.pem'), os.path.join(room, 'c.pem')
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', key, '-out', cert,
                        '-days', '14000', '-subj', '/CN=' + name], check=True, capture_output=True)
        return (subprocess.run(['openssl', 'pkcs8', '-topk8', '-nocrypt', '-in', key, '-outform', 'DER'], check=True,
                               capture_output=True).stdout,
                subprocess.run(['openssl', 'x509', '-in', cert, '-outform', 'DER'], check=True, capture_output=True).stdout)


def line(key, cert):
    both = '%s.%s' % (base64.b64encode(key).decode(), base64.b64encode(cert).decode())
    return 'SMARTWORKER-APK-KEY-1.%s.%s' % (both, hashlib.sha256(both.encode()).hexdigest()[:8])


if __name__ == '__main__':
    if len(sys.argv) == 4:
        from tools import sign_apk
        with open(sys.argv[1]) as fh:
            print(sys.argv[3], 'signed with a trial key,', sign_apk.code(sign_apk.sign(sys.argv[2], sys.argv[3], fh.read())))
    else:
        print(line(*halves()))
