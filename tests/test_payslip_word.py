"""The payslip said "Pending" to a man with his whole wage in his hand.

There are two ways to say a wage was handed over: the Paid mark on Payroll, and
"Wages Paid" on the Transactions screen, which is what that form offers first.
Payroll counts both. The payslip read the mark alone. ₹700 earned and ₹700 given
on the Transactions screen was "Paid" on Payroll, ₹0 owed on his account, and on
the sheet he is handed, and in the PDF that goes to WhatsApp:

    Net Payable ₹700.00        Pending

₹300 of it given read the same, with not a word about the ₹300. His own screen
and his report said so too.

One rule answers all of them now (routes.wage_received), so each way of paying
is asked here of every screen that has a word for it, in both languages. The
sums are worked out by hand. Runs on a database of its own.
"""
import json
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

import timeutil
import main  # noqa: F401
import bulk
import ledger
import models as m
import routes as R
from app import app, db

# A fixed day, so the sums below stay true next year.
TODAY = date(2026, 12, 23)
for module in (timeutil, R, ledger, bulk):
    if hasattr(module, 'today_ist'):
        module.today_ist = lambda: TODAY

app.config['WTF_CSRF_ENABLED'] = False
fails = []


def check(label, got, want=True):
    if got == want:
        print('  PASS %s' % label)
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


with app.app_context():
    ACCOUNT = R.create_owner('Zz Malik', '9811100201', 'Zz Crusher', None, 'pehla12345').account_id
c = app.test_client()
c.post('/login', data={'username': '9811100201', 'password': 'pehla12345'})

made = [0]


def man(days=1, start=date(2026, 12, 1), before=0):
    """₹700 a day, here `days` days of December, and `before` days of the month
    before when he started then."""
    made[0] += 1
    n = made[0]
    with app.app_context():
        w = m.Worker(account_id=ACCOUNT, worker_id='ZZ%03d' % n, full_name='Zz Mazdoor %d' % n,
                     phone='98112%05d' % n, position='Helper', department='Other', employee_type='Full Time',
                     join_date=start, pay_type='daily', daily_rate=700, status='active')
        db.session.add(w)
        db.session.commit()
        wid = w.id
    work(wid, range(1, days + 1))
    work(wid, range(1, before + 1), 11)
    return wid


def work(wid, days, month=12):
    with app.app_context():
        for d in days:
            db.session.add(m.AttendanceRecord(account_id=ACCOUNT, worker_id=wid, date=date(2026, month, d),
                                              status='present'))
        db.session.commit()


def away(wid, *days):
    with app.app_context():
        m.AttendanceRecord.query.filter(m.AttendanceRecord.worker_id == wid, m.AttendanceRecord.date.in_(
            [date(2026, 12, d) for d in days])).delete(synchronize_session=False)
        db.session.commit()


def generate(month=12):
    c.post('/payroll/save', data={'month': month, 'year': 2026})


def record(wid, month=12):
    with app.app_context():
        return m.PayrollRecord.query.filter_by(worker_id=wid, month=month, year=2026).first().id


def mark(wid):
    c.post('/payroll/%d/toggle_paid' % record(wid), data={'to': 'paid'})


def part(wid, rupees):
    c.post('/payroll/%d/settle' % record(wid), data={'paid_amount': str(rupees)})


def give(wid, rupees, kind='wage_payment'):
    r = c.post('/api/worker_transaction', data={'worker_id': wid, 'txn_type': kind, 'amount': rupees,
                                                'date': '2026-12-20', 'payment_mode': 'cash'})
    if not r.get_json()['success']:
        raise AssertionError(r.get_json())


def cancel(wid):
    with app.app_context():
        t = m.WorkerTransaction.query.filter_by(worker_id=wid).order_by(m.WorkerTransaction.id.desc()).first().id
    c.post('/transactions/%d/cancel' % t)


def plain(html):
    html = re.sub(r'(?s)<!--.*?-->|<(script|style).*?</\1>', ' ', html)
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', html)).strip()


WORDS = {'en': {'paid': 'Paid', 'partial': 'Part Paid', 'pending': 'Pending', 'drawn': 'Already drawn'},
         'hi': {'paid': 'दे दिया', 'partial': 'कुछ दिया', 'pending': 'बाक़ी', 'drawn': 'पहले ले लिया'}}
