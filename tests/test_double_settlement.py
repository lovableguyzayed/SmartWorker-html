"""One wage, handed over once, recorded two ways, counted twice.

The app offers two ways to say a month's wage was paid, and they did not
know about each other:

  * the transactions screen: a `wage_payment` for the month
  * the payroll screen: tick the month Paid, which writes `paid_amount`

`ledger._allocate()` adds BOTH into the same bucket -- it adds the payroll
figure for the month, and then lands settlement transactions on top -- so
an employer who did both for one payment was told he had paid twice.

Measured on a monthly man at Rs 23,000, in either order:

    a Rs 23,000 wage payment recorded   settled Rs 23,000, square
    then the month ticked Paid          settled Rs 46,000, Rs 23,000 CREDIT

and worse on a part payment, which is the case an employer actually meets:

    Rs 10,000 of Rs 23,000 handed over  settled Rs 10,000, Rs 13,000 owed
    the payroll row still read          PENDING, settled Rs 0
    so he ticks the month Paid          settled Rs 33,000, Rs 10,000 credit

The row reading "pending" after Rs 10,000 was handed over is what invites
the second entry. Nothing warned him: the flash said only "marked as Paid".
A Rs 10,000 phantom credit is money an employer would hold back from next
month's wage.

Two fixes, and they are deliberately different:

  * Ticking the month now TOPS UP to the month's wage instead of adding on
    top of it, and says what was already on record. This is arithmetic,
    because the tick means "this month is settled" and that is a statement
    about a total.
  * Recording a wage payment against a month already ticked paid WARNS and
    does not change the arithmetic, because a second payment can be
    genuine -- an arrear, a correction -- and refusing real money entry is
    the worse error. The note names the remedy: untick the month instead.
    It replaced a note that said "the amount is recorded in their account",
    which was reassuring and wrong.

An ADVANCE against a paid month is not this bug and keeps the old sentence:
that is money taken, not the same wage recorded twice. Checked here,
because a fix that swallowed it would be a regression.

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
PRE = None
SALARY = 23000.0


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
        # /payroll/save writes a row for the whole roster.
        if PRE is not None:
            keep = PRE or [-1]
            db.session.execute(text(
                'delete from payroll_records where month = :m and year = :y '
                'and id not in (%s)' % ','.join(str(int(i)) for i in keep)),
                {'m': MONTH, 'y': YEAR})
        db.session.commit()


with app.app_context():
    PRE = [r[0] for r in db.session.execute(text(
        'select id from payroll_records where month = :m and year = :y'),
        {'m': MONTH, 'y': YEAR}).all()]

scrub()


def make(suffix):
    with app.app_context():
        admin = m.User.query.filter_by(role='admin').first()
        w = m.Worker(account_id=admin.account_id, worker_id='ZZST' + suffix,
                     full_name='%s %s' % (MARK, suffix),
                     phone='900004' + suffix.rjust(5, '0'),
                     position='Operator', department='Civil',
                     employee_type='permanent',
                     join_date=TODAY.replace(day=1),
                     pay_type='monthly', monthly_salary=SALARY,
                     status='active')
        db.session.add(w)
        db.session.commit()
        return w.id


def settled_and_outstanding(wid):
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            st = routes.worker_ledger(db.session.get(m.Worker, wid))
            return round(st['settled'], 2), round(st['outstanding'], 2)


def row_id(wid):
    with app.app_context():
        rec = m.PayrollRecord.query.filter_by(
            worker_id=wid, month=MONTH, year=YEAR).first()
        return rec.id if rec else None


def paid_amount(wid):
    with app.app_context():
        rec = m.PayrollRecord.query.filter_by(
            worker_id=wid, month=MONTH, year=YEAR).first()
        return None if rec is None else rec.paid_amount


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

        print('\n--- the whole wage paid, then the month ticked ---')
        a = make('11')
        generate()
        pay(a, 23000)
        check('the payment alone settles the month',
              settled_and_outstanding(a), (23000.0, 0.0))
        r = c.post('/payroll/%d/toggle_paid' % row_id(a),
                   follow_redirects=True)
        check('ticking it as well does NOT settle it twice',
              settled_and_outstanding(a), (23000.0, 0.0))
        check('because the tick wrote nothing on top', paid_amount(a), 0.0)
        said = r.get_data(as_text=True)
        check('and it says what was already on record',
              'nothing further was added' in said
              or 'कुछ और नहीं जोड़ा गया' in said, True)

        print('\n--- part paid, then the month ticked ---')
        b = make('22')
        generate()
        pay(b, 10000)
        check('Rs 10,000 of Rs 23,000 leaves Rs 13,000 owed',
              settled_and_outstanding(b), (10000.0, 13000.0))
        r = c.post('/payroll/%d/toggle_paid' % row_id(b),
                   follow_redirects=True)
        check('ticking it settles the month exactly once',
              settled_and_outstanding(b), (23000.0, 0.0))
        check('and the tick added only the rest', paid_amount(b), 13000.0)
        said = r.get_data(as_text=True)
        check('and it says only the rest was added',
              'only the rest was added' in said
              or 'सिर्फ़ बाक़ी रक़म जोड़ी गई' in said, True)

        print('\n--- ticked first, then a payment recorded: a WARNING ---')
        d = make('33')
        generate()
        c.post('/payroll/%d/toggle_paid' % row_id(d), follow_redirects=True)
        check('the tick alone settles the month',
              settled_and_outstanding(d), (23000.0, 0.0))
        r = pay(d, 23000)
        said = r.get_data(as_text=True)
        check('it warns that the same wage would count twice',
              'counts the same wage twice' in said
              or 'वही मज़दूरी दो बार गिनी जाएगी' in said, True)
        check('and names the remedy',
              'untick the month instead' in said
              or 'निशान हटा दें' in said, True)
        check('the old reassuring sentence is gone',
              "payroll figure stays as it is" in said, False)

        print('\n--- an ADVANCE on a paid month is a different thing ---')
        e = make('44')
        generate()
        c.post('/payroll/%d/toggle_paid' % row_id(e), follow_redirects=True)
        r = pay(e, 500, kind='advance')
        said = r.get_data(as_text=True)
        check('it keeps the sentence written for it',
              'has already been paid in full' in said
              or 'पहले ही पूरा चुका दिया गया' in said, True)
        check('and is not called a double wage',
              'counts the same wage twice' in said, False)

        print('\n--- one way only, which must be untouched ---')
        f = make('55')
        generate()
        pay(f, 23000)
        check('payment only, month left unticked',
              settled_and_outstanding(f), (23000.0, 0.0))
        g = make('66')
        generate()
        c.post('/payroll/%d/toggle_paid' % row_id(g), follow_redirects=True)
        check('tick only, no payment recorded',
              settled_and_outstanding(g), (23000.0, 0.0))
        check('and the tick wrote the whole wage', paid_amount(g), 23000.0)

        print('\n--- unticking still reopens the month ---')
        c.post('/payroll/%d/toggle_paid' % row_id(g), follow_redirects=True)
        check('the month is owed again', settled_and_outstanding(g),
              (0.0, 23000.0))
        check('and the stored figure is cleared', paid_amount(g), 0.0)

        print('\n--- and the SCREEN says what the account says ---')
        # Before this, the row only ever looked at the Paid tick: a month
        # paid in full by a recorded payment read "Pending, Rs 23,000 still
        # owed". That is what made the tick get pressed as well, and the
        # account then counted the wage twice. The row now counts both, and
        # says which part came from where.
        def screen(wid):
            with app.app_context():
                with app.test_request_context():
                    admin = m.User.query.filter_by(role='admin').first()
                    login_user(admin)
                    flask.g.account_id = admin.account_id
                    rows, _t, _s = routes._build_payroll_rows(MONTH, YEAR)
                    hit = [x for x in rows if x['worker'].id == wid]
                    if not hit:
                        return None
                    r = hit[0]
                    return (r['status'], r['settled'], r['still_owed'],
                            r['txn_paid'])

        h = make('77')
        generate()
        check('a fresh month reads pending and owes the wage',
              screen(h), ('pending', 0.0, 23000.0, 0.0))
        pay(h, 23000)
        check('paid in full on the account: the row says paid, nothing owed',
              screen(h), ('paid', 23000.0, 0.0, 23000.0))

        i = make('88')
        generate()
        pay(i, 10000)
        check('part paid on the account: partial, and the rest still owed',
              screen(i), ('partial', 10000.0, 13000.0, 10000.0))

        j = make('99')
        generate()
        c.post('/payroll/%d/toggle_paid' % row_id(j), follow_redirects=True)
        check('ticked, with nothing on the account: paid, and txn_paid zero',
              screen(j), ('paid', 23000.0, 0.0, 0.0))

        # An advance on the account must not read as a wage handed over.
        # The first teeth run missed this: widening the batch query to every
        # transaction type was NOT caught, because no worker with a payroll
        # row and an advance had their screen row checked. Net falls to
        # Rs 22,500 because an advance is a deduction on the payslip, and
        # that is the figure still owed.
        k = make('aa')
        generate()
        pay(k, 500, kind='advance')
        check('an advance is not counted as a wage paid',
              screen(k), ('pending', 0.0, 22500.0, 0.0))

        print('\n--- the OTHER two ways paid_amount gets written ---')
        # toggle_paid was taught to top up. Two other routes write
        # paid_amount and were left behind, which a grep for every reader
        # and writer of the figure found -- not a new hunt, the tail of
        # this one. Measured before the fix, on a Rs 23,000 month already
        # paid Rs 23,000 on the account, BOTH gave Rs 46,000 settled and
        # the man Rs 23,000 in credit.
        #
        # The modal one was worse than before: it is pre-filled from
        # row.settled, which the screen fix made the combined figure, so
        # opening it and pressing save put the account's payment into the
        # tick as well.
        p1 = make('ee')
        generate()
        pay(p1, 23000)
        r = c.post('/api/bulk/payroll',
                   data={'action': 'paid', 'ids': str(p1),
                         'month': str(MONTH), 'year': str(YEAR)})
        texts = ' '.join(x.get('text', '')
                         for x in (r.get_json() or {}).get('messages', []))
        check('bulk mark-paid does not settle it twice',
              settled_and_outstanding(p1), (23000.0, 0.0))
        check('and the tick holds nothing on top', paid_amount(p1), 0.0)
        check('and bulk says why',
              'already had wages recorded' in texts
              or 'पहले ही दर्ज थी' in texts, True)

        p2 = make('ff')
        generate()
        pay(p2, 23000)
        prefill = screen(p2)[1]
        check('the modal is pre-filled with the combined figure',
              prefill, 23000.0)
        r = c.post('/payroll/%d/settle' % row_id(p2),
                   data={'paid_amount': str(prefill)},
                   follow_redirects=True)
        check('saving that does not settle it twice',
              settled_and_outstanding(p2), (23000.0, 0.0))
        check('and the tick holds nothing on top', paid_amount(p2), 0.0)
        # The badge is judged on the TOTAL typed, not on the reduced figure
        # the tick ends up holding, or a month settled in full reads
        # partial. Proving the teeth showed this was unchecked.
        with app.app_context():
            rec = m.PayrollRecord.query.filter_by(
                worker_id=p2, month=MONTH, year=YEAR).first()
            check('and the stored status says paid, not partial',
                  rec.status, 'paid')
        said = r.get_data(as_text=True)
        check('and it says what was already on record',
              'nothing further was added' in said
              or 'कुछ और नहीं जोड़ा गया' in said, True)

        # The twins: both paths must still settle a month that has nothing
        # on the account, and the modal must still record a part payment.
        p3 = make('gg')
        generate()
        c.post('/api/bulk/payroll',
               data={'action': 'paid', 'ids': str(p3),
                     'month': str(MONTH), 'year': str(YEAR)})
        check('bulk still settles a month with nothing on the account',
              settled_and_outstanding(p3), (23000.0, 0.0))
        check('and the tick holds the whole wage', paid_amount(p3), 23000.0)

        # Bulk mark-PENDING: it clears the tick's own figure and must not
        # touch what the account holds. Unchecked until proving the teeth
        # showed a break on this branch slipping through.
        pp = make('jj')
        generate()
        pay(pp, 23000)
        c.post('/api/bulk/payroll',
               data={'action': 'paid', 'ids': str(pp),
                     'month': str(MONTH), 'year': str(YEAR)})
        c.post('/api/bulk/payroll',
               data={'action': 'pending', 'ids': str(pp),
                     'month': str(MONTH), 'year': str(YEAR)})
        check('bulk pending clears the tick to exactly zero',
              paid_amount(pp), 0.0)
        check('and the money on the account is untouched',
              settled_and_outstanding(pp), (23000.0, 0.0))

        p4 = make('hh')
        generate()
        c.post('/payroll/%d/settle' % row_id(p4),
               data={'paid_amount': '10000'}, follow_redirects=True)
        check('the modal still records a part payment',
              settled_and_outstanding(p4), (10000.0, 13000.0))
        check('and the tick holds it', paid_amount(p4), 10000.0)
        check('and the row reads partial', screen(p4)[0], 'partial')

        p5 = make('ii')
        generate()
        pay(p5, 10000)
        c.post('/payroll/%d/settle' % row_id(p5),
               data={'paid_amount': '15000'}, follow_redirects=True)
        check('Rs 10,000 on the account plus Rs 5,000 handed over now',
              settled_and_outstanding(p5), (15000.0, 8000.0))
        check('and the tick holds only the difference', paid_amount(p5),
              5000.0)

        print('\n--- and the SLIP says what the screen says ---')
        # The slip read payroll_record.settled_amount, the tick alone. Once
        # the screen counted both, the two sheets disagreed -- and measured
        # on a month paid as a recorded payment and then ticked, the
        # WORKER'S OWN SLIP said "Rs 0 was handed over for this month.
        # Rs 23,000 is still owed, because the attendance changed after
        # payment." False, and the reason invented. That sheet is what a man
        # is shown and read out, so it is the worse of the two to be wrong,
        # and it was a regression of the screen fix: before it, the tick
        # held the whole figure and the slip was right.
        def slip(wid):
            body = c.get('/payroll/slip/%d?month=%d&year=%d'
                         % (wid, MONTH, YEAR)).get_data(as_text=True)
            return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', body))

        n = make('bb')
        generate()
        pay(n, 23000)
        c.post('/payroll/%d/toggle_paid' % row_id(n), follow_redirects=True)
        text_n = slip(n)
        # "Paid ₹23,000", the label and the figure together. The first
        # version of this check looked for '23,000' anywhere on the sheet
        # and passed even with the figure reverted to the tick alone,
        # because the gross and the net carry it too -- the same
        # assert-the-claim-not-the-subject mistake as the Aadhaar probe.
        check('the slip shows the wage as handed over, beside the Paid label',
              'Paid ₹23,000' in text_n, True)
        check('and does not claim nothing was handed over',
              '₹0 was handed over' in text_n, False)
        check('nor invent a shortfall',
              'is still owed, because the attendance changed' in text_n,
              False)

        o = make('cc')
        generate()
        c.post('/payroll/%d/toggle_paid' % row_id(o), follow_redirects=True)
        check('a month settled by the tick alone is unchanged',
              'is still owed, because the attendance changed' in slip(o),
              False)

        # The twin: a REAL gap must still be said, or the fix has silenced
        # a warning that earns its place. A daily man paid for ten days,
        # then five more days marked.
        q = make('dd')
        with app.app_context():
            admin = m.User.query.filter_by(role='admin').first()
            w = db.session.get(m.Worker, q)
            w.pay_type, w.daily_rate, w.monthly_salary = 'daily', 600, None
            for d in range(1, 11):
                db.session.add(m.AttendanceRecord(
                    account_id=admin.account_id, worker_id=q,
                    date=TODAY.replace(day=d), status='present'))
            db.session.commit()
        generate()
        c.post('/payroll/%d/toggle_paid' % row_id(q), follow_redirects=True)
        check('ten days paid: nothing is said about a shortfall',
              'is still owed, because the attendance changed' in slip(q),
              False)
        with app.app_context():
            admin = m.User.query.filter_by(role='admin').first()
            for d in range(11, 16):
                db.session.add(m.AttendanceRecord(
                    account_id=admin.account_id, worker_id=q,
                    date=TODAY.replace(day=d), status='present'))
            db.session.commit()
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
                      routes.wage_paid_by_transactions(f, MONTH, YEAR),
                      23000.0)
                check('it does not count an advance as a wage paid',
                      routes.wage_paid_by_transactions(e, MONTH, YEAR), 0.0)
                nxt = (TODAY.replace(day=1)
                       + datetime.timedelta(days=40))
                check('nor a different month',
                      routes.wage_paid_by_transactions(f, nxt.month,
                                                       nxt.year), 0.0)

    print('\n--- the three sentences in Hindi ---')
    for en in [
        '₹23,000 was already recorded as paid for that month, so nothing '
        'further was added.',
        '₹10,000 was already recorded as paid for that month, so only the '
        'rest was added.',
        'December 2026 is already recorded as paid in full for Rakesh Negi. '
        'Recording this payment as well counts the same wage twice in their '
        'account. If this is the payment that month was ticked for, untick '
        'the month instead.',
    ]:
        hi = i18n.translate_flash(en, 'hi')
        check('translated: %s...' % en[:34], hi != en, True)
        check('  and the figure or name survives',
              bool(re.search(r'₹[\d,.]+|Rakesh Negi', hi)), True)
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
