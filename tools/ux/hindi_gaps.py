"""What is still in English when the interface is set to Hindi.

Half-translated is worse than untranslated: it reads as unfinished. This
renders every screen in Hindi and reports the interface text still in Latin
script, skipping the things that genuinely stay — worker names, site and
project names, employee ids, amounts, dates and the brand.

It reports per screen, worst first, so the next hour of translation work
goes where it shows.
"""
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from app import app
import routes  # noqa: F401
import bulk    # noqa: F401
import models as m

app.config['WTF_CSRF_ENABLED'] = False

SCREENS = ['/dashboard', '/workers', '/attendance', '/payroll',
           '/payroll/preview', '/transactions', '/closures', '/assignments',
           '/scan', '/settings', '/profile', '/notifications',
           '/add_worker', '/dues', '/transactions']

with app.app_context():
    w = m.Worker.query.order_by(m.Worker.id).first()
    SCREENS += ['/worker/%d' % w.id, '/edit_worker/%d' % w.id,
                '/worker_attendance/%d' % w.id, '/worker/%d/report' % w.id,
                '/payroll/slip/%d' % w.id, '/id_card/%d' % w.id]
    # Proper nouns in the data are not translation gaps.
    DATA = set()
    for row in m.Worker.query.all():
        DATA |= set(re.findall(r"[A-Za-z][\w'’.-]+", row.full_name or ''))
        DATA |= {row.worker_id or ''}
        # Word by word, not as whole strings: a designation the employer
        # typed in reaches the screen as "Crane Operator • Civil", and
        # matching only the whole "Crane Operator" left both words looking
        # like untranslated interface text.
        for value in (row.position, row.department):
            DATA |= set(re.findall(r"[A-Za-z][\w'’.-]+", value or ''))
    for model, field in ((m.Site, 'name'), (m.Project, 'name'),
                         (m.WorkTask, 'name'), (m.Department, 'name')):
        for row in model.query.all():
            DATA |= set(re.findall(r"[A-Za-z][\w'’.-]+", getattr(row, field) or ''))

SKIP = {'SmartWorker', 'QR', 'PDF', 'PNG', 'CSV', 'ID', 'IST', 'UTC', 'AM',
        'PM', 'OT', 'UPI', 'IFSC', 'PAN', 'GST', 'OTP', 'ESI', 'EPF', 'SUN',
        'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'Munsi'}
SKIP |= {d for d in DATA if d}
# Staff names are data exactly as worker names are: a supervisor called
# "Site Supervisor" is not an untranslated string.
with app.app_context():
    for row in m.User.query.all():
        for value in (row.full_name, row.username, row.email,
                      getattr(row, 'position', None)):
            DATA |= set(re.findall(r"[A-Za-z][\w'’.-]+", value or ''))
    for row in m.Site.query.all():
        for value in (row.address, row.contact_person):
            DATA |= set(re.findall(r"[A-Za-z][\w'’.-]+", value or ''))
    # The company's own name and address, and what the employer typed on a
    # transaction. They head every payslip and report, and they are his
    # words, not the interface's.
    for row in m.CompanySetting.query.all():
        for value in (row.name, row.address, row.email, row.website):
            DATA |= set(re.findall(r"[A-Za-z][\w'’.-]+", value or ''))
    for row in m.WorkerTransaction.query.all():
        DATA |= set(re.findall(r"[A-Za-z][\w'’.-]+", row.description or ''))
# Word by word as well as whole: an email address reaches the screen as
# "demo@acme.test", which splits into words the whole-string match misses.
DATA |= {word for value in list(DATA)
         for word in re.findall(r"[A-Za-z]+", value)}
# A language names itself in its own script: the picker should read
# "English", not "अंग्रेज़ी", or somebody who cannot read Hindi cannot
# find his way back out of it.
SKIP |= {'English'}
SKIP |= {d for d in DATA if d}

# HTML entities are not words. &rarr; was being read as "rarr" and counted
# as untranslated English on three screens.
ENTITY = re.compile(r'&[A-Za-z][A-Za-z0-9]{1,8};')

TAGS = re.compile(r'<(script|style)[^>]*>.*?</\1>', re.S | re.I)
TEXT = re.compile(r'>([^<>]+)<')
LATIN_WORD = re.compile(r"[A-Za-z][A-Za-z'’]{2,}")
#: The attributes a person actually reads or hears. `placeholder` is left
#: out on purpose: its contents are format examples — ABCDE1234F for a PAN,
#: HDFC0001234 for an IFSC — which are the same in every language.
ATTRS = re.compile(r'\b(data-confirm|aria-label|title)="([^"]{3,})"')

per_screen = defaultdict(set)
with app.test_client() as c:
    c.post('/login', data={'username': 'demo@acme.test',
                           'password': 'demo12345'}, follow_redirects=True)
    with c.session_transaction() as s:
        s['lang'] = 'hi'
    for path in SCREENS:
        html = TAGS.sub(' ', c.get(path).get_data(as_text=True))
        chunks = [(c_, '') for c_ in TEXT.findall(html)]
        # Attributes too, which this tool used to be blind to. It read the
        # text between tags, and a confirmation dialog is not text between
        # tags — so ten of the eleven "are you sure?" dialogs sat in raw
        # English while the tool reported zero gaps. Those are the only
        # strings in the application where not understanding costs you the
        # data. aria-label is the same kind of attribute and was the same
        # kind of broken.
        chunks += [(value, ' (%s)' % attr)
                   for attr, value in ATTRS.findall(html)]
        for chunk, where in chunks:
            chunk = ' '.join(chunk.split())
            if not chunk or '{{' in chunk:
                continue
            words = [w for w in LATIN_WORD.findall(ENTITY.sub(' ', chunk))
                     if w not in SKIP]
            if words:
                per_screen[path].add(chunk[:60] + where)

total = sum(len(v) for v in per_screen.values())
print('%d run(s) of English text across %d Hindi screens\n'
      % (total, len(per_screen)))
for path, runs in sorted(per_screen.items(), key=lambda kv: -len(kv[1])):
    print('  %-26s %3d' % (path, len(runs)))
    for run in sorted(runs)[:6]:
        print('        %s' % run)
    if len(runs) > 6:
        print('        … and %d more' % (len(runs) - 6))
