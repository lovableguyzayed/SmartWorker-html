"""The whole app on the owner's phone: every worker's screens, and the photos.

Measured with the server 1.2 seconds away: the main screens opened off the
phone in 4 ms, and every worker's page, account, attendance and payslip after
1.2 seconds the first time, and not at all with no signal. And a photo in the
bucket was never shown once the service worker was there: the policy its file
came with let it fetch from nowhere but the app.

Here the phone is given time to fetch, the server is then really stopped, and
screens that were never opened are opened. Then something is changed from
elsewhere, and only what it touches is fetched again.

Runs on a database of its own, made here and thrown away.
"""
import html
import io
import logging
import os
import re
import sys
import tempfile
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)


# The bucket. Any name under .supabase.co is answered from here.
class Bucket(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'image/png')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(PHOTO)

    def log_message(self, *a):
        pass


from PIL import Image  # noqa: E402

picture = io.BytesIO()
Image.new('RGB', (40, 40), 'orange').save(picture, 'PNG')
PHOTO = picture.getvalue()
bucket = HTTPServer(('127.0.0.1', 0), Bucket)
threading.Thread(target=bucket.serve_forever, daemon=True).start()
PHOTOS = 'http://zz.supabase.co:%d' % bucket.server_port

os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ['SUPABASE_URL'] = PHOTOS
for name in ('SMS_PROVIDER', 'SUPABASE_SERVICE_KEY'):
    os.environ.pop(name, None)

import app as app_module  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from flask import request  # noqa: E402
from timeutil import today_ist  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
# Pictures are allowed over https. The bucket here has no certificate.
app_module._CSP = app_module._CSP.replace('blob: https:', 'blob: http: https:')
fails, FETCHED = [], []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


@app.after_request
def note(res):
    if request.headers.get('X-For-Phone'):
        FETCHED.append(request.full_path.rstrip('?'))
    return res


def business(mobile, workers, days=8):
    with app.app_context():
        acc = R.create_owner('Zz Malik', mobile, 'Zz', None, 'malik12345').account_id
        ids = []
        for n in range(workers):
            w = m.Worker(account_id=acc, worker_id='WA%d%03d' % (acc, n), full_name='Zz Mazdoor %02d' % n, phone='98%03d%05d' % (acc, n),
                         department='Crushing', position='Helper', pay_type='daily', daily_rate=500, status='active',
                         employee_type='Daily Wage', join_date=today_ist() - timedelta(days=100),
                         profile_image='%s/%d.png' % (PHOTOS, n) if n < 4 else None)
            db.session.add(w)
            db.session.flush()
            ids.append(w.id)
            for d in range(days):
                db.session.add(m.AttendanceRecord(account_id=acc, worker_id=w.id, date=today_ist() - timedelta(days=d), status='present'))
        db.session.commit()
        return acc, ids


def client(mobile):
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': 'malik12345'})
    return c


A, W = business('9811102401', 4)
B, MANY = business('9811102402', 60, days=90)

print('What the server says')
c = client('9811102402')
begin = time.time()
said = c.get('/api/phone/pages').get_json()
took = time.time() - begin
check('sixty workers, ninety days each: under a second', took < 1.0)
print('       %.2f s, %d screens' % (took, len(said['pages'])))
there = {p[0] for p in said['pages']}
links = {html.unescape(x) for page in ('/workers', '/payroll', '/attendance') for x in re.findall(
    r'href="(/(?:worker/\d+|worker_attendance/\d+|payroll/slip/\d+|workers|attendance(?=\?start))(?:\?[^"#]*)?)"', c.get(page).get_data(as_text=True))}
check('the lists go on, on a second page', [x for x in links if 'start=' in x], ['/attendance?start=50'])
check('every address the lists lead to is among them, letter for letter',
      sorted(x for x in links if x not in there and 'left=' not in x), [])
check('and all of them open', sorted({c.get(p).status_code for p in list(there)[:40]}), [200])
check('asked again: nothing', c.get('/api/phone/pages?have=' + said['stamp']).status_code, 204)
stamps = dict(map(tuple, said['pages']))
c.post('/transactions/save', data={'worker_id': MANY[7], 'txn_type': 'advance', 'amount': '300', 'date': today_ist().isoformat()})
now = dict(map(tuple, c.get('/api/phone/pages').get_json()['pages']))
moved = {a for a in now if now[a] != stamps.get(a)}
check('one advance: his four screens and the main ones', sorted(a for a in moved if re.search(r'/\d+', a)),
      sorted(a for a in now if re.search(r'/%d(/|\?|$)' % MANY[7], a)))
with app.app_context():
    old = m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(
        worker_id=MANY[9], date=today_ist() - timedelta(days=60)).one()
    old.status = 'absent'
    db.session.commit()
later = dict(map(tuple, c.get('/api/phone/pages').get_json()['pages']))
check('a day two months ago put right: his too', later['/worker/%d/account' % MANY[9]] != now['/worker/%d/account' % MANY[9]])
with app.app_context():
    munshi = m.User(username='zzmunshi', email='mu@x.test', phone='9811102403', full_name='Mu', role='attendance', account_id=A)
    munshi.set_password('malik12345')
    db.session.add(munshi)
    db.session.commit()
