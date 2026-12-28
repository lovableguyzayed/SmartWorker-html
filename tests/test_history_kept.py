"""Nobody who worked here can be deleted, and those who left can be found.

A settled worker was deleted with every day he worked and every rupee he was
paid. The button beside it, "keeps all records", kept them where no screen led:
the list showed only those still working.

Two more came with the delete. A worker with a login of his own was an error
page on Postgres. One with a salary rule of his own left the rule behind with
no worker on it, and that is how the whole company's rule is written.

Runs on a database of its own, made here and thrown away. TEST_DATABASE_URL
runs it on another, empty one.
"""
import html
import os
import re
import sys
import tempfile
import threading

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = (os.environ.get('TEST_DATABASE_URL')
                              or 'sqlite:///' + os.path.join(tmp, 't.db'))
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

from datetime import timedelta  # noqa: E402

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import today_ist  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
OWNER, MUNSHI, PASSWORD = '9811100801', '9811100803', 'malik12345'
TODAY = today_ist()
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-60s %s' % (label, repr(got)[:28]))
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


def signed_in(who):
    client = app.test_client()
    client.post('/login', data={'username': who, 'password': PASSWORD})
    with client.session_transaction() as s:
        s['lang'] = 'en'
    return client


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, PASSWORD).account_id
    u = m.User(username='zzmunshi8', email='zz8@x.test', phone=MUNSHI, full_name='Zz Munshi',
               role='attendance', account_id=ACC)
    u.set_password(PASSWORD)
    db.session.add(u)
    db.session.commit()


def worker(name, days=0, paid=0, month=None, status='active'):
    """`days` days at 500, `paid` of it handed over. `month` is a payroll row's wage."""
    with app.app_context():
        w = m.Worker(account_id=ACC, worker_id='ZZ-' + name, full_name='Zz ' + name,
                     phone='9000000000', department='Zz', position='Zz', pay_type='daily',
                     daily_rate=500, status=status, employee_type='Daily Wage',
                     join_date=TODAY - timedelta(days=60))
        db.session.add(w)
        db.session.flush()
        for n in range(days):
            db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=w.id, status='present',
                                              date=TODAY - timedelta(days=n)))
        if paid:
            db.session.add(m.WorkerTransaction(account_id=ACC, worker_id=w.id, amount=paid,
                                               txn_type='wage_payment', date=TODAY))
        if month is not None:
            db.session.add(m.PayrollRecord(
                account_id=ACC, worker_id=w.id, year=TODAY.year, month=TODAY.month,
                total_days=30, present_days=0, gross_pay=month, net_pay=month,
                status='paid' if month else 'pending', paid_amount=month or None))
        db.session.commit()
        return w.id


def left_of(wid):
    """(is he there, days, payments, months)"""
    with app.app_context():
        return (db.session.get(m.Worker, wid) is not None,) + tuple(
            model.query.filter_by(worker_id=wid).count()
            for model in (m.AttendanceRecord, m.WorkerTransaction, m.PayrollRecord))


def said(got):
    return html.unescape(got.get_data(as_text=True))


def delete(wid):
    return said(owner.post('/worker/%d/delete' % wid, follow_redirects=True))


def listed(client, address='/workers'):
    return re.findall(r'data-ms-label="Zz ([^"]+)"', client.get(address).get_data(as_text=True))


owner, munshi = signed_in(OWNER), signed_in(MUNSHI)

print('== he worked, was paid in full, and left ==')
RAM = worker('Ram', days=4, paid=2000)
check('he is not deleted, and it says what is on record',
      'On record: 4 days of attendance, 0 months of wages, 1 money entry.' in delete(RAM), True)
check('nothing of his is gone', left_of(RAM), (True, 4, 1, 0))
page = said(owner.get('/worker/%d' % RAM))
check('his screen has no delete button, and says why',
      ('/worker/%d/delete' % RAM in page, 'This worker cannot be deleted' in page), (False, True))
owner.post('/worker/%d/deactivate' % RAM)
check('marked as left, he is off the list', 'Ram' in listed(owner), False)

print('\n== and he can still be found ==')
SITA = worker('Sita', days=1, paid=500)
page = said(owner.get('/workers'))
check('the list says how many', ('Working here: 1' in page, 'Have left: 1' in page), (True, True))
check('and shows them', listed(owner, '/workers?left=1'), ['Ram'])
check('searching among them stays among them',
      (listed(owner, '/workers?left=1&search=Ram'), listed(owner, '/workers?left=1&search=Sita')),
      (['Ram'], []))
check('the search box remembers which list', 'name="left" value="1"'
      in said(owner.get('/workers?left=1')), True)
check('his screen, days and account open', [owner.get(a % RAM).status_code for a in (
    '/worker/%d', '/worker_attendance/%d', '/worker/%d/report', '/worker/%d/account')], [200] * 4)
check('a munshi is not shown them', (listed(munshi, '/workers?left=1'),
                                     'Have left' in said(munshi.get('/workers'))), (['Sita'], False))
owner.post('/worker/%d/deactivate' % RAM)
check('he comes back to work with everything', (sorted(listed(owner)), left_of(RAM)),
      (['Ram', 'Sita'], (True, 4, 1, 0)))
page = said(owner.get('/workers'))
check('nobody has left: no second list to look at', 'Have left' in page, False)

