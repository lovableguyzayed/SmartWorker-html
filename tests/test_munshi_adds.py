"""A munshi writes down a new worker; the owner writes the pay.

Somebody new at the gate in the morning could only be added by the owner, so a
munshi could not mark them until the owner had time. Now a munshi may add one,
if the owner has said so for that login in Settings: the name and the mobile,
and nothing else that is sent. The owner hears of it the same day, and until a
rate is written it is asked for behind the bell.

Two faults about money were in the way, and were there for the owner's own
workers too. Measured on somebody added on Sunday, whose first rate, 600, was
written on Tuesday:

    the two days worked before that         0, not 1,200   ("from today" was chosen beforehand)
    half a day                              0, not 300     (half of no rate was kept as nought)

And after any raise written on that form, half a day stayed half of the old
rate: 600 to 700 left it at 300.

What a munshi's phone does without a signal is in test_munshi_adds_phone.py.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
from datetime import datetime, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
DATABASE = os.environ.get('TEST_DATABASE_URL')          # another kind of database, to try it on
os.environ['DATABASE_URL'] = DATABASE or 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import logging  # noqa: E402
import timeutil  # noqa: E402

# Ten in the morning on a Tuesday: a week in which the weekly reminder is still to come.
AHEAD = datetime(2026, 12, 29, 10, 0) - datetime.now()


class Clock(datetime):
    @staticmethod
    def now(tz=None):
        return datetime.now(tz) + AHEAD


timeutil.datetime = Clock

import main  # noqa: E402,F401
import authguard  # noqa: E402
import models as m  # noqa: E402
import reminders  # noqa: E402
import routes as R  # noqa: E402
import tenancy  # noqa: E402
import terms  # noqa: E402
from app import SCHEMA_PATCHES, app, db  # noqa: E402
from flask_login import login_user  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
T = timeutil.today_ist()
DAY = timedelta(days=1)
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


OWNER, IMRAN, SITEA, BOTH, PROJ, OTHER, THEIRS, LABOUR = ['98111061%02d' % n for n in range(1, 9)]
with app.app_context():
    owner = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345')
    ACC = owner.account_id
    THEM = R.create_owner('Yy Malik', OTHER, 'Yy', None, 'malik12345').account_id

    def login(phone, name, account=ACC, **more):
        user = m.User(username=phone, email=phone + '@x.test', phone=phone, full_name=name, account_id=account, **{'role': 'attendance', **more})
        user.set_password('malik12345')
        db.session.add(user)
        db.session.flush()
        return user.id

    A, B, C = [m.Site(account_id=ACC, name=name) for name in ('क्रशर प्लांट', 'खदान', 'पुराना गोदाम')]
    C.status = 'archived'
    db.session.add_all([A, B, C])
    db.session.flush()
    P = m.Project(account_id=ACC, name='सड़क', site_id=B.id)
    db.session.add(P)
    db.session.flush()
    WHO = {'imran': login(IMRAN, 'इमरान'), 'sitea': login(SITEA, 'सलमान', assigned_site_ids='%d,%d' % (A.id, C.id)),
           'both': login(BOTH, 'दिनेश', assigned_site_ids='%d,%d' % (A.id, B.id)), 'proj': login(PROJ, 'मोहन', assigned_project_ids=str(P.id)),
           'theirs': login(THEIRS, 'उनका', account=THEM)}
    for n, (name, where, status) in enumerate([('अशोक', A, 'active'), ('बबलू', A, 'active'), ('गोपाल', B, 'active'), ('हरीश', B, 'inactive')]):
        w = m.Worker(account_id=ACC, worker_id='CR00%d' % (n + 1), full_name=name, phone='981110620%d' % n, department='Crusher', position='हेल्पर', employee_type='Daily Wage',
                     status=status, join_date=T - 60 * DAY, pay_type='daily', daily_rate=500, half_day_rate=250, start_time=time(9), end_time=time(18), late_free_minutes=10,
                     left_on=T - 20 * DAY if status == 'inactive' else None)
        db.session.add(w)
        db.session.flush()
        db.session.add(m.ProjectAssignment(account_id=ACC, worker_id=w.id, site_id=where.id, start_date=T - 60 * DAY))
    # A worker with a login of their own, who marks two others.
    login(LABOUR, 'अशोक', role='worker', worker_id=m.Worker.query.filter_by(full_name='अशोक').first().id, can_mark_attendance=True, assigned_worker_ids='2,3')
    db.session.commit()
    SITE = {'A': A.id, 'B': B.id, 'C': C.id, 'P': P.id}


def person(phone, lang='hi'):
    authguard.reset_for_tests()
    client = app.test_client()
    client.post('/login', data={'username': phone, 'password': 'malik12345'})
    client.post('/language/' + lang)
    return client


def every(model, **by):
    return db.session.query(model).execution_options(include_all_tenants=True).filter_by(**by).all()


def man(name):
    with app.app_context():
        return [dict(id=w.id, code=w.worker_id, phone=w.phone, rate=w.pay_rate, half=w.half_day_rate, kind=w.pay_type, since=(w.join_date - T).days, status=w.status,
                     bank=w.bank_account_number, old=w.opening_balance, start=w.account_from, dept=w.department, job=w.position, type=w.employee_type,
                     photo=w.profile_image, card=bool(w.qr_code), shift=(w.start_time, w.end_time, w.late_free_minutes),
                     at=[(a.site_id, a.project_id, a.status) for a in w.assignments], terms=terms.of(w)) for w in every(m.Worker, full_name=name)]


def add(client, name, phone, headers=None, **more):
    return client.post('/add_worker', data=dict(full_name=name, phone=phone, **more), headers=headers or {}, follow_redirects=not headers)


def words(answer):
    page = answer.get_data(as_text=True)
    return ' '.join(re.sub(r'<[^>]+>', ' ', re.sub(r'(?s)<(script|style)\b.*?</\1>', ' ', page)).split())


def rows(client, path='/attendance'):
    return re.findall(r'class="ep-name">([^<]+)<', client.get(path).get_data(as_text=True))


def switch(client, who, to):
    return client.post('/settings/attendance_user/%d/may_add' % WHO[who], data={'to': to}, follow_redirects=True)


def may(who):
    with app.app_context():
        return db.session.get(m.User, WHO[who]).can_add_workers


def as_owner(what):
    with app.test_request_context('/'):
        login_user(db.session.get(m.User, m.User.query.filter_by(phone=OWNER).first().id))
        tenancy.set_request_account()
        return what()


def owed(name):
    return as_owner(lambda: R.worker_ledger(m.Worker.query.filter_by(full_name=name).first())['outstanding'])


malik, imran = person(OWNER), person(IMRAN)

print('== until the owner says so, nothing is different ==')
check('the column is empty on a login from before, and that is no', (dict(SCHEMA_PATCHES['users'])['can_add_workers'], may('imran')), ('BOOLEAN', None))
page = add(imran, 'चोरी', '9811106300')
check('a munshi who adds is told to ask the owner, and nobody is made', ('मालिक' in words(page), man('चोरी')), (True, []))
for path in ('/attendance', '/attendance?search=xyz', '/workers', '/workers?search=xyz', '/dashboard', '/profile'):
    check('nothing on %s leads there' % path, 'add_worker' in imran.get(path).get_data(as_text=True), False)
check('nor is there a place for one kept on the phone', 'id="ep-new"' in imran.get('/attendance').get_data(as_text=True), False)
check('the owner\'s own screens have it as before', [('add_worker' in malik.get(path).get_data(as_text=True)) for path in ('/attendance', '/workers', '/dashboard')], [True] * 3)

print('\n== the switch ==')
page = malik.get('/settings').get_data(as_text=True)
check('beside each munshi: no', re.findall(r'data-may-add="(\w+)"', page), ['no'] * 4)
check('one of them is allowed', ('इमरान अब नए मज़दूर जोड़ सकते हैं।' in words(switch(malik, 'imran', 'yes')), may('imran'), may('sitea')), (True, True, None))
switch(malik, 'imran', 'yes')
check('the same press once more does not undo it', may('imran'), True)
switch(malik, 'imran', 'no')
check('and it can be taken back', (may('imran'), '/add_worker' in imran.get('/attendance').get_data(as_text=True)), (False, False))
for who in ('imran', 'sitea', 'both', 'proj'):
    switch(malik, who, 'yes')
switch(imran, 'imran', 'no')
check('a munshi cannot press it', may('imran'), True)
check('nor the owner of another business', (switch(person(OTHER), 'imran', 'no').status_code, may('imran')), (404, True))
with app.app_context():
    ME, HEAD = [m.User.query.filter_by(phone=phone).first().id for phone in (OWNER, LABOUR)]
malik.post('/settings/attendance_user/%d/may_add' % HEAD, data={'to': 'yes'})
malik.post('/settings/attendance_user/%d/may_add' % ME, data={'to': 'yes'})
with app.app_context():
    check('nor is it for anybody but a munshi', [db.session.get(m.User, one).can_add_workers for one in (HEAD, ME)], [None, None])

print('\n== the name and the mobile, and nothing else that is sent ==')
form = imran.get('/add_worker').get_data(as_text=True)
check('the form has only those', sorted(set(re.findall(r'<(?:input|select)[^>]* name="(\w+)"', form)) - {'csrf_token', 'join_date'}), ['full_name', 'phone'])
check('the screens lead to it now', [(what in imran.get(path).get_data(as_text=True)) for path, what in (
    ('/attendance', '<a href="/add_worker" class="ep-add">'), ('/attendance?search=xyz', '<a href="/add_worker"'), ('/workers', '<a href="/add_worker"'))], [True] * 3)
check('and the phone fetches it ahead', '/add_worker' in re.search(r'data-ahead="([^"]*)"', imran.get('/dashboard').get_data(as_text=True)).group(1).split())
page = add(imran, '  राजू   कश्यप ', '+91 98111 06301', pay_type='monthly', daily_rate='9999', monthly_salary='90000', bank_account_number='123456789012', bank_ifsc='HDFC0001234',
           opening_amount='50000', account_from='2026-12-01', join_date='2026-01-01', department='Office', position='Manager', aadhaar_number='123412341234', employee_type='Full Time')
raju = man('राजू कश्यप')
check('made once, on today, with the number put right', [(r['phone'], r['since'], r['status'], r['card']) for r in raju], [('9811106301', 0, 'active', True)])
check('no rate, whatever was sent, nor an old balance, nor a bank', [raju[0][k] for k in ('rate', 'kind', 'old', 'start', 'bank', 'photo')], [0.0, 'daily', None, None, None, None])
check('in the department most are in, with the next number of it', (raju[0]['dept'], raju[0]['code'], raju[0]['job'], raju[0]['type']), ('Crusher', 'CR005', 'मज़दूर', 'Daily Wage'))
check('on the hours of the business', raju[0]['shift'], (time(9), time(18), 10))
check('it is said, with the number, and not a word about pay', ('मज़दूर राजू कश्यप जुड़ गया, आईडी: CR005' in words(page), '₹' in words(page), 'रेट' in words(page), 'मज़दूरी' in words(page)), (True, False, False, False))
check('first on the list of the day, for the munshi and for the owner', (rows(imran)[0], rows(malik)[0]), ('राजू कश्यप', 'राजू कश्यप'))
imran.post('/mark_attendance', data={'worker_id': raju[0]['id'], 'date': T.isoformat(), 'status': 'present'})
with app.app_context():
    check('and is marked like anybody else', [(r.status, r.date) for r in every(m.AttendanceRecord, worker_id=raju[0]['id'])], [('present', T)])
check('then they are one of the others', rows(imran)[0] != 'राजू कश्यप')
check('nothing is made without a name, or without a number', (add(imran, '', '9811106302').status_code, add(imran, 'बिना नंबर', '').status_code, man('बिना नंबर')), (200, 200, []))
check('  and that is said', 'ये भरें: फ़ोन।' in words(add(imran, 'बिना नंबर', ' ')))

print('\n== a munshi who looks after some places ==')
sitea, both, proj = person(SITEA), person(BOTH), person(PROJ)
check('one place: it is not asked', 'name="place"' in sitea.get('/add_worker').get_data(as_text=True), False)
add(sitea, 'एक साइट', '9811106310')
check('the new worker is put there, so the munshi sees them', (man('एक साइट')[0]['at'], rows(sitea)[0]), ([(SITE['A'], None, 'active')], 'एक साइट'))
check('  and one of another place does not', 'एक साइट' in rows(proj), False)
check('two places: it is asked, and only those two', re.findall(r'<option value="([^"]*)"', both.get('/add_worker').get_data(as_text=True).split('name="place"')[1]),
      ['', 'site-%d' % SITE['A'], 'site-%d' % SITE['B']])
check('without an answer nobody is made', ('ये भरें: साइट।' in words(add(both, 'दो साइट', '9811106311')), man('दो साइट')), (True, []))
check('nor with a place that is not theirs', ('ये भरें: साइट।' in words(add(both, 'दो साइट', '9811106311', place='site-%d' % SITE['C'])), man('दो साइट')), (True, []))
add(both, 'दो साइट', '9811106311', place='site-%d' % SITE['B'])
check('with one, there; whoever started today leads, by name', (man('दो साइट')[0]['at'], rows(both)[:2]), ([(SITE['B'], None, 'active')], ['एक साइट', 'दो साइट']))
add(proj, 'सड़क वाला', '9811106312')
check('a project counts as a place, with its site', (man('सड़क वाला')[0]['at'], rows(proj)), ([(SITE['B'], SITE['P'], 'active')], ['सड़क वाला']))

print('\n== somebody who is here already ==')
page = add(imran, 'राजू  कश्यप', '09811106301')
check('the same name and number: not made twice, and said with the number they have', (len(man('राजू कश्यप')), 'राजू कश्यप पहले से सूची में हैं, आईडी: CR005' in words(page)), (1, True))
page = add(imran, 'राजू का भाई', '9811106301')
check('another name on that number is another person, and that is said', (len(man('राजू का भाई')), 'यह नंबर राजू कश्यप (CR005) का भी है।' in words(page)), (1, True))
page = add(sitea, 'गोपाल', '9811106202')
check('one of another place is not made twice either', (len(man('गोपाल')), 'किसी और साइट पर' in words(page)), (1, True))
check('  nor is a munshi told whose number it is there', 'गोपाल' in words(add(sitea, 'नया नाम', '9811106202')), False)
page = add(imran, 'हरीश', '9811106203')
check('somebody who has left: the owner takes them back', (len(man('हरीश')), man('हरीश')[0]['status'], 'ये पहले यहाँ काम करके छोड़ चुके हैं।' in words(page)), (1, 'inactive', True))
add(imran, 'हरीश', '9811106203')
page = words(malik.get('/notifications'))
check('  who is told, once', (page.count('हरीश (CR004) — काम पर वापस आए'), '“काम छोड़ चुके” खोलकर उन्हें वापस लें' in page), (1, True))

print('\n== what the phone is told, for an entry that waited on it ==')
ref = {'X-Once': 'munshi-harish-0001', 'X-Waited': '60', 'Accept': 'application/json'}
said = add(imran, 'हरीश', '9811106203', headers=ref).get_json()
check('not accepted, with the reason', (said['success'], 'मालिक' in said['messages'][0]['text']), (False, True))
malik.post('/worker/%d/deactivate' % man('हरीश')[0]['id'], data={'to': 'active', 'day': T.isoformat()})
said = add(imran, 'हरीश', '9811106203', headers=ref).get_json()
check('sent again after the owner has taken them back, it is them', (said['success'], said.get('worker', {}).get('code'), man('हरीश')[0]['status']), (True, 'CR004', 'active'))
said = add(imran, 'देर से', '9811106320', headers={'X-Once': 'munshi-late-0001', 'X-Waited': '86400', 'Accept': 'application/json'}).get_json()
check('added on the phone yesterday, they are here since yesterday', (said['success'], said['worker']['name'], man('देर से')[0]['since']), (True, 'देर से', -1))
switch(malik, 'sitea', 'no')
said = add(sitea, 'बंद के बाद', '9811106321', headers={'X-Once': 'munshi-off-00001', 'X-Waited': '60', 'Accept': 'application/json'}).get_json()
check('the switch turned off meanwhile: not accepted, and why', (said['success'], 'मालिक' in said['messages'][0]['text'], man('बंद के बाद')), (False, True, []))
switch(malik, 'sitea', 'yes')

print('\n== who else ==')
labour = person(LABOUR)
labour.post('/add_worker', data={'full_name': 'अपना आदमी', 'phone': '9811106330'})
check('a worker\'s own login cannot, though it marks others', man('अपना आदमी'), [])
add(person(THEIRS), 'दूसरे का', '9811106331')
check('nor a munshi of another business who was not allowed', man('दूसरे का'), [])
check('nobody signed in: the sign-in screen', app.test_client().get('/add_worker').headers['Location'].startswith('/login'))

print('\n== the owner hears of it ==')
MADE = ['देर से', 'नया नाम', 'राजू का भाई', 'सड़क वाला', 'दो साइट', 'एक साइट', 'राजू कश्यप']
page = malik.get('/notifications').get_data(as_text=True)
card = re.search(r'(?s)<section data-new-men.*?</section>', page).group(0)
check('behind the bell are those without a rate, the latest first', re.findall(r'break-words">([^<]+)<', card), MADE)
check('  each leads to the form where it is written', re.findall(r'href="/edit_worker/(\d+)"', card), [str(man(name)[0]['id']) for name in MADE])
check('  and in the list is who wrote them down', 'राजू कश्यप (CR005) — नया मज़दूर' in words(malik.get('/notifications')) and 'दिनेश · खदान' in page)
with app.app_context():
    check('on the bell it is one thing, not one for each and again for the list', [n.title for n in every(m.Notification, is_read=False) if n.title.endswith('new worker')], [])
check('  and it is on it', as_owner(lambda: bool(R.bell_notices()['new_men'])))
check('in English the list says "New worker"', 'राजू कश्यप (CR005) — New worker' in words(person(OWNER, 'en').get('/notifications')))


def plan(phone=OWNER, now=None):
    def look():
        login_user(m.User.query.filter_by(phone=phone).first())
        tenancy.set_request_account()
        return [(i['title'], i['body'], i['url'], i['now']) for i in reminders.plan(now=now)[1] if i['kind'] == 'new_men']
    with app.test_request_context('/', headers={'Accept-Language': 'hi'}):
        from flask import session
        session['lang'] = 'hi'
        return look()


check('and the phone says it at once', plan(), [('नया मज़दूर: देर से, नया नाम और 5', 'उनका रेट लिखें। तब तक उनके दिनों का पैसा नहीं जुड़ेगा।', '/notifications', True)])
check('  not to the munshi', plan(IMRAN), [])
check('  nor for ever: after a week the weekly reminder has it', plan(now=timeutil.now_ist() + 8 * DAY), [])
malik.post('/add_worker', data={'full_name': 'मालिक का', 'phone': '9811106340', 'position': 'x', 'department': 'Crusher', 'employee_type': 'Daily Wage', 'pay_type': 'daily', 'join_date': T.isoformat()})
malik.post('/worker/%d/modify' % man('मालिक का')[0]['id'], data={'mod_type': 'other', 'description': 'पुराने हैं'})
check('whom the owner adds without a rate is not news to the owner', 'मालिक का' in [w.full_name for w in as_owner(R.new_men_to_price)], False)
check('a munshi has none of it', 'data-new-men' in imran.get('/notifications', follow_redirects=True).get_data(as_text=True), False)

print('\n== the first rate ==')


def since(name, days):
    """As if they had been written down so many days ago, and worked."""
    with app.app_context():
        w = every(m.Worker, full_name=name)[0]
        w.join_date, w.created_at = T - days * DAY, timeutil.now_ist() - days * DAY
        for a in w.assignments:
            a.start_date = w.join_date
        for n in range(days, 0, -1):
            db.session.add(m.AttendanceRecord(account_id=w.account_id, worker_id=w.id, date=T - n * DAY, status='present',
                                              check_in_time=datetime.combine(T - n * DAY, time(9)), check_out_time=datetime.combine(T - n * DAY, time(18))))
        db.session.commit()
        return w.id


def sends(name, **more):
    """The owner's form as it comes to them, with what they write."""
    page = malik.get('/edit_worker/%d' % man(name)[0]['id']).get_data(as_text=True)
    now = man(name)[0]
    half = re.search(r'(?s)id="daily-policy-settings".*?name="half_day_rate"\s+value="([^"]*)"', page).group(1)
    beforehand = re.findall(r'name="terms_from" value="(\w+)" checked', page)
    data = dict(full_name=name, phone=now['phone'], position=now['job'], department=now['dept'], employee_type=now['type'], join_date=(T + now['since'] * DAY).isoformat(),
                account_from='', pay_type='daily', daily_rate='', half_day_rate=half, half_day_grace_minutes='20', no_work_no_pay='on', start_time='09:00', end_time='18:00',
                late_free_minutes='10', closure_calculation_method='daily_percent', closure_extra_percentage='0')
    if beforehand:
        data['terms_from'] = beforehand[0]
    data.update(more)
    data = {key: value for key, value in data.items() if value is not None}
    return page, half, beforehand, malik.post('/edit_worker/%d' % now['id'], data=data, follow_redirects=True)


