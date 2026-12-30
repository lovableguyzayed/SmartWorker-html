"""One name for one thing in English, and "1 worker", not "1 workers".

The same man was a Worker on one screen and an Employee on the next, his slip a
Payroll Slip and a Payslip, his work a Position, a Role and a Designation; the
owner was an Administrator; a holiday was a Closure here and a closed day there.
And a count was said as "3 worker(s)" or "1 workers". In Hindi none of that
shows: each thing has its one word there, and nouns do not change with a count.

So: every sentence of the screens and of the server is read for the words that
were given up; every sentence with a count in it is said for one and for three;
and then the screens themselves are read, for everybody who can sign in.

Runs on a database of its own, made here and thrown away.
"""
import ast
import html
import io
import json
import os
import re
import sys
import tempfile
from datetime import timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
sys.path[:0] = [ROOT, HERE]
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import openpyxl  # noqa: E402
from jinja2 import Environment  # noqa: E402

import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import authguard  # noqa: E402
import full_business  # noqa: E402
import i18n  # noqa: E402
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from timeutil import today_ist  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


#: Given up, and what is said instead.
GIVEN_UP = {r'employees?\b': 'worker', r'payroll slips?\b': 'payslip', r'(administrator|admin)\b': 'owner', r'positions?\b': 'designation',
            r'closures?\b': 'closed day', r'(he|his|him)\b': 'they, their, them', r'/project rate\b': '/project'}
OLD = re.compile(r'(?<![\w/@#.-])(?:%s)' % '|'.join(GIVEN_UP), re.I)
#: A figure and the plural of what it counts.
PLURAL = re.compile(r'(%\(\w+\)[sdg]|%[ndg]|\{\w+\}) (?:[a-z]+ )?(workers|days|months|hours|minutes|seconds|entries|records|payments|photos|screens|names|tries|things)\b')
#: Never said of one.
ALWAYS_MANY = {
    '%(n)s things are waiting for you': 'one thing is said by its own name',
    'In %(n)s days the database closes': 'the last is "Tomorrow the database closes"',
    '%(sum)s owed for %(days)s days': 'fifteen at least', '%(sum)s owed for %(days)s days or more': 'fifteen at least',
    '%(days)s days: %(sum)s': 'fifteen at least',
    'Only the {n} names on this phone were looked through. The others can be found when the internet is back.': 'a whole page of them',
    'Coming: {n} of {all} screens': 'some seventy of them',
    'From {x} to {x} is {x} hours of work. Check the times.': 'asked only from sixteen hours on',
    'Up to {x} minutes late or early: not cut on {x} day(s).': 'a note that is kept: said by its pattern, below',
}

print('== the sentences ==')
READS = Environment(extensions=['jinja2.ext.i18n', 'jinja2.ext.do'])
TEMPLATES = os.path.join(ROOT, 'templates')
screens, unsaid = {}, []
for name in sorted(os.listdir(TEMPLATES)):
    if name.endswith('.html'):
        body = open(os.path.join(TEMPLATES, name), encoding='utf-8').read()
        for line, _fn, text in READS.extract_translations(body, gettext_functions=('_', 'noun')):
            if isinstance(text, str):
                screens.setdefault(text, '%s:%d' % (name, line))
        # A count belongs inside: _('…(s)…') % {…}, or |replace('%n', …).
        for call in re.finditer(r"""_\(\s*('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")\s*\)(\s*%|\|replace\('%n')?""", body):
            if '(s)' in call.group(1) and not call.group(2):
                unsaid.append((name, call.group(1)[:60]))
check('the screens were read', len(screens) > 1200)
check('none has a word that was given up', {at: t for t, at in screens.items() if OLD.search(t)}, {})
check('none counts in the plural only', {at: t for t, at in screens.items() if PLURAL.search(t) and t not in ALWAYS_MANY}, {})
check('and each count is put where it belongs', unsaid, [])