print('\n== a name typed by mistake ==')
GALAT = worker('Galat')
check('has a delete button', '/worker/%d/delete' % GALAT in said(owner.get('/worker/%d' % GALAT)), True)
check('and goes', ('permanently deleted' in delete(GALAT), left_of(GALAT)),
      (True, (False, 0, 0, 0)))
KHALI = worker('Khali', month=0)
delete(KHALI)
check('also after "generate payroll" wrote him an empty month', left_of(KHALI), (False, 0, 0, 0))
MAHINA = worker('Mahina', month=9000)
check('but not with a month that was paid', ('1 month of wages' in delete(MAHINA),
                                             left_of(MAHINA)), (True, (True, 0, 0, 1)))

print('\n== what hung on him ==')
NIYAM = worker('Niyam')
with app.app_context():
    db.session.add(m.SalaryPolicy(account_id=ACC, worker_id=NIYAM, basis_days=26,
                                  salary_basis='fixed'))
    u = m.User(username='zzniyam', email='zzn@x.test', full_name='Zz Niyam', role='worker',
               account_id=ACC, worker_id=NIYAM)
    u.set_password(PASSWORD)
    db.session.add(u)
    db.session.add(m.ProjectAssignment(account_id=ACC, worker_id=NIYAM, start_date=TODAY))
    db.session.commit()
delete(NIYAM)
with app.app_context():
    check('his login goes with him', (left_of(NIYAM)[0], m.User.query.filter_by(
        username='zzniyam').count()), (False, 0))
    check('and his salary rule does not become everybody\'s',
          m.SalaryPolicy.query.filter_by(account_id=ACC).count(), 0)

print('\n== twenty at a time ==')
A, C, D = worker('Kaam', days=2, paid=1000), worker('Bhool'), worker('Udhaar', days=2)
reply = owner.post('/api/bulk/workers', data={'action': 'delete', 'ids': [A, C, D]}).get_json()
check('only the mistake goes', [left_of(w)[0] for w in (A, C, D)], [True, False, True])
check('nothing is lost', (left_of(A), left_of(D)), ((True, 2, 1, 0), (True, 2, 0, 0)))
texts = [x['text'] for x in reply['messages']]
check('and each is accounted for', [t.split(':')[0].split('.')[0] for t in texts],
      ['Deleted 1 worker', '1 worker not deleted', '1 worker kept'])
owner.post('/language/hi')
reply = owner.post('/api/bulk/workers', data={'action': 'delete', 'ids': [A, D]}).get_json()
check('in Hindi too', [t for x in reply['messages'] for t in re.findall('[A-Za-z]{3,}', x['text'])], [])
page = said(owner.post('/worker/%d/delete' % A, follow_redirects=True))
check('and on his own screen', ('मिटाया नहीं जा सकता: 2 दिन की हाज़िरी' in page,
                                'Deactivate' in page), (True, False))

# --- on the phone ---------------------------------------------------------
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://127.0.0.1:%d' % server.server_port
EXE = os.environ.get('UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')

print('\n== on the phone ==')
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=EXE, args=['--no-sandbox'])
    ctx = br.new_context(viewport={'width': 320, 'height': 700}, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    asked = []
    pg.on('dialog', lambda d: (asked.append(d.message), d.accept()))
    pg.goto(B + '/login')
    pg.fill('input[name=username]', OWNER)
    pg.fill('input[name=password]', PASSWORD)
    pg.click('#signin-form button[type=submit]')
    pg.wait_for_url(lambda u: '/login' not in u)
    pg.evaluate("""() => fetch('/language/hi', {method: 'POST',
        body: new URLSearchParams({csrf_token: document.querySelector(
            'meta[name=csrf-token]').content})}).then(() => 0)""")
    pg.goto(B + '/worker/%d' % RAM)
    pg.evaluate('() => showWorkerActionsModal()')
    note = pg.locator('#cannot-delete')
    note.scroll_into_view_if_needed()
    check('the reason is on the screen', (note.is_visible(), note.evaluate(
        '(e) => { const b = e.getBoundingClientRect(); return b.left >= 0 && b.right <= innerWidth; }')),
        (True, True))
    if os.environ.get('SHOT'):
        pg.screenshot(path=os.environ['SHOT'] + '-menu.png')
    pg.locator('form[action$="/deactivate"] button').tap()
    pg.wait_for_selector('text=सारा रिकॉर्ड रखा है')
    pg.goto(B + '/workers')
    tab = pg.locator('a[href$="left=1"]')
    box = tab.bounding_box()
    check('the second list is a button of a proper size, not cut off',
          (box['height'] >= 44, tab.evaluate('(e) => e.scrollWidth <= e.clientWidth')), (True, True))
    tab.tap()
    pg.wait_for_selector('[data-ms-label="Zz Ram"]')
    check('and he is there', pg.locator('[data-ms-label]').count(), 1)
    pg.wait_for_function('() => document.getAnimations().every((a) => a.playState !== "running")')
    check('nothing runs off the side', pg.evaluate(
        '() => document.documentElement.scrollWidth <= innerWidth'), True)
    if os.environ.get('SHOT'):
        pg.screenshot(path=os.environ['SHOT'] + '-left.png')
    pg.goto(B + '/workers')
    check('the question before a bulk delete is in Hindi', re.findall('[A-Za-z]{3,}', pg.locator(
        '[data-ms-action=delete]').get_attribute('data-ms-confirm').replace('%n', '')), [])
    br.close()
server.shutdown()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('ALL PASS')
