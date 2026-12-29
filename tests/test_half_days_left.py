"""Half a day that stayed at half of an old rate: the owner is asked, once.

Until Step 61 a raise written on the form left half a day where it was. The box
is folded away and came filled in, so 600 to 700 left it at 300, and every half
day from then on was worth 50 too little. A first rate written later left it at
nought. New raises are right; whoever was raised before then is still on it.

The list of changes says what the rate was, so those can be told from the ones
whose half day was agreed apart. The owner is shown both sums and says which is
right (half_days_left in routes.py). Checked here to the rupee: who is asked and
who is not, that the sum on the button is what is owed after it, a month that is
paid, two raises, one still to come, a press sent twice, and both languages.

Runs on a database of its own, made here and thrown away.
"""
import html
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import main  # noqa: E402,F401
import authguard  # noqa: E402
import i18n  # noqa: E402
import models as m  # noqa: E402
import reminders  # noqa: E402
import routes as R  # noqa: E402
import terms  # noqa: E402
from app import app, db  # noqa: E402

logging.disable(logging.ERROR)
app.config['WTF_CSRF_ENABLED'] = False
fails = []

# A Wednesday, with days of the month on both sides of it.
TODAY = date(2026, 12, 16)
for module in (R, terms, m, reminders):
    if hasattr(module, 'today_ist'):
        module.today_ist = lambda: TODAY
DAY = timedelta(days=1)


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


def login(mobile, lang='en'):
    authguard.reset_for_tests()
    c = app.test_client()
    c.post('/login', data={'username': mobile, 'password': 'malik12345'})
    return speak(c, lang)


def speak(c, lang):
    with c.session_transaction() as s:
        s['lang'] = lang
    return c


def account(mobile, name):
    with app.app_context():
        acc = R.create_owner(name, mobile, name, None, 'malik12345').account_id
    return acc, login(mobile)


A, owner = account('9811101901', 'Zz Malik')
B, other = account('9811101902', 'Zz Paraya')
ID = {}
#: The 5th and the 15th of each month are half days, the rest whole ones.
HALVES = (5, 15)


def worker(name, raises=((600.0, 700.0, date(2026, 11, 10)),), dated=False, acc=A, first=date(2026, 11, 1), **kw):
    """Raised as the form did it until Step 61: the new rate on the row, half a
    day as it was, the old rate in the list of changes. ``dated``: since 26
    December 2026 what held before is kept too, with its last day."""
    row = dict(account_id=acc, worker_id='HD%d' % len(ID), full_name='Zz ' + name, phone='98112%05d' % len(ID),
               department='Crushing', position='Helper', employee_type='Daily Wage', status='active', join_date=first,
               pay_type='daily', daily_rate=raises[-1][1] if raises else 700.0, half_day_rate=300.0,
               start_time=time(9), end_time=time(18), no_work_no_pay=True, created_at=datetime.combine(first, time(8)))
    with app.app_context():
        w = m.Worker(**dict(row, **kw))
        db.session.add(w)
        db.session.flush()
        for old, new, day in raises:
            db.session.add(m.WorkerModification(
                account_id=acc, worker_id=w.id, mod_type='salary_change', field_name='Daily Rate',
                old_value=None if old is None else str(old), new_value=str(new), description='Daily Rate changed',
                effective_date=day, created_at=datetime.combine(min(day, TODAY), time(10))))
            if dated:
                db.session.add(m.WorkerTerms(
                    account_id=acc, worker_id=w.id, until=day - DAY, terms=json.dumps(dict(terms.of(w), daily_rate=old)),
                    created_at=datetime.combine(min(day, TODAY), time(10))))
        day = first
        while day <= (w.left_on or TODAY - DAY):
            half = day.day in HALVES
            db.session.add(m.AttendanceRecord(
                account_id=acc, worker_id=w.id, date=day, status='present', leave_type='half' if half else None,
                check_in_time=datetime.combine(day, time(9)), check_out_time=datetime.combine(day, time(13 if half else 18))))
            day += DAY
        db.session.commit()
        ID[name] = w.id


def seen(name, fn):
    with app.test_request_context('/'):
        R.g.account_id = A
        return fn(db.session.get(m.Worker, ID[name]))