def server_sentences():
    """What the server says, each slot of an f-string as {}. Not what is told to
    a log, the database or the next programmer."""
    quiet = {'debug', 'info', 'warning', 'error', 'exception', 'critical', 'print', 'compile', 'text', 'execute', 'route'}
    for name in ('routes.py', 'bulk.py', 'reminders.py', 'salary.py', 'terms.py', 'restore.py', 'account_delete.py', 'authguard.py'):
        tree = ast.parse(open(os.path.join(ROOT, name), encoding='utf-8').read())
        skip = {id(x) for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, 'attr', getattr(n.func, 'id', '')) in quiet
                and not (isinstance(n.func, ast.Name) and n.func.id == 'flash') for x in ast.walk(n)}
        skip |= {id(n.body[0].value) for n in ast.walk(tree) if getattr(n, 'body', None) and isinstance(n.body, list) and isinstance(n.body[0], ast.Expr)}
        skip |= {id(x) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for x in ast.walk(n) if x is not n}
        for n in ast.walk(tree):
            if id(n) in skip:
                continue
            if isinstance(n, ast.JoinedStr):
                text = ''.join(v.value if isinstance(v, ast.Constant) else '{x}' for v in n.values)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                text = n.value
            else:
                continue
            if re.search('[a-z]{2}:? |[A-Z][a-z]+$', text) and not text.startswith('no: '):
                yield text, '%s:%d' % (name, n.lineno)


server = dict(server_sentences())
check('the server was read', len(server) > 500)
#: Kept in the database as it always was; said otherwise on the screen (below).
STORED = 'Closure day extra pay ({x}% via {x}) applied.'
check('nor does the server say one', {at: t for t, at in server.items() if OLD.search(t) and t != STORED}, {})
check('nor count in the plural only', {at: t for t, at in server.items() if PLURAL.search(t) and t not in ALWAYS_MANY}, {})
check('those that may are all still said', [t for t in ALWAYS_MANY if t not in screens and t not in server], [])

print('\n== one of them, and three ==')
SLOT = r'(?:%\(\w+\)[sdg]|%[sdgn]|\{\w*\})'


def of(text, n):
    text = re.sub(SLOT + r'(?= of ' + SLOT + r' [a-z]+\(s\))|' + SLOT + r'(?=(?: [a-z-]+){0,2} [a-z]+\(s\))', str(n), text)
    return i18n.translate_note(re.sub(SLOT, 'X', text), 'en')


counted = sorted({t for t in [*screens, *server] if '(s)' in t and 'account(s), ' not in t})
check('there are plenty', len(counted) > 60)
check('none keeps its (s)', [t for t in counted for n in (1, 3) if '(s)' in of(t, n)], [])
nouns = lambda t: re.findall(r'([a-z]+)\(s\)', t)
check('one is one', [of(t, 1) for t in counted for noun in nouns(t) if re.search(r'(?<![\w.])1 (?:[a-z-]+ ){0,2}(?:%ss|%sies|%s (?:are|were|have))\b' % (noun, noun[:-1], noun), of(t, 1))], [])
check('and three are three', [of(t, 3) for t in counted for noun in nouns(t) if re.search(r'(?<![\w.])3 (?:[a-z-]+ ){0,2}%s\b' % noun, of(t, 3))], [])
#: Where more than the noun changes. Read them: this is what a person sees.
for text, one, three in (
        ('%(count)s worker(s) have their own rule. It stays.', '1 worker has their own rule. It stays.', '3 workers have their own rule. It stays.'),
        ('%(n)s worker(s) are waiting.', '1 worker is waiting.', '3 workers are waiting.'),
        ('%n worker(s) already have money paid against this month.', '1 worker already has money paid against this month.',
         '3 workers already have money paid against this month.'),
        ('%(count)s worker(s) have left, but %(days)s unmarked day(s) are still being paid.', '1 worker has left, but 1 unmarked day is still being paid.',
         '3 workers have left, but 3 unmarked days are still being paid.'),
        ('%(hours)s overtime hour(s) are recorded this month with no overtime rate set, for %(count)s worker(s).',
         '1 overtime hour is recorded this month with no overtime rate set, for 1 worker.',
         '3 overtime hours are recorded this month with no overtime rate set, for 3 workers.'),
        ('%d entry(s) were left out, because their worker is not in the backup.', '1 entry was left out, because their worker is not in the backup.',
         '3 entries were left out, because their worker is not in the backup.'),
        ('{x} worker(s) were marked already. Nothing was changed for them.', '1 worker was marked already. Nothing was changed for them.',
         '3 workers were marked already. Nothing was changed for them.'),
        ('%d day(s) of this month were never marked and are charged as absences.', '1 day of this month never marked, counted as absent.',
         '3 days of this month never marked, counted as absent.'),
        ('Joined %s, so %d of %d day(s) are eligible: ', 'Joined X, so 1 of 1 day is eligible: ', 'Joined X, so 3 of 3 days are eligible: ')):
    check('is still said: ' + text[:50], text in screens or text in server)
    check('  ' + one, [of(text, 1), of(text, 3)], [one, three])