since('राजू कश्यप', 2)
page, half, beforehand, answer = sends('राजू कश्यप', daily_rate='600')
check('the form says who wrote them down, and when', 'इमरान ने जोड़ा, 27 दिसंबर 2026 को।' in words(malik.get('/edit_worker/%d' % man('देर से')[0]['id'])) or 'इमरान ने जोड़ा' in re.sub(r'<[^>]+>', '', page))
check('it asks from which day, and the first day is chosen beforehand', (beforehand, 'यह रेट किस दिन से गिना जाए?' in page, 'पहले दिन से, 27' in page, 'शुरू से' in re.search(r'(?s)id="terms-choices".*?</fieldset>', page).group(0)),
      (['start'], True, True, False))
check('no half day is shown before there is a rate', half, '')
check('the days worked before it was written are paid: 2 x 600, and today', owed('राजू कश्यप'), 1800.0)
check('  and it is said', 'रेट पहले दिन से गिना जाएगा: 27 दिस 2026' in words(answer))
check('half a day is half of it', man('राजू कश्यप')[0]['half'], 300.0)
check('no old rate is kept for days that had none', as_owner(lambda: terms.kept(m.Worker.query.filter_by(full_name='राजू कश्यप').first())), [])
check('nor is it taken for a rate that was changed', as_owner(lambda: len(R.rates_changed_before())), 0)
check('they are behind the bell no more', 'राजू कश्यप' in [w.full_name for w in as_owner(R.new_men_to_price)], False)

