"""Money written twice before the app asked: the owner is shown it, and says.

Since Step 66 whoever writes the same money again is asked. What was there twice
by then nobody was asked about. A mukadam and the owner had both written it; or
it was the app: until 23 December 2026 a payment whose answer was lost on the way
was sent again, and written again (test_send_once.py). Each such pair took the
money from a worker's wages a second time.

They are looked for and shown, with what is owed after either answer
(written_before in routes.py). Checked here to the rupee: which are asked about
and which are not, that the sum on the button is what is owed once it is
pressed, for every type of money and in a month that is paid; that an answer
from an old screen, or sent twice, never takes away the only entry left; that
nothing moves by itself; and both languages.

Runs on a database of its own, made here and thrown away.
"""
import html
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta
from datetime import time as at

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import ledger  # noqa: E402
import models as m  # noqa: E402
import reminders  # noqa: E402
import routes as R  # noqa: E402
import terms  # noqa: E402
from app import app, db  # noqa: E402
from flask_login import login_user  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
OWNER, MUKADAM, MUNSHI, OTHER, PASSWORD = '9811102201', '9811102202', '9811102203', '9811102204', 'malik12345'
ALL = {'include_all_tenants': True}
fails, WHO, W = [], {}, {}

# Tuesday 5 January 2027, a few days after the app began to ask. Of the months
# below October is paid, November is worked out and not paid, December is open.
NOW = datetime(2027, 1, 5, 9, 30)
for module in (R, terms, m, reminders, ledger):
    for name, value in (('today_ist', lambda: NOW.date()), ('now_ist', lambda: NOW)):
        if hasattr(module, name):
            setattr(module, name, value)


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    malik, paraya = (R.create_owner(name, mobile, name, None, PASSWORD) for name, mobile in (('Zz Malik', OWNER), ('Zz Paraya', OTHER)))
    A, WHO[OWNER], B, WHO[OTHER] = malik.account_id, malik.id, paraya.account_id, paraya.id
    for account, name, more in ((A, 'Zz Ramu', {}), (A, 'Zz Salim', {}), (A, 'Zz Gaya', {'status': 'inactive', 'left_on': date(2026, 12, 20)}),
                                (A, 'Zz Purana', {'account_from': date(2026, 12, 1), 'opening_balance': 900}), (B, 'Zz Unka', {})):
        w = m.Worker(**dict(dict(account_id=account, worker_id='TB%d' % len(W), full_name=name, phone='900000020%d' % len(W), department='Crushing', position='Helper',
                                 employee_type='Daily Wage', status='active', join_date=date(2026, 10, 1), pay_type='daily', daily_rate=500, overtime_enabled=False, no_work_no_pay=True), **more))
        db.session.add(w)
        db.session.flush()
        W[name] = w.id
        day = date(2026, 10, 1)
        while day <= (w.left_on or NOW.date()):
            if day.weekday() != 6:
                db.session.add(m.AttendanceRecord(account_id=account, worker_id=w.id, date=day, status='present'))
            day += timedelta(days=1)
    for mobile, name, more in ((MUKADAM, 'Zz Mukadam', {'role': 'worker', 'worker_id': W['Zz Salim'], 'can_mark_attendance': True, 'can_record_transactions': True,
                                                        'assigned_worker_ids': str(W['Zz Ramu'])}), (MUNSHI, 'Zz Munshi', {'role': 'attendance'})):
        u = m.User(username='u' + mobile, email=mobile + '@x.test', phone=mobile, full_name=name, account_id=A, **more)
        u.set_password(PASSWORD)
        db.session.add(u)
        db.session.flush()
        WHO[mobile] = u.id
    db.session.commit()


def client(mobile, lang='en'):
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': PASSWORD})
    return speak(c, lang)


def speak(c, lang):
    with c.session_transaction() as s:
        s['lang'] = lang
    return c


owner, mukadam, munshi, other = (client(mobile) for mobile in (OWNER, MUKADAM, MUNSHI, OTHER))
for month in (10, 11):
    owner.post('/payroll/save', data={'month': month, 'year': 2026})


