"""A nought too many is asked about before it is saved.

Rs 50,000 typed for Rs 5,000 was saved without a word, and so was Rs 9,999
crore. Now the five places where money is typed ask when the sum is more than a
month of the worker's pay. A mukadam is asked as well, above a round sum: he is
not told what anybody earns. An everyday advance is asked nothing.

Runs on a database of its own, made here and thrown away.
"""
import os
import sys
import tempfile
import threading
from datetime import timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import today_ist  # noqa: E402

logging.disable(logging.ERROR)
TODAY, fails = today_ist(), []
OWNER, MUKADAM = '9811101101', '9811101102'


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    A = R.create_owner('Malik', OWNER, 'Namuna', None, 'malik12345').account_id
    ids = []
    for n, (kind, rate) in enumerate((('daily', {'daily_rate': 500}), ('monthly', {'monthly_salary': 15000}),
                                      ('hourly', {'hourly_rate': 50}), ('project', {'project_rate': 40000}), ('daily', {}))):
        w = m.Worker(account_id=A, worker_id='BS%d' % n, full_name='Zz %s %d' % (kind, n), phone='980000000%d' % n,
                     department='Crushing', position='Helper', employee_type='Daily Wage', pay_type=kind, status='active',
                     join_date=TODAY - timedelta(days=60), overtime_enabled=False, **rate)
        db.session.add(w)
        db.session.flush()
        ids.append(w.id)
    u = m.User(username='mk', email='mk@x.test', phone=MUKADAM, full_name='Zz Mukadam', role='worker', account_id=A, worker_id=ids[1],
               can_mark_attendance=True, can_record_transactions=True, assigned_worker_ids=str(ids[0]))
    u.set_password('malik12345')
    db.session.add(u)
    db.session.commit()

print('== above what it asks ==')
with app.test_request_context('/'):
    from flask_login import login_user, logout_user
    login_user(m.User.query.filter_by(phone=OWNER).one())
    check('a month of his pay; a round sum if there is no rate', [R.ask_above(db.session.get(m.Worker, i)) for i in ids],
          [15000, 15000, 12000, 40000, 10000])
    logout_user()
    login_user(m.User.query.filter_by(phone=MUKADAM).one())
    check('to a mukadam always the round sum', R.ask_above(db.session.get(m.Worker, ids[0])), 10000)


def saved():
    with app.app_context():
        return sorted(t.amount for t in m.WorkerTransaction.query.execution_options(include_all_tenants=True).all())


def forget():
    with app.app_context():
        db.session.execute(db.text('delete from worker_transactions'))
        db.session.commit()


print('\n== more than a crore is refused, on every way in ==')
app.config['WTF_CSRF_ENABLED'] = False
owner, mukadam = app.test_client(), app.test_client()
owner.post('/login', data={'username': OWNER, 'password': 'malik12345'})
mukadam.post('/login', data={'username': MUKADAM, 'password': 'malik12345'})
crore = dict(worker_id=ids[0], txn_type='advance', amount='99999999999', date=TODAY.isoformat())
said = [owner.post('/transactions/save', data=crore, follow_redirects=True), owner.post('/api/worker_transaction', data=crore),
        owner.post('/api/attendance/transaction', data=crore), mukadam.post('/me/team/transaction', data=crore, follow_redirects=True),
        owner.post('/worker/%d/modify' % ids[0], data={'mod_type': 'bonus', 'amount': '99999999999'}, follow_redirects=True)]
check('and says so', ['sum is too large' in r.get_data(as_text=True) for r in said], [True] * 5)
check('nothing was saved', saved(), [])
app.config['WTF_CSRF_ENABLED'] = True

