"""Attendance-based salary calculation for fixed monthly-salary workers.

Why this module exists
----------------------
The payroll engine in routes.py paid a monthly worker their full salary and
deducted only for *leave* days beyond quota. An absent day cost nothing, and a
worker who joined on the 6th was paid the whole month. Employers need to set
their own policy, so the rules live here as configuration rather than as
assumptions baked into the pay run.

Design notes
------------
* Everything is a pure function of (worker, policy, attendance). No database
  access, no request context — which is what makes the whole policy matrix
  testable without a server.
* Money is Decimal end to end. Floats cannot hold 22000/30 exactly, and a
  0.004 error repeated across a 200-worker payroll is a real discrepancy.
  Decimal values only become floats at the boundary, where the rest of the
  app expects them.
* Nothing here is deducted for a day before the worker joined. That rule is
  enforced in one place — `eligible_days` — rather than at each call site.
"""

from __future__ import annotations

import calendar as _cal
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

from money import money as _rupees   # one way to write an amount

# ---------------------------------------------------------------------------
# Policy vocabulary. Stored as these exact strings, so changing one is a
# migration, not an edit.
# ---------------------------------------------------------------------------

SALARY_BASIS = ('fixed', 'calendar')          # fixed N days, or the real month length
ROUNDING = ('none', 'nearest', 'up', 'down')
#: A fixed basis shorter than any month counts working days, not calendar days.
WORKING_DAYS_BASIS = 28

JOINING_MODE = ('calendar', 'attendance')     # spec's Method B and Method A
CALC_METHOD = ('salary_minus_deductions', 'rate_times_payable_days')

#: What a day with no attendance row at all is worth.
#:
#: 'paid'   the day costs nothing. Only a day somebody marked Absent is
#:          deducted. This is what the app has always done, and it is a
#:          real policy — plenty of employers pay the salary and dock only
#:          what they deliberately record.
#: 'absent' a past day nobody marked is charged like any other absence.
#:
#: The difference is not small and it is silent: a month with five days
#: nobody got round to marking paid out in full, measured at ₹23,000
#: against ₹20,345 for the same five days marked Absent. Default stays
#: 'paid' so no existing account's figures move until an employer picks
#: the other one.
UNMARKED_DAYS = ('paid', 'absent')

#: WHERE the rounding is applied, which is a different question from how.
#:
#: 'rate'  round the daily rate, then multiply. ₹23,000 over 26 days is
#:         ₹884.6154, rounded to ₹885, and 25 attended days pay ₹22,125.
#:         The figure on the payslip is a whole rupee and the arithmetic can
#:         be done in your head, which is why site payrolls do it this way.
#: 'total' multiply the exact rate, round the month's total once at the end.
#:         25 days pay ₹884.6154 x 25 = ₹22,115.38, rounded to ₹22,115.
#:
#: They are not the same amount, and 'rate' has one consequence worth
#: knowing before choosing it: a whole-rupee daily rate almost never
#: multiplies back to the salary. ₹885 x 26 is ₹23,010 and ₹767 x 30 is
#: ₹23,010 — ten rupees more than the ₹23,000 the worker is on. That shows
#: up on any month paid as rate x days, and it is the arithmetic, not a bug
#: to be fixed: a rounded rate cannot divide a salary exactly. 'total' has
#: no such gap because it rounds once, at the end.
#:
#: Default stays 'rate', so no account's existing figures move until an
#: employer picks the other one.
ROUNDING_STAGE = ('rate', 'total')

#: How the owner may want what is handed over for a month in whole rupees: see
#: whole_rupees. Once, at the end, of the exact sum. The day's rate of a salary and
#: every line above that end go by ROUNDING, as they always did.
WHOLE = ('nearest', 'up', 'down')

#: Applied when neither the worker nor the company has configured anything.
#: Chosen to reproduce the behaviour the app had before this module existed:
#: absence deduction off, so no existing worker's pay changes until an
#: employer turns it on deliberately.
DEFAULT_POLICY = {
    'salary_basis': 'fixed',
    'basis_days': 30,
    'rounding': 'nearest',
    'rounding_stage': 'rate',
    'joining_mode': 'calendar',
    'paid_leave_enabled': True,
    'monthly_leave_allowance': 0.0,
    'leave_carry_forward': False,
    'absence_deduction_enabled': False,
    'calculation_method': 'salary_minus_deductions',
    'unmarked_days': 'paid',
    #: Rupees deducted per chargeable day. None = derive it from the salary
    #: (salary / basis, rounded by the policy), which is what the
    #: specification asks for. It is not None by default because workers
    #: configured before this engine existed carry their own
    #: leave_deduction_per_day, and silently re-rating their deductions to
    #: the derived figure would change what people are paid. seed_from_worker
    #: carries that value across; an employer clearing it opts into the
    #: derived rate.
    'deduction_rate': None,
}

