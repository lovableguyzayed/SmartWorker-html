"""Money given to somebody is written on the list of workers, in four presses.

An advance of ₹500 took eight presses and some typing: Transactions, the +, the
worker out of a list of all of them, the kind out of another, the sum, Save. On
the card of the worker, on their page and in their account there was no button
for it at all. Now there is one on the card, and a small box: who, what they had
this month, two kinds, four sums or any other, and a button that says what it
will write.

Money written from a list, quickly, can go wrong in ways a long form does not:
to the wrong one, twice, on yesterday's date, a nought too many, or not at all
because there was no signal. So everything here is pressed as on a phone, with
the app's own service worker, and what counts is what the server has afterwards.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
import threading
import time
from datetime import timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import today_ist  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, MUNSHI, PASSWORD = '9811101601', '9811101602', 'malik12345'
TODAY = today_ist()
ALL = {'include_all_tenants': True}
RAMU, SALIM, GONE = 0, 1, 2
fails, W = [], []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, PASSWORD).account_id
    for n, (name, pay) in enumerate([('Zz Ramu', {'pay_type': 'daily', 'daily_rate': 500}), ('Zz Salim', {'pay_type': 'monthly', 'monthly_salary': 15000}),
                                     ('Zz Gaya', {'pay_type': 'daily', 'daily_rate': 500, 'status': 'inactive', 'left_on': TODAY})]
                                    + [('Aa Aadmi %d' % k, {'pay_type': 'daily', 'daily_rate': 500}) for k in range(9)]):
        w = m.Worker(**dict(dict(account_id=ACC, worker_id='ZZ%02d' % n, full_name=name, phone='90000000%02d' % n, department='Z', position='Zhelper',
                                 employee_type='Daily Wage', status='active', join_date=TODAY - timedelta(days=80)), **pay))
        db.session.add(w)
        db.session.flush()
        W.append(w.id)
    # What counts as had this month, and three that do not: cancelled, a bonus, and last month's.
    for kind, amount, day, status in (('advance', 1000, TODAY, 'active'), ('advance', 300, TODAY, 'cancelled'), ('bonus', 200, TODAY, 'active'),
                                      ('advance', 700, TODAY.replace(day=1) - timedelta(days=1), 'active')):
        db.session.add(m.WorkerTransaction(account_id=ACC, worker_id=W[RAMU], txn_type=kind, amount=amount, date=day, status=status, created_by=1))
    munshi = m.User(username='u' + MUNSHI, email=MUNSHI + '@x.test', phone=MUNSHI, full_name='Zz Munshi', role='attendance', account_id=ACC)
    munshi.set_password(PASSWORD)
    db.session.add(munshi)
    db.session.commit()

#: Seconds an answer is on its way. It says what was so when it was asked for.
SLOW = {'/workers': 0.0, '/api/worker_transaction': 0.0}
ASKED = {'/workers': 0}
as_it_is = app.wsgi_app


def slow_line(environ, start):
    answer = as_it_is(environ, start)
    if environ['PATH_INFO'] in ASKED:
        ASKED[environ['PATH_INFO']] += 1
    time.sleep(SLOW.get(environ['PATH_INFO'], 0))
    return answer


app.wsgi_app = slow_line
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://localhost:%d' % server.server_port
SEEN = {'n': 0}


def written():
    """What the server has that it did not have when this was last asked."""
    with app.app_context():
        rows = m.WorkerTransaction.query.execution_options(**ALL).order_by(m.WorkerTransaction.id).all()
        new, SEEN['n'] = rows[SEEN['n']:], len(rows)
        return [(W.index(t.worker_id), t.txn_type, t.amount, (t.date - TODAY).days) for t in new]


def change(model, i, **what):
    with app.app_context():
        for name, value in what.items():
            setattr(db.session.get(model, i, execution_options=ALL), name, value)
        db.session.commit()


written()
CARD = '[data-ms-item="%s"]'
SAVE = '#quick-money [type=submit]'
#: The list as this phone would have it from `back` days ago.
KEPT_SINCE = """async ([back, now, then]) => { for (const k of await caches.keys()) { const c = await caches.open(k);
    for (const r of await c.keys()) { if (new URL(r.url).pathname !== '/workers') continue;
        const res = await c.match(r), h = new Headers(res.headers), ms = back * 24 * 3600 * 1000;
        h.set('X-Kept-At', String(Date.now() - ms));
        const body = (await res.text()).replace(/data-drawn="(\\d+)"/, (_, n) => `data-drawn="${Number(n) - ms}"`)
            .split(now).join(then).split(`data-month="${now.slice(0, 7)}"`).join(`data-month="${then.slice(0, 7)}"`);
        await c.put(r, new Response(body, {status: 200, headers: h})); } } }"""

#: The phone's letters made bigger. Android enlarges the letters and leaves the boxes.
LETTERS = """(k) => { const still = new CSSStyleSheet(); still.replaceSync('* { transition: none !important; }'); document.adoptedStyleSheets = [...document.adoptedStyleSheets, still];
    const all = [...document.querySelectorAll('main, main *')].map((e) => [e, getComputedStyle(e)])
        .map(([e, s]) => [e, parseFloat(s.fontSize), parseFloat(s.lineHeight)]);
    for (const [e, size, line] of all) { e.style.setProperty('font-size', size * k + 'px', 'important'); if (line) e.style.setProperty('line-height', line * k + 'px', 'important'); } }"""
#: The buttons on a card and in the box that stick out of their row, or that their own words stick out of.
STICKS_OUT = """() => [...document.querySelectorAll('.worker-actions, .quick-row')].flatMap((row) => { const edge = row.getBoundingClientRect().right + 1;
    return [...row.children].filter((b) => b.getBoundingClientRect().right > edge || b.scrollWidth > b.clientWidth + 1).map((b) => b.textContent.trim()); }).slice(0, 4)"""

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get('UX_CHROME') or None, args=['--no-sandbox'])
    ctx = br.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True)
    ctx.set_default_timeout(8000)
    pg = ctx.new_page()
    errors, asked, answer, taps = [], [], [True], [0]
    pg.on('pageerror', lambda e: errors.append(str(e)[:200]))

    def on_question(d):
        asked.append(d.message)
        d.accept() if answer[0] else d.dismiss()
    pg.on('dialog', on_question)

    def until(found, seconds=8):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if found():
                    return True
            except Exception:
                pass                # between two pages
            pg.wait_for_timeout(50)
        return False

    def tap(sel):
        pg.locator(sel).locator('visible=true').first.tap()
        taps[0] += 1

    def money_of(n):
        tap(CARD % W[n] + ' [data-act=quickMoney]')

    opened = lambda: pg.locator('#quick-money-modal').is_visible()
    said = lambda: ' '.join(pg.locator('.sync-toast').all_inner_texts())
    had = lambda: (pg.inner_text('#quick-money-who'), pg.inner_text('#quick-money-had'))
    save_says = lambda: (pg.inner_text(SAVE), pg.locator(SAVE).is_enabled())
    quiet = lambda: ctx.service_workers[0].evaluate('() => { lastMutationAt = 0; }')     # 15 seconds after something was sent
    kept = lambda: pg.evaluate("caches.match('/workers', {ignoreVary: true}).then((r) => r ? r.text() : '')")
    kept_had = lambda n: (re.findall(r'data-ms-item="%d".*?data-had="([\d.]+)"' % W[n], kept(), re.S) or ['nothing'])[0]
    language = lambda lang: pg.evaluate("""(lang) => fetch('/language/' + lang, {method: 'POST',
        body: new URLSearchParams({csrf_token: document.querySelector('meta[name=csrf-token]').content})}).then((r) => r.status)""", lang)

    pg.goto(B + '/login')
    pg.fill('#signin-form [name=username]', OWNER)
    pg.fill('#signin-form [name=password]', PASSWORD)
    pg.tap('#signin-form button[type=submit]')
    pg.wait_for_url('**/dashboard*')
    pg.wait_for_function('() => navigator.serviceWorker.controller')
    pg.goto(B + '/workers')
    language('hi')
    pg.goto(B + '/dashboard')

    print('== four presses ==')
    taps[0] = 0
    tap('nav a[href="/workers"]')
    pg.wait_for_url('**/workers')
    pg.locator(CARD % W[RAMU]).scroll_into_view_if_needed()
    pg.wait_for_timeout(400)
    where = pg.evaluate('scrollY')
    money_of(RAMU)
    check('it says who, and what they had this month', had(), ('Zz Ramu', '₹1,000'))
    check('nothing is chosen, so nothing can be saved', save_says(), ('सेव करें', False))
    tap('[data-sum="500"]')
    check('the last button says what it will write', save_says(), ('₹500 पेशगी लिखें', True))
    tap(SAVE)
    check('it is written, once, today', (until(lambda: not opened()), written()), (True, [(RAMU, 'advance', 500.0, 0)]))
    check('  in four presses', taps[0], 4)
    check('  and said', [x in said() for x in ('Zz Ramu', '₹500')], [True, True])
    stayed = []
    for _ in range(12):                     # the server's own list comes meanwhile
        stayed.append(abs(pg.evaluate('scrollY') - where) < 3)
        pg.wait_for_timeout(150)
    check('  and the list is where it was, and stays there', (where > 0, all(stayed), pg.url), (True, True, B + '/workers'))
    money_of(RAMU)
    check('opened again, it has been counted', had(), ('Zz Ramu', '₹1,500'))
    with app.app_context():
        last = m.WorkerTransaction.query.execution_options(**ALL).order_by(m.WorkerTransaction.id.desc()).first()
        check('how it was paid was not asked, and is not made up', last.payment_mode, None)

    print('\n== any sum, and the other kind ==')
    pg.fill('#quick-money [name=amount]', '750.5')
    check('a sum of one\'s own', save_says(), ('₹750.50 पेशगी लिखें', True))
    tap('[data-kind=wage_payment]')
    check('  as wages', save_says(), ('₹750.50 मज़दूरी लिखें', True))
    tap(SAVE)
    check('  is written as wages', (until(lambda: not opened()), written()), (True, [(RAMU, 'wage_payment', 750.5, 0)]))
    money_of(RAMU)
    check('  which are no advance', had()[1], '₹1,500')
    check('  and the next box begins anew', (pg.get_attribute('[data-kind=advance]', 'aria-pressed'), pg.input_value('#quick-money [name=amount]')), ('true', ''))
    for sum_ in ('0', '-5', ''):
        pg.fill('#quick-money [name=amount]', sum_)
        check('  %r cannot be saved' % sum_, pg.locator(SAVE).is_enabled(), False)
    tap('[data-act=quickClose]')
    check('put away, nothing is written', (opened(), written()), (False, []))

    print('\n== a nought too many ==')
    answer[0] = False
    money_of(RAMU)
    pg.fill('#quick-money [name=amount]', '50000')
    tap(SAVE)
    pg.wait_for_timeout(400)
    check('it is asked about', (len(asked), [x in asked[-1] for x in ('Zz Ramu', '₹50,000', '₹15,000')] if asked else None), (1, [True] * 3))
    check('  "no": nothing is written, and it can be put right', (written(), opened(), save_says()[1]), ([], True, True))
    answer[0] = True
    tap(SAVE)
    check('  "yes": it is', (until(lambda: not opened()), written()), (True, [(RAMU, 'advance', 50000.0, 0)]))

    print('\n== pressed twice, and refused ==')
    money_of(SALIM)
    tap('[data-sum="200"]')
    pg.evaluate("() => { const b = document.querySelector('%s'); b.click(); b.click(); }" % SAVE)
    until(lambda: not opened())
    pg.wait_for_timeout(400)
    check('two quick presses are one entry', written(), [(SALIM, 'advance', 200.0, 0)])
    change(m.Worker, W[SALIM], account_from=TODAY + timedelta(days=1))
    money_of(SALIM)
    tap('[data-sum="1000"]')
    tap(SAVE)
    check('what the server will not take is said, and the box stays', (until(lambda: 'Zz Salim' in said() and '₹200' not in said()), opened(), written()), (True, True, []))
    change(m.Worker, W[SALIM], account_from=None)
    tap(SAVE)
    check('  and it can be sent again', (until(lambda: not opened()), written()), (True, [(SALIM, 'advance', 1000.0, 0)]))

    print('\n== the copy on the phone ==')
    check('the list that is kept has the new sums too', (until(lambda: kept_had(SALIM) == '1200.0', 6), kept_had(RAMU)), (True, '51500.0'))
    kept_money = lambda: pg.evaluate("caches.match('/transactions', {ignoreVary: true}).then((r) => r ? r.text() : '')")
    check('  and so has Transactions, opened or not', until(lambda: '₹52,700' in kept_money(), 6))

    print('\n== the whole form ==')
    money_of(SALIM)
    tap('[data-kind=wage_payment]')
    tap('[data-sum="2000"]')
    tap('[data-act=quickWhole]')
    pg.wait_for_url('**/transactions')
    until(lambda: pg.locator('#txn-modal').is_visible())
    check('another day: the same worker, kind and sum, in the form for it',
          [pg.input_value('#txn-' + x) for x in ('worker', 'type', 'amount')] + [pg.locator('#txn-modal').is_visible()], [str(W[SALIM]), 'wage_payment', '2000', True])
    pg.goto(B + '/dashboard')
    pg.goto(B + '/transactions')
    pg.wait_for_timeout(300)
    check('and it does not open by itself after that', (pg.locator('#txn-modal').is_visible(), written()), (False, []))

    print('\n== no signal ==')
    quiet()
    pg.goto(B + '/workers')
    pg.wait_for_timeout(400)
    ctx.set_offline(True)
    pg.goto(B + '/workers')
    pg.wait_for_timeout(400)
    money_of(SALIM)
    tap('[data-sum="500"]')
    tap(SAVE)
    check('it is kept on the phone, and said', (until(lambda: not opened()), 'इस फ़ोन' in said() or 'फ़ोन में' in said(), written()), (True, True, []))
    check('  with the day on it', pg.evaluate("() => getQueuedItems().then((all) => all.map((one) => new URLSearchParams(one.body).get('date')))"), [TODAY.isoformat()])
    money_of(SALIM)
    check('  and counted in what they had', until(lambda: had() == ('Zz Salim', '₹1,700')))
    tap('[data-act=quickClose]')
    pg.evaluate('() => showEntries()')
    until(lambda: pg.locator('#entries-modal').is_visible())
    waiting = pg.inner_text('#entries-list')
    check('  the list of what waits says who, how much and what', [x in waiting for x in ('Zz Salim', '₹500', 'पेशगी')], [True] * 3)
    pg.evaluate('() => closeEntries()')
    ctx.set_offline(False)
    pg.evaluate("() => window.dispatchEvent(new Event('online'))")
    got = []
    until(lambda: got.extend(written()) or got)
    pg.wait_for_timeout(500)
    check('with a signal it goes by itself, once', got + written(), [(SALIM, 'advance', 500.0, 0)])
    ASKED['/workers'] = 0
    pg.goto(B + '/dashboard')
    until(lambda: ASKED['/workers'] > 0)        # Home fetches the main screens ahead; that is over
    pg.wait_for_timeout(1500)
    ctx.set_offline(True)
    pg.evaluate("""([who, day]) => fetch('/api/worker_transaction', {method: 'POST', body: new URLSearchParams({worker_id: who, txn_type: 'advance', amount: 300, date: day})})""", [W[SALIM], TODAY.isoformat()])
    ctx.set_offline(False)
    pg.evaluate("() => window.dispatchEvent(new Event('online'))")
    check('  and from another screen too the kept list hears of it', until(lambda: kept_had(SALIM) == '2000.0'), True)
    written()

    print('\n== the answer is lost on its way ==')
    quiet()
    pg.goto(B + '/workers')
    lost = []

    def lose(route):
        if lost:
            return route.continue_()
        lost.append(route.fetch().status)       # the server has it
        route.abort()
    ctx.route('**/api/worker_transaction', lose)
    money_of(RAMU)
    tap('[data-sum="200"]')
    tap(SAVE)
    until(lambda: not opened())
    until(lambda: pg.evaluate('() => getQueuedItems().then((all) => all.length)') == 0)
    pg.wait_for_timeout(300)
    check('the server had it, and it is not written again', (lost, written()), ([200], [(RAMU, 'advance', 200.0, 0)]))
    ctx.unroute('**/api/worker_transaction')

    print('\n== a list from before ==')
    for back, label in ((1, 'yesterday'), (40, 'the month before')):
        quiet()
        pg.goto(B + '/workers')
        pg.wait_for_timeout(500)
        then = TODAY - timedelta(days=back)
        pg.evaluate(KEPT_SINCE, [back, TODAY.isoformat(), then.isoformat()])
        ctx.set_offline(True)
        pg.goto(B + '/workers')
        until(lambda: pg.input_value('#quick-money [name=date]') == TODAY.isoformat())
        money_of(RAMU)
        same_month = then.month == TODAY.month
        check('kept since %s: what they had is %s' % (label, 'as it was' if same_month else 'that month\'s, and is not said of this one'), had()[1], '₹51,700' if same_month else '₹0')
        tap('[data-sum="200"]')
        tap(SAVE)
        until(lambda: not opened())
        ctx.set_offline(False)
        pg.evaluate("() => window.dispatchEvent(new Event('online'))")
        got = []
        until(lambda: got.extend(written()) or got)
        check('  and it is written today', got, [(RAMU, 'advance', 200.0, 0)])
        with app.app_context():         # so that the next is counted from the same
            m.WorkerTransaction.query.execution_options(**ALL).order_by(m.WorkerTransaction.id.desc()).first().status = 'cancelled'
            db.session.commit()

    print('\n== while the box is open ==')
    pg.goto(B + '/workers')
    pg.wait_for_timeout(500)
    change(m.Worker, W[RAMU], position='Zforeman')
    quiet()
    SLOW['/workers'] = 1.0
    pg.goto(B + '/workers')
    money_of(RAMU)
    tap('[data-sum="500"]')
    pg.wait_for_timeout(5000)
    check('a newer list does not take it away', (opened(), had()[0], save_says()[0], 'Zforeman' in pg.inner_text(CARD % W[RAMU])), (True, 'Zz Ramu', '₹500 पेशगी लिखें', False))
    tap('[data-act=quickClose]')
    check('  and is shown when it is put away', until(lambda: 'Zforeman' in pg.inner_text(CARD % W[RAMU])))
    in_words = lambda sum_: '₹{:,.0f}'.format(float(sum_))
    on_card = lambda n: pg.get_attribute(CARD % W[n] + ' [data-act=quickMoney]', 'data-had')
    quiet()
    pg.goto(B + '/workers')
    pg.wait_for_timeout(700)
    before = on_card(RAMU)
    SLOW['/workers'] = 3.0                  # the list with it will be a while
    money_of(RAMU)
    tap('[data-sum="500"]')
    tap(SAVE)
    until(lambda: not opened())
    money_of(RAMU)
    check('what was just written is counted at once', had()[1], in_words(float(before) + 500))
    tap('[data-kind=wage_payment]')
    tap('[data-sum="200"]')
    tap(SAVE)
    until(lambda: not opened())
    money_of(RAMU)
    check('  and wages are not', (had()[1], written()), (in_words(float(before) + 500), [(RAMU, 'advance', 500.0, 0), (RAMU, 'wage_payment', 200.0, 0)]))
    tap('[data-act=quickClose]')
    SLOW['/workers'] = 0.0
    pg.goto(B + '/workers')
    until(lambda: float(on_card(RAMU)) == float(before) + 500)
    before = on_card(RAMU)
    change(m.Worker, W[RAMU], position='Zhelper')
    quiet()
    SLOW['/workers'] = 2.0
    pg.goto(B + '/workers')
    money_of(RAMU)
    tap('[data-sum="500"]')
    tap(SAVE)
    until(lambda: not opened())
    check('written while the list is still on its way', written(), [(RAMU, 'advance', 500.0, 0)])
    pg.wait_for_timeout(7000)
    money_of(RAMU)
    check('  that list does not say that they had less', had()[1], in_words(float(before) + 500))
    SLOW['/workers'] = 0.0
    pg.keyboard.press('Escape')
    check('Escape puts it away', opened(), False)
    SLOW['/api/worker_transaction'] = 1.5
    money_of(SALIM)
    tap('[data-sum="2000"]')        # not a sum they had today: that would be asked about (test_money_twice.py)
    tap(SAVE)
    tap('[data-act=quickClose]')
    money_of(RAMU)
    pg.fill('#quick-money [name=amount]', '750')
    pg.wait_for_timeout(2500)
    check('the answer about one leaves the box of the next open', (written(), opened(), had()[0], save_says()), ([(SALIM, 'advance', 2000.0, 0)], True, 'Zz Ramu', ('₹750 पेशगी लिखें', True)))
    SLOW['/api/worker_transaction'] = 0.0
    tap('[data-act=quickClose]')
    pg.evaluate("() => MultiSelect.enter('workers')")
    pg.locator(CARD % W[RAMU]).evaluate("(card) => card.scrollIntoView({ block: 'center' })")
    pg.wait_for_timeout(400)
    at = pg.locator(CARD % W[RAMU] + ' [data-act=quickMoney]').bounding_box()
    pg.touchscreen.tap(at['x'] + at['width'] / 2, at['y'] + at['height'] / 2)
    pg.wait_for_timeout(200)
    check('while several are being chosen it chooses, and opens nothing', (opened(), re.findall(r'\d+', pg.inner_text('.ms-bar'))[:1]), (False, ['1']))
    pg.evaluate('() => MultiSelect.exit()')

    print('\n== who was looked for ==')
    quiet()
    pg.goto(B + '/workers?search=Salim')
    check('one is found', pg.locator('[data-act=quickMoney]').count(), 1)
    money_of(SALIM)
    tap('[data-sum="200"]')
    tap(SAVE)
    check('  and the money is that one\'s', (until(lambda: not opened()), written()), (True, [(SALIM, 'advance', 200.0, 0)]))
    check('nobody who has left has the button', (pg.goto(B + '/workers?left=1').status, 'Zz Gaya' in pg.inner_text('main'), pg.locator('[data-act=quickMoney]').count()), (200, True, 0))

    print('\n== in English ==')
    language('en')
    quiet()
    pg.goto(B + '/workers?search=Ramu')
    money_of(RAMU)
    tap('[data-sum="1000"]')
    first = save_says()[0]
    tap('[data-kind=wage_payment]')
    check('both kinds', (first, save_says()[0]), ('Save ₹1,000 as an advance', 'Save ₹1,000 as wages paid'))
    tap('#quick-money [name=amount]')
    for tall in (740, 420, 330):            # and the keyboard under it: Android makes the page as much shorter
        pg.set_viewport_size({'width': 360, 'height': tall})
        pg.wait_for_timeout(250)
    check('with the keyboard up, the sum and the button are in sight',
          [pg.locator(x).evaluate('(e) => { const r = e.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }') for x in ('#quick-money [name=amount]', SAVE)], [True, True])
    pg.set_viewport_size({'width': 360, 'height': 740})
    tap('[data-act=quickClose]')

    print('\n== small phones and big letters ==')
    for lang in ('en', 'hi'):
        language(lang)
        quiet()
        for width, letters in ((320, 1), (360, 1.3), (320, 1.3)):
            pg.set_viewport_size({'width': width, 'height': 740})
            pg.goto(B + '/workers')
            until(lambda: pg.evaluate('document.documentElement.lang') == lang)
            pg.wait_for_timeout(300)
            pg.locator('[data-act=quickMoney]').first.evaluate('(b) => b.click()')
            pg.evaluate(LETTERS, letters)
            check('%s, %d px, letters x%s: no button sticks out' % (lang, width, letters), pg.evaluate(STICKS_OUT), [])
    pg.set_viewport_size({'width': 360, 'height': 740})
    check('nothing broke on the way', errors, [])
    ctx.close()

    print('\n== in the app: Back ==')
    ctx = br.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, service_workers='block')
    ctx.add_init_script('window.cordova = { exec() {} };')
    pg = ctx.new_page()
    pg.goto(B + '/login')
    pg.fill('#signin-form [name=username]', OWNER)
    pg.fill('#signin-form [name=password]', PASSWORD)
    pg.tap('#signin-form button[type=submit]')
    pg.wait_for_url('**/dashboard*')
    tap('nav a[href="/workers"]')
    pg.wait_for_url('**/workers')
    money_of(RAMU)
    tap('[data-sum="500"]')
    pg.evaluate("() => { document.dispatchEvent(new Event('deviceready')); document.dispatchEvent(new Event('backbutton', { cancelable: true })); }")
    pg.wait_for_timeout(300)
    check('Back puts the box away, and stays on the list', (opened(), pg.url), (False, B + '/workers'))
    check('  with nothing left in it', pg.input_value('#quick-money [name=amount]'), '')
    br.close()
server.shutdown()

print('\n== whose it is not ==')
c = app.test_client()
app.config['WTF_CSRF_ENABLED'] = False
c.post('/login', data={'username': MUNSHI, 'password': PASSWORD})
page = c.get('/workers').get_data(as_text=True)
check('the munshi sees the list, and nothing of this', ['Zz Ramu' in page] + [x in page for x in ('quickMoney', 'quick-money', 'data-had', 'quickmoney.js')], [True] + [False] * 4)
check('  and cannot write it', (c.post('/api/worker_transaction', data={'worker_id': W[RAMU], 'txn_type': 'advance', 'amount': 5}).status_code, written()), (403, []))

print('\n%s' % ('%d FAILED: %s' % (len(fails), fails) if fails else 'ALL PASS'))
sys.exit(1 if fails else 0)
