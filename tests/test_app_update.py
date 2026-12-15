"""The app picks up a deploy without being reinstalled.

The Android app is a window onto the server, so a deploy already is the
update. What kept a phone on an old build was that nothing told it: the
WebView loads the document once (NativeShell swaps screens over XHR) and the
service worker serves pages cache-first, so the running app never re-reads
the page a new build would serve -- and the stale HTML carries the old ?v=
stamps, dragging the old CSS and JS along with it. Reinstalling looked like
the only way out because, in practice, it was.

static/js/update.js closes that. This suite holds the four pieces that make
it work, each of which is silently breakable by an unrelated edit:

  1. Every page carries <meta name="app-version"> with the build that
     rendered it, and it matches what /healthz reports. If the meta tag goes
     or the context variable is renamed, the comparison has nothing to read
     and the app quietly stops updating itself -- with no symptom until a
     customer is on a month-old build.
  2. update.js is actually loaded by base.html. A script nobody includes is
     the most expensive kind of dead code: it looks like the feature exists.
  3. The service worker does NOT cache /healthz. A cached probe answer is a
     stale build number, and comparing against a stale number is worse than
     not comparing: it reloads an app that is already current.
  4. The reload is guarded -- one per build, remembered -- so a deploy the
     reload cannot reach does not put the app in a reload loop. A loop would
     throw away a half-typed attendance entry every few seconds, which is a
     good deal worse than the stale screen it was meant to cure.

Proving the checks have teeth. Each break was applied to the real file, the
suite run against it, and the file restored:

  - deleted the meta tag from base.html      -> caught ("page carries
                                                <meta name=app-version>")
  - renamed app_version in app.py            -> caught ("page build ==
                                                probe build")
  - removed the /healthz guard from sw.js    -> caught ("sw.js lets
                                                /healthz past the cache")
  - removed the reload guard's CALL SITE     -> ESCAPED at first, see below
  - dropped the <script> line from base.html -> caught ("base.html
                                                includes js/update.js")

The fourth one is why this exercise is worth doing. The check read

    'alreadyHandled' in update_js

and the function's own definition contains that word, so deleting only the
line that CALLS it left the guard sitting in the file, never consulted, and
the check saw nothing wrong -- while the app was one failed reload away from
reloading itself in a loop. A name proves a thing was written, not that it
runs. The check now asserts the decision verbatim:

    'if (alreadyHandled(served)) return;' in update_js

With that, all five breaks are caught.

Run from the project root:  python3 tests/test_app_update.py
"""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)

from app import app, GIT_COMMIT
import routes  # noqa: F401
import bulk    # noqa: F401

fails = []


def check(label, got, want):
    ok = got == want
    if not ok:
        fails.append((label, got, want))
    print('  %-5s %-62s %r' % ('OK' if ok else 'FAIL', label, got))


app.config['TESTING'] = True
app.config['WTF_CSRF_ENABLED'] = False


def read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
        return fh.read()


print('\n== the version the page declares ==')

with app.test_client() as client:
    probe = client.get('/healthz')
    check('/healthz answers 200', probe.status_code, 200)
    served = (probe.get_json() or {}).get('commit')
    check('/healthz names a build', bool(served), True)

    # /login renders for anybody, so it is the page to read without a session.
    page = client.get('/login')
    check('/login renders', page.status_code, 200)
    html = page.get_data(as_text=True)

    found = re.search(
        r'<meta\s+name="app-version"\s+content="([^"]*)"', html)
    check('page carries <meta name="app-version">', bool(found), True)
    declared = found.group(1) if found else None

    # The whole mechanism is this one equality. If the page says one build
    # and the probe says another on a server that has not been redeployed
    # mid-test, the comparison is wired to the wrong value and every phone
    # would reload on a loop.
    check('page build == probe build', declared, served)
    check('build is the one the app booted with', declared, GIT_COMMIT)

print('\n== the checker is actually loaded ==')

base = read('templates/base.html')
check('base.html includes js/update.js',
      "filename='js/update.js'" in base, True)
check('meta is rendered from app_version',
      'content="{{ app_version }}"' in base, True)

update_js = read('static/js/update.js')
check('update.js reads the meta tag',
      'meta[name="app-version"]' in update_js, True)
check('update.js asks /healthz', "fetch('/healthz'" in update_js, True)
check('update.js asks for it uncached',
      "cache: 'no-store'" in update_js, True)
check('update.js reloads on a difference',
      'window.location.reload()' in update_js, True)

print('\n== the probe is never answered from cache ==')

sw = read('static/sw.js')
check('sw.js lets /healthz past the cache',
      "url.pathname === '/healthz'" in sw, True)

# A cached probe would be read as a stale build number. The guard has to sit
# before the page-caching branch, or the request is intercepted before it is
# ever reached.
guard_at = sw.find("url.pathname === '/healthz'")
pages_at = sw.find('const isPageRequest')
check('the guard sits before the page branch',
      guard_at != -1 and pages_at != -1 and guard_at < pages_at, True)

print('\n== the reload cannot become a loop ==')

check('update.js remembers the build it reloaded for',
      "sessionStorage" in update_js and 'sw-updated-to' in update_js, True)
# Named, not merely defined. Looking for the word 'alreadyHandled' passed
# while the guard was defined and never called -- removing only the call
# site left the function sitting there, unused, and the check saw nothing
# wrong. So assert the decision itself: the build is consulted, and the
# reload is abandoned, before anything happens.
check('update.js consults the guard before reloading',
      'if (alreadyHandled(served)) return;' in update_js, True)
check('update.js records the build before reloading',
      'if (!remember(served)) return;' in update_js, True)
# No memory must mean no reload, not an unguarded one: a browser with site
# data blocked would otherwise reload forever.
check('no memory means no reload',
      re.search(r'catch\s*\(e\)\s*\{[^}]*return true;', update_js) is not None,
      True)
check('update.js throttles repeat checks',
      'THROTTLE_MS' in update_js, True)
check('update.js does nothing without a build id',
      "RUNNING === 'unknown'" in update_js, True)

print('\n== the service worker cache was bumped ==')

# The file's own instruction: bump CACHE_NAME whenever the caching rules
# change, because activate() wipes every older cache and that is how a phone
# holding stale assets gets cleaned out. The /healthz guard is such a change.
bumped = re.search(r"CACHE_NAME = 'smartworker-v(\d+)'", sw)
check('CACHE_NAME is versioned', bool(bumped), True)
check('CACHE_NAME is at least v44',
      int(bumped.group(1)) >= 44 if bumped else False, True)

print('\n== resume is what triggers it ==')

check('checks on resume (Cordova)', "'resume'" in update_js, True)
check('checks when the app becomes visible',
      "'visibilitychange'" in update_js, True)
check('checks when the network comes back',
      "'online'" in update_js, True)

print()
if fails:
    print('%d FAILED' % len(fails))
    for label, got, want in fails:
        print('  %-62s got %r, want %r' % (label, got, want))
    sys.exit(1)
print('all checks passed')