def owed(name):
    return seen(name, lambda w: R.worker_ledger(w)['outstanding'])


def month(name, number, key='base_pay'):
    first = date(2026, number, 1)
    last = (first + timedelta(days=32)).replace(day=1) - DAY
    return seen(name, lambda w: R.calculate_pay_summary(w, m.AttendanceRecord.query.filter(
        m.AttendanceRecord.worker_id == w.id, m.AttendanceRecord.date >= first,
        m.AttendanceRecord.date <= last).order_by(m.AttendanceRecord.date).all(), first, last)[key])


def paid(name, number, part=None):
    """The month saved and paid, whole or in part, as Payroll does it."""
    owner.post('/payroll/save', data={'month': number, 'year': 2026})
    owner.post('/api/bulk/payroll', data={'action': 'paid', 'ids': str(ID[name]), 'month': number, 'year': 2026})
    if part:
        with app.app_context():
            row = m.PayrollRecord.query.execution_options(include_all_tenants=True).filter_by(
                worker_id=ID[name], month=number).one()
            row.paid_amount, row.status = part, 'pending'
            db.session.commit()


def page(c=None):
    return (c or owner).get('/payroll/half-days').get_data(as_text=True)


def card(name, c=None):
    found = re.search(r'(?s)data-half-day="%d".*?</section>' % ID[name], page(c))
    return found and found.group(0)


def words(text):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', text))).strip()


def sums(name):
    """What would be owed, by the two buttons: half of the rate, and as it is."""
    return [float(x.replace(',', '')) for x in re.findall(r'Still owed: ₹([\d,.]+)', words(card(name)))]


def answer(name, which, c=None, shown=None):
    if shown is None:
        shown = html.unescape(re.search(r'name="shown" value="([^"]*)"', card(name)).group(1))
    return (c or owner).post('/worker/%d/half-day-rate' % ID[name], data={'answer': which, 'shown': shown},
                             follow_redirects=True).get_data(as_text=True)


def edit(name, **kw):
    """The edit form as the browser sends it, with these boxes changed."""
    with app.app_context():
        w = db.session.get(m.Worker, ID[name])
        form = dict(full_name=w.full_name, phone=w.phone, position=w.position, department=w.department,
                    employee_type=w.employee_type, join_date=w.join_date.isoformat(), pay_type='daily',
                    daily_rate=w.daily_rate, half_day_rate=w.half_day_rate, no_work_no_pay='on',
                    start_time='09:00', end_time='18:00')
    form.update(kw)
    return owner.post('/edit_worker/%d' % ID[name], data=form, follow_redirects=True).get_data(as_text=True)


def lines(name):
    """The list of changes, latest first, as the screen has it."""
    found = owner.get('/worker/%d' % ID[name]).get_data(as_text=True)
    found = re.search(r'(?s)Modification History.*?</section>', found).group(0)
    return [words(x) for x in re.findall(r'(?s)<div class="p-3 bg-gray-50 rounded-xl">(.*?)</div>\s*</div>\s*(?=<div class="p-3|</div>)', found)]


def half(name):
    return seen(name, lambda w: w.half_day_rate)


print('Who is asked')
worker('Raju')                                                          # 600 to 700, half a day still 300
worker('Pehla', raises=((None, 600.0, date(2026, 12, 1)),), half_day_rate=0.0)
worker('Kam', raises=((700.0, 600.0, date(2026, 11, 10)),), half_day_rate=350.0)
worker('Alag', half_day_rate=320.0)                                     # half of nothing it ever was
worker('Theek', half_day_rate=350.0)
worker('Khali', half_day_rate=None)
worker('Shuru', raises=())                                              # 300 for 700 since the day they came
worker('Mahina', pay_type='monthly', daily_rate=None, monthly_salary=15000.0, half_day_rate=300.0)
worker('Gaya', status='inactive', left_on=date(2026, 12, 8))
worker('GayaDiya', status='inactive', left_on=date(2026, 11, 28))
paid('GayaDiya', 11)
worker('GayaPoora', first=date(2026, 11, 6), status='inactive', left_on=date(2026, 11, 14))     # not one half day
worker('Paraya', acc=B)
asked = re.findall(r'data-half-day="(\d+)"', page())
check('raised, given a first rate, or lowered, with half a day left where it was; and who left and is still owed',
      sorted(asked), sorted(str(ID[n]) for n in ('Raju', 'Pehla', 'Kam', 'Gaya')))
