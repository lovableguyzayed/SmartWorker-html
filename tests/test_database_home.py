"""The app says where its database is, and the day a free one is shut.

Render shuts a free database thirty days after it was made and erases it a
fortnight later, with every worker and every payment in it. The day is on
Render's own screens, where the owner did not find it. Now the app works it
out from the name of the database, and says it behind the bell, in Settings and
on the phone, until he says that it is paid for or it has outlived the day.

Checked: names of every kind, the day itself and the days around it, what is
said and to whom, and that the address, with the password in it, is nowhere.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
FILE = os.path.join(tempfile.mkdtemp(), 'zz-kahan-hai.db')
os.environ['DATABASE_URL'] = 'sqlite:///' + FILE
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import html  # noqa: E402
import logging  # noqa: E402
import main  # noqa: E402,F401
import authguard  # noqa: E402
import database_home as D  # noqa: E402
import models as m  # noqa: E402
import reminders  # noqa: E402
import routes as R  # noqa: E402
from app import app, db  # noqa: E402
from flask_login import login_user  # noqa: E402

logging.disable(logging.CRITICAL)
app.config['WTF_CSRF_ENABLED'] = False
OWNER, OTHER, MUNSHI, WORKER = '9811103001', '9811103002', '9811103003', '9811103004'
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS ' + label)
    else:
        fails.append(label)
        print('  FAIL %s\n       got  %r\n       want %r' % (label, got, want))


print('== whose it is, from the address ==')
SECRET = 'postgresql://malik:zz-gupt-9@'
for says, host in ((('Render', date(2023, 9, 4)), 'dpg-cjqkgdj6fquc73dkqnmg-a/smart'),
                   # A public log that has this name in it is of 15 October: 21:19 there is the 16th here.
                   (('Render', date(2023, 10, 16)), 'dpg-ckm5engu1l6c73f2s23g-a.oregon-postgres.render.com:5432/smart'),
                   (('Render', None), 'dpg-vvvvvvvvvvvvvvvvvvvv-a/smart'), (('Render', None), 'pg.singapore-postgres.render.com/smart'),
                   (('Supabase', None), 'aws-0-ap-south-1.pooler.supabase.com:6543/postgres'), (('Supabase', None), 'db.abcd.supabase.co/postgres?sslmode=require'),
                   (('neon.tech', None), 'ep-dry-1.ap-southeast-1.aws.neon.tech/x'), (('', None), '10.0.0.7:5432/x'), (('', None), 'localhost/x'),
                   (('', None), 'dpg-short-a/x'), (('', None), 'dpg-cjqkgdj6fquc73dkqnmgx-a/x')):
    found = D.home(SECRET + host)
    check(host.split('/')[0], (found.company, found.made and found.made.date()), says)
check('a file on the server', D.home(os.environ['DATABASE_URL']), D.Home('file', None))

print('\n== the day itself ==')
MADE = datetime(2026, 12, 5, 9, 30)
check('thirty days, and a fortnight more', D.closing(MADE, date(2026, 12, 28)), (date(2027, 1, 4), date(2027, 1, 18)))
check('said until three days after it, when it may still be on its way', [bool(D.closing(MADE, date(2027, 1, 4) + timedelta(days=n))) for n in (0, 3, 4)], [True, True, False])

DAY = date(2026, 12, 28)


def on(day):
    """The app, on that day."""
    global DAY
    DAY = day


for module in (R, reminders):
    module.today_ist, module.now_ist = (lambda: DAY), (lambda: datetime(DAY.year, DAY.month, DAY.day, 9, 0))


def lives(company, made=None):
    R.DATABASE = D.Home(company, made)
    R._SERVER_OF['until'] = 0


with app.app_context():
    A = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'malik12345').account_id
    B = R.create_owner('Zz Doosra', OTHER, 'Zz2', None, 'malik12345').account_id
    ids = {}
    for acc, count in ((A, 9), (B, 2)):
        w = m.Worker(account_id=acc, worker_id='ZZ1', full_name='Zz Ram', phone='9000000000', department='Z', position='Z', pay_type='daily', daily_rate=500,
                     status='active', employee_type='x', join_date=date(2026, 9, 1))
        db.session.add(w)
        db.session.flush()
        ids[acc] = w.id
        for n in range(count):
            db.session.add(m.AttendanceRecord(account_id=acc, worker_id=w.id, date=date(2026, 12, 1) + timedelta(days=n), status='present'))
    for name, role, extra in ((MUNSHI, 'attendance', {}), (WORKER, 'worker', {'worker_id': ids[A]})):
        u = m.User(username=name, email=name + '@x.test', phone=name, full_name='Zz ' + role, role=role, account_id=A, **extra)
        u.set_password('malik12345')
        db.session.add(u)
    for account in m.Account.query.all():
        account.created_at, account.last_backup_at = datetime(2026, 11, 20), datetime(2026, 12, 27)
    db.session.commit()


def come(who, lang='hi'):
    authguard.reset_for_tests()
    c = app.test_client()
    c.post('/login', data={'username': who, 'password': 'malik12345'})
    c.post('/language/' + lang)
    return c


def text(client, path, box):
    """What a card says, or None."""
    page = client.get(path, follow_redirects=True).get_data(as_text=True)
    at = page.find(box)
    if at < 0:
        return None
    inside = re.sub(r'<[^>]+>', ' ', page[page.find('>', at) + 1:page.find('</section>' if 'closing' in box else 'href="/reminders"', at)])
    return ' '.join(html.unescape(inside).split())


def planned(who, off=(), lang='en'):
    """[(day, title, body)] of the reminders about it, for the coming week."""
    with app.test_request_context('/api/reminders'):
        login_user(m.User.query.filter(m.User.phone == who).one())
        from flask import g, session
        session['lang'] = lang
        g.pop('account_id', None)
        items = reminders.plan(off=off)[1]
        return [(datetime.fromtimestamp(i['at'] / 1000, reminders.IST).strftime('%d %b %H:%M'), i['title'], i['body']) for i in items if i['kind'] == 'database']


BELL, CARD = 'data-database-closing', 'data-database class'
print('\n== a free one at Render, a week before ==')
lives('Render', MADE)
owner = come(OWNER)
bell = text(owner, '/notifications', BELL) or ''
check('behind the bell: the day it is shut and the day all of it is erased, in Hindi', ('डेटाबेस मुफ़्त वाला है तो 04 जनवरी 2027 को बंद हो जाएगा' in bell, '18 जनवरी 2027 को उसमें रखा सब कुछ मिट जाएगा' in bell,
      [w for w in re.findall('[A-Za-z.]{2,}', bell) if w not in ('dashboard.render.com', 'PostgreSQL', 'Render')]), (True, True, []))
with app.test_request_context('/'):
    login_user(m.User.query.filter_by(phone=OWNER).one())
    waiting = R.waiting_behind_the_bell()
    lives('Supabase')
    check('the bell counts it, and Home has nothing else of it', (waiting - R.waiting_behind_the_bell(), BELL in owner.get('/dashboard').get_data(as_text=True)), (1, False))
lives('Render', MADE)
card = text(owner, '/settings', CARD) or ''
check('Settings: whose it is, since when, and the same', ('Render कंपनी के सर्वर पर, 05 दिसंबर 2026 से।' in card, '04 जनवरी 2027' in card, 'पैसे वाला प्लान ले लिया' in card), (True, True, True))
check('on the phone: seven days before', planned(OWNER), [('28 Dec 10:00', 'In 7 days the database closes', 'Take a backup, and a paid plan at Render. Otherwise every record is erased on 18 January.'),
                                                         ('30 Dec 10:00', 'In 5 days the database closes', planned(OWNER)[0][2]), ('01 Jan 10:00', 'In 3 days the database closes', planned(OWNER)[0][2]),
                                                         ('02 Jan 10:00', 'In 2 days the database closes', planned(OWNER)[0][2]), ('03 Jan 10:00', 'Tomorrow the database closes', planned(OWNER)[0][2]),
                                                         ('04 Jan 10:00', 'Today the database closes', planned(OWNER)[0][2])])
on(date(2027, 1, 3))
said = planned(OWNER)
check('and the plan he has by then goes on when the server is silent: closed, and until when it can be had back', [t for _, t, _ in said[:4]] + [said[-1][2]], [
    'Tomorrow the database closes', 'Today the database closes', 'The database has closed', 'The database has closed', 'Take a paid plan at Render before 18 January. After that every record is erased.'])
on(date(2027, 1, 5))
check('asked the day after: it answers, so it has not closed today', [d[:6] for d, _, _ in planned(OWNER)][:1], ['06 Jan'])
on(date(2027, 1, 3))
check('a switch to turn it off', ('data-remind-kind="database"' in owner.get('/reminders').get_data(as_text=True), planned(OWNER, off=('database',))), (True, []))
check('in Hindi', [w for _, t, b in planned(OWNER, lang='hi') for w in re.findall('[A-Za-z]{2,}', t + b) if w != 'Render'], [])

print('\n== to nobody else ==')
on(date(2026, 12, 28))
for who, name in ((OTHER, 'the owner of another business on this server'), (MUNSHI, 'a munshi'), (WORKER, 'a worker')):
    c = come(who)
    check(name, (text(c, '/notifications', BELL), text(c, '/settings', CARD), planned(who), 'data-remind-kind="database"' in c.get('/reminders').get_data(as_text=True)), (None, None, [], False))
    c.post('/settings/database_paid')
with app.app_context():
    check('and none of them can say that it is paid for', m.Notification.query.filter_by(category='database').count(), 0)

print('\n== he has paid for it ==')
owner.post('/settings/database_paid')
owner.post('/settings/database_paid')
check('it is quiet: the bell, the phone, the switch', (text(owner, '/notifications', BELL), planned(OWNER), 'data-remind-kind="database"' in owner.get('/reminders').get_data(as_text=True)), (None, [], False))
with app.app_context():
    rows = [(n.account_id, n.title, n.body, n.is_read) for n in m.Notification.query.filter_by(category='database')]
check('written once, on his list, as read', rows, [(A, 'A paid plan was taken for the database', 'Render · 05 Dec 2026', True)])
check('Settings says that he said so', 'आपने बताया है कि यह पैसे वाला है।' in (text(owner, '/settings', CARD) or ''))
lives('Render', datetime(2026, 12, 26, 12, 0))
check('another database, made later, is another matter', '25 जनवरी 2027' in (text(owner, '/notifications', BELL) or ''))
with app.app_context():
    line = m.Notification.query.filter_by(category='database').one().id
owner.post('/api/bulk/notifications', data={'action': 'delete', 'ids': line})
lives('Render', MADE)
check('that line rubbed out of the list: he is told again', '04 जनवरी 2027' in (text(owner, '/notifications', BELL) or ''))

print('\n== it has outlived its day ==')
lives('Render', datetime(2026, 11, 3, 12, 0))
check('then it is a paid one: nothing at the bell or on the phone, and Settings says why', (text(owner, '/notifications', BELL), planned(OWNER), 'यह उसके बाद भी चल रहा है, यानी पैसे वाला है।' in text(owner, '/settings', CARD)), (None, [], True))
lives('Render', None)
check('a name that does not say when: as old as the first business in it', '20 नवंबर 2026 से' in text(owner, '/settings', CARD) and '20 दिसंबर 2026' not in text(owner, '/settings', CARD))

print('\n== somewhere else ==')
for company, words in (('Supabase', 'Supabase कंपनी के सर्वर पर, कम से कम 20 नवंबर 2026 से। यहाँ 30 दिन बाद कुछ नहीं मिटता।'), ('neon.tech', 'neon.tech कंपनी के सर्वर पर'), ('', 'एक दूसरे सर्वर पर'), ('file', 'इसी सर्वर की एक फ़ाइल में')):
    lives(company)
    check(company or 'an address that says nothing', (words in text(owner, '/settings', CARD), text(owner, '/notifications', BELL), planned(OWNER)), (True, None, []))
pages = ' '.join(owner.get(p).get_data(as_text=True) for p in ('/settings', '/notifications', '/reminders', '/api/reminders', '/dashboard'))
check('the address is on no screen', [w for w in ('zz-kahan-hai', 'sqlite', 'postgresql://', 'dpg-') if w in pages], [])

print('\n%s' % ('ALL PASS' if not fails else '%d FAILED: %s' % (len(fails), '; '.join(fails))))
sys.exit(1 if fails else 0)