_TWOPLACES = Decimal('0.01')


def _dec(value) -> Decimal:
    """Money as Decimal, via str so float noise never enters the arithmetic."""
    if value is None:
        return Decimal('0')
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _money(value: Decimal) -> float:
    """Decimal out to the float the rest of the app stores and renders."""
    return float(value.quantize(_TWOPLACES, rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------------------
# Policy resolution
# ---------------------------------------------------------------------------

POLICY_FIELDS = tuple(DEFAULT_POLICY.keys())


def normalise_policy(raw) -> dict:
    """Coerce a stored row, a dict, or None into a complete, valid policy.

    Unknown or missing values fall back to the default rather than raising:
    a payroll run must not fail because one dropdown holds something
    unexpected.
    """
    policy = dict(DEFAULT_POLICY)
    if raw is None:
        return policy

    get = raw.get if isinstance(raw, dict) else lambda k, d=None: getattr(raw, k, d)
    for field in POLICY_FIELDS:
        value = get(field, None)
        if value is None:
            continue
        policy[field] = value

    if policy['salary_basis'] not in SALARY_BASIS:
        policy['salary_basis'] = DEFAULT_POLICY['salary_basis']
    if policy['rounding'] not in ROUNDING:
        policy['rounding'] = DEFAULT_POLICY['rounding']
    if policy['rounding_stage'] not in ROUNDING_STAGE:
        policy['rounding_stage'] = DEFAULT_POLICY['rounding_stage']
    if policy['joining_mode'] not in JOINING_MODE:
        policy['joining_mode'] = DEFAULT_POLICY['joining_mode']
    if policy['calculation_method'] not in CALC_METHOD:
        policy['calculation_method'] = DEFAULT_POLICY['calculation_method']
    if policy['unmarked_days'] not in UNMARKED_DAYS:
        policy['unmarked_days'] = DEFAULT_POLICY['unmarked_days']

    try:
        policy['basis_days'] = max(1, min(31, int(policy['basis_days'])))
    except (TypeError, ValueError):
        policy['basis_days'] = DEFAULT_POLICY['basis_days']
    try:
        policy['monthly_leave_allowance'] = max(0.0, float(policy['monthly_leave_allowance']))
    except (TypeError, ValueError):
        policy['monthly_leave_allowance'] = 0.0
    if policy['deduction_rate'] is not None:
        try:
            policy['deduction_rate'] = max(0.0, float(policy['deduction_rate']))
        except (TypeError, ValueError):
            policy['deduction_rate'] = None

    for flag in ('paid_leave_enabled', 'leave_carry_forward', 'absence_deduction_enabled'):
        policy[flag] = bool(policy[flag])
    # None of these is a setting, so none is in POLICY_FIELDS. They travel with
    # the policy into the copy that is kept with a month once it is paid.
    # How a part month is priced under 28 working days: a share of the salary,
    # or as it was until 25 December 2026, each calendar day at the full rate.
    policy['part_month'] = 'rate' if get('part_month', None) == 'rate' else 'share'
    # The extra for half a day worked on a closure: half of a day's, or as it
    # was until 26 December 2026, the whole day's.
    policy['closure_half'] = 'whole' if get('closure_half', None) == 'whole' else 'half'
    # The free days are the owner's answer and not the worker's own quota.
    policy['house_absence'] = bool(get('house_absence', None))
    # The owner's choice about whole rupees, for a month it is for.
    policy['round_last'] = get('round_last', None) if get('round_last', None) in WHOLE else None
    return policy


# ---------------------------------------------------------------------------
# The pieces of the calculation
# ---------------------------------------------------------------------------

def basis_days_for(policy: dict, period_start: date, period_end: date) -> int:
    """Days the monthly salary is considered to cover.

    'calendar' uses the real length of the month, so February pays the same
    monthly salary over 28 (or 29) days and a daily rate is correspondingly
    higher. 'fixed' divides by a constant — usually 30 — which is what most
    Indian site payrolls do.
    """
    if policy['salary_basis'] == 'calendar':
        return _cal.monthrange(period_start.year, period_start.month)[1]
    return int(policy['basis_days'])


def apply_rounding(value: Decimal, mode: str) -> Decimal:
    """Round one amount by the policy's rounding mode.

    The same four modes govern a daily rate and a month's total, so they are
    written once here. 'none' still quantizes to paise — an amount with
    fourteen decimal places is not "unrounded", it is unprintable.
    """
    if mode == 'none':
        return value.quantize(_TWOPLACES, rounding=ROUND_HALF_UP)
    if mode == 'up':
        return value.quantize(Decimal('1'), rounding=ROUND_CEILING)
    if mode == 'down':
        return value.quantize(Decimal('1'), rounding=ROUND_FLOOR)
    return value.quantize(Decimal('1'), rounding=ROUND_HALF_UP)   # 'nearest'


def whole_rupees(value, how: str) -> Decimal:
    """A sum in whole rupees the way the owner chose: 'up' is never less than it,
    'down' never more, 'nearest' is the closer one, and from the half the one above.

    To the paisa first: ₹5,121.000000000001 is what ten days of a rate come to on
    a computer, and rounded up it was a rupee too much.

    A sum that is ten rupees more before is ten more after, below nothing as well.
    So what a month came to, less what was paid of it, is what is left of it."""
    amount = _dec(value).quantize(_TWOPLACES, rounding=ROUND_HALF_UP)
    if how == 'up':
        return amount.quantize(Decimal('1'), rounding=ROUND_CEILING) + 0
    if how == 'nearest':
        amount += Decimal('0.5')
    return amount.quantize(Decimal('1'), rounding=ROUND_FLOOR) + 0


def daily_rate(monthly_salary, policy: dict, period_start: date, period_end: date):
    """Return (exact_rate, rounded_rate) as Decimals.

    The exact rate is kept so the report can show both — the employer wants to
    see that 22000/30 is 733.33 before the policy rounds it to 734.
    """
    basis = basis_days_for(policy, period_start, period_end)
    exact = _dec(monthly_salary) / Decimal(basis)
    return exact, apply_rounding(exact, policy['rounding'])


def eligible_window(worker_join_date, period_start: date, period_end: date,
                    left_on=None):
    """The slice of the payroll period the worker was actually employed for.

    Returns (start, end, eligible_days). A worker who joined after the period
    ends gets zero days, and one who joined before it started gets the whole
    period — the joining date never *adds* days. The same at the other end for
    one who left: `left_on` is the last day he is paid for.
    """
    if left_on and left_on < period_end:
        period_end = left_on
    start = period_start
    if worker_join_date and worker_join_date > period_start:
        start = worker_join_date
    if start > period_end:
        return start, period_end, 0
    return start, period_end, (period_end - start).days + 1


def split_attendance(records, window_start: date, window_end: date) -> dict:
    """Count attendance inside the eligible window only.

    Anything dated before the worker joined is ignored outright, which is the
    single rule that stops a pre-joining absence from being deducted.
    """
    counts = {'present': 0, 'late': 0, 'absent': 0, 'leave': 0, 'half': 0,
              'before_joining': 0, 'outside_period': 0}
    for rec in records:
        if rec.date < window_start:
            if rec.date >= window_start.replace(day=1):
                counts['before_joining'] += 1
            else:
                counts['outside_period'] += 1
            continue
        if rec.date > window_end:
            counts['outside_period'] += 1
            continue
        if rec.status in counts:
            counts[rec.status] += 1
        counts['half'] += bool(getattr(rec, 'is_half_day', False))
    # A half day is one of the present or late ones, and half of it is not.
    counts['payable_present'] = counts['present'] + counts['late'] - counts['half'] / 2
    return counts


def apply_leave_allowance(absent_days: int, leave_days: int, policy: dict,
                          carried_balance: float = 0.0) -> dict:
    """Decide how many absent days are actually chargeable.

    The spec treats the monthly allowance as covering *absences*: with an
    allowance of 2 and 4 absences, 2 are deducted. Days already recorded as
    approved leave consume the same allowance first, because an approved paid
    leave must not also be charged — otherwise the same day is deducted twice,
    once as leave and once as absence.
    """
    if not policy['paid_leave_enabled']:
        return {
            'allowance': 0.0,
            'carried_in': 0.0,
            'available': 0.0,
            'leave_covered': 0.0,
            'absence_covered': 0.0,
            'chargeable_absences': float(absent_days),
            'chargeable_leaves': float(leave_days),
            'unused_allowance': 0.0,
        }

    allowance = float(policy['monthly_leave_allowance'])
    carried_in = float(carried_balance) if policy['leave_carry_forward'] else 0.0
    available = allowance + max(carried_in, 0.0)

    leave_covered = min(float(leave_days), available)
    available -= leave_covered

    absence_covered = min(float(absent_days), available)
    available -= absence_covered

    return {
        'allowance': allowance,
        'carried_in': carried_in,
        'available': allowance + max(carried_in, 0.0),
        'leave_covered': leave_covered,
        'absence_covered': absence_covered,
        'chargeable_absences': float(absent_days) - absence_covered,
        'chargeable_leaves': float(leave_days) - leave_covered,
        'unused_allowance': available,
    }


def unmarked_in_pay(breakdown):
    """How many of the days nobody marked are in this month's pay.

    Not those charged as absences. And none of a part month that is paid by the
    days attended: a day with no row earns nothing there. Beside a worker paid
    for three marked days the payroll screen said "11 unmarked day(s) being
    paid", and advised paying less.

    Asked of the breakdown, which is kept with a month once it is saved, so an
    old month answers as well as a new one.
    """
    policy = breakdown.get('policy') or {}
    part_month = (breakdown.get('eligible_days') or 0) < (breakdown.get('total_calendar_days') or 0)
    if part_month and policy.get('joining_mode') == 'attendance':
        return 0
    return max(int(breakdown.get('unmarked_days') or 0) - int(breakdown.get('charged_unmarked_days') or 0), 0)


# ---------------------------------------------------------------------------
# The whole calculation
# ---------------------------------------------------------------------------

def compute(worker, policy, records, period_start: date, period_end: date,
            carried_leave_balance: float = 0.0,
            unmarked_days: int = 0) -> dict:
    """Full monthly salary breakdown for one worker.

    Every number the report needs is returned, along with `explanation`: the
    ordered sentences that say how the figure was reached. The report renders
    those rather than re-deriving the arithmetic, so the explanation can never
    drift from the calculation.

    `unmarked_days` is how many days of this period are in the past, fall
    inside this worker's employment, are not a closure, and carry no
    attendance row at all. It is counted by the caller and passed in, not
    worked out here, for the reason the rest of this module keeps its
    distance: today's date and the closure calendar are request-scoped, and
    a test has to be able to hand this function known figures. It is used
    only when the policy says unmarked days are absences; the default
    policy ignores it entirely.
    """
    policy = normalise_policy(policy)
    monthly_salary = _dec(getattr(worker, 'monthly_salary', 0) or 0)

    total_calendar_days = _cal.monthrange(period_start.year, period_start.month)[1]
    basis = basis_days_for(policy, period_start, period_end)
    exact_rate, rounded_rate = daily_rate(monthly_salary, policy, period_start, period_end)

    # Which of the two the arithmetic below actually multiplies by. On
    # 'total' the exact rate is carried all the way through and the month's
    # figure is rounded once at the very end, which is the only way the days
    # can add back up to the salary: ₹885 x 26 is ₹23,010, ₹884.6154 x 26 is
    # ₹23,000 exactly. On 'rate' — the default, and what the app has always
    # done — the whole-rupee rate is what gets multiplied, because that is
    # the figure the employer quotes and can check by hand.
    round_total = policy['rounding_stage'] == 'total'
    calc_rate = exact_rate if round_total else rounded_rate
    # For the sum that is handed over. Where the owner has no rounding the rate is
    # cut to the paisa only to be written down, and three times ₹766.67 is a paisa
    # more than three days of ₹23,000: rounded down, that was a rupee.
    fine_rate = exact_rate if policy['rounding'] == 'none' else calc_rate

    # Where paying starts: the joining date, or the later day the employer
    # chose to start this worker's account from (models.Worker.pay_start).
    hired = getattr(worker, 'join_date', None)
    join_date = getattr(worker, 'pay_start', None) or hired
    from_account = bool(join_date and hired and join_date > hired)
    left_on = getattr(worker, 'left_on', None)
    win_start, win_end, eligible_days = eligible_window(join_date, period_start, period_end, left_on)
    joined_midway = bool(join_date and period_start < join_date <= period_end)
    left_midway = bool(left_on and period_start <= left_on < period_end)
    part_month = joined_midway or left_midway

    counts = split_attendance(records, win_start, win_end)

    # Days nobody marked, charged as absences when the employer has asked
    # for that. Added before the leave allowance rather than after, so a
    # forgotten day is covered by the month's paid leave exactly like a day
    # somebody typed Absent into — otherwise the allowance would protect
    # the deliberate absence and not the accidental one, which is backwards.
    #
    # Ignored for a joining month under joining_mode 'attendance': that
    # branch pays only for attended days, so a day with no row is already
    # unpaid and charging it again would deduct it twice.
    charge_unmarked = (policy['unmarked_days'] == 'absent'
                       and unmarked_days > 0
                       and not (policy['joining_mode'] == 'attendance' and part_month))
    # Half a day is half an absence: covered by the paid leave, charged or not
    # charged, by the same rule the employer chose for a whole one.
    absent_for_allowance = (counts['absent'] + counts['half'] / 2
                            + (unmarked_days if charge_unmarked else 0))

    leave_info = apply_leave_allowance(absent_for_allowance, counts['leave'], policy,
                                       carried_leave_balance)

    # Absence deduction can be switched off entirely; when it is, absences are
    # recorded in the report but cost nothing.
    if policy['absence_deduction_enabled']:
        deduction_days = _dec(leave_info['chargeable_absences']) + _dec(leave_info['chargeable_leaves'])
    else:
        deduction_days = _dec(leave_info['chargeable_leaves'])

    explanation = []
    exact = None                    # the gross before anything was rounded, where that is another

    # --- gross eligible salary -------------------------------------------
    if eligible_days <= 0:
        # Joined after this period closed, so there is no employment to pay
        # for. Checked before everything else: without this the fall-through
        # branch below paid a full month's salary to someone who had not
        # started yet.
        gross = Decimal('0')
        deduction_days = Decimal('0')
        explanation.append(
            'Left on %s, so no salary is payable for this period.' % left_on.strftime('%d %b %Y')
            if left_on and left_on < period_start else
            ('The account starts on %s, after this period, so no salary is payable.'
             if from_account else
             'Joining date %s falls after this period, so no salary is payable.')
            % (join_date.strftime('%d %b %Y') if join_date else '-')
        )
    elif policy['joining_mode'] == 'attendance' and part_month:
        # Method A: pay only for days actually worked since joining.
        payable_days = _dec(counts['payable_present'])
        # Every day of the month attended is the month's salary, not more.
        gross = min(calc_rate * payable_days, monthly_salary)
        exact = min(fine_rate * payable_days, monthly_salary)
        explanation.append(
            'Left on %s. Paid for %g attended day(s) until then at %s/day.'
            % (left_on.strftime('%d %b %Y'), float(payable_days), _rupees(calc_rate))
            if left_midway else
            ('The account starts on %s. Paid for %g attended day(s) from then at '
             '%s/day.' if from_account else
             'Joined %s. Paid for %g attended day(s) from the joining date at '
             '%s/day.') % (join_date.strftime('%d %b %Y'), float(payable_days),
                         _rupees(calc_rate))
        )
        # Absences are already excluded by only paying attended days; charging
        # them again would deduct the same day twice.
        deduction_days = Decimal('0')
    elif part_month:
        # Method B: pro-rate the month by eligible calendar days, then deduct.
        if getattr(worker, 'salary_until', None):
            why, seen = 'On a monthly salary until %s, so %d of %d day(s) are counted: ', left_on
        elif getattr(worker, 'salary_from', None):
            why, seen = 'On a monthly salary from %s, so %d of %d day(s) are counted: ', join_date
        elif left_midway:
            why, seen = 'Left on %s, so %d of %d day(s) are eligible: ', left_on
        elif from_account:
            why, seen = 'The account starts on %s, so %d of %d day(s) are counted: ', join_date
        else:
            why, seen = 'Joined %s, so %d of %d day(s) are eligible: ', join_date
        why %= (seen.strftime('%d %b %Y'), eligible_days, total_calendar_days)
        if policy['part_month'] == 'rate':
            gross = calc_rate * Decimal(eligible_days)
            exact = fine_rate * Decimal(eligible_days)
            explanation.append(why + '%d x %s = %s.' % (
                eligible_days, _rupees(calc_rate), _rupees(gross)))
        elif basis < WORKING_DAYS_BASIS:
            # 26 is the days a man works in a month. The days counted here are
            # calendar days, his weekly off among them, and paying each at a
            # 26th gave ₹17,310 of a ₹15,000 salary to one who came on the
            # 2nd. So he gets the same share of the salary as of the month.
            gross = exact = monthly_salary * Decimal(eligible_days) / Decimal(total_calendar_days)
            if not round_total:
                gross = apply_rounding(gross, policy['rounding'])
            explanation.append(why + '%s x %d / %d = %s.' % (
                _rupees(monthly_salary), eligible_days, total_calendar_days, _rupees(gross)))
        else:
            # A rate rounded up, times 30 days, can come to more than the month.
            gross = min(calc_rate * Decimal(eligible_days), monthly_salary)
            exact = min(fine_rate * Decimal(eligible_days), monthly_salary)
            explanation.append(why + '%d x %s = %s.' % (
                eligible_days, _rupees(calc_rate), _rupees(gross)))
    elif policy['calculation_method'] == 'rate_times_payable_days':
        payable_days = Decimal(basis) - deduction_days
        gross = calc_rate * Decimal(basis)
        exact = fine_rate * Decimal(basis)
        explanation.append(
            'Daily rate %s x %d day(s) basis = %s.'
            % (_rupees(calc_rate), basis, _rupees(gross))
        )
    else:
        gross = monthly_salary
        explanation.append('Full monthly salary %s applies.'
                           % _rupees(monthly_salary))

    # --- deductions --------------------------------------------------------
    # A configured rate wins over the derived one, so a worker set up before
    # this engine existed keeps being deducted at the figure their record
    # already carries.
    if policy['deduction_rate'] is not None:
        deduction_rate = fine_rate = _dec(policy['deduction_rate'])
    else:
        deduction_rate = calc_rate
    deduction_amount = deduction_rate * deduction_days
    if deduction_days > 0:
        explanation.append(
            'Deduction: %g day(s) x %s = %s.'
            % (float(deduction_days), _rupees(deduction_rate),
               _rupees(deduction_amount))
        )
    if policy['paid_leave_enabled'] and leave_info['allowance']:
        explanation.append(
            'Paid leave allowance %g day(s) covered %g absence(s) and %g leave(s).'
            % (leave_info['allowance'], leave_info['absence_covered'],
               leave_info['leave_covered'])
        )
    if not policy['absence_deduction_enabled'] and counts['absent']:
        explanation.append(
            'Absence deduction is switched off, so %d absent day(s) were not charged.'
            % counts['absent']
        )
    # Only when somebody marked one, so an ordinary month keeps its lines.
    if counts['half']:
        explanation.append(
            ('%d half day(s) count as %g day(s) absent.' % (counts['half'], counts['half'] / 2))
            if policy['absence_deduction_enabled'] else
            'Absence deduction is switched off, so %d half day(s) were not charged.' % counts['half'])
    # Only when it changed the money.
    #
    # This said it both ways round at first — the paid case too, so that a
    # gap in the marking was visible whatever the policy. On the default
    # policy that is every payslip of every month still running, saying
    # that something did not happen. The explanation under the salary
    # table had been tuned to exactly five lines, with the print
    # stylesheet squeezed to keep the slip on two sheets; a sixth line
    # took every payslip and every worker report to three, the last of
    # them nearly empty. tests/test_print_pages.py counts the sheets and
    # caught it.
    #
    # The count is in the breakdown either way (`unmarked_days`), so a
    # screen that wants to show "8 days were never marked" still can. A
    # payslip explains how the figure was reached, and on the paid setting
    # these days did not reach it.
    if charge_unmarked:
        explanation.append(
            '%d day(s) of this month were never marked and are charged as '
            'absences.' % unmarked_days
        )
    if counts['before_joining']:
        explanation.append(
            '%d attendance record(s) before the joining date were ignored.'
            % counts['before_joining']
        )

    net = gross - deduction_amount
    if net < 0:
        net = Decimal('0')
        explanation.append('Deductions exceeded the eligible salary; net floored at 0.')

    # On 'total' the month's figure is rounded here, once, and the word
    # "rounded" is added to the line that is already being printed rather
    # than on a line of its own. The explanation block under the salary
    # table is five lines and the print stylesheet is squeezed to keep a
    # payslip on two sheets — a sixth line took every slip to three, which
    # tests/test_print_pages.py caught the last time (see the note on
    # unmarked days above).
    rounded_note = ''
    exact = (gross if exact is None else exact) - fine_rate * deduction_days
    if round_total:
        # The gross and the deduction are rounded too, not only the net.
        #
        # Rounding the net alone left the month's figure a whole rupee on the
        # payslip while the gross it was derived from kept its paise — and the
        # account and dues screens are built from the gross, not the net
        # (ledger.build takes `gross` out of compute_month). So a worker's
        # payslip said ₹19,167 and his statement said ₹19,166.67 for the same
        # month. Whichever one the employer quoted, the other one contradicted
        # him.
        #
        # Rounded here rather than inside each branch above so the explanation
        # keeps the real arithmetic — "25 day(s) at ₹766.67/day" is how the
        # figure was reached — and the final line shows what it was rounded
        # to. The net is then the difference of two whole rupees, so the line
        # adds up as printed.
        before = (gross, deduction_amount, net)
        gross = apply_rounding(gross, policy['rounding'])
        deduction_amount = apply_rounding(deduction_amount, policy['rounding'])
        net = gross - deduction_amount
        if net < 0:
            net = Decimal('0')
        if (gross, deduction_amount, net) != before:
            rounded_note = ' (rounded)'
    explanation.append('Final payable: %s - %s = %s%s.'
                       % (_rupees(gross), _rupees(deduction_amount),
                          _rupees(net), rounded_note))

    return {
        # identity / inputs
        'monthly_salary': _money(monthly_salary),
        'salary_basis': policy['salary_basis'],
        'basis_days': basis,
        'rounding': policy['rounding'],
        'rounding_stage': policy['rounding_stage'],
        'join_date': join_date,
        'joined_midway': joined_midway,
        'period_start': period_start,
        'period_end': period_end,
        # rates
        'daily_rate_exact': float(exact_rate.quantize(Decimal('0.0001'))),
        # The rate the month was actually priced at, not the rate the
        # rounding mode would produce in the abstract. On 'total' those are
        # different numbers, and a payslip whose rate does not multiply up
        # to its own gross is a payslip nobody can check.
        'daily_rate': _money(calc_rate),
        'deduction_rate': _money(deduction_rate),
        'deduction_rate_is_derived': policy['deduction_rate'] is None,
        # days
        'total_calendar_days': total_calendar_days,
        'eligible_days': eligible_days,
        'present_days': counts['present'],
        'late_days': counts['late'],
        'payable_present_days': counts['payable_present'],
        'absent_days': counts['absent'],
        'half_days': counts['half'],
        'leave_days': counts['leave'],
        # Days of this period with no attendance row at all, and how many of
        # them this policy charged for. Both are reported whatever the
        # policy says, so the payslip can show "6 days were never marked"
        # on an account that pays for them as readily as on one that does
        # not — the count is a fact about the month either way.
        'unmarked_days': unmarked_days,
        'charged_unmarked_days': unmarked_days if charge_unmarked else 0,
        'unmarked_days_policy': policy['unmarked_days'],
        'records_before_joining': counts['before_joining'],
        # leave
        'leave_allowance': leave_info['allowance'],
        'leave_carried_in': leave_info['carried_in'],
        'paid_leave_used': leave_info['leave_covered'] + leave_info['absence_covered'],
        'unpaid_leave_days': leave_info['chargeable_leaves'],
        'unused_leave_allowance': leave_info['unused_allowance'],
        # money
        'deduction_days': float(deduction_days),
        'deduction_amount': _money(deduction_amount),
        'gross_eligible_salary': _money(gross),
        # The two before anything was rounded, the one less the other.
        'exact': _money(exact),
        'net_payable': _money(net),
        # provenance
        'policy': policy,
        'explanation': explanation,
    }


# ---------------------------------------------------------------------------
# Database-facing helpers. Kept at the bottom so everything above stays a pure
# function of its arguments and remains testable without an app context.
# ---------------------------------------------------------------------------

def resolve_policy(worker, company_policy=None, worker_policy=None) -> dict:
    """Layer worker override over company default over the built-in default.

    Only fields the override actually sets take precedence; an override row
    that leaves a field as None inherits the company value, so an employer can
    change one rule for one person without restating the whole policy.
    """
    base = normalise_policy(company_policy)
    if worker_policy is None:
        return base
    merged = dict(base)
    for field in POLICY_FIELDS:
        value = getattr(worker_policy, field, None)
        if value is not None:
            merged[field] = value
    return normalise_policy(merged)


def with_house_rule(policy: dict, rule, free_days) -> dict:
    """The policy, with the owner's answer about absence laid over it.

    'cut' charges a day's own salary for each day absent after the free ones.
    Free days do not carry over: an absence is not entered in the leave
    ledger, so a carried balance would cover the same month's absences for
    ever and nothing would be cut.
    """
    if rule == 'full':
        return dict(policy, absence_deduction_enabled=False)
    if rule == 'cut':
        return dict(policy, absence_deduction_enabled=True, paid_leave_enabled=True,
                    monthly_leave_allowance=float(free_days or 0),
                    leave_carry_forward=False, deduction_rate=None, house_absence=True)
    return policy


def policy_differences(before: dict, after: dict):
    """(field, old, new) for each rule that changed — the audit log's input."""
    before = normalise_policy(before)
    after = normalise_policy(after)
    return [(f, before[f], after[f]) for f in POLICY_FIELDS if before[f] != after[f]]


#: Labels for the settings screen and the report, so the stored value and the
#: words the employer reads can never drift apart.
LABELS = {
    'salary_basis': {'fixed': 'Fixed days', 'calendar': 'Actual calendar days'},
    'rounding': {'none': 'No rounding', 'nearest': 'Nearest rupee',
                 'up': 'Always round up', 'down': 'Always round down'},
    'rounding_stage': {'rate': 'Round the daily rate, then multiply',
                       'total': "Round the month's total, not the daily rate"},
    'round_last': {'nearest': 'To the nearest rupee', 'up': 'Always up (round up)', 'down': 'Always down (round down)',
                   'keep': 'Leave it as it comes'},
    'fine_stops': {'day': 'Not more than that day\'s pay', 'keep': 'The whole fine, even above that day\'s pay'},
    'joining_mode': {'calendar': 'Calendar days from joining date',
                     'attendance': 'Actual attendance since joining'},
    'calculation_method': {'salary_minus_deductions': 'Monthly salary minus deductions',
                           'rate_times_payable_days': 'Daily rate x payable days'},
    'holiday_method': {'daily_percent': 'A percentage of the day', 'hourly_percent': 'A percentage of the hours worked'},
    'late_fine_type': {'minute': 'A fine for each minute', 'hour': 'A fine for each hour', 'day': 'One fine for the day'},
    'absence_rule': {'cut': 'Yes, cut the day', 'full': 'No, pay the full salary'},
    'unmarked_days': {'paid': 'Paid, like a normal working day',
                      'absent': 'Counted as absent'},
}


#: The policy fields in words, for the change log on the settings screen.
#: It printed the column name with the underscores taken out —
#: "absence deduction False -> True" — which is the database talking, not
#: the application.
FIELD_LABELS = {
    'absence_rule': 'Pay for absent days',
    'shift_start': 'Work starts', 'shift_end': 'Work ends', 'late_free_minutes': 'Minutes late that cost nothing',
    'overtime_after_minutes': 'Overtime after how many minutes',
    'holiday_method': 'Extra on a closed day', 'holiday_percent': 'Extra on a closed day (%)',
    'late_fine_type': 'The fine for coming late', 'late_fine': 'Fine (₹)',
    'absence_from': 'From when',
    'absence_free_days': 'Free days off in a month',
    'salary_basis': 'Salary basis',
    'basis_days': 'Days in a month',
    'rounding': 'Rounding',
    'rounding_stage': 'Rounded on',
    'round_last': 'Whole rupees (round off)',
    'round_from': 'Whole rupees: from when',
    'fine_stops': 'Limit of the late fine', 'fine_stops_from': 'Limit of the late fine: from when',
    'joining_mode': 'Mid-month joining',
    'paid_leave_enabled': 'Paid leave',
    'monthly_leave_allowance': 'Paid leave days a month',
    'leave_carry_forward': 'Leave carry-forward',
    'absence_deduction_enabled': 'Absence deduction',
    'calculation_method': 'Calculation method',
    'unmarked_days': 'Days nobody marked',
    'deduction_rate': 'Deduction per day',
}


def field_label(field: str) -> str:
    """One policy field, in words."""
    return FIELD_LABELS.get(field, (field or '').replace('_', ' ').strip())


def value_label(field: str, value):
    """One stored audit value, in words.

    The audit table keeps str(value), so a boolean arrives as 'True', a
    quantity as '2.0', and a field that was not set before as None. All
    three were printed exactly like that.
    """
    if value is None or value == '':
        return '—'
    text = str(value)
    if text in ('True', 'False'):
        return 'On' if text == 'True' else 'Off'
    names = LABELS.get(field)
    if names and text in names:
        return names[text]
    try:                                  # 2.0 -> 2, 766.67 -> 766.67
        number = float(text)
        return ('%g' % number)
    except (TypeError, ValueError):
        return text


def describe(policy: dict) -> list:
    """Policy as (label, value) pairs for display."""
    p = normalise_policy(policy)
    basis = LABELS['salary_basis'][p['salary_basis']]
    if p['salary_basis'] == 'fixed':
        basis = '%s (%d)' % (basis, p['basis_days'])
    return [
        ('Salary basis', basis),
        ('Rounding', LABELS['rounding'][p['rounding']]),
        ('Rounded on', LABELS['rounding_stage'][p['rounding_stage']]),
        *([(FIELD_LABELS['round_last'], LABELS['round_last'][p['round_last']])] if p['round_last'] else []),
        ('Mid-month joining', LABELS['joining_mode'][p['joining_mode']]),
        ('Paid leave', ('%g day(s) per month' % p['monthly_leave_allowance'])
                       if p['paid_leave_enabled'] else 'Disabled'),
        ('Leave carry-forward', 'On' if p['leave_carry_forward'] else 'Off'),
        ('Absence deduction', 'On' if p['absence_deduction_enabled'] else 'Off'),
        ('Calculation method', LABELS['calculation_method'][p['calculation_method']]),
        ('Days nobody marked', LABELS['unmarked_days'][p['unmarked_days']]),
    ]


def seed_from_worker(worker) -> dict:
    """Policy implied by a worker's own pre-existing fields.

    Workers configured before salary policies existed already carry a leave
    quota and a per-day deduction. Using those as the starting point means
    turning this feature on changes nobody's pay until an employer edits a
    rule on purpose.
    """
    seeded = dict(DEFAULT_POLICY)
    allowance = getattr(worker, 'allowed_leaves_per_month', None)
    if allowance is not None:
        seeded['monthly_leave_allowance'] = float(allowance or 0)
    seeded['paid_leave_enabled'] = bool(getattr(worker, 'leave_policy_enabled', True))
    # The behaviour this replaces accrued unused quota from the joining date
    # and spent it before charging anything, so a legacy worker keeps that.
    # A company policy saved by the employer overrides it.
    seeded['leave_carry_forward'] = True
    rate = getattr(worker, 'leave_deduction_per_day', None)
    if rate:
        seeded['deduction_rate'] = float(rate)
    # The worker's own "monthly working days" is NOT read as the salary
    # basis, deliberately.
    #
    # It used to be, and that is how a ₹23,000 worker came to be priced at
    # ₹885 a day: the field defaults to 26 on the add-worker form, nobody
    # types anything into it, and 23000/26 is ₹884.62. The employer's rule
    # is that a monthly salary is divided by 30 whatever the month — 28, 30
    # or 31 days, the month is a month — so the basis belongs to the salary
    # policy, where it can be seen and changed, and not to a per-worker
    # field that quietly says 26.
    #
    # The field still means what it says for counting shifts (closure extra
    # pay prices a day off it), and an employer who really does want a
    # 26-day basis sets it in Settings, where it reads as a rule rather
    # than as a default nobody chose.
    return seeded
