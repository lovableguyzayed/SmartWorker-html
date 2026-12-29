"""Every word is whole and in its own place, in English as in Hindi.

The app was looked at in Hindi, whose words are short. In English, on the same
360px phone, twenty-eight places were broken, and in Hindi five: "Presen / t"
in a pill, "Holid / ay", the time somebody left lying under the dot of
"Present", "Decemb" and "All work" in the boxes of Transactions, and in a
worker's report the last column, what he is to be paid, off the side of the
screen. A test for sideways scrolling sees none of that.

So each screen is read off the screen itself (cut_words.js): for the owner, the
munshi, a worker, the head of a gang, a business with nobody in it yet, and
nobody signed in; with the boxes that open on a press; in both languages; on a
narrow phone, a usual one and a wide one, and with the phone's letters bigger.

The day is held at the 30th of September, a Wednesday: the longest names a day
and a month have. In May everything would fit.

    python3 tests/test_words_fit.py en+hi all              everything, and what is wrong
    python3 tests/test_words_fit.py en 360x1 /dashboard    one screen in one size

Runs on a database of its own, made here and thrown away.
"""
import os
import sys
import tempfile
import threading
import time as clock
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
sys.path[:0] = [ROOT, HERE]
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import timeutil  # noqa: E402

AHEAD = datetime(2026, 9, 30, 17, 40) - datetime.now()


class Clock(datetime):
    @staticmethod
    def now(tz=None):
        return datetime.now(tz) + AHEAD


timeutil.datetime = Clock

import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import authguard  # noqa: E402
import full_business  # noqa: E402
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
TODAY = timeutil.today_ist()
OWNER, MUNSHI, WORKER, HEAD, NEW = '9811105301', '9811105302', '9811105303', '9811105304', '9811105305'
READ = open(os.path.join(HERE, 'cut_words.js'), encoding='utf-8').read()
KINDS = ('broken', 'out', 'over', 'cut', 'half', 'aside')
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    full_business.make(m, R, db, TODAY, (OWNER, MUNSHI, WORKER, HEAD))
    R.create_owner('Arun Mehta', NEW, 'Himalaya Stone Works', None, full_business.PASSWORD)
    db.session.commit()
I = full_business.months(app, m, TODAY, OWNER)
with app.app_context():
    # A munshi who may add workers, and one of theirs who has no rate yet.
    munshi = m.User.query.filter_by(phone=MUNSHI).first()
    munshi.can_add_workers = True
    new = m.Worker(account_id=munshi.account_id, worker_id='HS098', full_name='Ram Lal', phone='9811105398', overtime_enabled=False, department='Construction', position='Worker',
                   employee_type='Daily Wage', status='active', join_date=TODAY - timedelta(days=3), pay_type='daily', start_time=datetime(2026, 9, 1, 9).time(),
                   end_time=datetime(2026, 9, 1, 18).time(), late_free_minutes=10, created_at=datetime.combine(TODAY - timedelta(days=3), datetime.min.time()))
    db.session.add(new)
    db.session.flush()
    db.session.add(m.WorkerModification(account_id=munshi.account_id, worker_id=new.id, mod_type='added', description='Added by ' + munshi.full_name,
                                        effective_date=new.join_date, created_by=munshi.id))
    # And one who was raised while half a day was not, with a month paid since.
    old = m.Worker(account_id=munshi.account_id, worker_id='HS097', full_name='Raju Lal', phone='9811105397', overtime_enabled=False,
                   department='Construction', position='Worker', employee_type='Daily Wage', status='active', join_date=TODAY - timedelta(days=75),
                   pay_type='daily', daily_rate=1250, half_day_rate=525, created_at=datetime.combine(TODAY - timedelta(days=75), datetime.min.time()))
    db.session.add(old)
    db.session.flush()
    before = TODAY.replace(day=1) - timedelta(days=1)
    db.session.add_all([
        m.WorkerModification(account_id=munshi.account_id, worker_id=old.id, mod_type='salary_change', field_name='Daily Rate', old_value='1050.0',
                             new_value='1250.0', description='Daily Rate changed', effective_date=TODAY - timedelta(days=70)),
        m.PayrollRecord(account_id=munshi.account_id, worker_id=old.id, month=before.month, year=before.year, total_days=30, present_days=20,
                        gross_pay=14000, net_pay=14000, paid_amount=14000, status='paid')])
    db.session.add_all([m.AttendanceRecord(account_id=munshi.account_id, worker_id=old.id, date=TODAY - timedelta(days=n), status='present', leave_type='half')
                        for n in range(1, 65)])
    db.session.commit()
    FRESH = new.id