def put(name='Zz Ramu', kind='advance', amount=700, day=date(2026, 12, 12), by=OWNER, when=None, **more):
    """One entry, as it was written on that day. Its number."""
    with app.app_context():
        t = m.WorkerTransaction(account_id=B if name == 'Zz Unka' else A, worker_id=W[name], txn_type=kind, amount=amount, date=day, created_by=by and WHO[by],
                                created_at=when or datetime.combine(day, at(10, 5)), **more)
        db.session.add(t)
        db.session.commit()
        return t.id


def forget():
    with app.app_context():
        for table in ('worker_transactions', 'notifications'):
            db.session.execute(db.text('delete from ' + table))
        db.session.commit()


def active(name=None):
    with app.app_context():
        return [t.id for t in m.WorkerTransaction.query.execution_options(**ALL).order_by(m.WorkerTransaction.id)
                if t.status == 'active' and (not name or t.worker_id == W[name])]


def owed(name):
    with app.test_request_context('/'):
        R.g.account_id = A
        return R.worker_ledger(db.session.get(m.Worker, W[name]))['outstanding']


words = lambda page: re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', re.sub(r'(?s)<script.*?</script>|<style.*?</style>', '', page)))).strip()
PAGE = '/transactions/twice'


def shown(c=None, page=PAGE):
    """[(what it says, the form that goes with it)], one for each on the screen."""
    text = (c or owner).get(page).get_data(as_text=True)
    out = []
    for box in re.findall(r'(?s)<section data-twice.*?</section>', text):
        out.append((words(box), {'path': re.search(r'action="([^"]+)"', box).group(1), 'shown': re.search(r'name="shown" value="([^"]+)"', box).group(1)}))
    return out


def answer(form, what, c=None):
    """The words said after it."""
    r = (c or owner).post(form['path'], data={'answer': what, 'shown': form['shown'], 'from': 'list'}, follow_redirects=True)
    return [words(note) for note in re.findall(r'(?s)<div class="alert.*?</div>\s*</div>|<div class="alert.*?</div>', r.get_data(as_text=True))]


def behind_the_bell(c=None):
    page = (c or owner).get('/notifications').get_data(as_text=True)
    found = re.search(r'(?s)<section data-written-before.*?</section>', page)
    return found and words(found.group(0))


def count(c=None):
    found = re.search(r'min-w-4 h-4[^>]*>(\d+)<', (c or owner).get('/dashboard').get_data(as_text=True))
    return int(found.group(1)) if found else 0


print('== which are asked about ==')
check('nothing twice: nothing is said anywhere', (behind_the_bell(), shown(), 'Nothing to answer here.' in words(owner.get(PAGE).get_data(as_text=True))), (None, [], True))
forget()
none = count()
for label, first, second, want in (
        ('the same, written by two people', {}, {'by': MUKADAM}, 1),
        ('the same, sent twice by the app', {}, {'when': datetime(2026, 12, 12, 10, 5, 40)}, 1),
        ('written by nobody knows whom, or when', {'by': None}, {'by': None, 'when': 'none'}, 1),
        ('another sum', {}, {'amount': 701}, 0), ('another type', {}, {'kind': 'loan'}, 0), ('another day', {}, {'day': date(2026, 12, 13)}, 0),
        ('another worker', {}, {'name': 'Zz Salim'}, 0), ('one of them cancelled', {}, {'status': 'cancelled'}, 0),
        ('both confirmed by the worker', {'acknowledged_at': NOW}, {'acknowledged_at': NOW}, 0), ('one of them confirmed', {'acknowledged_at': NOW}, {}, 1),
        ('two numbers of the bank', {'reference_no': '441233445566'}, {'reference_no': '441233445577'}, 0),
        ('the same number of the bank', {'reference_no': '441233445566'}, {'reference_no': '441233445566'}, 1), ('a number on one of them', {'reference_no': '441233445566'}, {}, 1),
        ('from before the account begins', {'name': 'Zz Purana', 'day': date(2026, 11, 20)}, {'name': 'Zz Purana', 'day': date(2026, 11, 20)}, 0),
        ('since the account began', {'name': 'Zz Purana'}, {'name': 'Zz Purana'}, 1), ('of somebody who has left', {'name': 'Zz Gaya'}, {'name': 'Zz Gaya'}, 1),
        ('the second written since the app asks', {}, {'when': datetime(2026, 12, 30, 9)}, 0), ('both of them since', {'when': datetime(2026, 12, 30, 9)}, {'when': datetime(2026, 12, 30, 9, 5)}, 0),
        ('a minute before it did', {}, {'when': datetime(2026, 12, 30, 2, 59)}, 1)):
    forget()
    put(**first)
    i = put(**{k: v for k, v in second.items() if v != 'none'})
    if second.get('when') == 'none':
        with app.app_context():
            db.session.get(m.WorkerTransaction, i, execution_options=ALL).created_at = None
            db.session.commit()
    check('%-42s %s' % (label, 'yes' if want else 'no'), (len(shown()), count() - none), (want, want))