since('एक साइट', 3)
sends('एक साइट', daily_rate='600', terms_from='today')
check('the owner may still say "from today"', (owed('एक साइट'), len(as_owner(lambda: terms.kept(m.Worker.query.filter_by(full_name='एक साइट').first())))), (0.0, 1))
since('दो साइट', 3)
sends('दो साइट', daily_rate='600', terms_from=None)
check('a form that does not ask, kept on a phone from before: from the first day', owed('दो साइट'), 1800.0)
since('सड़क वाला', 3)
malik.post('/worker/%d/modify' % man('सड़क वाला')[0]['id'], data={'mod_type': 'salary_change', 'new_salary': '600', 'effective_date': ''})
check('written on the worker\'s page, with no day: from the first day, and half a day with it', (owed('सड़क वाला'), man('सड़क वाला')[0]['half'] in (None, 300.0)), (1800.0, True))
since('राजू का भाई', 3)
malik.post('/worker/%d/modify' % man('राजू का भाई')[0]['id'], data={'mod_type': 'salary_change', 'new_salary': '600', 'effective_date': (T - DAY).isoformat()})
check('  with a day: from that day', owed('राजू का भाई'), 600.0)
since('मालिक का', 2)
with app.app_context():         # as every one of these was kept until now
    every(m.Worker, full_name='मालिक का')[0].half_day_rate = 0.0
    db.session.commit()
