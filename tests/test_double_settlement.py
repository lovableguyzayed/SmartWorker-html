"""One wage, handed over once, recorded two ways, counted twice.

This file records a bug that is NOT fixed, the warnings that now stand in
front of it, and the regression I caused by trying to fix it. Read the whole
docstring before changing any expectation here.

THE BUG. There are two ways to say a month's wage was paid:

  * a `wage_payment` on the transactions screen
  * the Paid tick on the payroll screen, which writes `paid_amount`

`ledger._allocate()` adds BOTH -- the payroll figure for the month, then
settlement transactions on top. Measured on a Rs 23,000 month, in either
order: Rs 46,000 settled, the man Rs 23,000 in credit. On a part payment
(Rs 10,000 handed over, then the month ticked) Rs 33,000 and Rs 10,000 of
phantom credit -- money an employer would hold back from next month's wage.

WHY THE ARITHMETIC IS LEFT ALONE. I first made the tick, the part-payment
modal and bulk mark-paid each subtract what was already on the account. That
broke something worse. `paid_amount` is what `payment_state`,
`_month_is_settled` and the payroll screen's `frozen` all read, so a month
settled WITH an account payment stopped being frozen -- and a later
correction then REWROTE its stored figure. Measured: a daily man paid
Rs 6,000 for ten days, five more days marked afterwards, and the saved
record moved from Rs 6,000 to Rs 9,000. Freezing exists to stop exactly
that, and rewriting a paid month's history is worse than a wrong total.

Fixing it properly means deciding whether the tick or the account is the
single truth. The shape is known -- in the ledger, as max(declared,
payments) per month rather than their sum, because the tick is a claim
about a TOTAL and the payments are evidence of part of it -- but under
'oldest_first' allocation "the payments for this month" is not even well
defined, since a payment can be carried back to an older debt. That is a
decision about the meaning of somebody's data, and it changes what the app
says people are owed on records that already exist. It is the owner's.

WHAT IS FIXED, and what this file guards:

  * every path that can cause the double count says so and names the
    remedy: the tick, the part-payment modal, bulk mark-paid, and recording
    a wage payment against a month already ticked;
  * the payroll screen counts wage payments on the account, so it no longer
    reads "Pending, Rs 23,000 still owed" on a month that was paid -- which
    is what made the tick get pressed a second time;
  * the payslip counts them too, after the screen fix left it telling a
    worker "Rs 0 was handed over for this month. Rs 23,000 is still owed,
    because the attendance changed after payment" -- false, with an invented
    reason, on the sheet he is read out;
  * the part-payment modal is pre-filled with the TICK's own figure, not the
    combined one, so opening it and pressing save changes nothing. Pre-filled
    with the combined figure it caused a double count from touching nothing;
  * freezing holds whether the month was settled by the tick or with an
    account payment beside it. That is the regression guard.

The double-count figures below are asserted deliberately. They are the
current, warned-about state. If somebody fixes the underlying semantics
these checks will fail -- which is the moment to come back and read this,
not a reason to delete them.

Run from the project root:  python3 tests/test_double_settlement.py
"""
import datetime
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)

import flask
from flask_login import login_user
from sqlalchemy import text

from app import app, db
import i18n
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

MARK = 'ZZSettle'
TODAY = routes.today_ist()
MONTH, YEAR = TODAY.month, TODAY.year
SALARY = 23000.0
PRE = None

with app.app_context():
    PRE = [r[0] for r in db.session.execute(text(
        'select id from payroll_records where month = :m and year = :y'),
        {'m': MONTH, 'y': YEAR}).all()]


def scrub():
    with app.app_context():
        ids = [r[0] for r in db.session.execute(text(
            "select id from workers where full_name like :p"),
            {'p': MARK + '%'}).all()]
        for table in ('worker_transactions', 'attendance_records',
                      'payroll_records', 'worker_modifications',
                      'leave_adjustments', 'project_assignments'):
            for wid in ids:
                db.session.execute(
                    text('delete from %s where worker_id = :i' % table),
                    {'i': wid})
        if ids:
            m.Worker.query.filter(m.Worker.id.in_(ids)).delete(
                synchronize_session=False)
        # /payroll/save writes a row for the whole roster, not just these.
        if PRE is not None:
            keep = PRE or [-1]
            db.session.execute(text(
                'delete from payroll_records where month = :m and year = :y '
                'and id not in (%s)' % ','.join(str(int(i)) for i in keep)),
                {'m': MONTH, 'y': YEAR})
        db.session.commit()