BADGE = {'en': dict(WORDS['en'], paid='✓ PAID'), 'hi': dict(WORDS['hi'], paid='✓ दे दिया')}


def slip(html):
    """(the badge by his name, what the box says beside the figure, the sentence under it, what is sent with it)"""
    badge = re.search(r'whitespace-nowrap(?: uppercase)?">([^<]+)</span>', html).group(1).strip()
    box = html[html.index('class="slip-net'):html.index('<!-- Signature row')]
    right, _, under = box.partition('text-right">')[2].partition('<p ')
    sent = json.loads(re.search(r'PAYSLIP_SHARE_TEXT = (".*?");', html).group(1)).split('\n')
    return badge, plain(right), plain('<p ' + under) if under else '', sent


def worker_of(wid):
    """His own login, made the way the owner makes it."""
    page = plain(c.post('/worker/%d/login' % wid, follow_redirects=True).get_data(as_text=True))
    user, word = re.search(r'Username: (\S+) Password: (\S+)', page).groups()
    his = app.test_client()
    his.post('/login', data={'username': user, 'password': word})
    return his


def say(label, wid, state, given=0, sentence='', saved=True, report=None, months=12):
    """Every screen with a word for this month says `state`, in both languages."""
    his = worker_of(wid)
    with app.test_request_context('/'):
        row = next(r for r in R._build_payroll_rows(months, 2026)[0] if r['worker'].id == wid)
        status = row['status']
    check('%s: payroll' % label, status, state if saved else 'unsaved')
    for lang in ('en', 'hi'):
        for who in (c, his):
            who.post('/language/' + lang)
        word = WORDS[lang][state]
        page = c.get('/payroll/slip/%d?month=%d&year=2026' % (wid, months)).get_data(as_text=True)
        badge, box, under, sent = slip(page)
        # A month nobody has generated is a draft, whatever was handed over.
        check('%s: the badge, %s' % (label, lang), badge,
              BADGE[lang][state] if saved else {'en': 'DRAFT', 'hi': 'अभी पक्की नहीं'}[lang])
        check('%s: the box, %s' % (label, lang), box, (word + ' ' + given) if given else word)
        if lang == 'en':
            check('%s: the sentence' % label, under.partition('Advance/loan')[0].strip(), sentence)
        else:
            check('%s: a sentence in Hindi, or none' % label, ('अभी बाक़ी है' in under or 'ज़्यादा है' in under,
                                                               'handed over' in under), (bool(sentence), False))
        check('%s: the message with the PDF, %s' % (label, lang),
              [x for x in sent if x.startswith(WORDS[lang]['paid'])],
              ['%s: %s.00' % (WORDS[lang]['paid'], given)] if given else [])
        mine = his.get('/me/payslip?month=%d&year=2026' % months).get_data(as_text=True)
        check('%s: his own payslip is the same, %s' % (label, lang), slip(mine), (badge, box, under, sent))
        home = his.get('/me?month=%d&year=2026' % months).get_data(as_text=True)
        chip = re.search(r'rounded-full text-xs font-semibold">\s*([^<]+?)\s*</span>', home).group(1)
        check('%s: his own screen, %s' % (label, lang), chip, word)
        if saved:
            page = c.get('/worker/%d/report' % wid).get_data(as_text=True)
            month = {'en': 'December 2026', 'hi': 'दिसंबर 2026'}[lang]
            check('%s: his report, %s' % (label, lang),
                  re.search(r'<td class="r-what">%s<br>([^<]+)</td>' % month, page).group(1), WORDS[lang][report or state])
    for who in (c, his):
        who.post('/language/en')


print('== nothing given, and all of it, each way ==')
a = man()
b, d, e = man(), man(), man()
generate()
say('nothing given', a, 'pending')
mark(b)
say('marked on Payroll', b, 'paid', '₹700')
give(d, 700)
say('given on Transactions', d, 'paid', '₹700')
part(e, 300)
give(e, 400)
say('some here, some there', e, 'paid', '₹700')
f = man()
give(f, 700)
say('given, and payroll never generated', f, 'paid', '₹700', saved=False)

print('\n== part of it ==')
STILL = '%s was handed over for this month. %s is still owed.'
g, h = man(), man()
generate()
give(g, 300)
say('part, on Transactions', g, 'partial', '₹300', STILL % ('₹300', '₹400'))
part(h, 300)
say('part, on Payroll', h, 'partial', '₹300', STILL % ('₹300', '₹400'))
page = c.get('/payroll/slip/%d?month=12&year=2026' % g).get_data(as_text=True)
check('and what is left goes with the PDF', slip(page)[3][1:4],
      ['Net Payable: ₹700.00', 'Paid: ₹300.00', 'Still owed: ₹400.00'])