from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://127.0.0.1:%d' % server.server_port
exe = os.environ.get('UX_CHROME')
with sync_playwright() as p:
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))

    def phone(who):
        c = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, service_workers='block')
        tab = c.new_page()
        tab.asked, tab.answer = [], False
        tab.on('dialog', lambda d: (tab.asked.append(d.message), d.accept() if tab.answer else d.dismiss()))
        tab.goto(BASE + '/login')
        tab.fill('#signin-form [name=username]', who)
        tab.fill('#signin-form [name=password]', 'malik12345')
        tab.evaluate("document.getElementById('signin-form').requestSubmit()")
        tab.wait_for_url(lambda u: '/login' not in u)
        return tab

    def three_ways(place, tab, enter, big, small, words):
        """No: not saved. Yes: saved. And a small sum: not asked."""
        forget()
        tab.asked.clear()
        tab.answer = False
        enter(big)
        tab.wait_for_timeout(700)
        check('%s: it asks' % place, tab.asked[-1:], [words])
        check('  no: nothing is saved', saved(), [])
        tab.answer = True
        enter(big)
        tab.wait_for_timeout(900)
        check('  yes: it is', saved(), [float(big)])
        forget()        # what a month's advances come to is asked by itself (test_month_of_advances)
        tab.asked.clear()
        enter(small)
        tab.wait_for_timeout(900)
        check('  an everyday sum is asked nothing', ([a for a in tab.asked if '₹' in a and '?' in a], saved()), ([], [float(small)]))

    print('\n== on the phone ==')
    tab = phone(OWNER)

    def on_transactions(sum_):
        tab.goto(BASE + '/transactions')
        tab.evaluate("openTxnModal()")
        tab.select_option('#txn-worker', str(ids[0]))
        tab.select_option('#txn-type', 'advance')
        tab.fill('#txn-amount', sum_)
        tab.locator('form[data-ask-sum] button[type=submit]').tap()

    OF_A_MONTH = 'Zz daily 0: ₹50,000. This is more than one month of pay (₹15,000). Is the sum right?'
    three_ways('Transactions', tab, on_transactions, '50000', '5000', OF_A_MONTH)

    def on_scanner(sum_):
        tab.goto(BASE + '/scan')
        tab.evaluate("fetch('/api/worker_lookup?code=BS0').then(r => r.json()).then(d => { currentWorker = d.worker; })")
        tab.wait_for_timeout(300)
        tab.evaluate("(s) => { document.getElementById('pay-amount').value = s; recordPayment(); }", sum_)
    three_ways('The scanner', tab, on_scanner, '50000', '5000', OF_A_MONTH)

    def on_day_panel(sum_):
        tab.goto(BASE + '/attendance')
        tab.evaluate("dvLoad('%s')" % TODAY)
        tab.wait_for_timeout(600)
        tab.evaluate("dvAddTxn()")
        tab.select_option('#dv-txn-worker', str(ids[0]))
        tab.select_option('#dv-txn-type', 'advance')
        tab.fill('#dv-txn-amount', sum_)
        tab.locator('[data-act=dvSaveTxn]').tap()
        tab.wait_for_timeout(500)
    three_ways('The day panel', tab, on_day_panel, '50000', '5000', OF_A_MONTH)

    def on_profile(sum_):
        tab.goto(BASE + '/worker/%d' % ids[0])
        tab.evaluate("showModifyModal()")
        tab.select_option('#mod-type', 'bonus')
        tab.evaluate("toggleModFields()")
        tab.fill('form[data-ask-sum] [name=amount]', sum_)
        tab.locator('form[data-ask-sum] button[type=submit]').tap()
    three_ways('The profile', tab, on_profile, '50000', '5000', OF_A_MONTH)

    team = phone(MUKADAM)

    def on_team(sum_):
        team.goto(BASE + '/me/team')
        team.locator('details summary').first.tap()
        team.fill('form[data-ask-sum] [name=amount]', sum_)
        team.locator('form[data-ask-sum] button[type=submit]').tap()
    three_ways('A mukadam, and no word of the pay', team, on_team, '12000', '5000', 'Zz daily 0: ₹12,000. Is the sum right?')

    print('\n== with no internet, and in Hindi ==')
    forget()
    tab.goto(BASE + '/transactions')
    tab.evaluate("fetch('/language/hi', {method: 'POST', body: new URLSearchParams({csrf_token: document.querySelector('meta[name=csrf-token]').content})})")
    tab.wait_for_timeout(500)
    tab.goto(BASE + '/transactions')
    tab.context.set_offline(True)
    tab.asked.clear()
    waiting = "entriesHere().then((h) => h.waiting.length)"

    def offline(sum_):
        tab.evaluate("openTxnModal()")
        tab.select_option('#txn-worker', str(ids[0]))
        tab.fill('#txn-amount', sum_)
        tab.locator('form[data-ask-sum] button[type=submit]').tap()
        tab.wait_for_timeout(700)
        return tab.evaluate(waiting)
    tab.answer = False
    check('no: it does not wait on the phone either', offline('50000'), 0)
    check('asked in Hindi', tab.asked, ['Zz daily 0: ₹50,000। यह एक महीने की कमाई (₹15,000) से ज़्यादा है। रक़म सही है?'])
    tab.answer = True
    check('yes: it does', offline('50000'), 1)
    tab.context.set_offline(False)
    tab.evaluate("window.dispatchEvent(new Event('online'))")
    for _ in range(40):
        tab.wait_for_timeout(400)
        if saved():
            break
    check('and goes when the internet is back', saved(), [50000.0])
    browser.close()
server.shutdown()

print('\n' + ('ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)))
sys.exit(1 if fails else 0)