check('a munshi is told nothing', client('9811102403').get('/api/phone/pages').status_code, 204)
policy = c.get('/sw.js').headers['Content-Security-Policy']
check('the worker may fetch from the one bucket', PHOTOS in policy)
check('  and a page still from nowhere else', 'supabase' in c.get('/dashboard').headers['Content-Security-Policy'], False)

print('On the phone')
R.ATTENDANCE_PER_PAGE = 3
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = 'http://localhost:%d' % server.server_port
SHOTS = os.environ.get('SHOTS')
with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.environ.get('UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'),
        args=['--host-resolver-rules=MAP *.supabase.co 127.0.0.1',
              '--disable-features=LocalNetworkAccessChecks,BlockInsecurePrivateNetworkRequests'])
    ctx = browser.new_context(viewport={'width': 360, 'height': 760}, device_scale_factor=2 if SHOTS else 1)
    page, wrong = ctx.new_page(), []
    page.on('pageerror', lambda e: wrong.append(str(e)))
    page.goto(URL + '/login')
    page.fill('[name=username]', '9811102401')
    page.fill('[name=password]', 'malik12345')
    page.keyboard.press('Enter')
    page.wait_for_url('**/dashboard')
    page.evaluate("() => fetch('/language/hi', {method: 'POST'})")
    page.goto(URL + '/dashboard')
    page.wait_for_function('() => navigator.serviceWorker.controller && window.wholeApp')

    def kept():
        return page.evaluate("() => phoneKeep.get('whole-app').then((k) => k || {})")

    page.evaluate('() => wholeApp()')
    for _ in range(120):
        if kept().get('whole'):
            break
        page.wait_for_timeout(250)
    k = kept()
    check('all of it is here, by itself', [k.get('whole'), len(k.get('pages', {})) == k.get('all'), k.get('photos')], [True, True, 4])
    first = len(FETCHED)
    page.evaluate('() => wholeApp()')
    check('nothing new: nothing fetched', len(FETCHED), first)
    page.goto(URL + '/settings')
    page.wait_for_function("() => /स्क्रीन और/.test(document.querySelector('[data-whole-app]').textContent)")
    print('       ' + page.inner_text('[data-whole-app]'))
    if SHOTS:
        page.locator('[data-whole-app]').scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(SHOTS, 'poora.png'))

    gone = '/worker/%d/account' % W[3]
    page.evaluate("""async (gone) => { for (const name of await caches.keys()) {
        const box = await caches.open(name);
        for (const one of await box.keys()) if (new URL(one.url).pathname === gone) await box.delete(one); } }""", gone)
    FETCHED.clear()
    page.wait_for_function('() => wholeApp()', timeout=20000)
    check('a screen the phone let go comes back, and only that one', [FETCHED, kept().get('whole')], [[gone], True])

    print('Something is changed on another phone')
    client('9811102401').post('/transactions/save', data={
        'worker_id': W[2], 'txn_type': 'advance', 'amount': '777', 'date': today_ist().isoformat()})
    page.goto(URL + '/worker/%d/account' % W[1])
    page.wait_for_timeout(300)
    FETCHED.clear()
    page.evaluate('() => wholeApp()')
    for _ in range(80):
        if kept().get('whole') and any('/%d' % W[2] in x for x in FETCHED):
            break
        page.wait_for_timeout(250)
    theirs = sorted({x for x in FETCHED if re.search(r'/\d+', x)})
    check('only that worker is fetched, and the main screens', [len(theirs), all(re.search(r'/%d(/|\?|$)' % W[2], x) for x in theirs)],
          [4, True])

    print('The server is gone')
    server.shutdown()
    server.server_close()
    bucket.shutdown()
    bucket.server_close()
    slow = []
    for address, word in (('/worker/%d' % W[3], 'Zz Mazdoor 03'), ('/worker/%d/account' % W[2], '777'),
                          ('/worker_attendance/%d' % W[0], 'Zz Mazdoor 00'), ('/payroll/slip/%d?month=%d&year=%d' % (
                              W[1], today_ist().month, today_ist().year), 'Zz Mazdoor 01'), ('/dashboard', 'होम')):
        begin = time.time()
        page.goto(URL + address, wait_until='domcontentloaded')
        slow.append(time.time() - begin)
        check('%s, never opened, opens' % re.sub(r'\d+', 'N', address), word in page.inner_text('body'))
    print('       slowest %.2f s' % max(slow))
    page.goto(URL + '/attendance')
    page.locator('#ep-next').click()
    page.wait_for_url('**/attendance?start=3')
    check('Attendance goes on to its second page', page.locator('.ep-name').all_inner_texts(), ['Zz Mazdoor 03'])
    page.goto(URL + '/worker/%d' % W[3])
    page.wait_for_timeout(500)
    check('with the photo', page.evaluate("""() => [...document.images].filter((i) => i.src.includes('supabase'))
        .map((i) => i.naturalWidth)"""), [40])
    check('no error on the pages', wrong, [])
    browser.close()

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
