"""Two lines in the list of a worker's changes read as the app keeps them.

The report and the page of a worker list what was changed and when: a new rate,
a promotion, a corrected day. All of it is in Hindi but where the worker was put
to work. The app writes that down as

    project Sadak / site Khadaan       Assigned to project Sadak and site Khadaan

and showed it so. "project" and "site" are the app's words and Sadak and Khadaan
are the owner's, so the first are said in the reader's language now and the names
stay as they were typed. So does a note the owner typed, and a post called "site
supervisor", which is not a place anybody was put.

And the day an account begins was shown as it is stored, 2026-11-19, beside a last
day that read 19 Nov 2026. Both are said the same way now. A date somebody typed
in a note is that person's.

Every kind of change is made here through its own form and read back, on both
screens and in both languages.
"""
import os
import re
import sys
import tempfile
from datetime import timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import html
import logging

import i18n
import main  # noqa: F401
import bulk  # noqa: F401
import models as m
import routes as R
from app import app, db

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
TODAY = R.today_ist()
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS %s' % label)
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


# What the owner wrote begins with Zz, so that it can be told from the app's words.
PROJECTS = ('Zzsadak', 'Zzroad / Zzbridge', 'Zzmarch', 'Zzpul and site Zzdo')
with app.app_context():
    A = R.create_owner('Zz Malik', '9811100201', 'Zz Crusher', None, 'pehla12345').account_id
    P = [m.Project(account_id=A, name=n) for n in PROJECTS]
    S = m.Site(account_id=A, name='Zzkhadaan')
    db.session.add_all(P + [S])

    def man(n):
        w = m.Worker(account_id=A, worker_id='CO%d' % n, full_name='Zzramu', phone='900000000%d' % n, department='Construction', position='Zzhelper', employee_type='Contract',
                     overtime_enabled=False, pay_type='monthly', monthly_salary=15000, status='active', join_date=TODAY - timedelta(days=60))
        db.session.add(w)
        return w
    placed, changed = man(1), man(2)
    db.session.commit()
    PLACED, CHANGED, P, S = placed.id, changed.id, [p.id for p in P], S.id

owner = app.test_client()
owner.post('/login', data={'username': '9811100201', 'password': 'pehla12345'})


def put(**where):
    owner.post('/worker/%d/assign' % PLACED, data=where)


def change(**what):
    owner.post('/worker/%d/modify' % CHANGED, data=what)


def words(part):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'(?s)<!--.*?-->|<[^>]+>', ' ', part))).strip()


def report(worker, lang):
    """The list on the report, last change first: [(kind, change, note)]"""
    owner.post('/language/' + lang)
    page = owner.get('/worker/%d/report' % worker).get_data(as_text=True)
    title = i18n.translate('Promotions & Modification History', lang).replace('&', '&amp;')
    table = page[page.index('report-section-title">' + title):]
    return [tuple(words(td) for td in re.findall(r'(?s)<td[^>]*>(.*?)</td>', tr))[1:]
            for tr in re.findall(r'(?s)<tr>(.*?)</tr>', table[:table.index('</table>')])[1:]]


def profile(worker, lang):
    """The same on the worker's page, the last eight, as one text."""
    owner.post('/language/' + lang)
    page = owner.get('/worker/%d' % worker).get_data(as_text=True)
    part = page[page.index(i18n.translate('Modification History', lang) + '</h2>'):]
    return words(part[:part.index('</section>')])


print('\n== where a worker was put ==')
put(project_id=P[0], site_id=S)
put(project_id=P[0])
put(site_id=S)
put(project_id=P[1], site_id=S)
put(project_id=P[2])
put(site_id=S, notes='Zz kaam tez karna hai')
put(site_id=S, notes='Assigned to site for two weeks')
KIND = 'काम पर लगाया'
check('in Hindi, and the names as they were typed', report(PLACED, 'hi')[::-1], [
    (KIND, KIND + ': — → प्रोजेक्ट Zzsadak / साइट Zzkhadaan', 'प्रोजेक्ट Zzsadak और साइट Zzkhadaan पर लगाया'),
    (KIND, KIND + ': — → प्रोजेक्ट Zzsadak', 'प्रोजेक्ट Zzsadak पर लगाया'),
    (KIND, KIND + ': — → साइट Zzkhadaan', 'साइट Zzkhadaan पर लगाया'),
    (KIND, KIND + ': — → प्रोजेक्ट Zzroad / Zzbridge / साइट Zzkhadaan', 'प्रोजेक्ट Zzroad / Zzbridge और साइट Zzkhadaan पर लगाया'),
    (KIND, KIND + ': — → प्रोजेक्ट Zzmarch', 'प्रोजेक्ट Zzmarch पर लगाया'),
    (KIND, KIND + ': — → साइट Zzkhadaan', 'Zz kaam tez karna hai'),
    (KIND, KIND + ': — → साइट Zzkhadaan', 'Assigned to site for two weeks')])
check('in English as it was', report(PLACED, 'en')[::-1][:4], [
    ('Assignment', 'Assignment: — → project Zzsadak / site Zzkhadaan', 'Assigned to project Zzsadak and site Zzkhadaan'),
    ('Assignment', 'Assignment: — → project Zzsadak', 'Assigned to project Zzsadak'),
    ('Assignment', 'Assignment: — → site Zzkhadaan', 'Assigned to site Zzkhadaan'),
    ('Assignment', 'Assignment: — → project Zzroad / Zzbridge / site Zzkhadaan', 'Assigned to project Zzroad / Zzbridge and site Zzkhadaan')])
