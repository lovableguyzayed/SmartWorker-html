"""One worker's running account, month by month.

Payroll answers "what is this month worth". It does not answer the
question a labourer actually asks, which is "how much is still mine".

Those are different questions whenever a month closes without being paid —
and on a site that is most months. Wages are drawn in pieces as they are
needed and settled when there is cash, so an unpaid August has to still be
visible in October, and every amount taken since has to count against it.
Before this, each month was computed in isolation: an August that was never
paid appeared nowhere afterwards, and the only way to know what a worker
was owed was to add up the months by hand.

The arithmetic, per month:

    closing = opening + earned - drawn - settled + round_off

  earned   what the month was worth, bonuses included — gross, before any
           advance, because an advance is money received and not a change
           in what the work was worth
  drawn    advances, loans and recoveries applied to this month, which are
           cash already in the worker's hand
  settled  wages handed over against this month: what marking a payroll
           month paid records, plus any wage_payment transaction
  round_off  nothing, unless the owner wants whole rupees: then the paise
           that make what is left of the month whole (_round_off)

Where a payment lands
---------------------
`allocation` decides, and the two answers differ:

  'month'        a payment belongs to the month it is dated in. A crusher
                 that pays a month at a time works this way.
  'oldest_first' a payment clears the oldest month still owed and spills
                 forward into the next. A crusher that owes August and
                 hands over ₹20,000 in October is clearing August, and
                 showing that money against October instead leaves August
                 looking untouched while October looks nearly settled —
                 both wrong, and wrong in opposite directions.

Only money handed over is allocated. What a month *earned* is fixed by the
attendance in it and never moves.

Where the account starts
------------------------
From the joining date, owing nothing, unless the employer said otherwise. A
business that starts using this app already owes its men something, or has lent
them something, and nobody is going to type in four years of attendance to
arrive at the figure. So a worker may carry `account_from`, the day counting
starts, and `opening_balance`, what was owed on that day. Work and payments
from before it are inside that one figure and are not counted again.

A month whose closing balance reaches zero is settled, and the statement
says so from the figures rather than from a status column — a badge that
can disagree with the numbers printed beside it is worse than no badge.
"""
import calendar as _cal
from datetime import date

import salary
from timeutil import today_ist

from models import (AttendanceRecord, PayrollRecord, WorkerTransaction,
                    TRANSACTION_DEDUCTION_TYPES, TRANSACTION_EARNING_TYPES, TRANSACTION_SETTLEMENT_TYPES)

#: The two house rules. 'month' is what the app did before the choice
#: existed, so it stays the default everywhere.
ALLOCATION_MODES = ('month', 'oldest_first')

#: Floats to two decimal places: ₹23,000 settled against ₹22,999.999999 is
#: settled. Everything that asks "is this month clear" uses this.
EPSILON = 0.005


def _month_range(year, month):
    return (date(year, month, 1),
            date(year, month, _cal.monthrange(year, month)[1]))


def months_between(start, end):
    """Every (year, month) from start's month to end's month, inclusive."""
    y, mth = start.year, start.month
    while (y, mth) <= (end.year, end.month):
        yield y, mth
        mth += 1
        if mth > 12:
            y, mth = y + 1, 1


def last_day(worker, upto, given, paid_months):
    """The day an account goes to. Nothing is earned after somebody's last day, so the
    months stop there; or at the last money given to them, which is often the
    settlement a month later, or a later month that was marked paid."""
    left_on = getattr(worker, 'left_on', None)
    if not left_on:
        return upto
    last = [worker.pay_start, min(upto, left_on)]
    last += [min(t.date, upto) for t in given[-1:]]
    last += [min(date(p.year, p.month, 1), upto) for p in paid_months if p.settled_amount]
    return max(last)


def _empty(worker=None):
    owed = round(float(getattr(worker, 'opening_balance', None) or 0), 2)
    return {'rows': [], 'earned': 0.0, 'drawn': 0.0, 'settled': 0.0, 'round_off': 0.0,
            'opening': owed, 'outstanding': owed, 'allocation': 'month',
            'oldest_open': None, 'open_months': 0}


