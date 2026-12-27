"""Long lists: somebody can be found in them, and sums are not cut.

Sixty workers made the payroll screen 22 phones long, with no way to a name but
the thumb. Lakhs ran out of their boxes on the screen of wages owed, and the
last sum of the saved months was cut on the report. And half a day written late
at night for a worker with no hours of his own went home at three in the
morning.

Runs on a database of its own, made here and thrown away.
"""
import logging
import os
import re
import sys
import tempfile
import threading
from datetime import date, datetime, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import today_ist  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.ERROR)
app.config['WTF_CSRF_ENABLED'] = False
SHOTS = os.environ.get('SHOTS')
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


# A month that is over.
LAST = today_ist().replace(day=1) - timedelta(days=1)
FIRST = LAST.replace(day=1)
NAMES = ['रमेश कुमार', 'सुरेश यादव', 'मोहन लाल', 'गीता देवी', 'रमेश थापा', 'आसिफ़ ख़ान', 'सुनीता', 'विक्रम बिष्ट', 'दिनेश', 'भोला',
         'Ramesh Singh', 'राजेंद्र']
with app.app_context():
    A = R.create_owner('Zz Malik', '9811102201', 'Zz', None, 'malik12345').account_id
    ID = []
    for n, name in enumerate(NAMES):
        w = m.Worker(account_id=A, worker_id='FL%03d' % n, full_name=name, phone='98111%05d' % n, department='Crushing',
                     position='Helper', employee_type='Daily Wage', status='active', join_date=FIRST, pay_type='daily',
                     daily_rate=900 if n == 2 else 50000, half_day_rate=450 if n == 2 else 25000, start_time=time(9) if n else None, end_time=time(18) if n else None,
                     overtime_enabled=False)
        db.session.add(w)
        db.session.flush()
        ID.append(w.id)
        for d in range(20):
            db.session.add(m.AttendanceRecord(account_id=A, worker_id=w.id, date=FIRST + timedelta(days=d), status='present'))
    db.session.commit()
owner = app.test_client()
owner.post('/login', data={'username': '9811102201', 'password': 'malik12345'})
MONTH = {'month': FIRST.month, 'year': FIRST.year}
owner.post('/payroll/save', data=MONTH)
owner.post('/api/bulk/payroll', data=dict(MONTH, action='paid', ids=str(ID[1])))

print('Half a day, written at eleven at night')
R.now_ist = lambda: datetime.combine(today_ist(), time(22, 59))
day = LAST
answer = owner.post('/api/mark_attendance', data={'worker_id': ID[0], 'date': day.isoformat(), 'status': 'half'}).get_json()
with app.app_context():
    r = m.AttendanceRecord.query.execution_options(include_all_tenants=True).filter_by(worker_id=ID[0], date=day).one()
    check('no hours of his own: the first half of the day', [r.check_in_time, r.check_out_time],
          [datetime.combine(day, time(9)), datetime.combine(day, time(13))])
    check('  and half his pay', '₹25,000' in ' '.join(x['text'] for x in answer['messages']))

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = 'http://127.0.0.1:%d' % server.server_port
SHOWN = """(id) => [...document.querySelectorAll('#' + id + ' [data-find-text]')].filter((e) => e.offsetParent)
    .map((e) => e.getAttribute('data-find-text').split(' FL')[0])"""