authguard.reset_for_tests()
server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = 'http://localhost:%d' % server.server_port

PAST = (TODAY - timedelta(days=4)).isoformat()
press = lambda sel, n=0: "() => document.querySelectorAll('%s')[%d].click()" % (sel.replace("'", '"'), n)
several = lambda scope: "() => { window.MultiSelect.enter('%s'); window.MultiSelect.selectAll(); }" % scope
UNFOLD = "() => document.querySelectorAll('details').forEach((d) => { d.open = true; })"
#: Somebody at the gate, who is then paid and asked to say that he has it.
SCANNED = "() => lookupWorker('%s', 'worker_id').then(() => { const b = document.getElementById('result-pay'); if (!b.classList.contains('hidden')) showPaymentAck({ id: 1, amount_text: '₹12,500', label: document.getElementById('pay-type').options[2].text }); })"
SCREENS = {
    None: ['/', '/login', '/register', '/forgot-password', '/reset-password', '/privacy', '/nothing-here'],
    OWNER: ['/dashboard', '/workers', '/add_worker', *['/worker/%d' % I[n] for n in (0, 1, 3, 4, 5, 9)], '/worker/%d/account' % I[0],
            '/worker/%d/report' % I[0], '/worker/%d/report' % I[3], '/worker_attendance/%d' % I[0], '/id_card/%d' % I[0],
            '/edit_worker/%d' % I[0], '/edit_worker/%d' % I[3], '/edit_worker/%d' % I[5], '/edit_worker/%d' % FRESH, '/worker/%d/login/powers' % I[3],
            '/attendance', '/attendance?date=' + PAST, '/scan', '/payroll', '/payroll?month=8&year=2026', '/payroll/preview',
            '/payroll/slip/%d' % I[0], '/payroll/slip/%d' % I[3], '/payroll/slip/%d?month=8&year=2026' % I[0], '/payroll/old-rates',
            '/payroll/half-days', '/payroll/twice', '/dues', '/transactions', '/closures', '/assignments', '/notifications', '/settings', '/settings/absence',
            '/settings/shift', '/settings/restore', '/reminders', '/profile', '/account/delete'],
    MUNSHI: ['/dashboard', '/attendance', '/attendance?search=xyz', '/workers', '/add_worker', '/scan', '/profile', '/worker/%d' % I[0]],
    WORKER: ['/me', '/me/payslip', '/worker/%d/account' % I[0], '/reminders'],
    HEAD: ['/me', '/me/team', '/scan'],
    NEW: ['/dashboard', '/workers', '/attendance', '/payroll', '/payroll/preview', '/dues', '/transactions', '/closures', '/assignments', '/settings'],
}
#: What opens on a press, and on which screen.
OPENS = {OWNER: [
    ('/worker/%d' % I[0], 'the menu of a worker', press('[data-act=showWorkerActionsModal]')),
    ('/worker/%d' % I[0], 'a change of rate or post', press('[data-act=showModifyModal]')),
    ('/worker/%d' % I[0], 'a posting', press('[data-act=showAssignModal]')),
    ('/worker/%d' % FRESH, 'a first rate', press('[data-act=showModifyModal]')),
    ('/edit_worker/%d' % FRESH, 'from which day a first rate counts', "() => { document.querySelector('[name=daily_rate]').value = '600'; document.getElementById('save-worker').click(); }"),
    ('/edit_worker/%d' % I[0], 'from which day a new rate counts', "() => { document.querySelector('[name=daily_rate]').value = '700'; document.getElementById('save-worker').click(); }"),
    ('/worker/%d' % I[3], 'the balance of leave', press('[data-act=showLeaveModal]')),
    ('/worker/%d' % I[3], 'extra leave', "() => { document.querySelector('[data-act=showModifyModal]').click(); const s = document.getElementById('mod-type'); s.value = 'leave_grant'; s.dispatchEvent(new Event('change', { bubbles: true })); }"),
    ('/worker/%d' % I[3], 'what is folded away', UNFOLD),
    ('/attendance', 'what is folded away', UNFOLD),
    ('/payroll/preview', 'what is folded away', UNFOLD),
    ('/scan', 'somebody scanned', SCANNED % 'HS004'),
    ('/attendance', 'other hours', press('[data-act=openAdjustModal]')),
    ('/attendance?date=' + PAST, 'money on a day', press('[data-act=dvAddTxn]')),
    ('/attendance?date=' + PAST, 'a closed day', press('[data-act=dvAddClosure]')),
    ('/workers', 'money for one of them', press('[data-act=quickMoney]', 7)),
    ('/workers', 'wages for one of them', "() => { document.querySelectorAll('[data-act=quickMoney]')[7].click(); document.querySelector('[data-kind=wage_payment]').click(); document.querySelector('[data-sum=\"2000\"]').click(); }"),
    ('/transactions', 'a new entry of money', press('[data-act=openTxnModal]')),
    ('/transactions', 'an entry being changed', press('[data-act=editTxn]')),
    ('/payroll?month=8&year=2026', 'a part payment', press('[data-act=openSettleModal]')),
    ('/assignments', 'the posting of one', press('[data-act=openAssignModal]')),
    ('/profile', 'own details', press('[data-act=showEditModal]')),
    ('/profile', 'a new password', press('[data-act=showPasswordModal]')),
    ('/profile', 'the recovery code', press('[data-act=showRecoveryModal]')),
    ('/id_card/%d' % I[0], 'the card to be saved', press('[data-act=showDownloadModal]')),
    ('/worker_attendance/%d' % I[0], 'the figures of a month', press('[data-act=showStatsModal]')),
    *[('/settings', 'settings, part %d' % n, press('[data-act=showSection]', n)) for n in range(1, 7)],
    *[('/settings', 'settings, %s being changed' % what, press('[data-act=%s]' % act)) for what, act in (('a site', 'editSite'), ('a project', 'editProject'), ('a user', 'editAttendanceUser'))],
    ('/closures', 'closed at one site', "() => { const s = document.getElementById('closure-scope'); s.value = 'site'; toggleScopeFields(); }"),
    ('/closures', 'closed for one project', "() => { const s = document.getElementById('closure-scope'); s.value = 'project'; toggleScopeFields(); }"),
    *[(path, 'several chosen', several(scope)) for path, scope in (('/workers', 'workers'), ('/attendance', 'attendance'), ('/transactions', 'transactions'),
        ('/payroll?month=8&year=2026', 'payroll'), ('/closures', 'closures'), ('/assignments', 'assignments'), ('/notifications', 'notifications'))],
    ('/add_worker', 'the whole form, paid by the month', """() => { document.querySelectorAll('details').forEach((d) => { d.open = true; });
        const s = document.querySelector('[name=pay_type]'); s.value = 'monthly'; s.dispatchEvent(new Event('change', { bubbles: true })); }"""),
], MUNSHI: [('/scan', 'somebody scanned', SCANNED % 'HS004'), ('/attendance', 'what is folded away', UNFOLD)],
    HEAD: [('/me/team', 'money from the head of a gang', UNFOLD), ('/scan', 'somebody scanned', SCANNED % 'HS002')]}