page, half, beforehand, answer = sends('मालिक का', daily_rate='600')
check('the owner\'s own, added without a rate before this: the same', (beforehand, half, owed('मालिक का'), man('मालिक का')[0]['half']), (['start'], '0', 1200.0, 300.0))
check('  and the form does not say a munshi wrote them down', ('ने जोड़ा' in words(malik.get('/edit_worker/%d' % man('देर से')[0]['id'])), 'ने जोड़ा' in re.sub(r'<[^>]+>', '', page)), (True, False))

# Had a rate once, which was emptied by mistake: the days it held are still at it.
sends('गोपाल', daily_rate='')
as_was = owed('गोपाल')
page, half, beforehand, answer = sends('गोपाल', daily_rate='600')
check('somebody whose rate was emptied and is written again has had one: "from today"', (beforehand, 'rate-wanted' in page, len(as_owner(lambda: terms.kept(m.Worker.query.filter_by(full_name='गोपाल').first())))), (['today'], False, 1))
page = words(malik.get('/worker/%d' % man('देर से')[0]['id']))
check('the box on the worker\'s page says from which day an empty one counts', ('ख़ाली छोड़ें तो पहले दिन से गिना जाएगा।' in page, 'ख़ाली छोड़ें तो पहले दिन से' in words(malik.get('/worker/%d' % man('बबलू')[0]['id']))), (True, False))
check('in the owner\'s list one press leads to the form, for those only', re.findall(r'href="/edit_worker/(\d+)" data-write-rate', malik.get('/workers').get_data(as_text=True)),
      [str(man(name)[0]['id']) for name in sorted(['देर से', 'नया नाम'])])