CUT = """() => [...document.querySelectorAll('main dd, main td, main th, main .text-lg')].filter((e) => {
    if (!e.offsetParent || !e.textContent.trim()) return false;
    const box = (e.closest('.report-wide, .rounded-2xl, .rounded-3xl') || document.body).getBoundingClientRect();
    const text = document.createRange(); text.selectNodeContents(e);
    return text.getBoundingClientRect().right > box.right + 1; }).map((e) => e.textContent.trim().slice(0, 30))"""
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get(
        'UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome'))
    ctx = browser.new_context(viewport={'width': 360, 'height': 760}, has_touch=True, service_workers='block',
                              device_scale_factor=2 if SHOTS else 1)
    page, wrong = ctx.new_page(), []
    page.on('pageerror', lambda e: wrong.append(str(e)))
    page.goto(URL + '/login')
    page.fill('[name=username]', '9811102201')
    page.fill('[name=password]', 'malik12345')
    page.keyboard.press('Enter')
    page.wait_for_url('**/dashboard')
    page.evaluate("() => fetch('/language/hi', {method: 'POST'})")

    def shot(name):
        if SHOTS:
            page.wait_for_timeout(400)
            page.screenshot(path=os.path.join(SHOTS, name + '.png'))

    print('Payroll')
    page.goto(URL + '/payroll?month=%d&year=%d' % (FIRST.month, FIRST.year))
    check('nobody unpaid is said to have been paid', 'पैसा देने के बाद से' in page.inner_text('#payroll-list'), False)
    check('all twelve', len(page.evaluate(SHOWN, 'payroll-list')), 12)
    page.fill('[data-find]', 'रमेश')
    check('by name', sorted(page.evaluate(SHOWN, 'payroll-list')), ['रमेश कुमार', 'रमेश थापा'])
    page.fill('[data-find]', 'fl010')
    check('by number, small letters too', page.evaluate(SHOWN, 'payroll-list'), ['Ramesh Singh'])
    page.fill('[data-find]', 'कोई नहीं')
    check('nobody: it says so', page.is_visible('[data-find-none]'))
    page.fill('[data-find]', '')
    page.click('[data-find-pick=paid]')
    check('who is paid', page.evaluate(SHOWN, 'payroll-list'), ['सुरेश यादव'])
    page.click('[data-find-pick=open]')
    check('who is not', len(page.evaluate(SHOWN, 'payroll-list')), 11)
    page.fill('[data-find]', 'रमेश')
    page.locator('[data-find]').scroll_into_view_if_needed()
    shot('dhoondo')
    # Select all must not take whom the search has hidden: "paid" is one press away.
    card = page.locator('[data-find-text]:visible').first
    card.scroll_into_view_if_needed()
    page.evaluate("""() => { MultiSelect.enter('payroll'); MultiSelect.selectAll(); }""")
    check('select all takes the two on the screen', page.evaluate('MultiSelect.count()'), 2)
    page.evaluate('MultiSelect.exit()')
    page.wait_for_timeout(300)

    print('More of them than one screen holds')
    R.PAYROLL_PER_PAGE = 10
    page.goto(URL + '/payroll?month=%d&year=%d' % (FIRST.month, FIRST.year))
    names = page.evaluate(SHOWN, 'payroll-list')
    far = next(n for n in NAMES if n not in names)
    page.fill('[data-find]', far.split()[0])
    check('not on this screen, and a way to look through all', page.is_visible('[data-find-all]'))
    page.click('[data-find-all]')
    page.wait_for_function('() => location.search.includes("q=")')
    page.wait_for_timeout(600)
    check('found there', far in page.evaluate("() => document.getElementById('payroll-list').innerText"))
    page.click('text=सब दिखाएँ')
    page.wait_for_function('() => !location.search.includes("q=")')
    R.PAYROLL_PER_PAGE = 100
    page.goto(URL + '/payroll?month=%d&year=%d' % (FIRST.month, FIRST.year))
    check('they fit on one: no such button', page.locator('[data-find-all]').count(), 0)

    print('Wages owed')
    page.goto(URL + '/dues')
    page.wait_for_timeout(400)
    check('no sum outside its box', page.evaluate(CUT), [])
    shot('baaki')
    page.fill('[data-find]', 'गीता')
    check('found', page.evaluate(SHOWN, 'dues-list'), ['गीता देवी'])

    print('The report')
    page.goto(URL + '/worker/%d/report' % ID[2])
    page.wait_for_timeout(400)
    check('no sum cut off', page.evaluate(CUT), [])
    check('and nothing to push sideways for it', page.evaluate("""() => [...document.querySelectorAll('.report-wide')]
        .filter((e) => e.scrollWidth > e.clientWidth + 1).length"""), 0)
    page.locator('.report-section-title', has_text='सेव किए गए').scroll_into_view_if_needed()
    shot('report')
    check('no error on the pages', wrong, [])
    browser.close()
server.shutdown()
with app.app_context():
    B = R.create_owner('Zz Chhota', '9811102202', 'Zz', None, 'malik12345').account_id
    db.session.add(m.Worker(account_id=B, worker_id='FM1', full_name='Zz Ek', phone='9811100991', department='x', position='x',
                            employee_type='x', status='active', join_date=FIRST, pay_type='daily', daily_rate=500))
    db.session.commit()
small = app.test_client()
small.post('/login', data={'username': '9811102202', 'password': 'malik12345'})
page = small.get('/payroll').get_data(as_text=True)
check('a list of a few has no search box', ['Zz Ek' in page, 'data-find-in' in page], [True, False])

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