check('what is no whole number is many, less than nothing counts the same',
      [i18n.counted(t) for t in ('0.5 day(s)', '1.0 day(s)', '-1 day(s)', '+2 day(s)', '0 day(s)', '1,001 worker(s)', '21 day(s)', '1 of 30 day(s) are counted')],
      ['0.5 days', '1.0 day', '-1 day', '+2 days', '0 days', '1,001 workers', '21 days', '1 of 30 days is counted'])
check('a (s) of somebody else is left', [i18n.counted(t) for t in ('Belt(s) broken', 'Ward 1(s)', 'HS001 worker(s)')], ['Belt(s) broken', 'Ward 1(s)', 'HS001 worker(s)'])
check('put in with %, with replace, and in a message', [i18n.translate('%(n)s worker(s)', 'en') % {'n': 1}, i18n.translate('For %n worker(s) of %t.', 'en').replace('%n', '1').replace('%t', '9'),
                                                       i18n.translate_flash('Put on 1 worker(s).', 'en'), i18n.translate_policy('1 day(s) per month', 'en')],
      ['1 worker', 'For 1 worker of 9.', 'Put on 1 worker.', '1 day per month'])
check('the Hindi hangs on the sentence as it is written', i18n.translate('%(n)s worker(s) are waiting.', 'hi') % {'n': 1}, '1 मज़दूर इंतज़ार में हैं।')

print('\n== what an old month was saved with ==')
for note, en, hi in (
        ('Closure day extra pay (50% via daily percent) applied.', 'Closed day bonus (50%) added.', 'बंदी के दिन काम करने का ज़्यादा पैसा जुड़ा (50%)।'),
        ('1 half day(s) count as 0.5 day(s) absent.', '1 half day, counted as 0.5 days absent.', '1 आधे दिन, यानी 0.5 दिन की ग़ैरहाज़िरी।'),
        ('Daily rate ₹1,462 x 26 day(s) basis = ₹38,012.', 'Daily rate ₹1,462 x 26 days = ₹38,012.', 'दिहाड़ी ₹1,462 × 26 दिन = ₹38,012।'),
        ('Up to 1 minutes late or early: not cut on 1 day(s).', 'Up to 1 minute late or early: not cut on 1 day.', '1 मिनट तक की देर माफ़: 1 दिन पैसा नहीं कटा।')):
    check(en, [i18n.translate_note(note, 'en'), i18n.translate_note(note, 'hi')], [en, hi])
run = 'Full monthly salary ₹15,000.50 applies. 1 day(s) of this month were never marked and are charged as absences. Final payable: ₹15,000.50 - ₹500 = ₹14,500.50.'
check('several in a row', i18n.translate_notes(run, 'en'),
      'Full monthly salary ₹15,000.50 applies. 1 day of this month never marked, counted as absent. Final payable: ₹15,000.50 - ₹500 = ₹14,500.50.')

print('\n== the screens ==')
OWNER, MUNSHI, WORKER, HEAD, NEW = '9811105401', '9811105402', '9811105403', '9811105404', '9811105405'
TODAY = today_ist()
with app.app_context():
    A = full_business.make(m, R, db, TODAY, (OWNER, MUNSHI, WORKER, HEAD))
    R.create_owner('Arun Mehta', NEW, 'Himalaya Stone Works', None, full_business.PASSWORD)
    first = m.Worker.query.execution_options(include_all_tenants=True).filter_by(account_id=A).order_by(m.Worker.id).first()
    for field, new in (('Worker Category', 'Contract'), ('Leave Balance', '+1 day(s)')):
        db.session.add(m.WorkerModification(account_id=A, worker_id=first.id, mod_type='other', field_name=field, new_value=new, effective_date=TODAY))
    # Raised once, and half a day was not: the question at /payroll/half-days.
    raised = m.Worker.query.execution_options(include_all_tenants=True).filter_by(account_id=A, pay_type='daily', status='active').order_by(m.Worker.id).first()
    raised.half_day_rate = raised.daily_rate / 2 - 50
    db.session.add(m.WorkerModification(account_id=A, worker_id=raised.id, mod_type='salary_change', field_name='Daily Rate', old_value=str(raised.daily_rate - 100),
                                        new_value=str(raised.daily_rate), description='Daily Rate changed', effective_date=TODAY - timedelta(days=40)))
    # Long past its last day, and called finished with no day written: the question at /payroll/late-jobs.
    mason = m.Worker.query.execution_options(include_all_tenants=True).filter_by(account_id=A, pay_type='project').first()
    wall = m.Project(account_id=A, name='Retaining Wall', status='completed', deadline=TODAY - timedelta(days=60), penalty_type='fixed', penalty_value=2500)
    db.session.add(wall)
    db.session.flush()
    db.session.add(m.ProjectAssignment(account_id=A, worker_id=mason.id, project_id=wall.id, start_date=TODAY - timedelta(days=75)))
    db.session.add(m.WorkerModification(account_id=A, worker_id=mason.id, mod_type='other', field_name='Project Delay Penalty', new_value='Ganga Bridge Foundation',
                                        description='The penalty stays as it was.', effective_date=TODAY))
    db.session.commit()
