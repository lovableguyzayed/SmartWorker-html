"""Whatever is typed into a box, the answer is a sentence and nothing is lost.

One "nan" for a sum, and the payroll, the transactions, every download and the
reminders of the whole business stopped opening, for good. A company phone box
with three numbers in it was refused by the live database, and with it the whole
form ("something went wrong"). A year typed as 26 was the year 26, and the money
written there was on no screen.

SQLite, which this runs on, would let all of them through by itself; what is
tested is that the app stops them first.

Runs on a database of its own, made here and thrown away.
"""
import io
import os
import re
import sys
import tempfile
from datetime import date, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import csv  # noqa: E402
import logging  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import excel  # noqa: E402
import i18n  # noqa: E402
import models as m  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
fails = []
T = R.today_ist()


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


with app.app_context():
    ACC = R.create_owner('Zz Malik', '9811102501', 'Zz', None, 'malik12345').account_id
    OTHER = R.create_owner('Zz Paraya', '9811102502', 'Zz B', None, 'malik12345').account_id
    w = m.Worker(account_id=ACC, worker_id='OV1', full_name='Zz Ek', phone='9811600001', department='Crushing', position='Helper',
                 employee_type='Daily Wage', status='active', join_date=T - timedelta(days=40), pay_type='daily', daily_rate=500,
                 start_time=time(9), end_time=time(18))
    theirs = m.Site(account_id=OTHER, name='Unki Jagah')
    db.session.add_all([w, theirs])
    db.session.commit()
    WHO, THEIRS = w.id, theirs.id
c = app.test_client()
c.post('/login', data={'username': '9811102501', 'password': 'malik12345'})
with c.session_transaction() as s:
    s['lang'] = 'en'


def said(path, **form):
    """(status, what the screen then says)"""
    r = c.post(path, data=form, headers={'Referer': 'http://localhost/settings', 'Accept': 'text/html'}, follow_redirects=True)
    page = r.get_data(as_text=True)
    return r.status_code, re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', re.sub(r'(?s)<(script|style).*?</\1>', ' ', page)))


def now(field):
    with app.app_context():
        return getattr(db.session.get(m.Worker, WHO), field)


def count(model):
    with app.app_context():
        return model.query.execution_options(include_all_tenants=True).filter_by(account_id=ACC).count()


print('== sums that are not sums ==')
for bad in ('nan', 'inf', '-inf', '1e308', '-5', '', 'abc'):
    code, page = said('/transactions/save', worker_id=WHO, txn_type='advance', amount=bad, date=T.isoformat())
    check('an advance of %r is not written' % bad, (code, count(m.WorkerTransaction)), (200, 0))
FORM = dict(full_name='Zz Ek', phone='9811600001', position='Helper', department='Crushing', employee_type='Daily Wage',
            join_date=(T - timedelta(days=40)).isoformat(), pay_type='daily', daily_rate='500', no_work_no_pay='on')
for field in ('daily_rate', 'half_day_rate', 'overtime_rate', 'late_deduction'):
    for bad in ('nan', 'inf', '1e308', '-1'):
        said('/edit_worker/%d' % WHO, **dict(FORM, overtime_enabled='on', late_policy_enabled='on', overtime_rate='50', **{field: bad}) if field != 'overtime_rate'
             else dict(FORM, overtime_enabled='on', overtime_rate=bad))
kept = [now(f) for f in ('daily_rate', 'half_day_rate', 'overtime_rate', 'late_deduction_per_day')]
check('nor is any rate in the form of a worker', [v is None or 0 <= v < 1e7 for v in kept], [True] * 4)
said('/worker/%d/modify' % WHO, mod_type='salary_change', new_salary='nan')
check('nor a raise', now('daily_rate'), 500.0)
check('every screen of the business still opens', [p for p in ('/payroll', '/transactions', '/dues', '/dashboard', '/payroll/export.xlsx', '/api/reminders',
      '/settings/backup', '/worker/%d/account' % WHO) if c.get(p).status_code != 200], [])

print('\n== days that are not days ==')
for bad in ('0026-12-01', '9999-12-31', '2026-02-31', 'kal'):
    said('/transactions/save', worker_id=WHO, txn_type='advance', amount='500', date=bad)
    said('/closures', date=bad, reason='Zz')
check('no money and no closed day is written on them', (count(m.WorkerTransaction), count(m.ClosureDay)), (0, 0))
said('/edit_worker/%d' % WHO, **dict(FORM, join_date='0026-01-01'))
check('and nobody joined in the year 26', now('join_date'), T - timedelta(days=40))

print('\n== longer than its place in the database ==')
code, page = said('/settings/company', name='Zz Crusher', phone='9876543210, 9876543211, 9876543212')
check('three numbers in the phone box: it says so', (code, 'one of the boxes is too long. At most 30 letters fit in it.' in page), (200, True))
code, page = said('/closures', date=T.isoformat(), reason='k' * 300)
check('a long reason for a closed day: the same', (code, 'At most 200 letters' in page, count(m.ClosureDay)), (200, True, 0))
got = c.post('/api/attendance/closure', data=dict(date=T.isoformat(), reason='k' * 300))
check('to a screen that asked by itself, in its own way', (got.status_code, got.is_json), (400, True))
check('and in Hindi', i18n.translate_flash('Not saved: one of the boxes is too long. At most 30 letters fit in it.', 'hi'),
      'सेव नहीं हुआ: एक ख़ाने में बहुत ज़्यादा लिखा है। उसमें 30 अक्षर तक आते हैं।')