#: Letters as big as the phone's owner wants them. Android enlarges the letters and leaves the boxes.
BIGGER = """(k) => { const still = new CSSStyleSheet(); still.replaceSync('* { transition: none !important; }'); document.adoptedStyleSheets = [...document.adoptedStyleSheets, still];
    const all = [...document.querySelectorAll('body, body *')].map((e) => [e, getComputedStyle(e)]).map(([e, s]) => [e, parseFloat(s.fontSize), parseFloat(s.lineHeight)]);
    for (const [e, size, line] of all) { e.style.setProperty('font-size', size * k + 'px', 'important'); if (line) e.style.setProperty('line-height', line * k + 'px', 'important'); } }"""
SIZES = ((360, 1), (320, 1), (393, 1))


def open_phone(browser, who, lang):
    tab = browser.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True, service_workers='block').new_page()
    tab.on('dialog', lambda d: d.accept())
    tab.goto(BASE + '/login')
    tab.request.post(BASE + '/language/' + lang, form={'csrf_token': tab.evaluate("document.querySelector('meta[name=csrf-token]').content")})
    if who:
        tab.goto(BASE + '/login')
        tab.fill('[name=username]', who)
        tab.fill('[name=password]', full_business.PASSWORD)
        tab.keyboard.press('Enter')
        tab.wait_for_url(lambda u: '/login' not in u)
    return tab