def money_of(workers, upto):
    """{worker id: (what he was given, his payroll months)} for a whole roster,
    asked once: an account of one man at a time was two questions each."""
    found = {worker.id: ([], []) for worker in workers}
    _, span_end = _month_range(upto.year, upto.month)
    for txn in WorkerTransaction.query.filter(
            WorkerTransaction.worker_id.in_(found), WorkerTransaction.date <= span_end,
            WorkerTransaction.status != 'cancelled').order_by(WorkerTransaction.date, WorkerTransaction.id):
        found[txn.worker_id][0].append(txn)
    for month in PayrollRecord.query.filter(PayrollRecord.worker_id.in_(found)):
        found[month.worker_id][1].append(month)
    return found


class Day:
    """What the pay reads of a marked day, and nothing more. The whole record of
    every day of two years, for everybody, was a third of the wait for the
    wages owed, and most of the memory."""
    __slots__ = ('date', 'status', 'check_in_time', 'check_out_time', 'leave_type', 'overtime_minutes', 'late_minutes', 'shift')
    HALF, is_half_day = AttendanceRecord.HALF, AttendanceRecord.is_half_day

    def __init__(self, *row):
        for name, value in zip(self.__slots__, row):
            setattr(self, name, value)


def _days_of(worker, first, last):
    asked = AttendanceRecord.query.with_entities(*(getattr(AttendanceRecord, name) for name in Day.__slots__))
    return [Day(*row) for row in asked.filter(
        AttendanceRecord.worker_id == worker.id, AttendanceRecord.date >= first,
        AttendanceRecord.date <= last).order_by(AttendanceRecord.date)]