print('\n== a raise ==')
page, half, beforehand, answer = sends('बबलू', daily_rate='700')
check('somebody with a rate: "from today", as it was', (beforehand, 'यह बदलाव किस दिन से गिना जाए?' in page or 'किस दिन से' in page, 'rate-wanted' in page), (['today'], True, False))
check('left as it came, half a day is half of the new rate', (half, man('बबलू')[0]['half']), ('250', 350.0))
sends('बबलू', half_day_rate='320', daily_rate='700')
check('one agreed apart is kept', man('बबलू')[0]['half'], 320.0)
sends('बबलू', daily_rate='800')
check('  and stays at the next raise', man('बबलू')[0]['half'], 320.0)

print('\n== put right, and taken away ==')
check('the worker\'s list of changes says who wrote them down', 'इमरान ने जोड़ा' in words(malik.get('/worker/%d' % man('राजू कश्यप')[0]['id'])))
add(both, 'गलती से', '9811106350', place='site-%d' % SITE['A'])
malik.post('/worker/%d/delete' % man('गलती से')[0]['id'])
check('one added by mistake can be deleted by the owner', man('गलती से'), [])
english = person(IMRAN, 'en')
page = add(english, 'Raju Two', '9811106360')
check('in English as well', ('Worker Raju Two added successfully with ID: CR0' in words(page), man('Raju Two')[0]['job']), (True, 'Worker'))
check('on what a munshi may do', 'Add a new worker' in words(english.get('/profile')))
check('and what is said when the signal goes: new workers stay on the phone too', 'Attendance, payments and new workers stay on this phone' in english.get('/attendance').get_data(as_text=True).replace('\\u0027', "'"))

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