forget()
put(name='Zz Unka', by=OTHER), put(name='Zz Unka', by=OTHER)
check('another business: only there', (len(shown()), len(shown(other))), (0, 1))
check('a munshi, a mukadam: not at all', [c.get(PAGE).status_code for c in (munshi, mukadam)], [302, 302])
forget()
put(), put(by=MUKADAM, when=datetime(2026, 12, 30, 9))
with app.app_context():
    db.session.add(m.Notification(account_id=A, title='The same money written twice', body='x', category='twice:%d' % active()[1]))
    db.session.commit()
check('one that is asked about behind the bell already is not asked about here too', (shown(), 'data-written-twice' in owner.get('/notifications').get_data(as_text=True)), ([], True))

print('\n== what is said ==')
forget()
put(by=MUKADAM, payment_mode='cash'), put(when=datetime(2026, 12, 12, 14, 30), description='dawai')
rows, was = shown(), owed('Zz Ramu')
R_ = lambda n: R.money.money(n)
check('who, how much, what, when, and both answers', rows[0][0],
      'Zz Ramu ₹700 · Advance Salary · 12 Dec 2026 1. by Zz Mukadam, 10:05 AM, Cash 2. by you, 2:30 PM: dawai '
      'It is the same money: cancel one Still owed: %s Both are right Still owed: %s' % (R_(was + 700), R_(was)))
check('  in Hindi', shown(speak(owner, 'hi'))[0][0],
      'Zz Ramu ₹700 · पेशगी तनख़्वाह · 12 दिसंबर 2026 1. Zz Mukadam ने, 10:05 AM, नक़द 2. आपने, 2:30 PM: dawai '
      'एक ही पैसा है: एक रद्द करें देना बाक़ी: %s दोनों सही हैं देना बाक़ी: %s' % (R_(was + 700), R_(was)))
page = words(owner.get(PAGE).get_data(as_text=True))
check('  the whole screen in Hindi', sorted(set(re.findall('[A-Za-z]{3,}', page[page.index('ये एक से'):page.index('सभी') if 'सभी' in page else None])) - {'Ramu', 'Mukadam', 'dawai'}), [])
check('behind the bell, in Hindi', behind_the_bell(), 'शायद पहले दो बार लिखा गया: 1 ऐप तब पूछती नहीं थी। देखकर बताएँ कि सही क्या है। देखें')
check('  and in English', behind_the_bell(speak(owner, 'en')), 'Perhaps written twice earlier: 1 The app did not ask then. Look, and say what is right. Look')
put(name='Zz Gaya', amount=99999, day=date(2026, 12, 5)), put(name='Zz Gaya', amount=99999, day=date(2026, 12, 5))
gaya = owed('Zz Gaya')
check('somebody who has left, and took more than they earned', shown()[1][0].split('10:05 AM 2.')[-1].split('10:05 AM ')[-1] + ' | ' + str('Has left' in shown()[1][0]),
      'It is the same money: cancel one Took %s more than they earned Both are right Took %s more than they earned | True' % (R_(-gaya - 99999), R_(-gaya)))