I = full_business.months(app, m, TODAY, OWNER)
authguard.reset_for_tests()
PAST = (TODAY - timedelta(days=4)).isoformat()
SEEN = {
    None: ['/login', '/register', '/forgot-password', '/privacy', '/nothing-here'],
    OWNER: ['/dashboard', '/workers', '/workers?left=1', '/add_worker', '/scan', '/attendance', '/attendance?date=' + PAST, '/payroll', '/payroll/preview',
            '/payroll/old-rates', '/payroll/half-days', '/payroll/late-jobs', '/payroll/twice', '/dues', '/transactions', '/transactions/twice', '/closures', '/assignments', '/notifications', '/settings', '/settings/absence', '/settings/round', '/settings/late-fine', '/settings/departments',
            '/settings/shift', '/settings/restore', '/reminders', '/profile', '/account/delete', '/api/reminders', '/api/worker_lookup?code=',
            *[shape % I[n] for shape in ('/worker/%d', '/worker/%d/account', '/worker/%d/report', '/worker_attendance/%d', '/id_card/%d', '/edit_worker/%d', '/payroll/slip/%d')
              for n in range(10)], '/worker/%d/login/powers' % I[3]],
    MUNSHI: ['/dashboard', '/attendance', '/workers', '/scan', '/profile', '/worker/%d' % I[0], '/payroll', '/api/worker_lookup?code=XX'],
    WORKER: ['/me', '/me/payslip', '/worker/%d/account' % I[0], '/api/reminders'],
    HEAD: ['/me', '/me/team', '/scan'],
    NEW: ['/dashboard', '/workers', '/attendance', '/payroll', '/dues', '/transactions', '/closures', '/assignments', '/settings', '/settings/departments',
          '/settings/departments/first'],
}
#: The addresses, the names of functions and of fields: nobody sees those.
UNSEEN = re.compile(r'^(?:/|dv[A-Z]|[a-z_]+$|https?:)|^/dashboard ')


def said_on(page):
    """The words on a page: what is printed, what its scripts will print, and
    what is read out to somebody who cannot see it."""
    if page.is_json:
        found = []

        def dig(x):
            if isinstance(x, dict):
                [dig(v) for v in x.values()]
            elif isinstance(x, list):
                [dig(v) for v in x]
            elif isinstance(x, str):
                found.append(x)
        dig(page.get_json())
        return found
    body = re.sub(r'<style\b.*?</style>|<!--.*?-->', ' ', page.get_data(as_text=True), flags=re.S)
    script = ' '.join(re.findall(r'<script\b[^>]*>(.*?)</script>', body, flags=re.S))
    body = re.sub(r'<script\b.*?</script>', ' ', body, flags=re.S)
    found = [json.loads('"%s"' % x) for x in re.findall(r'"((?:[^"\\\n]|\\.)*)"', re.sub(r"\\'", "'", script)) if '\\x' not in x]
    found += re.findall(r'(?:aria-label|title|placeholder|alt|data-(?:confirm|ms-[a-z]+|words))="([^"]*)"', body)
    found += re.sub(r'<[^>]+>', '\n', body).split('\n')
    return [x for x in (re.sub(r'\s+', ' ', html.unescape(x)).strip() for x in found) if x and not UNSEEN.search(x)]


def phone(who, lang):
    c = app.test_client()
    c.post('/language/' + lang)
    if who:
        c.post('/login', data={'username': who, 'password': full_business.PASSWORD})
        c.post('/language/' + lang)
    return c