limits = {m.CompanySetting: ('phone', 'email', 'gst_number'), m.ClosureDay: ('reason',), m.Site: ('name',), m.Department: ('name',)}
pages = c.get('/settings').get_data(as_text=True) + c.get('/closures').get_data(as_text=True)
wrong = []
for model, names in limits.items():
    for name in names:
        box = re.findall(r'<input[^>]*name="%s"[^>]*>' % name, pages)
        longest = {int(x) for b in box for x in re.findall(r'maxlength="(\d+)"', b)}
        column = model.__table__.columns.get(name)
        if column is None or not box or not longest or min(longest) > column.type.length:
            wrong.append((model.__name__, name, longest, column is not None and column.type.length))
check('the boxes themselves stop there', wrong, [])

print('\n== what is not there any more ==')
for form in (dict(site_id=99999), dict(project_id=99999), dict(site_id=THEIRS), dict(site_id=99999999999999999999)):
    code, page = said('/worker/%d/assign' % WHO, **form)
    check('put on %s: said, not written' % form, (code, count(m.ProjectAssignment)), (200, 0))
check('numbers too large for the database are simply not found', [c.get(p).status_code for p in (
    '/worker/99999999999999999999', '/transactions?worker=99999999999999999999', '/payroll/slip/99999999999999999999')], [404, 200, 404])
code, _ = said('/settings/attendance_user/99999999999999999999/toggle')
check('a login likewise', code, 404)
r = c.post('/settings/company', data=dict(name='Zz Crusher', logo=(io.BytesIO(b'<html>not a picture'), 'logo.png')),
           content_type='multipart/form-data', headers={'Accept': 'text/html'}, follow_redirects=True)
check('a file that only calls itself a picture', (r.status_code, c.get('/settings').status_code), (200, 200))

print('\n== the same thing pressed twice at the same moment ==')
with app.test_request_context('/api/mark_attendance', headers={'Accept': 'application/json'}):
    twice = R._refused_by_the_database(IntegrityError('insert', {}, Exception('UNIQUE constraint failed: attendance_records.worker_id')))
    gone = R._refused_by_the_database(IntegrityError('insert', {}, Exception('violates foreign key constraint')))
    check('the second is asked to look and come again, not told that it is broken', (twice[1], 'from another phone' in twice[0].get_json()['message']), (503, True))
    check('something deleted meanwhile: it says that', (gone[1], 'no longer there' in gone[0].get_json()['message']), (400, True))

print('\n== a closed day is what was chosen ==')
for n, kind in enumerate(('holiday', 'national', 'company', 'emergency', 'maintenance', 'other', 'zzz')):
    said('/closures', date=(T + timedelta(days=n + 1)).isoformat(), reason='Zz %s' % kind, type=kind)
with app.app_context():
    rows = m.ClosureDay.query.execution_options(include_all_tenants=True).filter_by(account_id=ACC).order_by(m.ClosureDay.date).all()
    check('every kind on the screen is kept, anything else is a holiday', [r.type for r in rows],
          ['holiday', 'national', 'company', 'emergency', 'maintenance', 'other', 'holiday'])
offered = re.findall(r'<option value="(\w+)"', re.search(r'(?s)<select name="type".*?</select>', c.get('/closures').get_data(as_text=True)).group(0))
check('and those are all the screen offers', sorted(offered), sorted(R.CLOSURE_TYPES))
for reason in ('Ek', 'Do'):
    c.post('/api/attendance/closure', data=dict(date=T.isoformat(), action='add', reason=reason, half_day='true' if reason == 'Do' else 'false'))
with app.app_context():
    rows = m.ClosureDay.query.execution_options(include_all_tenants=True).filter_by(account_id=ACC, date=T).all()
    check('written twice from the day it is still one closed day', [(r.reason, r.half_day) for r in rows], [('Do', True)])

print('\n== a name that Excel would take for a sum ==')
with app.app_context():
    db.session.add(m.Worker(account_id=ACC, worker_id='OV2', full_name='=1+1', phone='+919811600002', department='@Loading', position='-Helper',
                            employee_type='Daily Wage', status='active', join_date=T, pay_type='daily', daily_rate=500))
    db.session.commit()
book = load_workbook(io.BytesIO(c.get('/export_data.xlsx').data))
cell = next(row[1] for row in book['Workers'].iter_rows() if row[0].value == 'OV2')
check('in the workbook it is a name', (cell.value, cell.data_type), ('=1+1', 's'))
text = c.get('/payroll/export.csv').data.decode('utf-8')
line = next(row for row in csv.reader(io.StringIO(text.lstrip('\ufeff'))) if row and row[0] == 'OV2')
check('in the CSV too', line[1:4], ["'=1+1", "'@Loading", "'-Helper"])
check('  which says it is in Hindi letters', text.startswith('\ufeff'))
check('  a phone number and a loss stay as they are', [excel.words(x) for x in ('+91 98116-00002', '-450', 'रामू', '')], ['+91 98116-00002', '-450', 'रामू', ''])

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
