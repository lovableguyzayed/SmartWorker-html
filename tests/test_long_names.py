"""A long Hindi name must not push a figure off a phone screen.

Indian names on a crusher roster are not uniform. "पप्पू" is one word.
"श्री रामेश्वर प्रसाद मुखर्जी चट्टोपाध्याय वरिष्ठ पर्यवेक्षक" is
fifty-eight characters, and somebody will type one like it, with the
honorific and the job title included, because that is how the man is known
at the gate.

A name is also the widest thing in every list row, and the money sits to
the right of it.

What I assumed before measuring, and what turned out to be true, differ.
The money is never pushed off the edge: the row's own containers hold the
layout whatever the name does. Removing the clamp entirely leaves the page
at 390/390 with nothing crossing the right edge. What the clamp actually
buys is that the NAME stays readable — without it the text is cut at 185px
of the 282px it needs, with no ellipsis and no second line, so the man on
the row cannot be identified.

There is a `.name-wrap` rule for this, added in an earlier round: a
two-line clamp with `overflow-wrap: anywhere`, used in place of `truncate`
on a worker's name across nine templates. This checks it actually holds,
in a real browser, at phone width, in Hindi — and keeps holding, because
a CSS change can undo it without anybody noticing until somebody cannot
read whose row they are looking at.

The viewport checks below pass either way, so they are a guard against a
future layout regression rather than proof of this one. The check that
catches the real harm is "the name is not cut off sideways".

Measured when this was written, with both names on the roster:

    screen        scrollWidth  clientWidth   overflow
    /payroll              390          390         no
    /workers              390          390         no
    /dues                 390          390         no
    /transactions         390          390         no
    /attendance           390          390         no

and the long name itself: 185px wide, clamped to 2 lines, 48px tall, not
clipped, with nothing anywhere on the page crossing the right edge.

Run from the project root:
    UX_CHROME=/opt/pw-browsers/chromium-1243/chrome-linux64/chrome \\
        python3 tests/test_long_names.py
"""
import datetime
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from sqlalchemy import text

from app import app, db
import models as m
import routes  # noqa: F401
import bulk    # noqa: F401