def build(worker, upto=None, compute_month=None, allocation='month', money=None, whole=None):
    """The worker's statement, oldest month first, plus the totals.

    `money` is his part of money_of(), when it was asked for everybody.

    `compute_month(worker, year, month, records)` returns this month's
    (gross, deductions, net); and, if the last sum of it is to be whole rupees,
    how (salary.WHOLE) and the paise that its lines were rounded by. It is
    passed in rather than imported so this module stays free of the
    request-scoped payroll code, and so a test can hand it known figures.

    `whole`: how what is owed in the end is made whole rupees, if it is.
    """
    if not worker or not worker.join_date:
        return _empty()
    if allocation not in ALLOCATION_MODES:
        # An unreadable setting must not change anybody's figures.
        allocation = 'month'

    # IST, not the server's clock: a server on UTC is still on yesterday
    # until 5:30 in the morning here.
    upto = upto or today_ist()
    starts = worker.pay_start
    owed_before = round(float(worker.opening_balance or 0), 2)
    first, _ = _month_range(starts.year, starts.month)
    _, span_end = _month_range(upto.year, upto.month)

    # Deductions and wage payments are both money handed over, and both are
    # allocated. Earnings are not: a bonus is already inside the month's
    # gross, and counting it here as well would pay it twice.
    #
    # From before he joined too: it counts in his first month (_allocate). It
    # did only if it was given in that same month, and an advance handed over
    # a week before the first of it was in nobody's account. What is from
    # before the account starts is already inside the opening balance.
    given, paid_months = money or money_of([worker], upto)[worker.id]
    txns = [t for t in given if not worker.account_from or t.date >= worker.account_from]
    payments = [t for t in txns
                if t.txn_type in TRANSACTION_DEDUCTION_TYPES
                or t.txn_type in TRANSACTION_SETTLEMENT_TYPES]
    if starts > upto:
        # He has not begun yet. What he has been given already is his to work off.
        extra, drawn, settled = (round(sum(float(t.amount or 0) for t in txns if t.txn_type in kinds), 2) for kinds in (
            TRANSACTION_EARNING_TYPES, TRANSACTION_DEDUCTION_TYPES, TRANSACTION_SETTLEMENT_TYPES))
        left = round(owed_before + extra - drawn - settled, 2)
        owed = float(salary.whole_rupees(left, whole)) if whole else left
        return dict(_empty(worker), allocation=allocation, earned=extra, drawn=drawn, settled=settled,
                    outstanding=owed, round_off=round(owed - left, 2))

    by_month = {}
    for r in _days_of(worker, first, span_end):
        by_month.setdefault((r.date.year, r.date.month), []).append(r)

    payroll = {(p.year, p.month): p for p in paid_months}

    upto = last_day(worker, upto, txns, paid_months)

    # Pass one: what each month was worth. Fixed by its attendance, so it is
    # settled before any money is allocated against it.
    span = list(months_between(starts, upto))
    earned, hows, paise = {}, {}, {}
    for year, month in span:
        # Net of what comes off the wage, not the gross. The deductions were
        # always computed and handed to this loop, and this loop used to
        # throw them away — so with EPF switched on, a man on ₹25,000 whose
        # payslip said ₹23,200 payable had an account saying ₹25,000 was
        # owed to him, every month, compounding. Measured: the two screens
        # differed by exactly the ₹1,800.
        #
        # It is not only statutory. A late-policy cut, an unpaid leave cut
        # and a project delay penalty all reduce the wage and all were
        # missing here. An advance is not among them: compute_month leaves
        # transaction deductions out of this figure on purpose, because the
        # allocation below already counts every advance as money handed
        # over, and taking it off here as well would subtract it twice.
        gross, deductions, _net, *how = compute_month(
            worker, year, month, by_month.get((year, month), []))
        hows[(year, month)], paise[(year, month)] = how if how and how[0] else (None, 0.0)
        earned[(year, month)] = round(
            float(gross or 0) - float(deductions or 0), 2)

    # Marking a payroll month paid is a statement about that month, so it is
    # never re-aimed at another one. Read from the saved row rather than
    # recomputed, so a later policy change cannot rewrite a closed month.
    # Only what is not on the account already: a wage recorded as a payment and
    # then marked paid was handed over once.
    from_payroll = {k: p.own_settled for k, p in payroll.items()
                    if k in earned}

    hows[span[-1]] = hows[span[-1]] or whole
    off = _round_off(span, earned, paise, from_payroll, payments, owed_before, hows)
    applied = _allocate(span, {key: earned[key] + off[key] for key in span}, from_payroll,
                        payments, allocation, owed_before)

    rows = []
    balance = owed_before
    earned_total = drawn_total = settled_total = 0.0
    for key in span:
        year, month = key
        hit = applied[key]
        drawn = round(hit['drawn'], 2)
        settled = round(hit['settled'], 2)
        gross = earned[key]

        opening = balance
        balance = round(opening + gross + off[key] - drawn - settled, 2)
        earned_total += gross
        drawn_total += drawn
        settled_total += settled

        record = payroll.get(key)
        rows.append({
            'year': year, 'month': month,
            'label': '%s %d' % (_cal.month_name[month], year),
            'opening': round(opening, 2),
            'earned': gross,
            'drawn': drawn,
            'settled': settled,
            'round_off': off[key],
            # Each payment by name, date and the part of it that landed here.
            'draws': hit['draws'],
            'from_payroll': round(from_payroll.get(key, 0.0), 2),
            'record': record,
            # Clear when nothing is left owing and the month was worth
            # something. A month with no attendance at all is neither paid
            # nor owed, and calling it settled would be a lie by badge.
            'paid': gross > EPSILON and balance <= EPSILON,
            'closing': balance,
        })

    open_rows = [r for r in rows if r['closing'] > EPSILON]
    return {
        'rows': rows,
        'opening': owed_before,
        'earned': round(earned_total, 2),
        'drawn': round(drawn_total, 2),
        'settled': round(settled_total, 2),
        'round_off': round(sum(off.values()), 2),
        'outstanding': round(balance, 2),
        'allocation': allocation,
        # What an employer wants at a glance: how far back the arrears go.
        'oldest_open': open_rows[0]['label'] if open_rows else None,
        'open_months': len(open_rows),
    }