bell = owner.get('/notifications').get_data(as_text=True)
check('behind the bell, with how many', 'Half a day at the old rate: 4 workers' in words(bell))
check('not on Home', 'Half a day' in words(owner.get('/dashboard').get_data(as_text=True)), False)
check('it says what is what', words(card('Raju')).split(' Half of the rate')[0].split('> ', 1)[1],
      'Zz Raju Rate ₹700, half a day ₹300 That is half of the old rate, ₹600. Half days still to be paid: 4')
check('nothing of an old rate for a first one', 'old rate' in card('Pehla'), False)

print('The sum on a button is what is owed after it')
# November has 28 whole days and 2 halves, December 13 and 2 until yesterday.
check('both sums, for a raise', sums('Raju'), [41 * 700 + 4 * 350.0, 41 * 700 + 4 * 300.0])
check('  a first rate', sums('Pehla'), [41 * 600 + 4 * 300.0, 41 * 600.0])
check('  a rate that went down', sums('Kam'), [41 * 600 + 4 * 300.0, 41 * 600 + 4 * 350.0])
check('looking changes nothing', [owed('Raju'), half('Raju')], [41 * 700 + 4 * 300.0, 300.0])
before = {n: sums(n) for n in ('Raju', 'Pehla', 'Kam', 'Gaya')}
told = {n: words(answer(n, 'half')) for n in ('Raju', 'Pehla', 'Kam')}
check('pressed: owed what the button said', {n: owed(n) for n in told}, {n: before[n][0] for n in told})
check('  and it is said', 'Zz Raju: half a day is half of the rate from 01 Nov 2026: ₹350. Still owed: ₹30,100.' in told['Raju'])
check('  and written in the list of changes', lines('Raju')[0].endswith('Half Day Rate : ₹300 → ₹350'))
check('not asked again', [n for n in told if card(n)], [])
shown = html.unescape(re.search(r'name="shown" value="([^"]*)"', card('Gaya')).group(1))
answer('Gaya', 'keep')
check('kept: nothing moves', [owed('Gaya'), half('Gaya')], [before['Gaya'][1], 300.0])
check('  it is written down, and is no change', ['Half a day stays ₹300' in lines('Gaya')[0], '→' in lines('Gaya')[0]], [True, False])
check('  and that was the last', ['data-half-day' in page(), 'data-half-days-left' in owner.get('/notifications').get_data(as_text=True)],
      [False, False])

print('Pressed again, or from an old screen')
again = answer('Gaya', 'half', shown=shown)
check('answered already: nothing is changed', ['This has been answered already.' in again, half('Gaya')], [True, 300.0])
worker('Beech')
shown = html.unescape(re.search(r'name="shown" value="([^"]*)"', card('Beech')).group(1))
edit('Beech', daily_rate=800, terms_from='today')                       # on another phone
said = answer('Beech', 'half', shown=shown)
check('the rate was changed meanwhile: not written, and it says so', ['The rate was changed meanwhile.' in said, half('Beech')], [True, 300.0])
check('  the screen has the new one', 'Rate ₹800, half a day ₹300' in words(card('Beech')))
check('an answer that is neither: nothing', [answer('Beech', 'x') and half('Beech')], [300.0])
worker('Phir')
with app.app_context():
    db.session.add(m.WorkerModification(account_id=A, worker_id=ID['Phir'], mod_type='other', field_name=R.HALF_SEEN, new_value='250.0'))
    db.session.commit()
check('answered for another sum than it is now: asked', bool(card('Phir')))
answer('Phir', 'keep')
check('  and not after this one', card('Phir'), None)

