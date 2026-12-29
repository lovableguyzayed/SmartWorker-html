"""What a worker was paid by, and when.

A worker row says what holds now: the rate, the shift, the fine, the overtime.
Every past day was priced by it too, so a raise given today was paid for
October as well, and a changed shift took a quarter off a month already paid.

So when any of it is changed, what held until then is kept with its last day
(models.WorkerTerms), and a day is priced by what held on it. A worker nobody
has changed since has nothing kept, and everything is as it was.

``on(worker, day)`` is the worker as of that day. It is the worker himself
when nothing was different then, so a caller may use it without asking.
"""
import json
from datetime import time, timedelta

from flask import g, has_app_context

from models import WorkerTerms, db

FIELDS = (
    'pay_type', 'daily_rate', 'monthly_salary', 'hourly_rate', 'project_rate',
    'start_time', 'end_time', 'monthly_working_days', 'standard_working_hours',
    'half_day_rate', 'half_day_grace_minutes', 'no_work_no_pay',
    'late_policy_enabled', 'late_deduction_per_day', 'late_deduction_type', 'late_grace_minutes', 'late_free_minutes',
    'overtime_enabled', 'overtime_rate', 'overtime_type', 'overtime_after_minutes',
    'closure_extra_pay_enabled', 'closure_calculation_method', 'closure_extra_percentage', 'closure_by_shift',
    'allowed_leaves_per_month', 'leave_deduction_per_day', 'leave_policy_enabled',
)
TIMES = ('start_time', 'end_time')
RATES = {'daily': 'daily_rate', 'monthly': 'monthly_salary', 'hourly': 'hourly_rate', 'project': 'project_rate'}
#: What only one way of being paid looks at. The edit form empties the rest.
ONLY = {
    'daily_rate': ('daily',), 'monthly_salary': ('monthly',), 'hourly_rate': ('hourly',), 'project_rate': ('project',),
    'monthly_working_days': ('monthly',), 'half_day_rate': ('daily', 'monthly'),
    'half_day_grace_minutes': ('daily', 'monthly'), 'late_free_minutes': ('daily', 'monthly'), 'closure_extra_pay_enabled': ('daily', 'monthly', 'hourly'),
    'allowed_leaves_per_month': ('monthly',), 'leave_policy_enabled': ('monthly',),
}
#: Where nought is an answer and empty another.
ZERO_COUNTS = ('late_grace_minutes', 'late_free_minutes', 'overtime_after_minutes')
#: What counts for nothing while its switch is off.
SWITCHED = {
    'late_deduction_per_day': 'late_policy_enabled', 'late_deduction_type': 'late_policy_enabled',
    'overtime_rate': 'overtime_enabled', 'overtime_type': 'overtime_enabled',
    'overtime_after_minutes': 'overtime_enabled',
    'closure_calculation_method': 'closure_extra_pay_enabled', 'closure_extra_percentage': 'closure_extra_pay_enabled', 'closure_by_shift': 'closure_extra_pay_enabled',
    'leave_deduction_per_day': 'leave_policy_enabled',
}


def _said(found):
    """The terms a day's pay can tell apart, to see whether two are the same."""
    paid = found.get('pay_type')
    out = {}
    for field in FIELDS:
        switch = SWITCHED.get(field, field)
        if paid not in ONLY.get(switch, (paid,)) or (switch != field and not found.get(switch)):
            continue
        value = found.get(field)
        out[field] = value if field in ZERO_COUNTS else value or None
    if paid == 'daily' and out.get('half_day_rate') is None and found.get('half_day_rate') is None:
        out['half_day_rate'] = (found.get('daily_rate') or 0) / 2 or None
    return out


def differ(one, other):
    """The fields in which the pay of two spells of one worker is not the same."""
    was, then = _said(now(one)), _said(now(other))
    return {field for field in FIELDS if was.get(field) != then.get(field)}


def of(worker):
    """What holds on the row now, as it can be kept."""
    found = {}
    for field in FIELDS:
        value = getattr(worker, field)
        found[field] = value.strftime('%H:%M') if isinstance(value, time) else value
    return found