words, wrong, looked = {}, [], 0
for who, paths in SEEN.items():
    c = phone(who, 'en')
    for path in paths:
        page = c.get(path, follow_redirects=True)
        looked += 1
        for text in said_on(page):
            words.setdefault((who, path), []).append(text)
            if OLD.search(text) or '(s)' in text or re.search(r'(?<![\w.,₹/:-])1 (?:workers|days|months|hours|minutes|records|entries)\b', text):
                wrong.append((path, text[:120]))
check('all %d of them, for everybody' % looked, [looked, len(words) == looked], [sum(map(len, SEEN.values())), True])
check('nothing on them that was given up, no (s), no "1 workers"', wrong, [])
on = lambda path, who=OWNER: words[(who, path)]
check('the kinds of worker begin with a capital', [t for t in ('Full time', 'Part time', 'Contract', 'Temporary', 'Daily wage') if t not in on('/workers')], [])
check('a contract is so much a project', '₹45,000/project' in on('/workers'))
check('in the middle of a sentence no capital', 'New daily rate (₹)' in on('/worker/%d' % I[0]))
check('the owner is the owner', ['Owner Account' in on('/profile'), on('/profile')[on('/profile').index('Role') + 1]], [True, 'Owner'])
check('a slip is a payslip', 'Payslip' in on('/payroll/slip/%d' % I[0]))
check('work is a designation', ['Designation' in on('/worker/%d' % I[0]), 'Designation (the work they do)' in on('/add_worker')], [True, True])
history = ' | '.join(on('/worker/%d' % I[0]))
check('a change written down in the old words', ['Worker Type' in history, 'Worker Category' in history, '+1 day' in history], [True, False, True])

print('\n== what is said after a button ==')
c = phone(OWNER, 'en')
c.post('/closures', data={'date': (TODAY + timedelta(days=9)).isoformat(), 'reason': 'Holi', 'type': 'holiday', 'duration': 'full'})
check('a closed day', 'Closed day added successfully' in ' '.join(said_on(c.get('/closures'))))
with app.app_context():
    shut = m.ClosureDay.query.execution_options(include_all_tenants=True).filter_by(account_id=A, reason='Holi').one().id
for action, said in (('lock', 'Locked attendance on 1 closed day.'), ('unlock', 'Unlocked attendance on 1 closed day.'), ('delete', 'Deleted 1 closed day.')):
    check(said, [x['text'] for x in c.post('/api/bulk/closures', data={'action': action, 'ids': str(shut)}).get_json()['messages']], [said])
got = [x['text'] for x in c.post('/api/attendance/bulk', data={'bulk_action': '1', 'action': 'present', 'status': 'present', 'date': TODAY.isoformat()}).get_json()['messages']]
check('several marked at once: no (s) in the answer', [got != [], [t for t in got if '(s)' in t]], [True, []])
check('one who may not is sent to the owner', 'Please ask the owner to make changes.' in ' '.join(said_on(phone(MUNSHI, 'en').get('/payroll', follow_redirects=True))))

print('\n== the papers ==')


def sheet(path, n=0):
    book = openpyxl.load_workbook(io.BytesIO(c.get(path).get_data()))
    return [[str(v) for v in row if v not in (None, '')] for row in book.worksheets[n].iter_rows(values_only=True)]


for path in ('/payroll/export.xlsx', '/export_data.xlsx', '/dues/export.xlsx'):
    cells = [v for row in sheet(path) for v in row]
    check(path, [v for v in cells if OLD.search(v) or '(s)' in v or re.search(r'\b1 (?:workers|records)\b', v)], [])
top = lambda path: next(row for row in sheet(path) if 'Worker ID' in row)
check('the headings of the payroll', ['Designation' in top('/payroll/export.xlsx'), 'Closed Day Bonus' in top('/payroll/export.xlsx')], [True, True])
check('and of the workers', ['Designation' in top('/export_data.xlsx'), 'Worker Type' in top('/export_data.xlsx')], [True, True])
for path in ('/payroll/export.csv', '/export_data'):
    first_line = c.get(path).get_data(as_text=True).split('\n')[0]
    check(path, ['Designation' in first_line, OLD.findall(first_line)], [True, []])

print('\n%d failed: %s' % (len(fails), '; '.join(fails)) if fails else '\nAll good')
sys.exit(1 if fails else 0)