check('the newest day comes first', [re.search(r'\d\d Dec', text).group(0) for text, _ in shown()], ['12 Dec', '05 Dec'])
check('looking at it changes nothing', (len(active()), owed('Zz Ramu'), len(shown())), (4, was, 2))

print('\n== the sum on the button is what is owed after it ==')
record = None
with app.app_context():
    record = next(p.id for p in m.PayrollRecord.query.execution_options(**ALL) if p.worker_id == W['Zz Ramu'] and p.month == 10)
owner.post('/payroll/%d/toggle_paid' % record, data={'to': 'paid'})
SUM = r'(?:Still owed: (−?₹[\d,.]+)|Took (₹[\d,.]+) more than they earned)'
as_owed = lambda n: ('Still owed: %s' % R_(n)) if n >= 0 else 'Took %s more than they earned' % R_(-n)
wrong = []
for kind in R.TRANSACTION_TYPE_LABELS:
    for day, month in ((date(2026, 10, 7), 'paid'), (date(2026, 11, 7), 'worked out'), (date(2026, 12, 7), 'open')):
        for what in ('one', 'right'):
            forget()
            put(kind=kind, day=day), put(kind=kind, day=day, by=MUKADAM)
            before, (text, form) = owed('Zz Ramu'), shown()[0]
            one, right = [s.group(0) for s in re.finditer(SUM, text)]
            said, after = answer(form, what), owed('Zz Ramu')
            if (one if what == 'one' else right) != as_owed(after) or len(active()) != (1 if what == 'one' else 2) or (what == 'right') != (before == after) or shown():
                wrong.append((kind, month, what, text[-120:], before, after))
check('ten types, three months, both answers: sixty times right', wrong, [])
forget()
put(day=date(2026, 10, 7)), put(day=date(2026, 10, 7))
said = answer(shown()[0][1], 'one')
check('in a month that is paid it says that the payroll stays', [said[0].split('Still')[0].strip(), 'has already been paid in full' in ' '.join(said)], ['Zz Ramu: one entry of ₹700 is cancelled.', True])
speak(owner, 'hi')
forget()
put(), put()
check('and it is said in Hindi', answer(shown()[0][1], 'one'), ['Zz Ramu: ₹700 की एक एंट्री रद्द हुई। देना बाक़ी: %s।' % R_(owed('Zz Ramu'))])
forget()
put(name='Zz Gaya', amount=99999), put(name='Zz Gaya', amount=99999)
said = answer(shown()[0][1], 'one')
check('  also of somebody who took too much', said[0], 'Zz Gaya: ₹99,999 की एक एंट्री रद्द हुई। कमाई से %s ज़्यादा ले चुके।' % R_(-owed('Zz Gaya')))
speak(owner, 'en')

print('\n== which one goes ==')
for label, entries, stays in (('the later one', ({}, {}), [0]), ('not the one the worker confirmed', ({}, {'acknowledged_at': NOW}), [1]),
                              ('not the one with a number of the bank', ({}, {'payment_mode': 'upi', 'reference_no': '4412334'}), [1])):
    forget()
    ids = [put(**e) for e in entries]
    answer(shown()[0][1], 'one')
    check(label, active(), [ids[n] for n in stays])