def _plain(kept):
    """What was kept, as the pay code reads it."""
    found = {field: kept[field] for field in FIELDS if field in kept}
    # Kept before there was such a thing: it did not hold then.
    for field in ('late_free_minutes', 'overtime_after_minutes', 'closure_by_shift'):
        found.setdefault(field, None)
    for field in TIMES:
        if found.get(field):
            hours, minutes = found[field].split(':')
            found[field] = time(int(hours), int(minutes))
    return found


class Then:
    """The worker, with the terms of another day. To be read, not saved."""

    def __init__(self, worker, terms):
        self.__dict__['_worker'] = base(worker)
        self.__dict__['_terms'] = terms

    def __getattr__(self, name):
        terms = self.__dict__['_terms']
        if name in terms:
            return terms[name]
        worker = self.__dict__['_worker']
        rule = getattr(type(worker), name, None)
        # pay_rate and the like are worked out from the fields above.
        return rule.fget(self) if isinstance(rule, property) else getattr(worker, name)

    def __setattr__(self, name, value):
        raise AttributeError('%s belongs to a day that is past; change the worker' % name)


def now(worker):
    """The terms of a worker, or of a worker as of some day, to build on."""
    return dict(worker.__dict__['_terms']) if isinstance(worker, Then) else _plain(of(worker))


def latest_contract(worker):
    """The price of the job. A price corrected later is the price: the job is
    counted once, so it has no days to divide between the two."""
    price = worker.project_rate
    for _, terms in kept(worker):
        if terms.get('pay_type') == 'project':
            price = terms.get('project_rate')
    worker = base(worker)
    return worker.project_rate if worker.pay_type == 'project' else price


def base(worker):
    return worker.__dict__['_worker'] if isinstance(worker, Then) else worker


def kept(worker):
    """[(last day, terms)] for one worker, oldest first. One query for all."""
    worker = base(worker)
    key = getattr(worker, 'id', None)
    if key is None or not has_app_context():
        return []
    if not hasattr(g, '_worker_terms'):
        rows = {}
        # Asked for in the middle of writing a day, whose row may not be
        # finished yet: reading must not save it.
        with db.session.no_autoflush:
            found = WorkerTerms.query.order_by(WorkerTerms.worker_id, WorkerTerms.until).all()
        for row in found:
            rows.setdefault(row.worker_id, []).append((row.until, _plain(json.loads(row.terms))))
        g._worker_terms, g._worker_spells = rows, {}
    # A change that was taken back leaves two spells that are the same: one.
    if key not in g._worker_spells:
        spells, following = [], _said(_plain(of(worker)))
        for until, found in reversed(g._worker_terms.get(key, [])):
            if _said(found) != following:
                spells.insert(0, (until, found))
                following = _said(found)
        g._worker_spells[key] = spells
    return g._worker_spells[key]


def _rate_in(found):
    return float(found.get(RATES.get(found.get('pay_type'))) or 0)


def never_priced(worker, before=None):
    """Nobody has written a rate for him until now: the days he has worked have
    no old one to be kept. ``before`` is ``of(worker)`` from ahead of a change."""
    worker = base(worker)
    kept(worker)                    # reads what was kept, once for everybody
    past = g.get('_worker_terms', {}).get(worker.id, ()) if has_app_context() else ()
    return not any(_rate_in(found) for found in [before or of(worker)] + [found for _, found in past])


def forget():
    if has_app_context():
        g.pop('_worker_terms', None)
        g.pop('_worker_spells', None)


def on(worker, day):
    """The worker as of that day."""
    if worker is None or day is None:
        return worker
    for until, terms in kept(worker):
        if day <= until:
            return Then(worker, terms)
    return base(worker)


def spans(worker, start, end):
    """[(worker, from, to)] over a period: one, unless something changed in it."""
    found, begins = [], start
    for until, terms in kept(worker):
        if until < begins:
            continue
        if until >= end:
            break
        found.append((Then(worker, terms), begins, until))
        begins = until + timedelta(days=1)
    found.append((on(worker, begins), begins, end))
    return found


def suppose(worker, rows, instead=False):
    """See the account as if these had been kept, without keeping them: ahead of
    what is kept already, or instead of it. ``forget()`` puts it back."""
    kept(worker)
    key = base(worker).id
    g._worker_terms[key] = [(until, _plain(found)) for until, found in rows] + (
        [] if instead else g._worker_terms.get(key, []))
    g._worker_spells.pop(key, None)