shown = profile(PLACED, 'hi')
check('on the page of the worker too', [x in shown for x in ('प्रोजेक्ट Zzsadak / साइट Zzkhadaan', 'प्रोजेक्ट Zzsadak और साइट Zzkhadaan पर लगाया')], [True, True])
check('  and no word of the app\'s in English there', re.findall(r'\bproject\b|\bsite\b(?! for two)|Assigned to(?! site for two)', shown), [])
put(project_id=P[3])
check('a project whose name reads like two places is not taken apart', report(PLACED, 'hi')[0][1], KIND + ': — → प्रोजेक्ट Zzpul and site Zzdo')

print('\n== every other change ==')
change(mod_type='promotion', new_position='site supervisor', new_salary='16000')
change(mod_type='promotion', new_position='project lead Zz')
change(mod_type='salary_change', new_salary='17000')
change(mod_type='leave_grant', days='1.5')
change(mod_type='other', description='Zz likha hua')
change(mod_type='other')
for kind in ('bonus', 'incentive', 'refreshment', 'extra_payment'):
    change(mod_type=kind, amount='100')
FORM = dict(
    full_name='Zzramu', phone='9000000003', department='Maintenance', position='Zzforeman', employee_type='Permanent',
    join_date=(TODAY - timedelta(days=50)).isoformat(), pay_type='daily', daily_rate='700', start_time='09:00', end_time='18:00', overtime_enabled='on',
    overtime_rate='70', overtime_type='hour', late_policy_enabled='on', late_deduction='5', late_deduction_type='minute', late_free_minutes='10',
    no_work_no_pay='on', closure_extra_pay_enabled='on', closure_calculation_method='daily_percent', closure_extra_percentage='50')
owner.post('/edit_worker/%d' % CHANGED, data=FORM)
owner.post('/worker/%d/deactivate' % CHANGED, data={'day': TODAY.isoformat()})
said = report(CHANGED, 'hi')
check('there are many kinds of them', len(said) > 15 and len({k for k, _, _ in said}) >= 9)
check('the posts are as they were typed', [c.split(': ')[1] for k, c, _ in said if k == 'तरक़्क़ी'], ['project lead Zz → Zzforeman', 'site supervisor → project lead Zz', 'Zzhelper → site supervisor'])
owners = ('site supervisor', 'project lead Zz')
left = []
for line in said:
    text = ' '.join(line)
    for typed in owners:
        text = text.replace(typed, '')
    left += [w for w in re.findall(r"[A-Za-z][A-Za-z'-]+", text) if not w.startswith('Zz') and w not in ('likha', 'hua')]
check('and nothing else in English', left, [])

print('\n== a day in it ==')
SHORT = {'en': 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(),
         'hi': 'जन फ़र मार्च अप्रै मई जून जुल अग सित अक्तू नव दिस'.split()}
FIRST, NEXT = TODAY - timedelta(days=40), TODAY - timedelta(days=9)
for begins in (FIRST.isoformat(), NEXT.isoformat(), ''):
    owner.post('/edit_worker/%d' % PLACED, data=dict(FORM, phone='9000000001', account_from=begins))
change(mod_type='other', description='Zz aaya 2026-11-19 ko')
for lang, began, last in (('en', 'Account Starts', 'Last Day'), ('hi', 'हिसाब शुरू', 'आख़िरी दिन')):
    said_as = lambda day: '%02d %s %d' % (day.day, SHORT[lang][day.month - 1], day.year)
    first, then, now = said_as(FIRST), said_as(NEXT), said_as(TODAY)
    lines = [c for _, c, _ in report(PLACED, lang)[::-1] if c.startswith(began)]
    check('the day an account begins, as anybody writes a day (%s)' % lang, lines,
          ['%s: — → %s' % (began, first), '%s: %s → %s' % (began, first, then), '%s: %s → —' % (began, then)])
    check('  and so on the page of the worker', '%s : %s → —' % (began, then) in profile(PLACED, lang))
    others = report(CHANGED, lang)
    check('  the last day reads the same', [c for _, c, _ in others if c.startswith(last)], ['%s: — → %s' % (last, now)])
    check('  a day in a note stays as it was typed', others[0][2], 'Zz aaya 2026-11-19 ko')
    check('  and no other is as it is stored', re.findall(r'\d{4}-\d\d-\d\d', ' '.join(' '.join(x) for x in report(PLACED, lang) + others[1:])), [])
with app.app_context():                 # "26" typed for the year, before that was looked at
    db.session.add(m.WorkerModification(account_id=A, worker_id=PLACED, mod_type='profile_edit', field_name='Account Starts', new_value='0026-11-19',
                                        effective_date=TODAY))
    db.session.commit()
check('what is no day of ours is shown as it was kept', report(PLACED, 'hi')[0][1], 'हिसाब शुरू: — → 0026-11-19')

print('\n%s' % ('%d FAILED: %s' % (len(fails), fails) if fails else 'ALL PASS'))
sys.exit(1 if fails else 0)