print('\n== given, then something changes ==')
i = man()
generate()
give(i, 700)
work(i, [2])
say('another day worked since', i, 'partial', '₹700', STILL % ('₹700', '₹700'), report='paid')
cancel(i)
say('the payment is cancelled', i, 'pending')
j = man(2)
generate()
give(j, 700)
mark(j)
say('marked over a payment', j, 'paid', '₹1,400')
cancel(j)
say('that payment is cancelled', j, 'partial', '₹700', STILL % ('₹700', '₹700'))
work(j, [3])
say('and he works on: open again, at today\'s figure', j, 'partial', '₹700', STILL % ('₹700', '₹1,400'))
with app.test_request_context('/'):
    line = next(r for r in R._build_payroll_rows(12, 2026)[0] if r['worker'].id == j)
    check('the same sum left on Payroll and on his account',
          (line['still_owed'], R.worker_ledger(db.session.get(m.Worker, j))['outstanding']), (1400.0, 1400.0))
away(j, 2, 3)
say('or comes to no more than he has', j, 'paid', '₹700', report='partial')

print('\n== marked paid, and days added after ==')
k = man(2)
generate()
mark(k)
work(k, [3])
say('the third day', k, 'paid', '₹1,400',
    '₹1,400 was handed over for this month. ₹700 is still owed, because the attendance changed after payment.')
# The old payslip went on saying ₹700 was owed after it had been given.
give(k, 700)
say('and it is given on Transactions', k, 'paid', '₹2,100')
n = man(2)
generate()
part(n, 1400)
away(n, 2)
say('a day taken away after it was paid', n, 'paid', '₹1,400',
    '₹1,400 was handed over for this month, which is ₹700 more than it now comes to, '
    'because the attendance changed after payment.')
s = man(2)
generate()
give(s, 700)
mark(s)
away(s, 2)
say('the same, half of it given on Transactions', s, 'paid', '₹1,400',
    '₹1,400 was handed over for this month, which is ₹700 more than it now comes to, '
    'because the attendance changed after payment.')
o = man(2)
generate()
part(o, 900)
away(o, 2)
say('and below what he had been given', o, 'paid', '₹900',
    '₹900 was handed over for this month, which is ₹200 more than it now comes to, '
    'because the attendance changed after payment.', report='partial')

print('\n== money for an older month is not this month\'s ==')
p = man(1, date(2026, 11, 1), before=3)
generate()
give(p, 2800)
say('₹2,100 of November with December\'s ₹700', p, 'paid', '₹700')
q = man(1, date(2026, 11, 1), before=3)
generate()
mark(q)
give(q, 2100)
say('marked, then November paid', q, 'paid', '₹700')

print('\n== more taken as advances than earned ==')
r = man()
generate()
give(r, 1000, 'advance')
say('Generate not pressed again', r, 'drawn', report='pending')
generate()
say('and pressed', r, 'drawn')
work(r, [2])
say('until he works it off', r, 'pending', report='drawn')

print('\n== the rule by itself ==')


class Row:
    """A saved month from before the app asked which money was which."""
    paid_on_account = None

    def __init__(self, paid, net, status='paid'):
        self.paid_amount, self.net_pay, self.status = paid, net, status
    settled_amount = m.PayrollRecord.settled_amount
    own_settled = m.PayrollRecord.own_settled
    payment_state = m.PayrollRecord.payment_state


for label, got, want in (
        ('an old mark beside the same payment is not doubled', R.wage_received(Row(23000, 23000), 23000, 23000), (23000.0, 'paid')),
        ('an old part mark and the rest on the account add up', R.wage_received(Row(10000, 23000, 'partial'), 23000, 13000), (23000.0, 'paid')),
        ('a mark with no sum kept means the whole month', R.wage_received(Row(None, 9000), 9000, 0), (9000.0, 'paid')),
        ('a month worth nothing is not paid', R.wage_received(None, 0, 0), (0.0, 'pending')),
        ('paise do not leave a wage unpaid', R.wage_received(None, 699.996, 700), (700.0, 'paid'))):
    check(label, got, want)

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('one month, one word, on every screen')
