"""What cannot wait on the phone says it was not saved; the rest is sent once.

With no signal every form answered "Saved locally. Will upload", in English.
A changed wage or a deleted payment then went by itself hours later, over
whatever had been changed since. Now only what adds something at the gate
waits: attendance, and a payment. Everything else says "not saved" and stays
filled in.

Runs on a database of its own, made here and thrown away.
"""
import os
import sys
import tempfile
import threading
import time
from datetime import timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from flask import request  # noqa: E402
from timeutil import now_ist, today_ist  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

logging.disable(logging.CRITICAL)
OWNER, PASSWORD, TODAY = '9811101101', 'malik12345', today_ist()
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-62s %s' % (label, repr(got)[:26]))
    else:
        fails.append(label)
        print('  FAIL %-62s got=%r want=%r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', OWNER, 'Zz', None, PASSWORD).account_id
    W = []
    for n in range(6):
        w = m.Worker(account_id=ACC, worker_id='ZZ%d' % n, full_name='Zz M%d' % n,
                     phone='900000000%d' % n, department='Z', position='Z', pay_type='daily',
                     daily_rate=500, status='active', employee_type='Daily Wage', overtime_enabled=False,
                     join_date=TODAY - timedelta(days=30))
        db.session.add(w)
        db.session.flush()
        W.append(w.id)
    db.session.commit()

arrived = []        # every entry that reaches the server, whether written or not
BROKEN = set()      # workers whose marks the server cannot handle just now


@app.before_request
def _watch():
    if request.headers.get('X-Once') and request.path.startswith('/api/'):
        who = request.form.get('worker_id', type=int)
        arrived.append((request.path, W.index(who) if who in W else None, request.form.get('status')))
        time.sleep(0.15)
        if who in BROKEN:
            return 'broken', 500
    return None


def status(n):
    with app.app_context():
        r = m.AttendanceRecord.query.filter_by(worker_id=W[n], date=TODAY).first()
        return r and r.status


def payments():
    with app.app_context():
        return [(t.amount, round((now_ist() - t.created_at).total_seconds() / 3600))
                for t in m.WorkerTransaction.query.filter_by(account_id=ACC).order_by(m.WorkerTransaction.id)]


