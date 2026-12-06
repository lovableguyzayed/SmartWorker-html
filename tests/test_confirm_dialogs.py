"""The dialogs that destroy things were speaking English.

Every irreversible action in this application asks first, through a
``data-confirm`` attribute the dispatcher turns into a dialog. Eleven of
them. Ten were raw English strings no translation ever touched, so on a
Hindi phone the last thing standing between a man's entire wage record
and oblivion read:

    Permanently delete Arvind Kejriwal? This will erase all their
    attendance and payroll records and cannot be undone.

The Hindi gap tool did not catch it and could not: it read the text
between tags, and an attribute is not text between tags. So "no English
left on a Hindi screen" was true of everything a reader sees in the page
and quietly untrue of the dialogs — the only strings in the application
where not understanding costs you the data.

Measured on the tree before this: 11 data-confirm attributes, 10 of them
untranslated.

Four of the attribute gaps were worse than untranslated, they were half
translated — ``aria-label="लगाएँ absent"`` — which is what a blind
worker's screen reader reads out.

The delete dialog also said nothing a person could weigh. "This will
erase all their records" is true and useless; what stops a hand is the
count. It now names the attendance days, the payroll months and the
money entries that go, and points at the thing that keeps them all —
make him inactive — which the same screen already offers one button up.

What is checked:

  * every data-confirm on every screen, rendered in Hindi, is free of
    English
  * so is every aria-label and title, the same class of attribute and the
    same kind of broken
  * a worker's own name inside a dialog stays as it is, because it is his
    name
  * the delete dialog carries the three real counts, and they match the
    database
  * and it names the alternative instead of only the danger

Run from the project root:  python3 tests/test_confirm_dialogs.py
"""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)

from app import app, db
import models as m
import routes  # noqa: F401
import bulk    # noqa: F401

fails = []


def check(label, got, want):
    ok = got == want
    if not ok:
        fails.append((label, got, want))
    print('  %-5s %-56s %r' % ('OK' if ok else 'FAIL', label, got))


app.config['TESTING'] = True
app.config['WTF_CSRF_ENABLED'] = False

#: Latin that stays Latin wherever it appears: acronyms, the brand, and
#: everything the employer himself typed in.
KEEP = {'SmartWorker', 'QR', 'PDF', 'PNG', 'CSV', 'ID', 'IST', 'UTC', 'AM',
        'PM', 'OT', 'UPI', 'IFSC', 'PAN', 'GST', 'OTP', 'ESI', 'EPF',
        'English'}

with app.app_context():
    first = m.Worker.query.order_by(m.Worker.id).first()
    WORKER_ID = first.id
    WORKER_NAME = first.full_name
    for row in m.Worker.query.all():
        for value in (row.full_name, row.position, row.department,
                      row.worker_id):
            KEEP |= set(re.findall(r"[A-Za-z]+", value or ''))
    for model, field in ((m.Site, 'name'), (m.Project, 'name'),
                         (m.WorkTask, 'name'), (m.Department, 'name')):
        for row in model.query.all():
            KEEP |= set(re.findall(r"[A-Za-z]+", getattr(row, field) or ''))
    for row in m.User.query.all():
        for value in (row.full_name, row.username, row.email):
            KEEP |= set(re.findall(r"[A-Za-z]+", value or ''))
    for row in m.CompanySetting.query.all():
        for value in (row.name, row.address, row.email, row.website):
            KEEP |= set(re.findall(r"[A-Za-z]+", value or ''))
    for row in m.WorkerTransaction.query.all():
        KEEP |= set(re.findall(r"[A-Za-z]+", row.description or ''))
    for row in m.Site.query.all():
        for value in (row.address, row.contact_person):
            KEEP |= set(re.findall(r"[A-Za-z]+", value or ''))
    counts = {
        'attendance': m.AttendanceRecord.query.filter_by(
            worker_id=WORKER_ID).count(),
        'payroll': m.PayrollRecord.query.filter_by(
            worker_id=WORKER_ID).count(),
        'transactions': m.WorkerTransaction.query.filter_by(
            worker_id=WORKER_ID).count(),
    }

