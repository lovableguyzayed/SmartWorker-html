"""A man is sent home by "Gone home", and by nothing else.

Pressing "present" a second time used to write the time he left. Ten minutes
after coming, that is half a day's pay. The same press could come from a finger
that bounced, from an ID typed twice, or from "All present" at five o'clock,
which also wrote five o'clock as the time everybody had come.

On a database of its own, made here and thrown away: first the rules, then the
screens in a browser, with a signal and without.
"""
import os
import sys
import tempfile
import threading
from datetime import datetime, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

import logging

import main  # noqa: F401
import bulk  # noqa: F401
import models as m
import routes as R
from app import app, db
from timeutil import now_ist, today_ist
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

logging.disable(logging.ERROR)
app.config['WTF_CSRF_ENABLED'] = False
EXE = os.environ.get('UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
OWNER, MUNSHI, MUKADAM = '9811100901', '9811100902', '9811100903'
TODAY = today_ist()
# A shift that has just begun, whenever this runs: a mark is then the time it is made.
SHIFT = (now_ist() - timedelta(minutes=10)).replace(second=0, microsecond=0)
DAY = TODAY.isoformat()
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-62s %s' % (label, repr(got)[:28]))
    else:
        fails.append(label)
        print('  FAIL %-62s got=%r want=%r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    site = m.Site(account_id=ACC, name='Zz Khadan')
    db.session.add(site)
    db.session.flush()
    IDS = {}
    for name in ('Ek', 'Do', 'Teen', 'Chaar', 'Mukadam'):
        w = m.Worker(account_id=ACC, worker_id='ZZ' + name.upper(), full_name='Zz ' + name,
                     phone='9811100903' if name == 'Mukadam' else '9811100999', position='x',
                     department='x', employee_type='Daily Wage', pay_type='daily', daily_rate=700,
                     half_day_rate=350, join_date=TODAY - timedelta(days=5), status='active',
                     start_time=SHIFT.time(), end_time=(SHIFT + timedelta(hours=8)).time(),
                     late_grace_minutes=1500,
                     overtime_enabled=True, overtime_rate=60)
        db.session.add(w)
        db.session.flush()
        IDS[name] = w.id
        db.session.add(m.ProjectAssignment(account_id=ACC, worker_id=w.id, site_id=site.id,
                                           start_date=TODAY - timedelta(days=5)))
    munshi = m.User(username='zzmunshi', email='mu@x.test', phone=MUNSHI, full_name='Zz Munshi',
                    role='attendance', account_id=ACC, assigned_site_ids=str(site.id))
    mukadam = m.User(username=MUKADAM, email='mk@x.test', phone=MUKADAM, full_name='Zz Mukadam',
                     role='worker', account_id=ACC, worker_id=IDS['Mukadam'],
                     can_mark_attendance=True,
                     assigned_worker_ids='%d,%d' % (IDS['Teen'], IDS['Chaar']))
    for u in (munshi, mukadam):
        u.set_password('malik12345')
        db.session.add(u)
    db.session.commit()


def day(name):
    """(status, has he come, has he left, his pay for the day)"""
    with app.test_request_context('/'):
        R.g.account_id = ACC
        r = m.AttendanceRecord.query.filter_by(worker_id=IDS[name], date=TODAY).first()
        if not r:
            return None
        pay = R.calculate_daily_wage_for_record(db.session.get(m.Worker, IDS[name]), r)[0]
        return r.status, bool(r.check_in_time), bool(r.check_out_time), pay


def set_day(name, status='present', came=None, left=None):
    with app.app_context():
        m.AttendanceRecord.query.filter_by(worker_id=IDS[name], date=TODAY).delete()
        if status:
            at = lambda t: t and datetime.combine(TODAY, t)
            db.session.add(m.AttendanceRecord(account_id=ACC, worker_id=IDS[name], date=TODAY,
                                              status=status, check_in_time=at(came),
                                              check_out_time=at(left)))
        db.session.commit()


def times(name):
    with app.app_context():
        r = m.AttendanceRecord.query.filter_by(worker_id=IDS[name], date=TODAY).first()
        return tuple(t and t.strftime('%H:%M') for t in (r.check_in_time, r.check_out_time))


def signed_in(who):
    c = app.test_client()
    c.post('/login', data={'username': who, 'password': 'malik12345'})
    with c.session_transaction() as s:
        s['lang'] = 'en'
    return c


def mark(c, name, status):
    a = c.post('/api/mark_attendance', data={'worker_id': IDS[name], 'date': DAY,
                                             'status': status}).get_json()
    return a['messages'][0]['text'] if a['messages'] else '', a


owner, munshi, mukadam = signed_in(OWNER), signed_in(MUNSHI), signed_in(MUKADAM)

for who, c in (('the owner', owner), ('the munshi', munshi)):
    print('Marked twice by ' + who)
    set_day('Ek', None)
    check('came', mark(c, 'Ek', 'present')[1]['row']['open'], True)
    said, a = mark(c, 'Ek', 'present')
    check('again: he is still here, on a full day', day('Ek'), ('present', True, False, 700.0))
    check('  and it says so', 'already marked. Nothing was changed' in said, True)
    said, a = mark(c, 'Ek', 'gone')
    check('gone home: written', day('Ek')[:3], ('present', True, True))
    check('  and the button goes', a['row']['open'], False)
    was = times('Ek')
    check('gone home again: nothing', 'has already gone home' in mark(c, 'Ek', 'gone')[0], True)
    check('present after that: he is not called back',
          'Nothing was changed' in mark(c, 'Ek', 'present')[0], True)
    check('  the times are as they were', times('Ek'), was)

print('Not somebody who never came')
set_day('Ek', None)
said, a = mark(owner, 'Ek', 'gone')
check('no mark that day: refused', [a['success'], day('Ek')], [False, None])
check('  with the reason', 'is not marked present that day' in said, True)
set_day('Ek', 'absent')
check('absent: refused', [mark(owner, 'Ek', 'gone')[1]['success'], day('Ek')[0]], [False, 'absent'])

print('A real change is still a change')
set_day('Ek', 'present', time(0, 10))
mark(munshi, 'Ek', 'late')
check('the munshi cannot turn present into late', day('Ek')[0], 'present')
mark(owner, 'Ek', 'late')
check('the owner can, and the man stays', day('Ek')[:3], ('late', True, False))
check('  with the time he came', times('Ek')[0], '00:10')
mark(owner, 'Ek', 'absent')
check('the owner can mark him absent', day('Ek')[:3], ('absent', False, False))
mark(owner, 'Ek', 'present')
check('and present again', day('Ek')[:3], ('present', True, False))

print('What it comes to')
now = (now_ist() - timedelta(minutes=30)).time()
if now < time(23, 0):
    set_day('Ek', 'present', now)
    check('half an hour: half a day, and it says so',
          ['Half-day rate will apply' in mark(owner, 'Ek', 'gone')[0], day('Ek')[3]], [True, 350.0])

print('Everybody at once')
set_day('Ek', 'present', time(0, 10))
set_day('Do', 'late', time(0, 20), time(0, 40))
set_day('Teen', None)
set_day('Chaar', 'absent')
owner.post('/api/attendance/bulk', data={'date': DAY, 'action': 'present', 'bulk_action': 'true',
                                         'status': 'present'})
check('"All present": the one here keeps his time', times('Ek'), ('00:10', None))
check('  the one who came late and left, his', [day('Do')[0], times('Do')], ['late', ('00:20', '00:40')])
check('  the unmarked is marked, and who was marked absent stays absent', [day('Teen')[:3], day('Chaar')[:3]],
      [('present', True, False), ('absent', False, False)])
owner.post('/api/bulk/attendance', data={'date': DAY, 'action': 'present', 'ids': [IDS['Do']]})
check('chosen from the list: his times stay too', times('Do'), ('00:20', '00:40'))

print('The mukadam')
set_day('Teen', None)


def team(name, status):
    return mukadam.post('/me/team/mark', data={'worker_id': IDS[name], 'status': status, 'date': DAY},
                        follow_redirects=True).get_data(as_text=True)


team('Teen', 'present')
check('twice present: said, not done',
      ['Nothing was changed' in team('Teen', 'present'), day('Teen')[:3]],
      [True, ('present', True, False)])
set_day('Teen', 'present', time(0, 0))
long_ago = now_ist().time() > time(8, 5)
team('Teen', 'gone')
check('gone home', day('Teen')[:3], ('present', True, True))
if long_ago:
    with app.app_context():
        r = m.AttendanceRecord.query.filter_by(worker_id=IDS['Teen'], date=TODAY).first()
        check('  with his overtime, which was lost before', r.overtime_minutes > 0, True)
check('not for a man off his list', [team('Ek', 'gone') and day('Ek')[2]], [False])

print('On the screens')
app.config['WTF_CSRF_ENABLED'] = True
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://127.0.0.1:%d' % server.server_port


def until(page, script, arg=None, seconds=10):
    for _ in range(seconds * 10):
        if page.evaluate(script, arg):
            return True
        page.wait_for_timeout(100)
    return False


SHOWN = """id => { const e = document.querySelector('[data-gone="' + id + '"]');
                   return !!e && getComputedStyle(e).display !== 'none'; }"""
QUEUED = 'async n => (await getQueuedItems()).length === n'

def press(page, selector):
    """Press it in the middle of the screen. While the ID box is being typed in
    the bottom bar is hidden, and the press that leaves the box brings it back.
    A mouse button let go over the bar was then no press on the button beside
    it. A finger's is (measured, held for 150 ms), but this test has a mouse."""
    page.evaluate("s => document.querySelector(s).scrollIntoView({block: 'center'})", selector)
    page.wait_for_timeout(500)
    page.click(selector)


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=EXE)

    def screen(who, path):
        ctx = browser.new_context(viewport={'width': 360, 'height': 740}, has_touch=True)
        page = ctx.new_page()
        asked = []
        page.answer = True

        def dialog(d):
            asked.append(d.message)
            d.accept() if page.answer else d.dismiss()

        page.on('dialog', dialog)
        page.goto(B + '/login')
        page.fill('[name=username]', who)
        page.fill('[name=password]', 'malik12345')
        page.keyboard.press('Enter')
        page.wait_for_url(lambda u: '/login' not in u)
        page.goto(B + path)
        page.wait_for_timeout(800)
        return ctx, page, asked

    for name in ('Ek', 'Do', 'Teen', 'Chaar'):
        set_day(name, None)
    ctx, page, asked = screen(OWNER, '/attendance')
    ek = '.ep-row[data-worker="%d"] ' % IDS['Ek']
    check('nobody marked: no button', page.evaluate(SHOWN, IDS['Ek']), False)
    press(page, ek + '[data-status=present]')
    check('present: the button comes', until(page, SHOWN, IDS['Ek']), True)
    press(page, ek + '[data-status=present]')
    page.wait_for_timeout(700)
    check('pressed again: he is still here', day('Ek')[:3], ('present', True, False))
    page.answer = False
    press(page, ek + '.ep-gone')
    page.wait_for_timeout(500)
    check('it asks, with his name', len(asked) == 1 and 'Zz Ek' in asked[0], True)
    check('"no" is no', day('Ek')[2], False)
    page.answer = True
    press(page, ek + '.ep-gone')
    check('"yes": the button goes', until(page, 'id => !(%s)(id)' % SHOWN, IDS['Ek']), True)
    check('  and he has gone', day('Ek')[:3], ('present', True, True))
    press(page, ek.strip() + ' [data-status=present]')
    page.wait_for_timeout(600)
    check('present after that changes nothing', day('Ek')[:3], ('present', True, True))
    box = page.evaluate("""s => { const e = document.querySelector(s); e.classList.remove('hidden');
        const r = e.getBoundingClientRect(); e.classList.add('hidden'); return r.height; }""", ek + '.ep-gone')
    check('big enough for a thumb', box >= 44, True)
    check('nothing runs off the side', page.evaluate('document.documentElement.scrollWidth'), 360)

    for answer, left in ((False, False), (True, True)):
        page.answer = answer
        for _ in range(1 if answer else 2):
            page.fill('#ep-quick-id', 'ZZDO')
            page.click('#ep-quick-btn')
            page.wait_for_timeout(900)
        check('an ID typed twice asks: %s' % ('yes' if answer else 'no'),
              day('Do')[:3], ('present', True, left))

    print('Without a signal')
    page.answer = True
    ctx.set_offline(True)
    chaar = '.ep-row[data-worker="%d"] ' % IDS['Chaar']
    press(page, chaar + '[data-status=present]')
    check('marked on the phone: the button comes', until(page, SHOWN, IDS['Chaar']), True)
    press(page, chaar + '.ep-gone')
    check('gone home: kept, and the button goes',
          until(page, QUEUED, 2) and until(page, 'id => !(%s)(id)' % SHOWN, IDS['Chaar']), True)
    page.evaluate('() => showEntries()')
    page.wait_for_timeout(400)
    check('the list calls it by its name', 'Gone home' in page.inner_text('#entries-modal')
          or 'घर गया' in page.inner_text('#entries-modal'), True)
    ctx.set_offline(False)
    check('with a signal both go', until(page, QUEUED, 0, 15), True)
    check('  in order', day('Chaar')[:3], ('present', True, True))
    page.evaluate("() => { document.getElementById('entries-modal').classList.add('hidden'); }")

    page.goto(B + '/account/delete')
    page.wait_for_timeout(500)
    ctx.set_offline(True)
    page.fill('#del-number', '1234')
    page.fill('#del-password', 'malik12345')
    page.click('main form button[type=submit]')
    page.wait_for_timeout(700)
    check('a form with a password is not kept on the phone', page.evaluate(QUEUED, 0), True)
    ctx.set_offline(False)
    ctx.close()

    ctx, page, asked = screen(MUKADAM, '/me/team')
    set_day('Teen', None)
    page.goto(B + '/me/team')
    card = 'section[data-worker-name="Zz Teen"] '
    check('the mukadam: no button yet', page.evaluate(SHOWN, IDS['Teen']), False)
    ctx.set_offline(True)
    press(page, card + 'form:has([value=present]) button')
    check('  marked with no signal: the button comes', until(page, SHOWN, IDS['Teen']), True)
    page.answer = False
    press(page, card + '[data-gone] button')
    page.wait_for_timeout(500)
    check('  "no" keeps nothing', page.evaluate(QUEUED, 1), True)
    page.answer = True
    press(page, card + '[data-gone] button')
    check('  "yes" is kept', until(page, QUEUED, 2), True)
    check('  and the button goes', until(page, 'id => !(%s)(id)' % SHOWN, IDS['Teen']), True)
    ctx.set_offline(False)
    check('  and both go', until(page, QUEUED, 0, 15) and day('Teen')[:3], ('present', True, True))
    if len(sys.argv) > 1:
        set_day('Teen', 'present', time(0, 5))
        page.goto(B + '/me/team')
        page.wait_for_timeout(800)
        page.screenshot(path=sys.argv[1] + 'team.png')
        ctx.close()
        for name in ('Ek', 'Do'):
            set_day(name, 'present', time(0, 5))
        set_day('Chaar', None)
        ctx, page, asked = screen(OWNER, '/attendance')
        page.locator(ek).scroll_into_view_if_needed()
        page.screenshot(path=sys.argv[1] + 'att.png')
    browser.close()
server.shutdown()

print()
if fails:
    print('%d FAILED: %s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
