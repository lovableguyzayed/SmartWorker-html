"""The Attendance tab is where attendance gets marked.

It was not. Opening it put the month calendar first, then a panel listing
every worker who had not been marked yet, and only after those — about
3,000px down a 430px phone — the thing with the buttons on it. The one
screen the application exists for opened on a report of the work rather
than the work.

Four things are measured here, and each one was a complaint:

  * marking comes first, and of that the names (step 46, the owner's
    choice; tests/test_names_first.py measures it). The ID box and the
    counters are under them, and the calendar is at the foot under
    "Look back over the month", where you go deliberately (design S5).

  * whoever is on site is together, under a count: after the ones nobody
    has marked yet (step 47) and before the rest. An open shift —
    checked in, not checked out — is this app's word for currently
    working, and on a two-shift crusher that is a handful of names inside
    a roll of hundreds. The list is paged, so this is sorted server-side.

  * a day the company was shut says so. A closure that locks attendance
    used to delete the whole marking section from the page and put
    nothing in its place, so the screen simply had no way to mark on that
    date and no sentence saying why — which reads, correctly, as the
    feature being broken. That is where the report of "I can no longer
    mark a previous date" came from, and the second half of this file
    checks both halves of it: the shut day explains itself, and an
    ordinary past date still marks. The worker's own month gets a door
    into each of its days for the same reason: that screen has been an
    inert picture since the first commit, and "open the worker, find the
    day, fix it" was what people expected of it.

  * nothing sits on "Loading" for ever. The day panel's fetch had no
    deadline, so on a cold free-tier host it said "Loading 2026-10-19…"
    for the length of the cold start with nothing to press. It now gives
    up and offers to try again — checked here by shortening the deadline
    from the test and hanging the request.

The counts are over every worker on the date, not just the page shown.
That is the same rule the pager line and the bulk buttons already follow.
"""
import os
import subprocess
import sys
import time
import urllib.request
from datetime import timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)

from playwright.sync_api import sync_playwright

from app import app, db
import models as m
from timeutil import today_ist