scrub()


def make(sfx, pay_type='monthly'):
    with app.app_context():
        admin = m.User.query.filter_by(role='admin').first()
        w = m.Worker(account_id=admin.account_id, worker_id='ZZST' + sfx,
                     full_name='%s %s' % (MARK, sfx),
                     phone='9000' + sfx.rjust(6, '0'),
                     position='Operator', department='Civil',
                     employee_type='permanent',
                     join_date=TODAY.replace(day=1),
                     pay_type=pay_type,
                     monthly_salary=SALARY if pay_type == 'monthly' else None,
                     daily_rate=600 if pay_type == 'daily' else None,
                     status='active')
        db.session.add(w)
        db.session.commit()
        return w.id


def mark_days(wid, days):
    with app.app_context():
        admin = m.User.query.filter_by(role='admin').first()
        for d in days:
            db.session.add(m.AttendanceRecord(
                account_id=admin.account_id, worker_id=wid,
                date=TODAY.replace(day=d), status='present'))
        db.session.commit()


def account(wid):
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            st = routes.worker_ledger(db.session.get(m.Worker, wid))
            return round(st['settled'], 2), round(st['outstanding'], 2)


def row_of(wid):
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            rows, _t, _s = routes._build_payroll_rows(MONTH, YEAR)
            hit = [x for x in rows if x['worker'].id == wid]
            return hit[0] if hit else None


def record_of(wid):
    with app.app_context():
        return m.PayrollRecord.query.filter_by(
            worker_id=wid, month=MONTH, year=YEAR).first()


print('today %s, month %s/%s, salary Rs %s' % (TODAY, MONTH, YEAR, SALARY))