print('\n== an answer that comes late, or twice ==')
forget()
ids = [put(), put()]
form = shown()[0][1]
owner.post('/transactions/%d/cancel' % ids[0], data={'to': 'cancelled'}, follow_redirects=True)
said = answer(form, 'one')
check('one was cancelled elsewhere: the other stays', (active(), said), ([ids[1]], ['This has been answered already.']))
forget()
ids = [put(), put(), put()]
form = shown()[0][1]
answer(form, 'one')
check('of three one goes', (active(), len(shown())), (ids[:2], 1))
said = answer(form, 'one')
check('  the same press again takes no other', (active(), said), (ids[:2], ['It was changed meanwhile. Look again.']))
answer(shown()[0][1], 'one')
check('  asked about the two that are left, and answered', (active(), shown()), (ids[:1], []))
forget()
ids = [put(), put()]
form = shown()[0][1]
answer(form, 'right')
check('both are right: never again', (active(), shown(), behind_the_bell(), count() - none), (ids, [], None, 0))
check('  and it is no line behind the bell', 'Zz Ramu' in words(owner.get('/notifications').get_data(as_text=True)), False)
check('another business cannot answer', (other.post(form['path'], data={'answer': 'one', 'shown': form['shown']}).status_code, active()), (404, ids))
check('  nor a munshi or a mukadam', ([c.post(form['path'], data={'answer': 'one', 'shown': form['shown']}).status_code for c in (munshi, mukadam)], active()), ([302, 302], ids))
owner.post('/transactions/%d/cancel' % ids[1], data={'to': 'cancelled'})
owner.post('/transactions/%d/cancel' % ids[1], data={'to': 'active'})
check('  not even after one is cancelled and brought back', shown(), [])
forget()
ids = [put(), put(), put()]
answer(shown()[0][1], 'right')
owner.post('/transactions/%d/cancel' % ids[2], data={'to': 'cancelled'})
check('  nor of the two that are left of three', shown(), [])
forget()
put(), put(), put(name='Zz Salim'), put(name='Zz Salim')
where = [owner.post(form['path'], data={'answer': 'right', 'shown': form['shown'], 'from': 'list'}).headers['Location'] for form in (shown()[0][1], shown()[1][1])]
check('while there is another it goes on to that, and after the last back behind the bell', where, [PAGE, '/notifications'])

print('\n== many ==')
forget()
for n in range(23):
    day = date(2026, 12, 23) - timedelta(days=n)
    put(name='Zz Salim', kind='refreshment', amount=50, day=day), put(name='Zz Salim', kind='refreshment', amount=50, day=day)
text = words(owner.get(PAGE).get_data(as_text=True))
check('twenty on the screen, and how many more', (len(shown()), 'and 3 more' in text, 'All 23 are right' in text, count() - none), (20, True, True, 1))
r = owner.post(PAGE, data={'shown': '22'}, follow_redirects=True).get_data(as_text=True)
check('all at once, from a screen that says another number: no', ('It was changed meanwhile' in r, len(shown())), (True, 20))
owner.post(PAGE, data={'shown': '23'})
check('  and from this one: all of them, and nothing is cancelled', (shown(), len(active()), behind_the_bell()), ([], 46, None))
forget()
put(), put()
check('of one or two it is not offered', 'are right' in words(owner.get(PAGE).get_data(as_text=True)).replace('Both are right', ''), False)

print('\n== the reminder of the week ==')


def planned(mobile, lang='en'):
    with app.test_request_context('/api/reminders'):
        from flask import session
        session['lang'] = lang
        u = db.session.get(m.User, WHO[mobile])
        login_user(u)
        R.g.account_id = u.account_id
        reminders._KEPT.clear()
        return [(i['title'] + ' ' + i['body']) for i in reminders.plan()[1] if i['kind'] in ('stuck_work', 'twice')]


for name, day in (('Zz Ramu', date(2026, 12, 1)), ('Zz Ramu', date(2026, 11, 28)), ('Zz Salim', date(2026, 12, 2))):
    put(name=name, day=day), put(name=name, day=day)


def whose(line, plan):
    return [sorted(n.split(', ')) for p in plan for n in re.findall(line + r': (.*?)(?: Press to finish it\.| दबाकर पूरा करें।|\n|$)', p)]


check('it is in it, each of them named once', whose('Perhaps written twice earlier', planned(OWNER)), [['Zz Ramu', 'Zz Salim']])
check('  in Hindi', whose('शायद पहले दो बार लिखा गया', planned(OWNER, 'hi')), [['Zz Ramu', 'Zz Salim']])
check('  and of nobody else\'s', [any('twice' in p for p in planned(who)) for who in (MUNSHI, MUKADAM, OTHER)], [False] * 3)