SCREENS = ['/dashboard', '/workers', '/attendance', '/payroll',
           '/transactions', '/closures', '/assignments', '/settings',
           '/profile', '/notifications', '/add_worker',
           '/worker/%d' % WORKER_ID, '/edit_worker/%d' % WORKER_ID,
           '/worker_attendance/%d' % WORKER_ID, '/dues']

ATTR = re.compile(r'\b(data-confirm|aria-label|title)="([^"]{3,})"')
WORD = re.compile(r"[A-Za-z][A-Za-z'’]{2,}")

pages = {}
with app.test_client() as client:
    client.post('/login', data={'username': 'demo@acme.test',
                                'password': 'demo12345'})
    with client.session_transaction() as sess:
        sess['lang'] = 'hi'
    for path in SCREENS:
        pages[path] = client.get(path).get_data(as_text=True)

print('--- no dialog, label or tooltip speaks English in Hindi ---')
offenders = {}
for path, html in pages.items():
    bad = set()
    for attr, value in ATTR.findall(html):
        # A line of JavaScript that happens to build an attribute is not a
        # string anybody translates.
        if '+' in value and '_TEXT' in value:
            continue
        if [w for w in WORD.findall(value) if w not in KEEP]:
            bad.add('%s="%s"' % (attr, value[:58]))
    if bad:
        offenders[path] = sorted(bad)

check('every screen is clean', offenders, {})
for path, items in offenders.items():
    for item in items:
        print('        %-24s %s' % (path, item))

print('\n--- and there really are dialogs to check ---')
confirms = sum(html.count('data-confirm="') for html in pages.values())
check('the confirmation dialogs are on these screens', confirms >= 8, True)
labels = sum(len(ATTR.findall(html)) for html in pages.values())
check('and plenty of labels and tooltips', labels > 30, True)

print('\n--- the delete dialog names what it destroys ---')
profile = pages['/worker/%d' % WORKER_ID]
dialog = ''
for _attr, value in ATTR.findall(profile):
    if str(counts['attendance']) in value and WORKER_NAME.split()[0] in value:
        dialog = value
        break
check('the dialog was found', bool(dialog), True)
check('it names the attendance days',
      str(counts['attendance']) in dialog, True)
check('and the payroll months', str(counts['payroll']) in dialog, True)
check('and the money entries', str(counts['transactions']) in dialog, True)
check('it still names the man', WORKER_NAME.split()[0] in dialog, True)
check('and it offers the way that keeps the records',
      'inactive' in dialog or 'बंद' in dialog, True)

print('\n--- those counts are the real ones ---')
with app.app_context():
    check('attendance rows',
          m.AttendanceRecord.query.filter_by(worker_id=WORKER_ID).count(),
          counts['attendance'])
    check('payroll rows',
          m.PayrollRecord.query.filter_by(worker_id=WORKER_ID).count(),
          counts['payroll'])
    check('money entries',
          m.WorkerTransaction.query.filter_by(worker_id=WORKER_ID).count(),
          counts['transactions'])
check('and at least one of them is not zero',
      max(counts.values()) > 0, True)

print('\n--- English still reads as English ---')
with app.test_client() as client:
    client.post('/login', data={'username': 'demo@acme.test',
                                'password': 'demo12345'})
    with client.session_transaction() as sess:
        sess['lang'] = 'en'
    page = client.get('/worker/%d' % WORKER_ID).get_data(as_text=True)
check('the delete dialog is in English for an English reader',
      'Permanently delete' in page, True)
check('and it carries the counts there too',
      str(counts['attendance']) in page, True)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('Nothing is destroyed on the strength of a sentence its owner '
      'cannot read.')