try:
    with app.test_client() as c:
        c.post('/login', data={'username': 'demo@acme.test',
                               'password': 'demo12345'})

        def generate():
            c.post('/payroll/save',
                   data={'month': str(MONTH), 'year': str(YEAR)},
                   follow_redirects=True)

        def pay(wid, amount, kind='wage_payment'):
            return c.post('/transactions/save',
                          data={'worker_id': str(wid), 'txn_type': kind,
                                'amount': str(amount),
                                'date': TODAY.isoformat()},
                          follow_redirects=True)

        def tick(wid):
            return c.post('/payroll/%d/toggle_paid' % record_of(wid).id,
                          follow_redirects=True)

        print('\n--- the double count, and the warning in front of it ---')
        a = make('11')
        generate()
        pay(a, 23000)
        check('the payment alone settles the month', account(a),
              (23000.0, 0.0))
        said = tick(a).get_data(as_text=True)
        check('ticking it as well still counts the wage twice',
              account(a), (46000.0, -23000.0))
        check('but it says so, and names the remedy',
              ('counts that money twice' in said
               and 'Untick the month' in said)
              or 'दो बार गिना' in said, True)

        print('\n--- the other order warns too ---')
        b = make('22')
        generate()
        tick(b)
        said = pay(b, 23000).get_data(as_text=True)
        check('the same twice', account(b), (46000.0, -23000.0))
        check('and the note says the wage counts twice',
              'counts the same wage twice' in said
              or 'वही मज़दूरी दो बार गिनी जाएगी' in said, True)

        print('\n--- the part-payment modal warns ---')
        d = make('33')
        generate()
        pay(d, 10000)
        r = c.post('/payroll/%d/settle' % record_of(d).id,
                   data={'paid_amount': '23000'}, follow_redirects=True)
        said = r.get_data(as_text=True)
        check('it stores what was typed', record_of(d).paid_amount, 23000.0)
        check('and says that money is now counted twice',
              'counts that money twice' in said
              or 'दो बार गिना' in said, True)

        print('\n--- bulk mark-paid warns ---')
        e = make('44')
        generate()
        pay(e, 23000)
        r = c.post('/api/bulk/payroll',
                   data={'action': 'paid', 'ids': str(e),
                         'month': str(MONTH), 'year': str(YEAR)})
        texts = ' '.join(x.get('text', '')
                         for x in (r.get_json() or {}).get('messages', []))
        check('bulk counts it twice as well', account(e),
              (46000.0, -23000.0))
        check('and bulk says so',
              'counted twice' in texts or 'दो बार' in texts, True)

        print('\n--- an ADVANCE on a paid month is a different thing ---')
        f = make('55')
        generate()
        tick(f)
        said = pay(f, 500, kind='advance').get_data(as_text=True)
        check('it keeps the sentence written for it',
              'has already been paid in full' in said
              or 'पहले ही पूरा चुका' in said, True)
        check('and is not called a double wage',
              'counts the same wage twice' in said, False)

        print('\n--- one way only, which must be untouched ---')
        g = make('66')
        generate()
        pay(g, 23000)
        check('payment only, month left unticked', account(g),
              (23000.0, 0.0))
        h = make('77')
        generate()
        tick(h)
        check('tick only, no payment recorded', account(h), (23000.0, 0.0))
        check('and the tick holds the whole wage',
              record_of(h).paid_amount, 23000.0)
        tick(h)
        check('unticking reopens the month', account(h), (0.0, 23000.0))
        check('and clears the stored figure', record_of(h).paid_amount, 0.0)

        print('\n--- FREEZING: the regression guard ---')
        # paid_amount is what payment_state, _month_is_settled and `frozen`
        # read. Subtracting the account's payment from it unfroze a settled
        # month, and a later correction rewrote its stored figure: Rs 6,000
        # became Rs 9,000. Both cases are checked, because only the one with
        # an account payment beside it broke.
        for tag, with_payment in (('with an account payment', True),
                                  ('by the tick alone', False)):
            w = make('8' + ('1' if with_payment else '2'), pay_type='daily')
            mark_days(w, range(1, 11))
            generate()
            if with_payment:
                pay(w, 6000)
            tick(w)
            rec = record_of(w)
            check('settled %s: payment_state is paid' % tag,
                  rec.payment_state, 'paid')
            check('  the month counts as settled',
                  routes._month_is_settled(rec), True)
            check('  and the row is frozen', row_of(w)['frozen'], True)
            mark_days(w, range(11, 16))
            generate()
            check('  and five more days do NOT rewrite the saved figure',
                  record_of(w).net_pay, 6000.0)

        print('\n--- the screen counts the account, so it stops lying ---')
        i = make('91')
        generate()
        check('a fresh month: pending, the wage owed',
              (row_of(i)['status'], row_of(i)['settled'],
               row_of(i)['still_owed'], row_of(i)['txn_paid']),
              ('pending', 0.0, 23000.0, 0.0))
        pay(i, 23000)
        check('paid in full on the account: paid, nothing owed',
              (row_of(i)['status'], row_of(i)['settled'],
               row_of(i)['still_owed'], row_of(i)['txn_paid']),
              ('paid', 23000.0, 0.0, 23000.0))
        j = make('92')
        generate()
        pay(j, 10000)
        check('part paid on the account: partial, the rest owed',
              (row_of(j)['status'], row_of(j)['settled'],
               row_of(j)['still_owed'], row_of(j)['txn_paid']),
              ('partial', 10000.0, 13000.0, 10000.0))
        k = make('93')
        generate()
        pay(k, 500, kind='advance')
        check('an advance is not counted as a wage paid',
              (row_of(k)['status'], row_of(k)['txn_paid']),
              ('pending', 0.0))

        print('\n--- the modal pre-fill is the TICK figure, not the total ---')
        # Pre-filled with the combined figure, opening the modal and pressing
        # save put the account's payment into the tick as well -- a double
        # count from touching nothing.
        body = c.get('/payroll?month=%d&year=%d' % (MONTH, YEAR)).get_data(
            as_text=True)
        hit = re.search(r'data-act-args=.\[\d+, "%s 92", ([\d.]+), ([\d.]+)\]'
                        % MARK, body)
        check('the modal offers the tick figure for a part-paid month',
              hit.group(2) if hit else None, '0.0')

        print('\n--- the SLIP says what the screen says ---')

        def slip(wid):
            b = c.get('/payroll/slip/%d?month=%d&year=%d'
                      % (wid, MONTH, YEAR)).get_data(as_text=True)
            return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', b))

        # The slip prints what the employer DECLARED was handed over, which
        # is what the man received. Deliberately not the account's combined
        # figure: the account adds the tick and the payment (the known double
        # count), and the sheet would read Paid Rs 46,000 on a Rs 23,000 wage.
        n = make('94')
        generate()
        pay(n, 23000)
        tick(n)
        text_n = slip(n)
        check('the slip prints what was declared handed over, beside Paid',
              'Paid ₹23,000' in text_n, True)
        check('and not the account\'s doubled figure',
              'Paid ₹46,000' in text_n, False)
        check('and does not claim nothing was handed over',
              '₹0 was handed over' in text_n, False)
        check('nor invent a shortfall',
              'is still owed, because the attendance changed' in text_n,
              False)

        # The twin: a REAL shortfall must still be said.
        q = make('95', pay_type='daily')
        mark_days(q, range(1, 11))
        generate()
        tick(q)
        check('ten days paid: nothing said about a shortfall',
              'is still owed, because the attendance changed' in slip(q),
              False)
        mark_days(q, range(11, 16))
        text_q = slip(q)
        check('five more days marked: the shortfall IS said',
              'is still owed, because the attendance changed' in text_q,
              True)
        check('and it names what was handed over beside Paid',
              'Paid ₹6,000' in text_q, True)

        print('\n--- the helper on its own ---')
        with app.app_context():
            with app.test_request_context():
                admin = m.User.query.filter_by(role='admin').first()
                login_user(admin)
                flask.g.account_id = admin.account_id
                check('it counts wage payments for the month',
                      routes.wage_paid_by_transactions(g, MONTH, YEAR),
                      23000.0)
                check('it does not count an advance as a wage paid',
                      routes.wage_paid_by_transactions(k, MONTH, YEAR), 0.0)
                nxt = TODAY.replace(day=1) + datetime.timedelta(days=40)
                check('nor a different month',
                      routes.wage_paid_by_transactions(g, nxt.month,
                                                       nxt.year), 0.0)

    print('\n--- the sentences in Hindi ---')
    for en in [
        'December 2026 is already recorded as paid in full for Rakesh Negi. '
        'Recording this payment as well counts the same wage twice in their '
        'account. If this is the payment that month was ticked for, untick '
        'the month instead.',
        '₹10,000 is already recorded as paid for that month on their '
        'account. Ticking the month as well counts that money twice. Untick '
        'the month and leave the payment, or remove the payment.',
        '3 मज़दूर already had wages recorded on their account, so that money '
        'is now counted twice. Untick those months, or remove the payments.',
    ]:
        hi = i18n.translate_flash(en, 'hi')
        check('translated: %s...' % en[:38], hi != en, True)
finally:
    scrub()
    with app.app_context():
        left = db.session.execute(text(
            "select count(*) from workers where full_name like :p"),
            {'p': MARK + '%'}).scalar()
        rows = db.session.execute(text(
            'select count(*) from payroll_records where month = :m '
            'and year = :y'), {'m': MONTH, 'y': YEAR}).scalar()
        orph = db.session.execute(text(
            'select count(*) from worker_transactions t where not exists '
            '(select 1 from workers w where w.id = t.worker_id)')).scalar()
    print('\ncleanup: %s workers, %s rows this month (was %d), %s orphan txns'
          % (left, rows, len(PRE), orph))
    if left or rows != len(PRE) or orph:
        fails.append(('left debris behind', (left, rows, orph),
                      (0, len(PRE), 0)))

print('\n%d check(s) failed' % len(fails))
for f in fails:
    print('  %s: got %r want %r' % f)
sys.exit(1 if fails else 0)