print('\n== with a finger ==')
app.config['WTF_CSRF_ENABLED'] = True
import threading  # noqa: E402
import time  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

forget()
ids = [put(name=name, day=day) for name, day in (('Zz Salim', date(2026, 12, 20)), ('Zz Ramu', date(2026, 12, 12)), ('Zz Gaya', date(2026, 12, 5))) for _ in (1, 2)]
SLOW = [0.0]
as_it_is = app.wsgi_app


def slow_line(environ, start):
    if environ['REQUEST_METHOD'] == 'POST':
        time.sleep(SLOW[0])
    return as_it_is(environ, start)


app.wsgi_app = slow_line
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('UX_CHROME') or None, args=['--no-sandbox'])
    ctx = browser.new_context(viewport={'width': 360, 'height': 640}, is_mobile=True, has_touch=True, service_workers='block')
    ctx.set_default_timeout(8000)
    tab = ctx.new_page()
    broken, asked, yes = [], [], [False]
    tab.on('pageerror', lambda e: broken.append(str(e)[:200]))
    tab.on('dialog', lambda d: (asked.append(d.message), d.accept() if yes[0] else d.dismiss()))

    def until(found, seconds=8):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if found():
                    return True
            except Exception:
                pass                # between two screens
            tab.wait_for_timeout(50)
        return False

    names = lambda: tab.locator('[data-twice] h2').all_inner_texts()
    tab.goto(BASE + '/login')
    tab.fill('#signin-form [name=username]', OWNER)
    tab.fill('#signin-form [name=password]', PASSWORD)
    tab.tap('#signin-form button[type=submit]')
    tab.wait_for_url(lambda u: '/login' not in u)
    tab.goto(BASE + '/notifications')
    tab.locator('[data-written-before] a').tap()
    check('from the bell to the screen', (until(lambda: len(names()) == 3), tab.url), (True, BASE + PAGE))
    ctx.set_offline(True)
    tab.locator('[data-twice] button[value=one]').nth(1).tap()
    tab.wait_for_timeout(500)
    check('with no internet nothing is answered, and it says so', (len(active()), names()[1], 'This was not saved' in ' '.join(tab.locator('.sync-toast').all_inner_texts())), (6, 'Zz Ramu', True))
    ctx.set_offline(False)
    SLOW[0] = 0.8
    button = tab.locator('[data-twice] button[value=one]').nth(1)
    button.scroll_into_view_if_needed()
    spot = button.bounding_box()
    for _ in range(3):              # an impatient thumb
        tab.touchscreen.tap(spot['x'] + 80, spot['y'] + 20)
        tab.wait_for_timeout(120)
    check('pressed three times, one goes, and the next one is not answered by it', (until(lambda: names() == ['Zz Salim', 'Zz Gaya']), len(active())), (True, 5))
    tab.wait_for_timeout(1200)
    check('  and that is all', (names(), active()), (['Zz Salim', 'Zz Gaya'], [ids[n] for n in (0, 1, 2, 4, 5)]))
    SLOW[0] = 0.0
    tab.locator('[data-twice] button[value=right]').first.tap()
    check('both are right, pressed: it goes, and nothing is cancelled', (until(lambda: names() == ['Zz Gaya']), len(active())), (True, 5))
    more = [put(name='Zz Salim', amount=sum_, day=date(2026, 12, 21)) for sum_ in (40, 40, 60, 60)]
    tab.goto(BASE + PAGE)
    tab.get_by_role('button', name='All 3 are right').tap()
    tab.wait_for_timeout(400)
    check('all of them: it asks first, and a no is a no', (asked, len(names())), (['Leave all 3 as they are? You will not be asked about them again.'], 3))
    yes[0] = True
    tab.get_by_role('button', name='All 3 are right').tap()
    check('  yes: back behind the bell, where it is asked no more', (until(lambda: tab.url == BASE + '/notifications'), tab.locator('[data-written-before]').count(), len(active())), (True, 0, 9))
    check('no script broke', broken, [])
    browser.close()

print()
print('ALL GOOD' if not fails else 'FAILED: ' + '; '.join(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
