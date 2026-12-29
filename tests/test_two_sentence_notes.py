"""Three lines of a Hindi Payroll were in English.

Under each worker Payroll says in words how his month was worked out, all of it
in one paragraph. To put that into Hindi the paragraph is cut into its notes at
the full stops. One note is two sentences:

    Joined 10 Dec 2026. Paid for 4 attended day(s) from the joining date at ₹500/day.

Cut at its own full stop, neither half was a note the app has Hindi for, so both
stayed in English. That was so for whoever joined, left or had his account begin
in the middle of a month, where a part month is paid by the days marked. The
worker read it on his own phone too. On the payslip, where each note has a line
to itself, it was in Hindi all along.

Asked here: those three, on every screen that has the paragraph, in both
languages; and that any two notes side by side read as they do one by one.
"""
import os
import re
import sys
import tempfile
from datetime import date

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging

import timeutil
import i18n
import main  # noqa: F401
import bulk
import ledger
import models as m
import routes as R
from app import app, db

TODAY = date(2026, 12, 23)
for module in (timeutil, R, ledger, bulk):
    if hasattr(module, 'today_ist'):
        module.today_ist = lambda: TODAY

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS %s' % label)
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


WHO = (('Beech Me Aaya', dict(join_date=date(2026, 12, 10)), (10, 11, 12, 14),
        '10 दिस 2026 को भर्ती। भर्ती की तारीख़ से 4 दिन की हाज़िरी पर ₹500 प्रतिदिन के हिसाब से भुगतान।',
        'Joined 10 Dec 2026. Paid for 4 attended days from the joining date at ₹500/day.'),
       ('Beech Me Gaya', dict(join_date=date(2026, 9, 1), left_on=date(2026, 12, 14), status='inactive'), (9, 10, 11), None,
        'Left on 14 Dec 2026. Paid for 3 attended days until then at ₹500/day.'),
       ('Khaata Beech Se', dict(join_date=date(2026, 9, 1), account_from=date(2026, 12, 9)), (9, 10, 11), None,
        'The account starts on 09 Dec 2026. Paid for 3 attended days from then at ₹500/day.'))
with app.app_context():
    A = R.create_owner('Zz Malik', '9811100201', 'Zz Crusher', None, 'pehla12345').account_id
    ids = []
    for n, (name, more, days, _, _) in enumerate(WHO):
        w = m.Worker(account_id=A, worker_id='CO%03d' % n, full_name=name, phone='900000000%d' % n, department='Z', position='Z', employee_type='Regular',
                     overtime_enabled=False, pay_type='monthly', monthly_salary=15000, **dict({'status': 'active'}, **more))
        db.session.add(w)
        db.session.flush()
        ids.append(w.id)
        for d in days:
            db.session.add(m.AttendanceRecord(account_id=A, worker_id=w.id, date=date(2026, 12, d), status='present'))
    login = m.User(username='w0', email='w0@x.test', phone='9811100203', full_name=WHO[0][0], role='worker', account_id=A, worker_id=ids[0])
    login.set_password('pehla12345')
    db.session.add(login)
    db.session.commit()


def signed_in(mobile):
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': 'pehla12345'})
    return c


def words(html):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', re.sub(r'(?s)<(script|style).*?</\1>|<!--.*?-->', ' ', html)))


owner, worker = signed_in('9811100201'), signed_in('9811100203')
owner.post('/settings/salary-policy', data={'joining_mode': 'attendance'})
ENGLISH = re.compile(r'Joined|Left on|account starts|Paid for|attended|joining date')
SCREENS = [('Payroll', owner, '/payroll?month=12&year=2026', (0, 1, 2))] + [
    ('the attendance of ' + WHO[n][0], owner, '/worker_attendance/%d?month=12&year=2026' % ids[n], (n,)) for n in range(3)] + [
    ('his own phone', worker, '/me', (0,))]
for lang in ('hi', 'en'):
    print('\n== in %s ==' % {'hi': 'Hindi', 'en': 'English'}[lang])
    for c in (owner, worker):
        c.post('/language/' + lang)
    for label, c, path, whose in SCREENS:
        text = words(c.get(path).get_data(as_text=True))
        if lang == 'hi':
            check('%s: no word of it in English' % label, ENGLISH.findall(text), [])
            for n in whose:
                said = WHO[n][3] or i18n.translate_note(WHO[n][4].replace('days', 'day(s)'), 'hi')
                check('  and there it is, whole: %s' % said[:44], said in text)
        else:
            check('%s: as it was' % label, [n for n in whose if WHO[n][4] not in text], [])

print('\n== any two notes, side by side ==')


def example(pattern):
    """A note of this shape, or None where it is something else than one."""
    text = pattern.strip('^$')
    for part, word in ((r'(.+?)', '10 Dec 2026'), (r'(.+)', 'not cut on 2 day(s).'), (r'(\S+?)', '50'), (r'(\S+)', '12'), (r'(\d+)', '3')):
        text = text.replace(part, word)
    text = re.sub(r'\\(.)', r'\1', text)
    # An old notification is among them: "Imran marked Ramu (CO001) as present on ...".
    return text if re.match(pattern, text) and re.match(r'[A-Z0-9].*\.$', text) and ' marked 10 Dec' not in text else None


for lang, least in (('hi', 45), ('en', 45)):
    notes = sorted({x for x in (example(p) for source in i18n._NOTE_PATTERNS_SOURCE.values() for p, _ in source) if x})
    alone = {n: i18n.translate_note(n, lang) for n in notes}
    wrong = [(a, b) for a in notes for b in notes if i18n.translate_notes(a + ' ' + b, lang) != alone[a] + ' ' + alone[b]]
    check('%s: %d notes, each beside each' % (lang, len(notes)), (wrong[:2], len(notes) >= least), ([], True))
check('two sentences long are three of them', len([n for n in notes if re.search(r'\. [A-Z]', n)]), 3)
check('and a sentence the app does not know stays as it is, and spoils none beside it',
      i18n.translate_notes('Something new. Statutory deductions applied. Something else.', 'hi'),
      'Something new. %s Something else.' % i18n.translate_note('Statutory deductions applied.', 'hi'))

print('\n%s' % ('%d FAILED: %s' % (len(fails), fails) if fails else 'ALL PASS'))
sys.exit(1 if fails else 0)