def read(tab, found, lang, where, sizes=SIZES, big=(360, 1.3)):
    for width, letters in sizes:
        tab.set_viewport_size({'width': width, 'height': 740})
        tab.wait_for_timeout(60)
        for kind, items in tab.evaluate(READ, full_business.TYPED).items():
            found.setdefault((lang, width, letters), {}).setdefault(kind, []).extend('%s: %s' % (where, x) for x in items)
    if big:
        tab.set_viewport_size({'width': big[0], 'height': 740})
        tab.evaluate(BIGGER, big[1])
        tab.wait_for_timeout(60)
        for kind, items in tab.evaluate(READ, full_business.TYPED).items():
            found.setdefault((lang,) + big, {}).setdefault(kind, []).extend('%s: %s' % (where, x) for x in items)
    tab.set_viewport_size({'width': 360, 'height': 740})


OPENED = {}


def look(lang, found, only=None):
    opened, started = 0, clock.time()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get('UX_CHROME') or None)
        for who in SCREENS:
            tab = open_phone(browser, who, lang)
            for path in SCREENS[who]:
                if only and path != only:
                    continue
                tab.goto(BASE + path)
                tab.wait_for_timeout(80)
                read(tab, found, lang, path)
                opened += 1
            for path, name, act in OPENS.get(who, []):
                if only and path != only:
                    continue
                tab.goto(BASE + path)
                tab.wait_for_timeout(120)
                try:
                    tab.evaluate(act)
                except Exception as why:
                    print('  %s %s: %s did not open: %s' % (lang, path, name, str(why)[:120]))
                    continue
                tab.wait_for_timeout(250)
                read(tab, found, lang, '%s, %s' % (path, name))
                opened += 1
            tab.context.close()
        browser.close()
    OPENED[lang] = opened
    print('  %s: looked at %d screens in %.0f s' % (lang, opened, clock.time() - started))


def look_both(langs, only=None):
    """The two languages at the same time, each with a browser of its own."""
    found = {}
    hands = [threading.Thread(target=look, args=(lang, found, only)) for lang in langs]
    for hand in hands:
        hand.start()
    for hand in hands:
        hand.join()
    return found


if len(sys.argv) > 1:                                       # looking at one thing by hand
    got = look_both(sys.argv[1].split('+'), sys.argv[3] if len(sys.argv) > 3 else None)
    for size in sorted(got):
        if len(sys.argv) > 2 and sys.argv[2] not in ('%d' % size[1], '%dx%s' % size[1:], 'all'):
            continue
        for kind in KINDS:
            for item in got[size].get(kind, []):
                print('  %s %dx%s %-6s %s' % (*size, kind, item[:230]))
    sys.exit()

print('== every word whole and in its place ==')
got = look_both(['en', 'hi'])
ALL = sum(len(SCREENS[who]) + len(OPENS.get(who, [])) for who in SCREENS)
check('all %d of them, in both languages, in four sizes' % ALL, [OPENED, sorted(got)],
      [{'en': ALL, 'hi': ALL}, [(lang, *size) for lang in ('en', 'hi') for size in ((320, 1), (360, 1), (360, 1.3), (393, 1))]])
for size in sorted(got):
    for kind in KINDS:
        check('%s, %dpx, letters x%s: nothing %s' % (*size, kind), [x[:200] for x in got[size].get(kind, [])], [])

print('\n%d failed' % len(fails) if fails else '\nAll good')
sys.exit(1 if fails else 0)