def _round_off(span, earned, paise, from_payroll, payments, owed_before, hows):
    """{month: what makes the sum that is left of it whole rupees}, for the months
    the owner wants so (`hows`: {month: one of salary.WHOLE, or None}).

    By the month the money is dated in, as the payslip has it, whatever month the
    house rule puts it on: what is owed in all does not hang on that rule. And an
    account that is square without it is square: whoever was paid what the
    screen said before there was a choice is not owed a rupee because of it."""
    given = {key: from_payroll.get(key, 0.0) for key in span}
    for txn in payments:
        key = max((txn.date.year, txn.date.month), span[0])
        if key in given:
            given[key] += float(txn.amount or 0)
    off, left, without = {}, owed_before, owed_before
    for key in span:
        month = earned[key] - given[key]
        without = round(without + month, 2)
        as_it_comes = left + month
        if not hows[key]:
            left = as_it_comes
        elif abs(without) < EPSILON:
            left = 0.0
        else:
            left = float(salary.whole_rupees(as_it_comes + paise[key], hows[key]))
        off[key] = round(left - as_it_comes, 2)
        left = round(left, 2)
    return off


def _allocate(span, earned, from_payroll, payments, allocation, owed_before=0.0):
    """Decide which month each payment lands on.

    Returns {month_key: {'drawn': x, 'settled': y, 'draws': [...]}} where a
    draw entry is {'txn', 'applied', 'month'} and 'month' is the month the
    payment was dated in — which is not this one when it was carried back to
    an older debt, and the statement says so.
    """
    hits = {k: {'drawn': 0.0, 'settled': 0.0, 'draws': []} for k in span}
    index = {k: i for i, k in enumerate(span)}

    def land(txn, shares):
        """Book one payment, which may have been split across months.

        Accumulated per month first and booked once, so a payment that part
        cleared August and part spilled into September shows as two lines
        and not as four.
        """
        for key, amount in shares.items():
            if amount <= EPSILON:
                continue
            bucket = hits[key]
            if txn.txn_type in TRANSACTION_SETTLEMENT_TYPES:
                bucket['settled'] += amount
            else:
                bucket['drawn'] += amount
            dated = (txn.date.year, txn.date.month)
            bucket['draws'].append({
                'txn': txn, 'applied': round(amount, 2),
                'month': dated,
                # True when the money was handed over in a later month than
                # the one it is clearing, which the statement spells out
                # rather than leaving the reader to spot the dates.
                'carried': dated != key,
            })

    # A month's own payroll settlement is applied to that month in both
    # modes. It is already aimed: letting it drift to an older month would
    # mean marking September paid had quietly closed August.
    for key in span:
        hits[key]['settled'] += from_payroll.get(key, 0.0)

    if allocation != 'oldest_first':
        for t in payments:
            # Given before he joined: his first month's.
            key = max((t.date.year, t.date.month), span[0])
            # A payment dated after the statement's span cannot be placed.
            # The query already bounds it, so this only guards a caller that
            # passes payments in by hand.
            if key in hits:
                land(t, {key: float(t.amount or 0)})
        return hits

    # Oldest first. Keep a remaining balance per month and send every payment
    # to the earliest month that still owes something.
    remaining = {k: round(earned[k] - from_payroll.get(k, 0.0), 2)
                 for k in span}
    # What was owed before the account started is the oldest debt there is. It
    # has no month of its own, so it is cleared with the first one.
    remaining[span[0]] = round(remaining[span[0]] + owed_before, 2)

    for t in payments:
        left = float(t.amount or 0)
        dated = (t.date.year, t.date.month)
        start = index.get(max(dated, span[0]), len(span) - 1)
        shares = {}
        # Only months up to and including the one the money was handed over
        # in can be cleared by it. Paying in October cannot settle a November
        # that has not happened yet; that money is an advance against work
        # still to come, and stays on the month it was given in.
        for key in span[:start + 1]:
            if left <= EPSILON:
                break
            if remaining[key] <= EPSILON:
                continue
            take = min(left, remaining[key])
            shares[key] = shares.get(key, 0.0) + take
            remaining[key] = round(remaining[key] - take, 2)
            left = round(left - take, 2)
        if left > EPSILON:
            # Nothing older is owed, so the rest is money ahead of the work.
            # It belongs to the month it was handed over in and pushes that
            # month's balance negative, which is the honest reading: the
            # worker has had more than has been earned so far.
            key = span[start]
            shares[key] = shares.get(key, 0.0) + left
            remaining[key] = round(remaining[key] - left, 2)
        land(t, shares)

    return hits