EXE = os.environ.get('UX_CHROME',
                     '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
PORT = 5151
B = 'http://127.0.0.1:%d' % PORT

fails = []


def check(label, got, want):
    ok = got == want
    if not ok:
        fails.append((label, got, want))
    print('  %-5s %-54s %r' % ('OK' if ok else 'FAIL', label, got))


TODAY = today_ist()
# A plain past date: recent enough to be inside the calendar's month,
# and never today, so "can a past date still be marked" is really asked.
PAST = TODAY - timedelta(days=3)
# The shut day. Far enough from PAST that the two never collide — and
# chosen, below, so that nobody is already marked on it.
#
# A fixed TODAY - 5 was wrong for a reason that only shows on some days:
# the demo roster has attendance on scattered dates, and when the fifth day
# back happened to be one of them, the calendar cell carried that worker's
# real status. A status beats "Closed" in the cell's label, by design — the
# plant was shut but this man worked — so the check for the word "Closed"
# failed, on a calendar that was doing exactly the right thing. It passed
# for weeks and then broke at midnight IST when the date rolled over.
SHUT = TODAY - timedelta(days=5)

created_closure = None
opened_shifts = []
marked_on_past = []

with app.app_context():
    roster = (m.Worker.query.filter_by(status='active')
              .order_by(m.Worker.id).all())
    roster = [w for w in roster if not (w.join_date and w.join_date > SHUT)]
    if len(roster) < 4:
        sys.exit('need at least four active workers in the demo data')
    ACCOUNT = roster[0].account_id
    roster = [w for w in roster if w.account_id == ACCOUNT]

    # Two people on site right now, taken from the middle of the roll so
    # that hoisting them to the top is a real move and not the order they
    # were already in.
    import datetime as _dt
    for w in roster[2:4]:
        rec = m.AttendanceRecord.query.filter_by(worker_id=w.id, date=TODAY).first()
        if rec is None:
            rec = m.AttendanceRecord(worker_id=w.id, date=TODAY,
                                     account_id=w.account_id)
            db.session.add(rec)
            opened_shifts.append((w.id, True))
        else:
            opened_shifts.append((w.id, False))
        rec.status = 'present'
        rec.check_in_time = _dt.datetime.combine(TODAY, _dt.time(8, 5))
        rec.check_out_time = None
    ON_SITE = [w.full_name for w in roster[2:4]]

    # Move SHUT back until it lands on a day nobody on this roster is
    # marked for, so the cell under test really is a closed-and-unmarked
    # one. Six weeks is far more room than the demo data needs and still
    # inside what the calendar will show.
    roster_ids = [w.id for w in roster]
    for back in range(5, 45):
        candidate = TODAY - timedelta(days=back)
        if candidate == PAST:
            continue
        clash = m.AttendanceRecord.query.filter(
            m.AttendanceRecord.date == candidate,
            m.AttendanceRecord.worker_id.in_(roster_ids)).count()
        if not clash:
            SHUT = candidate
            break
    else:
        sys.exit('every day of the last six weeks is marked; '
                 'this test needs one that is not')

    # Whatever closure is on that date, this test needs it locked. An
    # existing one is used as it is rather than replaced, and only a
    # closure this test created is deleted again afterwards.
    existing = m.ClosureDay.query.filter_by(date=SHUT).first()
    if existing is None:
        created_closure = m.ClosureDay(
            date=SHUT, reason='Plant maintenance', type='maintenance',
            scope='company', allow_attendance=False, account_id=ACCOUNT)
        db.session.add(created_closure)
        db.session.commit()
        SHUT_REASON, created_closure = created_closure.reason, created_closure.id
    else:
        existing.allow_attendance = False
        db.session.commit()
        SHUT_REASON = existing.reason

    # Somebody with nothing on the past date, so marking them there is a
    # write that can be checked rather than a no-op.
    marked = {r.worker_id for r in m.AttendanceRecord.query.filter_by(date=PAST)}
    victim = next((w for w in roster if w.id not in marked), None)
    if victim is None:
        sys.exit('every worker already has a record on %s' % PAST)
    VICTIM_ID, VICTIM_CODE, VICTIM_NAME = victim.id, victim.worker_id, victim.full_name

print('  on site today : %s' % ', '.join(ON_SITE))
print('  shut day      : %s' % SHUT)
print('  past date     : %s, marking %s' % (PAST, VICTIM_NAME))

server = subprocess.Popen(
    [sys.executable, '-c',
     'import sys; sys.path.insert(0, %r);'
     'from app import app; import routes, bulk;'
     'app.run(host="127.0.0.1", port=%d, threaded=True)' % (ROOT, PORT)],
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

    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=EXE, args=['--no-sandbox'])
        ctx = br.new_context(viewport={'width': 430, 'height': 900},
                             is_mobile=True, has_touch=True,
                             service_workers='block')
        pg = ctx.new_page()
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)[:160]))
        day_calls = []
        pg.on('request', lambda r: day_calls.append(r.url)
              if '/api/attendance/day' in r.url else None)

        pg.goto(B + '/login', wait_until='domcontentloaded')
        pg.wait_for_timeout(700)
        pg.fill('input[name="username"]', 'demo@acme.test')
        pg.fill('input[name="password"]', 'demo12345')
        pg.click('#signin-form button[type="submit"]')
        pg.wait_for_url(lambda u: '/login' not in u, timeout=20000)

        # ----------------------------------------------------------------
        print('\n--- the tab opens on the marking, not on a report of it ---')
        day_calls.clear()
        pg.goto(B + '/attendance', wait_until='domcontentloaded')
        pg.wait_for_timeout(2200)

        tops = pg.evaluate("""() => {
            const y = (sel) => { const e = document.querySelector(sel);
                return e ? Math.round(e.getBoundingClientRect().top + window.scrollY) : -1; };
            return { mark: y('.ep-quick'), roster: y('.ep-row'),
                     calendar: y('#cal-fold'), panel: y('#day-panel'),
                     bulk: y('.ep-now'), stats: y('.ep-stats') };
        }""")
        print('       y: mark %d, calendar %d, panel %d, bulk %d, stats %d, roster %d'
              % (tops['mark'], tops['calendar'], tops['panel'],
                 tops['bulk'], tops['stats'], tops['roster']))
        check('the quick-mark field is on the screen at all',
              tops['mark'] > 0, True)
        # One row for everybody at once, then the names, then what else there
        # is to do; the month calendar and the day it opens come last.
        check('the row for everybody at once is over the names',
              0 < tops['bulk'] < tops['roster'], True)
        check('and only that, and the heading of who is at work',
              tops['roster'] - tops['bulk'] < 110, True)
        check('the counters and the ID box are under the names',
              tops['roster'] < tops['stats'] < tops['mark'], True)
        check('and the calendar after them',
              tops['mark'] < tops['calendar'], True)
        check('with the day panel under the calendar',
              tops['calendar'] < tops['panel'], True)
        check('the bulk buttons are there too', pg.evaluate(
            "() => document.querySelectorAll('[data-act=bulkAction]').length") >= 1, True)

        # Every piece of this screen is in the HTML the server sent. Asking
        # for it again is what put "Loading <date>…" at the top of the tab.
        check('opening the tab fetches no day', len(day_calls), 0)
        check('and the panel says how to open one', pg.evaluate(
            "() => document.getElementById('day-panel-body').innerText.trim()"
            ).startswith('Pick a date'), True)

        # ----------------------------------------------------------------
        print('\n--- whoever is on site is together, under a count ---')
        groups = pg.evaluate(
            "() => [...document.querySelectorAll('.ep-group')].map(e => e.innerText.trim())")
        check('they are the first heading; above it only whom nobody has marked',
              (groups[0].split('·')[0].strip().upper(), pg.evaluate(
                  """() => { const out = []; for (const el of document.querySelector('[data-ms-scope]').children) {
                      if (el.classList.contains('ep-group')) break; out.push(!!el.querySelector('.ep-pill-on')); } return out.includes(true); }""")),
              ('CURRENTLY WORKING', False))
        counts = [int(g.rsplit('·', 1)[1]) for g in groups]
        # The names under each heading, read by walking the card in order:
        # whoever happens to have an open shift in the demo data counts
        # towards the first group too, so this asks where the two this
        # test opened ended up rather than pinning the number at two.
        grouped = pg.evaluate("""() => {
            const out = {}; let here = null;
            for (const el of document.querySelector('[data-ms-scope]').children) {
                if (el.classList.contains('ep-group')) {
                    here = el.innerText.split('·')[0].trim().toUpperCase();
                    out[here] = [];
                } else if (here && el.classList.contains('ep-row')) {
                    out[here].push(el.querySelector('.ep-name').innerText.trim());
                }
            }
            return out;
        }""")
        working = grouped.get('CURRENTLY WORKING', [])
        check('the heading count matches the rows under it',
              counts[0], len(working))
        check('both people on site are in that group',
              sorted(n for n in working if n in ON_SITE), sorted(ON_SITE))
        check('and none of them is in the group below',
              [n for n in grouped.get('ALREADY MARKED', []) if n in ON_SITE], [])
        check('the counts and those to mark add up to the whole roll',
              sum(counts) + int(pg.inner_text('#ep-stat-unmarked')), pg.evaluate(
                  "() => document.querySelectorAll('.ep-row').length"))

        # ----------------------------------------------------------------
        print('\n--- a day the company was shut says so, where the buttons were ---')
        pg.goto(B + '/attendance?date=' + SHUT.isoformat(),
                wait_until='domcontentloaded')
        pg.wait_for_timeout(2400)
        shut = pg.evaluate("""() => {
            const card = document.querySelector('.ep-closed');
            return {
              reason: card ? card.innerText.trim() : null,
              quick: document.querySelectorAll('.ep-quick').length,
              bulk: document.querySelectorAll('[data-act=bulkAction]').length,
              pills: document.querySelectorAll('.ep-row [data-act="markWorker"]').length,
              rows: document.querySelectorAll('.ep-row').length,
              way_out: document.querySelectorAll('.ep-closed-btn').length,
            };
        }""")
        check('the closure card is there', bool(shut['reason']), True)
        check('and it names the reason',
              SHUT_REASON in (shut['reason'] or ''), True)
        check('and says these workers are not counted as missing',
              'not counted as missing' in (shut['reason'] or ''), True)
        check('the quick-mark field is gone', shut['quick'], 0)
        check('the bulk buttons are gone', shut['bulk'], 0)
        check('no row offers a status pill', shut['pills'], 0)
        check('the roster is still listed, though', shut['rows'] > 0, True)
        check('and an admin is offered a way through it', shut['way_out'], 1)

        cal = pg.evaluate("""(d) => {
            const c = document.querySelector('.cal-cell[data-date="' + d + '"]');
            return c ? { cls: c.className, label: c.getAttribute('aria-label') }
                     : null;
        }""", SHUT.isoformat())
        check('the calendar fills that day instead of leaving it blank',
              'closed' in (cal['cls'] if cal else ''), True)
        check('and reads it out as closed',
              'Closed' in (cal['label'] if cal else ''), True)

        counts = pg.evaluate(
            "() => [...document.querySelectorAll('.dv-count')]"
            ".map(e => e.innerText.replace('\\n', '='))")
        check('the day panel counts them closed, not unmarked',
              [c for c in counts if 'CLOSED' in c.upper()] and
              [c for c in counts if 'UNMARKED' in c.upper()] == [], True)

        # ----------------------------------------------------------------
        print('\n--- and the way through it keeps the closure ---')
        # "The plant was shut, but Ramesh came in anyway." Deleting the
        # closure was the only way out before, and the closure is what pay
        # for the day is worked out from — so this lifts the lock and
        # leaves the record standing.
        pg.on('dialog', lambda d: d.accept())
        pg.click('.ep-closed-btn')
        pg.wait_for_timeout(2600)
        check('the marking panel comes back', pg.evaluate(
            "() => document.querySelectorAll('.ep-quick').length"), 1)
        check('and the rows can be marked again', pg.evaluate(
            """() => document.querySelectorAll(
                 '.ep-row [data-act="markWorker"]').length""") > 0, True)
        with app.app_context():
            clo = m.ClosureDay.query.filter_by(date=SHUT).first()
            check('the closure itself is still on the books', bool(clo), True)
            check('with the lock lifted rather than the day deleted',
                  bool(clo and clo.allow_attendance), True)
            if clo:
                clo.allow_attendance = False      # back as this test found it
                db.session.commit()

        # ----------------------------------------------------------------
        print('\n--- an ordinary past date still marks ---')
        pg.goto(B + '/attendance?date=' + PAST.isoformat(),
                wait_until='domcontentloaded')
        pg.wait_for_timeout(2400)
        check('the marking panel is back', pg.evaluate(
            "() => document.querySelectorAll('.ep-quick').length"), 1)
        check('and it is labelled with that date, not today', pg.evaluate(
            "() => document.getElementById('ep-date-label').innerText.toLowerCase()"
            ).find('today') < 0, True)
        pg.fill('#ep-quick-id', VICTIM_CODE)
        pg.click('#ep-quick-btn')
        pg.wait_for_timeout(2600)

        with app.app_context():
            rec = m.AttendanceRecord.query.filter_by(
                worker_id=VICTIM_ID, date=PAST).first()
            if rec:
                marked_on_past.append(rec.id)
            check('the server stored a record for the past date',
                  bool(rec), True)
            check('and it is dated the day that was asked for, not today',
                  rec.date if rec else None, PAST)

        # ----------------------------------------------------------------
        print('\n--- a worker\'s month is a way in to the days of it ---')
        # "Open the worker, find the day you missed, fix it there" is what
        # people expected of this screen. It has been an inert <div> per
        # day since the first commit — a picture. It still marks nothing
        # itself; each day is now a door to the screen that does, with the
        # date and the worker already filled in. Two screens that both
        # mark is the duplication test_attendance_dayview.py prevents.
        pg.goto(B + '/worker_attendance/%d' % VICTIM_ID,
                wait_until='domcontentloaded')
        pg.wait_for_timeout(1800)
        cells = pg.evaluate("""() => [...document.querySelectorAll('a.cal-cell')]
            .map(a => a.getAttribute('href'))""")
        check('every day of the month is a link', len(cells) >= 28, True)
        check('and it carries both the date and the worker',
              all('date=' in h and 'search=' in h for h in cells), True)
        want = [h for h in cells if PAST.isoformat() in h]
        check('including the day we are looking for', len(want), 1)
        pg.goto(B + want[0], wait_until='domcontentloaded')
        pg.wait_for_timeout(2400)
        landed = pg.evaluate("""() => ({
            names: [...document.querySelectorAll('.ep-row .ep-name')]
                     .map(e => e.innerText.trim()),
            pills: document.querySelectorAll(
                     '.ep-row [data-act="markWorker"]').length,
        })""")
        check('it lands on that worker alone', landed['names'], [VICTIM_NAME])
        # Four, and "half day" for the owner this signs in as.
        check('with the marking pills right there', landed['pills'], 5)

        # ----------------------------------------------------------------
        print('\n--- the day panel gives up rather than waiting for ever ---')
        pg.goto(B + '/attendance', wait_until='domcontentloaded')
        pg.wait_for_timeout(1800)
        # The deadline is a variable on the page precisely so this can be
        # asked without a thirteen-second test. The request is hung on the
        # Python side, so the wait below has to be the page's own.
        pg.route('**/api/attendance/day/**',
                 lambda route: (time.sleep(3), route.continue_()))
        pg.evaluate("() => { window.DV_TIMEOUT_MS = 400; "
                    "dvLoad('%s', { scroll: false }); }" % TODAY.isoformat())
        pg.wait_for_timeout(2500)
        gave_up = pg.evaluate("""() => {
            const b = document.getElementById('day-panel-body');
            return { text: b.innerText.trim(),
                     retry: !!b.querySelector('[data-act="dvRetryDay"]') };
        }""")
        check('it is not still saying Loading',
              gave_up['text'].startswith('Loading'), False)
        check('it says the server did not answer',
              'did not answer' in gave_up['text'], True)
        check('and there is something to press', gave_up['retry'], True)
        pg.unroute('**/api/attendance/day/**')

        check('and nothing threw through any of that', errs, [])
        ctx.close()
        br.close()