def from_log(log, held):
    """[(last day, terms)] as they would have been kept, out of the list of
    changes that was always written. ``log``: [(day it began, field, old)],
    any order; ``held``: what the last of them left. For rates changed before
    the days were kept apart."""
    rows = []
    for day in sorted({d for d, _, _ in log}, reverse=True):
        held = dict(held)
        halves = held['half_day_rate'] is not None and held['half_day_rate'] == (held['daily_rate'] or 0) / 2
        for _, field, old in reversed([x for x in log if x[0] == day]):
            held[field] = old
        if halves:
            held['half_day_rate'] = held['daily_rate'] / 2 if held['daily_rate'] else None
        rows.append((day - timedelta(days=1), held))
    return rows[::-1]


def half_left_behind(found, older):
    """Is half a day still half of a rate that is over? The rate was changed and
    the half-day rate was not. One that is half of no older rate was agreed
    apart, and is as it should be."""
    rate, half = found.get('daily_rate') or 0, found.get('half_day_rate')
    return bool(found.get('pay_type') == 'daily' and rate and half is not None and abs(half - rate / 2) >= 0.01
                and any(abs(half - was / 2) < 0.01 for was in older))


def half_days_mended(worker, start, older):
    """[(row, last day, terms, put back)] of every spell, with half a day put
    back to half of the rate wherever it was left behind, from ``start`` on. The
    spell that day falls in the middle of is divided there. What holds now comes
    last and has neither a row nor a last day. Nothing is written: ``suppose()``
    shows what it comes to, and ``mend()`` keeps it."""
    rows = WorkerTerms.query.filter_by(worker_id=worker.id).order_by(WorkerTerms.until).all()
    found, begins = [], worker.pay_start
    for row, until, held in [(row, row.until, json.loads(row.terms)) for row in rows] + [(None, None, of(worker))]:
        left = (until is None or until >= start) and half_left_behind(held, older)
        if left:
            if not begins or begins < start:
                found.append((None, start - timedelta(days=1), held, False))
            held = dict(held, half_day_rate=held['daily_rate'] / 2)
        found.append((row, until, held, left))
        begins = until and until + timedelta(days=1)
    return found


def mend(worker, spells, by=None):
    """Write what half_days_mended() found. Only half a day is touched, so a row
    keeps the day it was made and who made it."""
    for row, until, held, _ in spells:
        if row is not None:
            row.terms = json.dumps(held)
        elif until is not None:
            db.session.add(WorkerTerms(worker_id=worker.id, until=until, terms=json.dumps(held), created_by=by))
        else:
            worker.half_day_rate = held['half_day_rate']
    db.session.flush()
    forget()


def keep(worker, rows, by=None):
    for until, found in rows:
        db.session.add(WorkerTerms(worker_id=worker.id, until=until, terms=json.dumps(found), created_by=by))
    db.session.flush()
    forget()


def was(worker, before, day):
    """The worker as of a day, ahead of ``change()``: the row has its new terms
    already, and ``before`` is what it had."""
    kept(worker)
    held = next((found for until, found in g._worker_terms.get(worker.id, []) if day <= until), None)
    return Then(worker, held or _plain(before))


def change(worker, before, start, by=None):
    """The row has just been given new terms. ``before`` is ``of(worker)``
    from ahead of that, ``start`` the first day of the new ones.

    Only what was changed is changed: a shift put right from the beginning
    leaves the raise of last month where it was. Returns True if anything was."""
    after = of(worker)
    new = {field: after[field] for field in FIELDS if after[field] != before[field]}
    if _said(after) == _said(before):
        return False
    begins = worker.pay_start
    rows = [(row, json.loads(row.terms))
            for row in WorkerTerms.query.filter_by(worker_id=worker.id).order_by(WorkerTerms.until).all()]
    eve = start - timedelta(days=1)
    if (not begins or start > begins) and all(row.until != eve for row, _ in rows):
        held = next((found for row, found in rows if row.until >= eve), before)
        row = WorkerTerms(worker_id=worker.id, until=eve, terms=json.dumps(held), created_by=by)
        db.session.add(row)
        rows = sorted(rows + [(row, dict(held))], key=lambda x: x[0].until)
    for row, found in rows:
        if row.until >= start:
            found.update(new)
            row.terms = json.dumps(found)
    db.session.flush()
    forget()
    return True