print('From which day')
worker('Dated', dated=True, raises=((600.0, 700.0, date(2026, 12, 3)),))
check('from the day of the raise', 'From 03 Dec 2026' in words(card('Dated')))
was = month('Dated', 11)
answer('Dated', 'half')
check('  the days before it are as they were', [was, month('Dated', 11)], [28 * 600 + 2 * 300.0] * 2)
check('  and the ones after it are right', month('Dated', 12), 2 * 600 + 11 * 700 + 2 * 350.0)
worker('DoBaar', dated=True, raises=((600.0, 650.0, date(2026, 11, 10)), (650.0, 700.0, date(2026, 12, 10))))
check('raised twice: both halves are on the button', 'Half of the rate: ₹325, ₹350' in words(card('DoBaar')))
now = sums('DoBaar')
answer('DoBaar', 'half')
check('  each rate has its own', [month('DoBaar', 11), month('DoBaar', 12), owed('DoBaar') == now[0]],
      [8 * 600 + 300 + 20 * 650 + 325.0, 8 * 650 + 325 + 5 * 700 + 350.0, True])
check('  and its own line in the list of changes', [x.split(' Half Day Rate')[0][-11:] + x.split(':')[1] for x in lines('DoBaar')[:2]],
      ['10 Dec 2026 ₹300 → ₹350', '10 Nov 2026 ₹300 → ₹325'])
worker('Aage', dated=True, raises=((600.0, 700.0, date(2026, 12, 20)),))
check('a raise still to come: from its day', 'From 20 Dec 2026' in words(card('Aage')))
answer('Aage', 'half')
check('  today half a day is what it was', [seen('Aage', lambda w: R._half_of(terms.on(w, TODAY + n * DAY))) for n in (0, 5)],
      [300.0, 350.0])

print('A month that is paid stays')
worker('Diya')
paid('Diya', 11)
text = words(card('Diya'))
check('from after it, and what is not made good is said', ['From 01 Dec 2026' in text, 'Half days still to be paid: 2' in text,
      'Half days in months already paid: 1, ₹50 less in all' in text], [True] * 3)
was, now = month('Diya', 11), sums('Diya')
answer('Diya', 'half')
check('  November as it was paid, December right', [month('Diya', 11), owed('Diya')], [was, now[0]])
check('  the worker page tells the two apart', 'Half day: ₹300' in words(
    re.search(r'(?s)id="spells".*?</section>', owner.get('/worker/%d' % ID['Diya']).get_data(as_text=True)).group(0)))
worker('KuchDiya')
paid('KuchDiya', 11)
paid('KuchDiya', 12, part=5000)
check('part of this month is paid: from today', 'From 16 Dec 2026' in words(card('KuchDiya')))
was = owed('KuchDiya')
answer('KuchDiya', 'half')
note = month('KuchDiya', 12, 'policy_note')
check('  nothing that is over moves, and the payslip says it', [owed('KuchDiya') == was,
      'Half a day: ₹300 until 15 Dec 2026, ₹350 from 16 Dec 2026.' in note], [True, True])
check('  in Hindi with no English left', re.findall('[A-Za-z]{3,}', i18n.translate_notes(note, 'hi')), [])

print('Both questions of one worker, in either order')
for name, first in (('Pehle', 'half'), ('Baad', 'old')):
    worker(name)
    if first == 'half':
        answer(name, 'half')
    owner.post('/worker/%d/old-rate' % ID[name], data={'answer': 'old'})
    if first == 'old':
        answer(name, 'half')
right = 8 * 600 + 300 + 20 * 700 + 350 + 13 * 700 + 2 * 350.0
check('the old days at the old rate and its half, the rest at the new', [owed('Pehle'), owed('Baad')], [right, right])
for name, first in (('PehleDiya', 'half'), ('BaadDiya', 'old')):
    worker(name)
    paid(name, 11)
    if first == 'half':
        answer(name, 'half')
    owner.post('/worker/%d/old-rate' % ID[name], data={'answer': 'old'})
    if first == 'old':
        answer(name, 'half')
spells = [seen(n, lambda w: [(str(until), t['daily_rate'], t['half_day_rate']) for until, t in terms.kept(w)] + [(w.daily_rate, w.half_day_rate)])
          for n in ('PehleDiya', 'BaadDiya')]
check('  with a month paid between the two: the same either way', spells,
      [[('2026-11-09', 600.0, 300.0), ('2026-11-30', 700.0, 300.0), (700.0, 350.0)]] * 2)