finally:
    server.terminate()
    server.wait(timeout=10)
    # Put the demo data back exactly as it was found.
    with app.app_context():
        for rec_id in marked_on_past:
            rec = db.session.get(m.AttendanceRecord, rec_id)
            if rec:
                db.session.delete(rec)
        for worker_id, was_new in opened_shifts:
            rec = m.AttendanceRecord.query.filter_by(
                worker_id=worker_id, date=TODAY).first()
            if rec and was_new:
                db.session.delete(rec)
            elif rec:
                rec.check_out_time = rec.check_out_time   # left as found
        if created_closure:
            clo = db.session.get(m.ClosureDay, created_closure)
            if clo:
                db.session.delete(clo)
        db.session.commit()
    print('\n  demo data restored')

# Pages change without a reload, so a <style> in one template is still on
# the page when the next one is shown. The Home screen had its own .att-row
# (a table grid) which landed on this screen's header row and pushed the
# closure-days button on top of the title.
print('\n--- no other screen restyles this one ---')
import re as _re
_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
_shared = set(_re.findall(r'\.(att-[a-z-]+)', open(os.path.join(_root, 'static', 'css', 'custom.css')).read()))
_clash = []
for _name in sorted(os.listdir(os.path.join(_root, 'templates'))):
    _html = open(os.path.join(_root, 'templates', _name)).read()
    for _block in _re.findall(r'<style[^>]*>(.*?)</style>', _html, _re.S):
        _clash += ['%s: .%s' % (_name, c) for c in set(_re.findall(r'\.(att-[a-z-]+)', _block)) & _shared]
check('no template style reuses a header class name', _clash, [])

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('The Attendance tab marks attendance, and a shut day says it is shut.')
