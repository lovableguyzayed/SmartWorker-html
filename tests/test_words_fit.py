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

Names were let off, since one may be wider than any column. They need not be on
the three screens where a name and a sum stand on one card: "Dharmendr / a
Singh" on Assignments, and with bigger letters "Rames / h". There a name is
whole too, and so is a sum of a lakh and more: 1,52,250 stood out of its box on
Payroll, and what was to be paid lay under the button beside it. Nor on Home
where the letters are big for the phone; with the usual ones it stays as its
owner knows it, and there "Venkateshwara" has no room on a phone of 360. And the
end of a name like गुड्डू, which hangs lower than any Latin letter, is not cut off.

The day is held at the 30th of September, a Wednesday: the longest names a day
and a month have. In May everything would fit.

    python3 tests/test_words_fit.py en+hi all              everything, and what is wrong
    python3 tests/test_words_fit.py en 360x1 /dashboard    one screen in one size

Runs on a database of its own, made here and thrown away.
"""
import base64
import io
import os
import re
import sys
import tempfile
import threading
import time as clock
from concurrent.futures import ThreadPoolExecutor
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
from PIL import Image, ImageChops  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

logging.disable(logging.CRITICAL)
TODAY = timeutil.today_ist()
OWNER, MUNSHI, WORKER, HEAD, NEW = '9811105301', '9811105302', '9811105303', '9811105304', '9811105305'
READ = open(os.path.join(HERE, 'cut_words.js'), encoding='utf-8').read()
KINDS = ('broken', 'out', 'over', 'under', 'cut', 'half', 'aside')
#: Two on big pay whose last month is saved. The first has had a part of it.
BIG = (('Raghuvendra Pratap', 152250, 60000), ('Dharmendra Singh', 100000, None))
NAMES = {w for person in full_business.PEOPLE + list(BIG) for w in person[0].split()}
TYPED = sorted(NAMES | set(full_business.TYPED))
#: The screens where names are not let off.
NAMES_WHOLE = ('/assignments', '/payroll', '/transactions')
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
    for n, (name, pay, had) in enumerate(BIG):
        one = m.Worker(account_id=munshi.account_id, worker_id='HS09%d' % (n + 5), full_name=name, phone='981110539%d' % (n + 5), overtime_enabled=False,
                       department='Construction', position='Worker', employee_type='Full Time', status='active', join_date=TODAY - timedelta(days=75),
                       pay_type='monthly', monthly_salary=pay, created_at=datetime.combine(TODAY - timedelta(days=75), datetime.min.time()))
        db.session.add(one)
        db.session.flush()
        db.session.add_all([m.AttendanceRecord(account_id=munshi.account_id, worker_id=one.id, date=TODAY - timedelta(days=d), status='present') for d in range(1, 65)])
        db.session.add_all([
            m.PayrollRecord(account_id=munshi.account_id, worker_id=one.id, month=before.month, year=before.year, total_days=before.day, present_days=before.day,
                            gross_pay=pay, net_pay=pay, paid_amount=had, status='partial' if had else 'pending'),
            m.WorkerTransaction(account_id=munshi.account_id, worker_id=one.id, txn_type='advance', amount=pay / 2, date=TODAY - timedelta(days=2)),
            m.ProjectAssignment(account_id=munshi.account_id, worker_id=one.id, start_date=TODAY - timedelta(days=9),
                                site_id=m.Site.query.filter_by(account_id=munshi.account_id).first().id)])
    # Two in one job, long past its last day and called finished with no day written. One of them has left, so there is a question on the last of a month too.
    wall = m.Project(account_id=munshi.account_id, name='Retaining Wall and Loading Platform', status='completed', deadline=TODAY - timedelta(days=60), penalty_type='fixed', penalty_value=1250)
    db.session.add(wall)
    db.session.flush()
    for n, name in enumerate(('Mohammad Imran Ansari', 'Gurpreet Singh')):
        one = m.Worker(account_id=munshi.account_id, worker_id='HS08%d' % n, full_name=name, phone='981110538%d' % n, overtime_enabled=False, department='Construction',
                       position='Mason', employee_type='Contract', status='active' if n else 'inactive', left_on=None if n else TODAY - timedelta(days=20),
                       join_date=TODAY - timedelta(days=75), pay_type='project', project_rate=385000,
                       created_at=datetime.combine(TODAY - timedelta(days=75), datetime.min.time()))
        db.session.add(one)
        db.session.flush()
        db.session.add(m.ProjectAssignment(account_id=munshi.account_id, worker_id=one.id, project_id=wall.id, start_date=TODAY - timedelta(days=75)))
        LATE = one.id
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
            '/payroll/half-days', '/payroll/late-jobs', '/payroll/slip/%d' % LATE, '/payroll/twice', '/dues', '/transactions', '/transactions/twice', '/closures', '/assignments', '/notifications', '/settings', '/settings/absence', '/settings/round', '/settings/late-fine', '/settings/departments',
            '/settings/shift', '/settings/restore', '/reminders', '/profile', '/account/delete'],
    MUNSHI: ['/dashboard', '/attendance', '/attendance?search=xyz', '/workers', '/add_worker', '/scan', '/profile', '/worker/%d' % I[0]],
    WORKER: ['/me', '/me/payslip', '/worker/%d/account' % I[0], '/reminders'],
    HEAD: ['/me', '/me/team', '/scan'],
    NEW: ['/dashboard', '/workers', '/attendance', '/payroll', '/payroll/preview', '/dues', '/transactions', '/closures', '/assignments', '/settings', '/settings/departments',
          '/settings/departments/first'],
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
    ('/add_worker', 'a department written there', press('[data-act=writeDepartment]')),
    ('/add_worker', 'the whole form, paid by the month', """() => { document.querySelectorAll('details').forEach((d) => { d.open = true; });
        const s = document.querySelector('[name=pay_type]'); s.value = 'monthly'; s.dispatchEvent(new Event('change', { bubbles: true })); }"""),
], MUNSHI: [('/scan', 'somebody scanned', SCANNED % 'HS004'), ('/attendance', 'what is folded away', UNFOLD)],
    HEAD: [('/me/team', 'money from the head of a gang', UNFOLD), ('/scan', 'somebody scanned', SCANNED % 'HS002')],
    NEW: [('/settings/departments/first', 'names pressed, and one more', """() => { document.querySelectorAll('#picks input').forEach((one) => { one.checked = true; });
        document.getElementById('one-more').value = 'Weighbridge and transport office'; pickOneMore(); }""")]}

#: Letters as big as the phone's owner wants them. Android enlarges the letters and leaves the boxes.
#: Home's list looks at them and lies otherwise a moment later (dashboard.html): that is waited for.
BIGGER = """(k) => { const still = new CSSStyleSheet(); still.replaceSync('* { transition: none !important; }'); document.adoptedStyleSheets = [...document.adoptedStyleSheets, still];
    const all = [...document.querySelectorAll('body, body *')].map((e) => [e, getComputedStyle(e)]).map(([e, s]) => [e, parseFloat(s.fontSize), parseFloat(s.lineHeight)]);
    for (const [e, size, line] of all) { e.style.setProperty('font-size', size * k + 'px', 'important'); if (line) e.style.setProperty('line-height', line * k + 'px', 'important'); }
    return new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(done)))); }"""
SIZES = ((360, 1), (320, 1), (393, 1))


def open_phone(browser, who, lang, fine=1):
    tab = browser.new_context(viewport={'width': 360, 'height': 740}, device_scale_factor=fine, is_mobile=True, has_touch=True, service_workers='block').new_page()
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
    path = re.split('[?,]', where)[0]

    def note(size):
        names_too = path in NAMES_WHOLE or (path == '/dashboard' and size != (360, 1))
        typed = [w for w in TYPED if not (names_too and w in NAMES)]
        for kind, items in tab.evaluate(READ, typed).items():
            # A list box shows one line, and a name in it may be longer than that.
            items = [x for x in items if kind != 'cut' or not NAMES & set(re.split(r'\W+', x))]
            found.setdefault((lang,) + size, {}).setdefault(kind, []).extend('%s: %s' % (where, x) for x in items)

    for width, letters in sizes:
        tab.set_viewport_size({'width': width, 'height': 740})
        tab.wait_for_timeout(60)
        note((width, letters))
    if big:
        tab.set_viewport_size({'width': big[0], 'height': 740})
        tab.evaluate(BIGGER, big[1])
        tab.wait_for_timeout(60)
        note(big)
    tab.set_viewport_size({'width': 360, 'height': 740})


#: Names whose end hangs lower than any other, and one that asks for more lines than a name may have.
LOW = ['गुड्डू', 'बिट्टू', 'लट्टू']
LONG = 'चौधरी श्रीं ' * 9
#: They are written with the letters an Android phone has (Noto Sans Devanagari, a
#: few glyphs of it, under the SIL Open Font License), and with this machine's own.
LETTERS = base64.b64encode(open(os.path.join(HERE, 'phone-letters.woff2'), 'rb').read()).decode()
NAMED = """async ([names, letters, show]) => {
    if (letters) { const f = new FontFace('Noto Sans Devanagari', Uint8Array.from(atob(letters), (c) => c.charCodeAt(0))); document.fonts.add(await f.load()); }
    const rule = new CSSStyleSheet(), rest = [];
    rule.replaceSync('* { transition: none !important; animation: none !important; content-visibility: visible !important; } ::highlight(rest) { color: #f0f; }' + (show ? '.name-wrap { overflow: ' + show + ' !important; }' : ''));
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, rule];
    const all = [...document.querySelectorAll('.name-wrap')].filter((e) => e.offsetHeight);
    if (names) all.forEach((e, n) => { e.textContent = names[n % names.length]; });
    for (const e of names ? all : []) {                      // what begins on a line too many is pink; red is somebody absent
        const most = getComputedStyle(e).webkitLineClamp, line = parseFloat(getComputedStyle(e).lineHeight), top = e.getBoundingClientRect().top + parseFloat(getComputedStyle(e).borderTopWidth), t = e.firstChild, r = document.createRange();
        for (let i = 0; i < t.length; i++) { r.setStart(t, i); r.setEnd(t, i + 1); if (r.getBoundingClientRect().top > top + (most - 0.5) * line) { r.setEnd(t, t.length); rest.push(r); break; } }
    }
    CSS.highlights.set('rest', new Highlight(...rest));
    if (names) all[0]?.scrollIntoView({ block: 'center' });
    return all.map((e) => e.getBoundingClientRect()).filter((q) => q.top > 90 && q.bottom < innerHeight - 90).map((q) => [q.left, q.top, q.right, q.bottom]); }"""


def feet(letters, screens=('/dashboard', '/payroll', '/assignments', '/transactions')):
    """({screen: names looked at}, {screen: px of a name hidden at its foot}, {screen: a line too many that shows}), from pictures."""
    looked, hidden, third, k = {}, {}, {}, 3
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get('UX_CHROME') or None)
        tab = open_phone(browser, OWNER, 'hi', k)
        tab.set_viewport_size({'width': 360, 'height': 1200})
        photo = lambda: Image.open(io.BytesIO(tab.screenshot())).convert('RGB')
        cut = lambda picture, at, above, below: [picture.crop((int(left * k), int(top * k) - above, int(right * k), int(bottom * k) + below)) for left, top, right, bottom in at]
        for path in screens:
            for size in (1, 1.3):
                tab.goto(BASE + path)
                tab.wait_for_timeout(120)
                if size != 1:
                    tab.evaluate(BIGGER, size)
                at, as_is = tab.evaluate(NAMED, [LOW, letters, '']), photo()
                looked[path] = looked.get(path, 0) + len(at)
                tab.evaluate(NAMED, [None, None, 'visible'])
                gone = [x.getbbox() for x in cut(ImageChops.difference(as_is, photo()).convert('L').point(lambda v: 255 if v > 70 else 0), at, 9, 24)]
                hidden[path] = max([hidden.get(path, 0)] + [round((x[3] - x[1]) / k, 1) for x in gone if x])
                tab.goto(BASE + path)
                tab.wait_for_timeout(120)
                if size != 1:
                    tab.evaluate(BIGGER, size)
                at, long = tab.evaluate(NAMED, [[LONG], letters, '']), photo()
                third[path] = third.get(path, 0) + sum(n for x in cut(long, at, 0, 15) for n, (r, g, b) in x.getcolors(1 << 20) if r > 150 and g < 120 and b > 150)
        browser.close()
    return looked, hidden, third


#: What stands beside a name, or under it: at the right edge of its card and not out of
#: it, two buttons as high as each other, and the figures of a month in one row.
SHAPE = """() => { const bad = [], at = (e) => e.getBoundingClientRect(), said = (e) => e.textContent.trim().replace(/\\s+/g, ' ').slice(0, 30), all = (sel, of) => [...(of || document).querySelectorAll(sel)].filter((e) => e.offsetHeight);
    const lines = all('.who-line'), under = { under: 0, beside: 0 };
    for (const line of lines) {
        const [a, b] = [line.firstElementChild, line.lastElementChild].map(at), edge = at(line), below = b.top >= a.bottom;
        under[below ? 'under' : 'beside']++;
        if (Math.abs(b.right - edge.right) > 1 || b.left < edge.left - 1 || a.left < edge.left - 1 || a.right > edge.right + 1) bad.push('not at the edge of its card: ' + said(line));
        if (all('.name-wrap', line).some((e) => e.scrollWidth > e.clientWidth + 1)) bad.push('a name runs out of its box: ' + said(line));
        const two = line.lastElementChild.matches('.who-does') ? all('button', line.lastElementChild).map(at) : [];
        if (two.length > 1 && (below ? two[0].top !== two[1].top || two[0].height !== two[1].height || two[0].left > edge.left + 1 : two[1].top < two[0].bottom || two[0].width !== two[1].width)) bad.push('its buttons: ' + said(line));
    }
    for (const row of all('.tiles-foot')) {
        const figures = [...row.children].map((e) => [at(e).top, at(e.lastElementChild).top]);
        if (figures.some(([box, figure]) => figures.some(([other, its]) => box === other && Math.abs(figure - its) > 0.5))) bad.push('figures not in a row: ' + said(row));
    }
    return [lines.length, under, bad]; }"""


def shapes():
    """({screen: rows looked at}, {(screen, size): what goes under the name and what stays}, what is wrong), and the buttons of a card while several are chosen."""
    looked, where, wrong = {}, {}, []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get('UX_CHROME') or None)
        tab = open_phone(browser, OWNER, 'en')
        for path in ('/assignments', '/payroll?month=8&year=2026', '/transactions'):
            for size in ((360, 1), (360, 1.3), (320, 1.6)):
                tab.set_viewport_size({'width': size[0], 'height': 740})
                tab.goto(BASE + path)
                tab.wait_for_timeout(120)
                tab.evaluate(BIGGER, size[1])
                looked[path], where[path, size], bad = tab.evaluate(SHAPE)
                wrong += ['%s %dx%s %s' % (path, *size, x) for x in bad]
                tab.evaluate("() => document.querySelectorAll('.who-line .name-wrap').forEach((e) => { e.textContent = 'Raghuvendra'.repeat(5); })")
                wrong += ['%s %dx%s, a name of one endless word: %s' % (path, *size, x) for x in tab.evaluate(SHAPE)[2]]
        tab.goto(BASE + '/assignments')
        tab.wait_for_timeout(120)
        own = "() => [...document.querySelectorAll('.who-does')].filter((e) => e.offsetHeight).length"
        buttons = [tab.evaluate(own), tab.evaluate("() => { window.MultiSelect.enter('assignments'); window.MultiSelect.selectAll(); }"), tab.evaluate(own),
                   tab.evaluate('() => window.MultiSelect.exit()'), tab.evaluate(own)][::2]
        browser.close()
    return looked, where, wrong, buttons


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
                why = ''
                for _ in range(25):                         # a past day is asked for when its screen is there
                    tab.wait_for_timeout(120)
                    try:
                        tab.evaluate(act)
                        break
                    except Exception as error:
                        why = str(error)
                else:
                    print('  %s %s: %s did not open: %s' % (lang, path, name, why[:120]))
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

print('== what stands beside a name, and what goes under it ==')
with ThreadPoolExecutor(3) as hands:                        # a browser for each
    rows, *names = [hands.submit(*one) for one in ((shapes,), (feet, LETTERS), (feet, None, ('/payroll', '/assignments', '/transactions')))]
looked, where, wrong, buttons = rows.result()
check('rows with a name were looked at on the three screens', {path: n > 9 for path, n in looked.items()}, dict.fromkeys(looked, True))
check('each is at the edge of its card, buttons as high as each other, figures in a row', wrong, [])
check('at the usual size all of them stay beside the name', sum(n['under'] for (path, size), n in where.items() if size == (360, 1)), 0)
check('and with the biggest letters on the smallest phone many go under it', all(n['under'] > 2 for (path, size), n in where.items() if size == (320, 1.6)), True)
check("while several are chosen a card's own buttons are away, and then back", [buttons[0] > 9, buttons[1], buttons[2] == buttons[0]], [True, 0, True])

print('== the foot of a name ==')
for whose, screens, one in (('a phone', 4, names[0]), ('this machine', 3, names[1])):
    looked, hidden, third = one.result()
    check('names with a tail were looked at on %d screens, in the letters of %s' % (screens, whose), [n > 3 for n in looked.values()], [True] * screens)
    check('nothing of them is cut off at the foot', {path: px for path, px in hidden.items() if px > 0.5}, {})
    check('and of a name with more lines than it may have nothing shows of the next', {path: n for path, n in third.items() if n}, {})

print('\n%d failed' % len(fails) if fails else '\nAll good')
sys.exit(1 if fails else 0)