server = make_server('127.0.0.1', 0, app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = 'http://127.0.0.1:%d' % server.server_port
EXE = os.environ.get('UX_CHROME', '/opt/pw-browsers/chromium-1194/chrome-linux/chrome')
WAITING = """() => new Promise((done) => { const q = indexedDB.open('smartworker-offline', 1);
    q.onsuccess = () => { q.result.transaction('sync-queue').objectStore('sync-queue').getAll()
        .onsuccess = (e) => { q.result.close(); done(e.target.result.length); }; }; })"""
MARK = """([w, d, s]) => fetch('/api/mark_attendance', {method: 'POST',
    headers: {'Content-Type': 'application/x-www-form-urlencoded'}, body: new URLSearchParams(
    {worker_id: w, status: s, date: d, marked_via: 'manual'}).toString()}).then((r) => r.json())"""

with sync_playwright() as p:
    br = p.chromium.launch(executable_path=EXE, args=['--no-sandbox'])
    ctx = br.new_context(viewport={'width': 360, 'height': 740}, is_mobile=True, has_touch=True,
                         service_workers='block')
    ctx.set_default_timeout(8000)

    def tab(path):
        pg = ctx.new_page()
        pg.on('dialog', lambda d: d.accept())
        pg.goto(B + path)
        return pg

    def until(found, seconds=8):
        end = time.time() + seconds
        while time.time() < end:
            if found():
                return True
            pg.wait_for_timeout(50)
        return False

    def mark(n, what='present', where=None):
        return (where or pg).evaluate(MARK, [str(W[n]), TODAY.isoformat(), what])

    pg = tab('/login')
    pg.fill('input[name=username]', OWNER)
    pg.fill('input[name=password]', PASSWORD)
    pg.click('#signin-form button[type=submit]')
    pg.wait_for_url(lambda u: '/login' not in u)
    pg.evaluate("""() => fetch('/language/hi', {method: 'POST', body: new URLSearchParams({csrf_token:
        document.querySelector('meta[name=csrf-token]').content})}).then(() => 0)""")

    print('== what cannot wait ==')
    pg.goto(B + '/edit_worker/%d' % W[0])
    ctx.set_offline(True)
    pg.wait_for_selector('text=बाक़ी बदलाव सेव नहीं होंगे')
    check('losing the signal says what will be kept and what will not', True, True)
    pg.fill('[name=daily_rate]', '650')
    pg.evaluate("() => [...document.forms].find((f) => f.elements.daily_rate).requestSubmit()")
    pg.click('#terms-modal button[type=submit]')         # from which day: today
    pg.wait_for_selector('text=यह सेव नहीं हुआ')
    check('a changed wage says it was not saved', True, True)
    check('and the question is not in front of it', pg.is_visible('#terms-modal'), False)
    check('and stays typed in', pg.input_value('[name=daily_rate]'), '650')
    check('nothing is kept to go later', pg.evaluate(WAITING), 0)
    ctx.set_offline(False)
    pg.goto(B + '/settings')
    ctx.set_offline(True)
    pg.evaluate("""() => { const f = [...document.forms].find((x) => /department\\/save/.test(x.action));
        f.elements.name.value = 'Zz Naya'; f.requestSubmit(); }""")
    pg.wait_for_selector('text=यह सेव नहीं हुआ')
    check('so does a new department', pg.evaluate(WAITING), 0)
    ctx.set_offline(False)
    pg.goto(B + '/workers')
    ctx.set_offline(True)
    pg.evaluate("""() => { const b = document.querySelector('[data-ms-action=deactivate]');
        const s = window.MultiSelect; s.enter('workers');
        s.selected.add(document.querySelector('[data-ms-item]').dataset.msItem);
        b.disabled = false; b.click(); }""")
    pg.wait_for_selector('.ms-toast')
    seen = pg.inner_text('.ms-toast')
    check('and several workers at once', 'सेव नहीं हुआ' in seen, True)
    ctx.set_offline(False)
    with app.app_context():
        check('the server has none of it', (db.session.get(m.Worker, W[0]).daily_rate,
              m.Department.query.filter_by(name='Zz Naya').count()), (500.0, 0))

    print('\n== what can ==')
    pg.goto(B + '/attendance')
    ctx.set_offline(True)
    mark(1)
    ctx.set_offline(False)
    check('attendance goes by itself', until(
        lambda: status(1) == 'present' and pg.evaluate(WAITING) == 0), True)
    # Marked by mistake, put right, and that was the mistake. The third press was
    # taken for the first one again, and dropped (step 48).
    ctx.set_offline(True)
    for what in ('absent', 'leave', 'absent', 'absent'):
        mark(1, what)
    check('absent, leave, absent: three marks, and the same one pressed again is none', pg.evaluate(WAITING), 3)
    ctx.set_offline(False)
    check('and what was pressed last is what he is', until(lambda: pg.evaluate(WAITING) == 0) and status(1), 'absent')
    pg.goto(B + '/transactions')
    ctx.set_offline(True)
    pg.evaluate("""([w]) => { const f = [...document.forms].find((x) => /transactions\\/save/.test(x.action));
        f.elements.worker_id.value = w; f.elements.txn_type.value = 'advance';
        f.elements.amount.value = '300'; f.requestSubmit(); }""", [str(W[1])])
    check('a payment too', until(lambda: pg.evaluate(WAITING) == 1), True)
    pg.evaluate("""() => new Promise((done) => { const q = indexedDB.open('smartworker-offline', 1);
        q.onsuccess = () => { const s = q.result.transaction('sync-queue', 'readwrite').objectStore('sync-queue');
            s.getAll().onsuccess = (e) => { const x = e.target.result[0]; x.timestamp -= 5 * 3600 * 1000;
                s.put(x).onsuccess = () => { q.result.close(); done(); }; }; }; })""")
    ctx.set_offline(False)
    check('written once, at the time it was made and not the time it came',
          (until(lambda: payments() != []), payments()), (True, [(300.0, 5)]))

    print('\n== two tabs ==')
    pg.goto(B + '/attendance')
    two = tab('/attendance')
    ctx.set_offline(True)
    for n in (2, 3, 4):
        mark(n)
    arrived.clear()
    ctx.set_offline(False)
    for one in (pg, two):
        one.evaluate("() => { window.dispatchEvent(new Event('online')); }")
    check('all three arrive', until(lambda: [status(n) for n in (2, 3, 4)] == ['present'] * 3), True)
    pg.wait_for_timeout(900)
    check('sent once each, not once from each tab', sorted(a[1] for a in arrived), [2, 3, 4])
    check('in the order they were made', [a[1] for a in arrived], [2, 3, 4])
    check('and the bar goes in both', until(lambda: all(
        'hidden' in t.get_attribute('#offline-indicator', 'class') for t in (pg, two))), True)
    two.close()

    print('\n== one the server chokes on ==')
    pg.goto(B + '/attendance')
    BROKEN.add(W[5])
    ctx.set_offline(True)
    mark(5, 'present')
    mark(2, 'absent')
    mark(5, 'absent')
    arrived.clear()
    ctx.set_offline(False)
    check('the others do not wait for it', until(lambda: status(2) == 'absent'), True)
    pg.wait_for_timeout(400)
    check('but his own second mark does', [a for a in arrived if a[1] == 5],
          [('/api/mark_attendance', 5, 'present')])
    check('both are still on the phone', pg.evaluate(WAITING), 2)
    pg.click('#offline-indicator')
    pg.wait_for_selector('[data-act=removeEntry]')
    check('each can be sent again or removed', (pg.locator('[data-act=sendEntryAgain]').count(),
          pg.locator('[data-act=removeEntry]').count()), (2, 2))
    BROKEN.clear()
    pg.locator('[data-act=sendEntryAgain]').first.tap()
    check('and pressed, they go, the later one last', until(lambda: status(5) == 'absent'), True)
    check('nothing is left', until(lambda: pg.evaluate(WAITING) == 0), True)
    br.close()
server.shutdown()

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('ALL PASS')