print('What the owner writes in the box is an answer too')
worker('Haath', half_day_rate=350.0)
edit('Haath', half_day_rate=300, terms_from='today')
check('300 written by hand for 700: not asked about', [half('Haath'), card('Haath')], [300.0, None])
check('  and it is in the list of changes', lines('Haath')[0].endswith('Half Day Rate : ₹350 → ₹300'))
edit('Haath', daily_rate=800, terms_from='today')
check('  raised after that: it was agreed apart, and stays', [half('Haath'), card('Haath')], [300.0, None])
worker('Saath', half_day_rate=350.0)
edit('Saath', daily_rate=800, terms_from='today')
check('a raise today takes half a day with it, in one line', [half('Saath'), card('Saath'), 'Half Day Rate' in ' '.join(lines('Saath'))],
      [400.0, None, False])
worker('Phone')
edit('Phone', phone='9811209999', terms_from='today')
check('another box saved is no answer', bool(card('Phone')))

print('Who may')
with app.app_context():
    for mobile, kw in (('9811101903', dict(role='attendance')), ('9811101904', dict(role='worker', worker_id=ID['Phone']))):
        user = m.User(username='zz' + mobile, email=mobile + '@x.test', phone=mobile, full_name='Zz', account_id=A, **kw)
        user.set_password('malik12345')
        db.session.add(user)
    db.session.commit()
shown = html.unescape(re.search(r'name="shown" value="([^"]*)"', card('Phone')).group(1))
for who, c in (('a munshi', login('9811101903')), ('the worker', login('9811101904'))):
    there = c.get('/payroll/half-days'), c.post('/worker/%d/half-day-rate' % ID['Phone'], data={'answer': 'half', 'shown': shown})
    check('%s neither sees it nor answers, and is sent to a screen of theirs' % who,
          [[x.status_code for x in there], any('half-days' in x.location or 'notifications' in x.location for x in there), half('Phone')],
          [[302, 302], False, 300.0])
check('another business sees only its own', [re.findall(r'data-half-day="(\d+)"', page(other)), other.post(
    '/worker/%d/half-day-rate' % ID['Phone'], data={'answer': 'half', 'shown': shown}).status_code, half('Phone')],
      [[str(ID['Paraya'])], 404, 300.0])

print('The phone says it once a week')
with app.test_request_context('/'):
    from flask_login import login_user
    login_user(m.User.query.execution_options(include_all_tenants=True).filter_by(phone='9811101901').one())
    R.g.account_id = A
    found = [x for x in reminders.plan(now=datetime.combine(TODAY, time(8)))[1] if x['kind'] == 'stuck_work']
check('on Wednesday, with the names, and it opens the question',
      [line for line in (found[0]['title'] + '\n' + found[0]['body']).split('\n') if 'Half a day' in line],
      ['Half a day at the old rate: Zz Beech, Zz Phone'])

print('In Hindi')
speak(owner, 'hi')
bell = words(re.search(r'(?s)data-half-days-left.*?</section>', owner.get('/notifications').get_data(as_text=True)).group(0))
screen = words(re.search(r'(?s)<main.*?</main>', page()).group(0))
kept = words(answer('Phone', 'keep'))
line = words(re.search(r'(?s)बदलाव का इतिहास.*?</section>', owner.get('/worker/%d' % ID['Phone']).get_data(as_text=True)).group(0))
check('the card', ['आधे दिन का रेट पुराना:' in bell, re.findall('[A-Za-z]{3,}', bell.split('>', 1)[1])], [True, []])
check('the screen', ['रेट का आधा करें: ₹350' in screen, '₹300 ही रखें' in screen,
                     [w for w in re.findall('[A-Za-z]{3,}', screen) if w not in ('Beech', 'Phone')]], [True, True, []])
check('the answer', 'Zz Phone: आधे दिन के ₹300 ही रहेंगे।' in kept)
check('the list of changes', ['आधे दिन का रेट देख लिया' in line, 'आधे दिन के ₹300 ही रहेंगे' in line], [True, True])
said = words(answer('Beech', 'half'))
check('the other answer, of two rates', 'Zz Beech: 01 नव 2026 से आधा दिन रेट का आधा: ₹350, ₹400। देना बाक़ी: ₹30,100।' in said)

print('\n%d failed' % len(fails) if fails else '\nall passed')
sys.exit(1 if fails else 0)