EXE = os.environ.get('UX_CHROME',
                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
HOST = '127.0.0.1'
PORT = int(os.environ.get('NAME_TEST_PORT', 5194))
B = 'http://%s:%d' % (HOST, PORT)
WIDTH = 390

# An honorific, four name-parts and a job title, which is how a long one
# actually arrives. And a single word, which is how a short one does.
LONG = 'श्री रामेश्वर प्रसाद मुखर्जी चट्टोपाध्याय वरिष्ठ पर्यवेक्षक'
SOLO = 'पप्पू'

SCREENS = ['/payroll?month=10&year=2026', '/workers', '/dues',
           '/transactions', '/attendance']

app.config['TESTING'] = True
app.config['WTF_CSRF_ENABLED'] = False

fails = []


def check(label, got, want):
    ok = got == want
    if not ok:
        fails.append((label, got, want))
    print('  %-5s %-50s %r' % ('OK' if ok else 'FAIL', label, got))


def scrub():
    with app.app_context():
        ids = [r[0] for r in db.session.execute(text(
            "select id from workers where worker_id like 'ZZLN%'")).all()]
        for table in ('attendance_records', 'payroll_records',
                      'worker_transactions', 'project_assignments',
                      'worker_modifications', 'worker_terms', 'leave_adjustments'):
            for wid in ids:
                db.session.execute(
                    text('delete from %s where worker_id = :i' % table),
                    {'i': wid})
        if ids:
            db.session.execute(text(
                "delete from workers where worker_id like 'ZZLN%'"))
        db.session.commit()


scrub()
with app.app_context():
    admin = m.User.query.filter_by(role='admin').first()
    ACCOUNT = admin.account_id
    for n, name in enumerate((LONG, SOLO)):
        w = m.Worker(account_id=ACCOUNT, worker_id='ZZLN%d' % n,
                     full_name=name, phone='90000034%02d' % n,
                     position='पर्यवेक्षक', department='Civil',
                     employee_type='permanent',
                     join_date=datetime.date(2026, 10, 1), pay_type='daily',
                     daily_rate=600, status='active')
        db.session.add(w)
        db.session.commit()
        # Attendance so he carries a figure; a row with no money would not
        # prove anything about the money being pushed off the edge.
        for d in range(1, 16):
            db.session.add(m.AttendanceRecord(
                account_id=ACCOUNT, worker_id=w.id,
                date=datetime.date(2026, 10, d), status='present'))
        db.session.commit()

server = subprocess.Popen(
    [sys.executable, '-c',
     'import sys; sys.path.insert(0, %r);'
     'from app import app; import routes, bulk;'
     'app.run(host="%s", port=%d, threaded=True)' % (ROOT, HOST, PORT)],
    cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(40):
        try:
            urllib.request.urlopen(B + '/login', timeout=1)
            break
        except Exception:
            time.sleep(0.5)
    else:
        sys.exit('could not start a server on %s' % B)

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=EXE,
                                    args=['--no-sandbox'])
        ctx = browser.new_context(viewport={'width': WIDTH, 'height': 844},
                                  is_mobile=True, has_touch=True,
                                  service_workers='block')
        pg = ctx.new_page()
        pg.goto(B + '/login', wait_until='domcontentloaded')
        pg.wait_for_selector('input[name="username"]', timeout=20000)
        pg.fill('input[name="username"]', 'demo@acme.test')
        pg.fill('input[name="password"]', 'demo12345')
        pg.click('#signin-form button[type="submit"]')
        pg.wait_for_url(lambda u: '/login' not in u, timeout=20000)
        # In Hindi, because that is the language the long name belongs to
        # and the one whose glyphs are taller.
        pg.request.post(B + '/language/hi')

        print('--- no screen scrolls sideways on a %dpx phone ---' % WIDTH)
        for path in SCREENS:
            pg.goto(B + path, wait_until='domcontentloaded')
            pg.wait_for_function(
                '() => document.readyState === "complete"', timeout=20000)
            sizes = pg.evaluate(
                '() => [document.documentElement.scrollWidth,'
                ' document.documentElement.clientWidth]')
            check('%s' % path.split('?')[0], sizes[0] <= sizes[1] + 1, True)

        print('\n--- and nothing is pushed past the right edge ---')
        pg.goto(B + '/payroll?month=10&year=2026',
                wait_until='domcontentloaded')
        pg.wait_for_function('() => document.readyState === "complete"',
                             timeout=20000)
        past = pg.evaluate("""(w) => {
            const bad = [];
            document.querySelectorAll('*').forEach(el => {
                const r = el.getBoundingClientRect();
                if (r.width > 0 && r.right > w + 1.5) {
                    bad.push(el.tagName + '.' +
                             String(el.className || '').slice(0, 30));
                }
            });
            return bad.slice(0, 5);
        }""", WIDTH)
        check('on the payroll screen', past, [])

        print('\n--- the long name is clamped, not spilling ---')
        shape = pg.evaluate("""(needle) => {
            for (const el of document.querySelectorAll('.name-wrap')) {
                if (!el.textContent.includes(needle)) continue;
                const r = el.getBoundingClientRect();
                const cs = getComputedStyle(el);
                return {
                    // The behaviour, which is what actually matters: the
                    // text must not run off the side of its own box, and a
                    // long name must use more than one line.
                    clippedSideways: el.scrollWidth > el.clientWidth + 1,
                    lines: Math.round(r.height / parseFloat(cs.lineHeight)),
                    withinViewport: r.right <= 390 + 1.5,
                    // And the rule that currently achieves it, so a
                    // replacement has to be deliberate rather than an
                    // accident of deleting a line.
                    clamp: String(cs.webkitLineClamp ||
                        cs.getPropertyValue('-webkit-line-clamp')),
                    wrap: cs.overflowWrap || cs.wordWrap,
                };
            }
            return null;
        }""", LONG[:12])
        check('the name was found on the row', shape is not None, True)
        if shape:
            # Measured with the clamp deliberately removed: the name was cut
            # at 185px of 282px with no ellipsis and no second line, while
            # the page itself stayed 390/390. So this is the check that
            # catches the real harm; the viewport ones above do not.
            check('the name is not cut off sideways',
                  shape['clippedSideways'], False)
            check('it uses two lines rather than one',
                  shape['lines'] >= 2, True)
            check('and it stays inside the screen',
                  shape['withinViewport'], True)
            check('by the two-line clamp', shape['clamp'], '2')
            # On this screen a word is broken only when it is wider than the
            # whole card, and the sum goes under the name before that. An
            # endless word is tried in tests/test_words_fit.py.
            check('and breaking a word only where it must', shape['wrap'], 'break-word')

        print('\n--- the one-word name is fine too ---')
        solo = pg.evaluate("""(needle) => {
            for (const el of document.querySelectorAll('.name-wrap')) {
                if (el.textContent.trim().startsWith(needle)) {
                    const r = el.getBoundingClientRect();
                    return {h: Math.round(r.height), shown: r.width > 0};
                }
            }
            return null;
        }""", SOLO)
        check('it is on the screen', bool(solo and solo['shown']), True)

        browser.close()
finally:
    server.terminate()
    try:
        server.wait(timeout=10)
    except Exception:
        server.kill()
    scrub()
    with app.app_context():
        print('\n--- and this test leaves nothing behind ---')
        check('its workers are gone', db.session.execute(text(
            "select count(*) from workers where worker_id like 'ZZLN%'"
        )).scalar(), 0)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('A long Hindi name wraps over two lines instead of being cut off.')
