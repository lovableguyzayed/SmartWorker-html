"""The server knows the app on every request, also those the service worker makes.

On a real Android (WebView 113) the service worker asks for screens under the
WebView's own name, without the mark the app adds. The kept Home then came
without cordova.js: no file could be saved from it, and no reminder set.

Runs on a database of its own, made here and thrown away.
"""
import os
import sys
import tempfile
import threading
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import routes as R  # noqa: E402
from app import app  # noqa: E402

logging.disable(logging.ERROR)
WEBVIEW = 'Mozilla/5.0 (Linux; Android 14; wv) AppleWebKit/537.36 Version/4.0 Chrome/113.0.5672.136 Mobile Safari/537.36'
MARKED = WEBVIEW + ' SmartWorkerApp/1'
CORDOVA = 'https://localhost/cordova.js'
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s   got=%r want=%r' % (label, got, want))


with app.app_context():
    R.create_owner('Namuna', '9811100701', 'Namuna', None, 'malik12345')

print('== the server ==')
c = app.test_client()
page = c.get('/login', headers={'User-Agent': WEBVIEW})
check('a browser gets no cordova.js', CORDOVA in page.get_data(as_text=True), False)
check('and no cookie that says "app"', 'sw_app' in str(page.headers.getlist('Set-Cookie')), False)
check('nor a policy that lets the app\'s files in', 'https://localhost' in page.headers['Content-Security-Policy'], False)
page = c.get('/login', headers={'User-Agent': MARKED})
check('the app does', CORDOVA in page.get_data(as_text=True))
page = c.get('/login', headers={'User-Agent': WEBVIEW})
check('and the service worker of that app, without the mark', CORDOVA in page.get_data(as_text=True))
check('with the policy to match', 'script-src \'self\' https://localhost' in page.headers['Content-Security-Policy'])

print('\n== the language, when the session is over and the login is not ==')
c = app.test_client()
c.post('/language/hi')
app.config['WTF_CSRF_ENABLED'] = False
c.post('/login', data={'username': '9811100701', 'password': 'malik12345'})
c.post('/language/hi')
c.get('/profile')
c.delete_cookie('session')
check('still Hindi', 'lang="hi"' in c.get('/profile').get_data(as_text=True))
c.post('/language/en')
c.delete_cookie('session')
check('English, once chosen, stays too', 'lang="en"' in c.get('/profile').get_data(as_text=True))
app.config['WTF_CSRF_ENABLED'] = True

print('\n== a screen kept from before, opened in the app ==')
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
from werkzeug.wsgi import ClosingIterator  # noqa: E402

# The kept screen is asked for twice as it opens: by the service worker, before
# the page has said that it is the app, and then by the page. A busy machine may
# answer the second first. Then the older answer is the one that is kept, and
# this stopped one time in five. What is tried here is what the page does, not
# how busy the machine is: they are answered in the order they are asked in.
unmarked_done, in_order, held = threading.Event(), threading.Event(), []
as_it_is = app.wsgi_app


def one_after_the_other(environ, start):
    if not in_order.is_set() or environ['PATH_INFO'] != '/dashboard':
        return as_it_is(environ, start)
    if 'sw_app=1' not in environ.get('HTTP_COOKIE', ''):
        return ClosingIterator(as_it_is(environ, start), [unmarked_done.set])
    if not held:
        held.append(unmarked_done.wait(10))
        time.sleep(1)
    return as_it_is(environ, start)


app.wsgi_app = one_after_the_other
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://127.0.0.1:%d' % server.server_port
exe = os.environ.get('UX_CHROME')


def until(tab, code, tries=60):
    # wait_for_function is refused by the page's own policy.
    for _ in range(tries):
        try:
            if tab.evaluate(code):
                return True
        except Exception:
            pass                    # between two pages
        tab.wait_for_timeout(250)
    return False


with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    # No mark on any request, as the service worker sends them; the page has it.
    phone = browser.new_context(user_agent=WEBVIEW)
    phone.route(CORDOVA, lambda r: r.fulfill(content_type='text/javascript', body='window.cordova = {};'))
    tab = phone.new_page()
    tab.goto(BASE + '/login')
    tab.fill('#signin-form [name=username]', '9811100701')
    tab.fill('#signin-form [name=password]', 'malik12345')
    tab.evaluate("document.getElementById('signin-form').requestSubmit()")
    tab.wait_for_url('**/dashboard')
    until(tab, '!!navigator.serviceWorker.controller')
    # For 15 seconds after something is sent, and the login was, the server is
    # asked first. A kept screen is shown at once only after that.
    phone.service_workers[0].evaluate('() => { lastMutationAt = 0; }')
    # Two screens are kept before the app is known. Which others are, fetched ahead,
    # depends on how busy the machine is.
    kept = []
    for screen in ('/workers', '/dashboard'):
        tab.goto(BASE + screen)
        kept.append(until(tab, "caches.match('%s', {ignoreVary: true}).then((kept) => !!kept)" % screen))
    check('two screens are kept', kept, [True, True])
    tab.reload()
    tab.wait_for_timeout(1500)
    check('kept without cordova.js', tab.evaluate('typeof window.cordova'), 'undefined')
    phone.add_init_script("Object.defineProperty(navigator, 'userAgent', {get: () => '%s'})" % MARKED)
    loads = []
    tab.on('load', lambda _: loads.append(tab.url))
    in_order.set()
    tab.reload()
    check('opened in the app it is fetched again, with it', until(tab, '!!window.cordova'))
    tab.wait_for_timeout(2500)
    check('once, not over and over', len(loads) <= 2)
    check('the first answer was for a browser, and came first', held, [True])
    tab.goto(BASE + '/workers')
    check('so is the next screen that was kept without it', until(tab, '!!window.cordova'))
    tab.goto(BASE + '/workers?search=nobody')
    check('and a screen that was not kept has it at once', tab.evaluate('typeof window.cordova'), 'object')
    browser.close()
server.shutdown()

print('\n' + ('ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)))
sys.exit(1 if fails else 0)
