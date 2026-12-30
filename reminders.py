"""What the phone reminds people of, and when.

The whole list is KINDS, further down: one line for each. To add one, write its
function and its line. Everything else — the switch on the reminders screen,
quiet hours, one message instead of ten, the lock screen, taking a message away
when the work is done — comes with it.

How it reaches somebody whose app is closed: /api/reminders answers with the
next seven days. The Android app keeps that plan on the phone and sets its own
alarms (cordova-plugins/smartworker-remote-bridge, Reminders.java), so it works
with no internet and while the server sleeps. Each time the app is opened, and
again when an alarm goes off and there is a signal, the plan is asked for
afresh. Whatever is no longer in it is taken off the screen.

A browser has no alarms, so nothing is shown there and the screen says so.

Whose data: the plan is worked out for whoever is signed in, through the same
functions the screens use. A munshi has no money in his. A worker has his own.

DECIDED, at the bottom, holds what was decided about every date, sum and status
the app keeps. tests/test_reminders.py fails when one is missing.
"""
import time as _time
from collections import namedtuple
from datetime import date, datetime, time, timedelta

from flask import g, jsonify, render_template, request
from flask_login import current_user, login_required

import i18n
import money
import routes as R
from app import app, db
from models import (Account, AttendanceRecord, ClosureDay, MinimumWage, Notification, Project,
                    ProjectAssignment, StatutoryDeduction, Worker, WorkerTransaction,
                    TRANSACTION_DEDUCTION_TYPES, TRANSACTION_SETTLEMENT_TYPES)
from timeutil import IST, now_ist, today_ist

DAYS = 7

#: Nothing makes a sound from nine at night until eight in the morning, but for
#: the day's account, which is at nine.
QUIET_FROM, QUIET_TO = time(21, 0), time(8, 0)

OWNER, MARKER, WORKER = 'owner', 'marker', 'worker'


# ---------------------------------------------------------------------------
# What a reminder is made from
# ---------------------------------------------------------------------------

class Plan:
    """The person, the day, and the figures more than one reminder needs."""

    def __init__(self, now=None):
        self.now = now or now_ist()
        self.today = self.now.date()
        self.days = [self.today + timedelta(days=n) for n in range(DAYS + 1)]
        self.lang = R._current_lang()
        self.items = []
        self.kind = None

    @property
    def who(self):
        roles = set()
        if current_user.is_admin:
            roles |= {OWNER, MARKER}
        elif current_user.is_worker:
            roles.add(WORKER)
            if current_user.is_supervisor:
                roles.add(MARKER)
        else:
            roles.add(MARKER)
        return roles

    def say(self, text, **words):
        return i18n.translate(text, self.lang) % words if words else i18n.translate(text, self.lang)

    def day_words(self, day):
        return i18n.format_date(day, '%d %B', self.lang).lstrip('0')

    def add(self, day, at, title, body, url, slot='', until=None, now=False, needs_fresh=False):
        """One message. `until`: after this it is not worth showing.

        `now`: shown as soon as the phone hears of it. `needs_fresh`: what it
        will say is not known yet; the phone shows it only if it can ask."""
        start = datetime.combine(day, at)
        end = until or datetime.combine(day, time(21, 0) if at < time(21, 0) else time(23, 59))
        if end <= self.now or (day - self.today).days > DAYS:
            return
        self.items.append({
            'id': ':'.join(x for x in (self.kind.key, day.strftime('%Y%m%d'), str(slot)) if x),
            'kind': self.kind.key, 'channel': self.kind.channel, 'at': _ms(start), 'until': _ms(end),
            'title': title, 'body': body, 'url': url, 'now': bool(now), 'fresh': bool(needs_fresh)})

    def names(self, people, most=4):
        """'Ram, Sita, Mohan and 3 more'"""
        shown = ', '.join(people[:most])
        more = len(people) - most
        return shown if more <= 0 else shown + self.say(' and %(n)s more', n=more)

    # --- figures, worked out once -------------------------------------------

    @property
    def work_days(self):
        """Weekdays this business works: any day of the last four weeks on
        which somebody was at work. All seven until there is a week to go by."""
        if not hasattr(self, '_work_days'):
            seen = {d for (d,) in db.session.query(AttendanceRecord.date).filter(
                AttendanceRecord.date >= self.today - timedelta(days=28),
                AttendanceRecord.date < self.today,
                AttendanceRecord.status.in_(('present', 'late'))).distinct()}
            self._work_days = {d.weekday() for d in seen} if len(seen) >= 6 else set(range(7))
        return self._work_days

    @property
    def owed(self):
        return _owed()


def _ms(moment):
    return int(moment.replace(tzinfo=IST).timestamp() * 1000)


#: {account: (when, rows)}. Working out what is owed walks every month of every
#: worker: about three seconds for three hundred. It is asked for whenever the
#: app is opened, so it is kept for ten minutes, or until something is saved.
#:
#: Each copy of the server keeps its own, and hears only of what was saved
#: through it. The phone therefore says when it asks because of something it
#: saved (``fresh``): it was reminded of wages it had just marked as paid.
_KEPT = {}
_KEEP_S = 600


@app.after_request
def _forget_owed(response):
    if request.method == 'POST' and current_user.is_authenticated:
        _KEPT.pop(current_user.account_id, None)
    return response


def _owed():
    """[{name, id, owed, before, since}] for everybody with an account.

    `before` is what is owed without this month's own wage, and `since` the end
    of the oldest month that is not cleared."""
    account = current_user.account_id
    kept = _KEPT.get(account)
    if kept and _time.time() - kept[0] < _KEEP_S:
        return kept[1]
    today = today_ist()
    workers, _ = R.workers_with_accounts()
    R._prefetch_dues_months(workers, today)
    rule, given = R._dues_allocation(), R.ledger.money_of(workers, today)
    rows = []
    for worker in workers:
        statement = R.worker_ledger(worker, allocation=rule, money=given[worker.id])
        this_month = sum(r['earned'] for r in statement['rows']
                         if (r['year'], r['month']) == (today.year, today.month))
        oldest = next((r for r in statement['rows'] if r['closing'] > 0.005), None)
        rows.append({'name': worker.full_name, 'id': worker.id, 'owed': statement['outstanding'],
                     'before': max(0.0, round(statement['outstanding'] - this_month, 2)),
                     'since': _month_end(oldest['year'], oldest['month']) if oldest else None})
    _KEPT[account] = (_time.time(), rows)
    return rows


def _month_end(year, month):
    return (date(year, month, 28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def _before(day):
    """The month before this day's: (year, month)."""
    last = day.replace(day=1) - timedelta(days=1)
    return last.year, last.month


# ---------------------------------------------------------------------------
# The conditions, one function each
# ---------------------------------------------------------------------------

def attendance(p):
    url = '/me/team' if current_user.is_worker else '/attendance'
    for day in p.days:
        if day.weekday() not in p.work_days:
            continue
        left = R.still_to_mark(day)
        if left:
            title = p.say('Attendance not marked: %(n)s worker(s)', n=left)
            p.add(day, time(11, 0), title, p.say('Press to mark it now.'), url, 'am',
                  until=datetime.combine(day, time(17, 59)))
            p.add(day, time(18, 0), title, p.say('The day is nearly over. Mark it before it is forgotten.'),
                  url, 'pm')


def still_here(p):
    """Came in the morning, and nobody has pressed "Gone home"."""
    url = '/me/team' if current_user.is_worker else '/attendance'
    here = {w.id: w.full_name for w in R._visible_active_workers(p.today)}
    names = [here[r.worker_id] for r in AttendanceRecord.query.filter(
        AttendanceRecord.date == p.today, AttendanceRecord.check_in_time.isnot(None),
        AttendanceRecord.check_in_time < datetime.combine(p.today, time(14, 0)),
        AttendanceRecord.check_out_time.is_(None),
        AttendanceRecord.status.in_(('present', 'late'))).all() if r.worker_id in here]
    for day in p.days:
        if day == p.today and not names:
            continue
        p.add(day, time(20, 0), p.say('"Gone home" is not pressed: %(n)s', n=len(names)),
              p.names(names) + '. ' + p.say('Overtime is added only then.'), url,
              needs_fresh=day != p.today)


def day_account(p):
    status = R.day_by_status(p.today)
    given = _given(p.today, p.today)
    came = status.get('present', 0) + status.get('late', 0)
    for day in p.days:
        if day == p.today and not (status or given):
            continue
        p.add(day, time(21, 0),
              p.say('Today: %(came)s present, %(away)s absent', came=came, away=status.get('absent', 0)),
              p.say('%(sum)s given. Not marked: %(left)s.', sum=money.money0(given),
                    left=R.still_to_mark(p.today)), '/dashboard', needs_fresh=day != p.today)


def week_account(p):
    for day in p.days:
        if day.weekday() != 6:
            continue
        first = day - timedelta(days=6)
        days = AttendanceRecord.query.filter(
            AttendanceRecord.date >= first, AttendanceRecord.date <= day,
            AttendanceRecord.status.in_(('present', 'late'))).count()
        given = _given(first, day)
        if day == p.today and not (days or given):
            continue
        p.add(day, time(19, 0), p.say('This week: %(sum)s given', sum=money.money0(given)),
              p.say('%(n)s day(s) of attendance in all.', n=days), '/transactions',
              needs_fresh=day != p.today)


def _given(first, last):
    """Money handed over between two days, wages and advances."""
    return sum(t.amount for t in WorkerTransaction.query.filter(
        WorkerTransaction.date >= first, WorkerTransaction.date <= last,
        WorkerTransaction.status == 'active',
        WorkerTransaction.txn_type.in_(TRANSACTION_DEDUCTION_TYPES + TRANSACTION_SETTLEMENT_TYPES)))


def last_month_pay(p):
    for day in p.days:
        if day.day not in (1, 3, 7, 10):
            continue
        year, month = _before(day)
        # Seen from the last days of a month, its own wage is what will be due.
        due = [r for r in p.owed if (r['before'] if day.month == p.today.month else r['owed']) > 0.5]
        total = sum(r['before'] if day.month == p.today.month else r['owed'] for r in due)
        if due:
            p.add(day, time(10, 0), p.say('%(month)s wages: %(sum)s to pay',
                                          month=i18n.month_name(month, p.lang), sum=money.money0(total)),
                  p.say('%(n)s worker(s) are waiting.', n=len(due)),
                  '/payroll?month=%d&year=%d' % (month, year))


def old_dues(p):
    """One message a day: the end of one month is 60 days gone on the same day
    as the end of the next is 30."""
    for day in p.days:
        late = []
        for age in (60, 45, 30, 15):
            rows = [r for r in p.owed if r['since'] and r['before'] > 0.5
                    and r['since'] + timedelta(days=age) == day]
            if rows:
                late.append((age, money.money0(sum(r['before'] for r in rows)), rows))
        if not late:
            continue
        names = [p.names([r['name'] for r in rows]) for _, _, rows in late]
        if len(late) == 1:
            title, body = p.say('%(sum)s owed for %(days)s days', sum=late[0][1], days=late[0][0]), names[0]
        else:
            title = p.say('%(sum)s owed for %(days)s days or more', days=late[-1][0],
                          sum=money.money0(sum(r['before'] for _, _, rows in late for r in rows)))
            body = '\n'.join(p.say('%(days)s days: %(sum)s', days=age, sum=total) + ' · ' + who
                             for (age, total, _), who in zip(late, names))
        p.add(day, time(10, 30), title, body, '/dues')


def all_dues(p):
    due = [r for r in p.owed if r['owed'] > 0.5]
    for day in p.days:
        if day.weekday() == 0 and due:
            oldest = min(r['since'] for r in due if r['since']) if any(r['since'] for r in due) else None
            p.add(day, time(9, 30), p.say('Wages still owed: %(sum)s', sum=money.money0(sum(r['owed'] for r in due))),
                  p.say('%(n)s worker(s) are waiting.', n=len(due)) + (
                      ' ' + p.say('Oldest: %(month)s.', month=i18n.month_name(oldest.month, p.lang)) if oldest else ''),
                  '/dues')


def _countdown(p, things, url, words):
    """Three days before, the day before, the day itself, and when it is past:
    the next day and then once a week. One message a day, however many."""
    for day in p.days:
        for left, key in ((3, 'soon'), (1, 'tomorrow'), (0, 'today')):
            names = [name for name, when in things if when - timedelta(days=left) == day]
            if names:
                p.add(day, time(9, 0), p.say(words[key], what=p.names(names, 2)),
                      p.say(words['do']), url, slot=key)
        past = [name for name, when in things if (day - when).days > 0 and ((day - when).days - 1) % 7 == 0]
        if past:
            p.add(day, time(9, 0), p.say(words['past'], what=p.names(past, 2)), p.say(words['do']), url,
                  slot='past')


def projects(p):
    rows = Project.query.filter(Project.status == 'active', Project.completion_date.is_(None)).all()
    _countdown(p, [(r.name, r.deadline or r.end_date) for r in rows if r.deadline or r.end_date],
               '/settings?tab=projects',
               {'soon': 'In 3 days: %(what)s has to be finished', 'tomorrow': 'Tomorrow: %(what)s has to be finished',
                'today': 'Today is the last day: %(what)s', 'past': 'Past its last day: %(what)s',
                'do': 'If it is done, write the day it was finished.'})


def postings(p):
    rows = ProjectAssignment.query.filter(ProjectAssignment.status == 'active',
                                          ProjectAssignment.end_date.isnot(None)).all()
    _countdown(p, [(r.worker.full_name, r.end_date) for r in rows if r.worker and r.worker.status == 'active'],
               '/assignments',
               {'soon': 'In 3 days the posting ends: %(what)s', 'tomorrow': 'Tomorrow the posting ends: %(what)s',
                'today': 'The posting ends today: %(what)s', 'past': 'The posting has ended: %(what)s',
                'do': 'Choose where they work next.'})


def holidays(p):
    url = '/closures' if current_user.is_admin else '/me' if current_user.is_worker else '/attendance'
    for shut in ClosureDay.query.filter(ClosureDay.date >= p.today,
                                        ClosureDay.date <= p.days[-1] + timedelta(days=3)).all():
        body = p.say('Attendance is locked that day.' if not shut.allow_attendance
                     else 'Whoever comes can still be marked.')
        for before, at, words in ((3, time(18, 30), 'Closed on %(day)s: %(why)s'),
                                  (1, time(18, 30), 'Closed tomorrow: %(why)s'),
                                  (0, time(8, 15), 'Closed today: %(why)s')):
            p.add(shut.date - timedelta(days=before), at,
                  p.say(words, day=p.day_words(shut.date), why=shut.reason), body, url,
                  slot='%d-%d' % (shut.id, before))


def deposits(p):
    """PF and ESI for a month are due by the fifteenth of the next."""
    rules = [r.name for r in StatutoryDeduction.query.filter_by(enabled=True)]
    for day in p.days:
        if rules and day.day in (12, 14, 15):
            p.add(day, time(10, 0), p.say('%(what)s: deposit by the 15th', what=', '.join(rules)),
                  p.say('For %(month)s. If it is deposited, there is nothing to do.',
                        month=i18n.month_name(_before(day)[1], p.lang)), '/payroll?month=%d&year=%d' % _before(day)[::-1])


def wage_floor(p):
    """The state changes minimum wages on the first of April and of October."""
    for day in p.days:
        if (day.day, day.month) in ((1, 4), (1, 10)) and MinimumWage.query.first():
            p.add(day, time(10, 30), p.say('Minimum wages may have changed today'),
                  p.say('Check the new rate and write it in Settings.'), '/settings?tab=salary')


def stuck_work(p):
    """Things left half done that cost somebody money. One message a week."""
    found = []
    people = Worker.query.all()
    no_end = [w for w in people if w.salary_still_runs]
    if no_end:
        found.append((p.say('Last day not written: %(who)s', who=p.names([w.full_name for w in no_end], 2)),
                      '/worker/%d' % no_end[0].id))
    if R.absence_not_asked():
        found.append((p.say('Is a monthly worker\'s absent day cut or paid?'), '/settings/absence'))
    no_rate = [w for w in people if w.status == 'active' and not w.has_pay_rate]
    if no_rate:
        found.append((p.say('No pay rate: %(who)s', who=p.names([w.full_name for w in no_rate], 2)),
                      '/edit_worker/%d' % no_rate[0].id))
    halves = R.half_days_left()
    if halves:
        found.append((p.say('Half a day at the old rate: %(who)s', who=p.names([w.full_name for w, _ in halves], 2)),
                      '/payroll/half-days'))
    fined = R.late_fine_not_asked()
    if fined:
        found.append((p.say('Late fine above the day\'s pay: %(who)s', who=p.names([w.full_name for w, _ in fined], 2)),
                      '/settings/late-fine'))
    jobs = R.late_jobs()
    if jobs:
        found.append((p.say('Delay penalty: %(what)s', what=p.names([job.name for job, _ in jobs], 2)), '/payroll/late-jobs'))
    over = [r for r in p.owed if r['owed'] < -0.5]
    if over:
        found.append((p.say('Took more than earned: %(who)s', who=p.names([r['name'] for r in over], 2)),
                      '/worker/%d/account' % over[0]['id']))
    if R.months_counted_twice():
        found.append((p.say('A month may have been paid twice'), '/payroll/twice'))
    for same, words, url in ((R.written_twice(), 'Written twice? %(who)s', '/notifications'),
                             (R.written_before(), 'Perhaps written twice earlier: %(who)s', '/transactions/twice')):
        if same:
            found.append((p.say(words, who=p.names(_whose(same), 2)), url))
    above = R.over_the_month()
    if above:
        found.append((p.say('Advances above a month of pay: %(who)s', who=p.names(_theirs(above), 2)), '/notifications'))
    # Only where workers do confirm their money: elsewhere none ever will be.
    if WorkerTransaction.query.filter(WorkerTransaction.acknowledged_at.isnot(None)).first():
        silent = WorkerTransaction.query.filter(
            WorkerTransaction.acknowledged_at.is_(None), WorkerTransaction.status == 'active',
            WorkerTransaction.date <= p.today - timedelta(days=7),
            WorkerTransaction.date >= p.today - timedelta(days=60)).count()
        if silent:
            found.append((p.say('Payments the worker has not confirmed: %(n)s', n=silent), '/transactions'))
    if R.may_have_recovery_code(current_user) and not current_user.recovery_hash:
        found.append((p.say('No recovery code for a forgotten password'), '/profile'))
    for day in p.days:
        if day.weekday() == 2 and found:
            p.add(day, time(10, 0), found[0][0] if len(found) == 1
                  else p.say('%(n)s things are waiting for you', n=len(found)),
                  p.say('Press to finish it.') if len(found) == 1 else '\n'.join(t for t, _ in found),
                  found[0][1])


def new_men(p):
    """A munshi has written down a new worker, who works now and earns nothing
    until the owner writes the rate. The same day, and once a day for a week;
    after that stuck_work() goes on saying it."""
    men = [w for w in R.new_men_to_price() if (w.created_at or p.now) >= p.now - timedelta(days=7)]
    if men:
        p.add(p.today, p.now.time(), p.say('New worker: %(who)s', who=p.names([w.full_name for w in men], 2)),
              p.say('Write the pay rate. Until then their days add no money.'),
              '/edit_worker/%d' % men[0].id if len(men) == 1 else '/notifications',
              slot=men[0].id, until=p.now + timedelta(days=7), now=True)


def _whose(same):
    """Each of them once, however much there is of theirs."""
    return list(dict.fromkeys(s.spare.worker.full_name for s in same))


def twice(p):
    """The same money written twice, where nobody could be asked: it had waited on
    a phone. The same day, and once a day for a week; after that stuck_work()
    goes on saying it."""
    new = [s for s in R.written_twice() if s.since >= p.now - timedelta(days=7)]
    if not new:
        return
    txn = new[0].entries[0]
    p.add(p.today, p.now.time(),
          p.say('Written twice? %(who)s', who=p.names(_whose(new), 2)),
          p.say('Look at each. Where it is the same money, cancel one.') if len(new) > 1 else
          p.say('%(sum)s, %(what)s, %(day)s. If it is the same money, cancel one.', sum=money.money(txn.amount),
                what=p.say(R.TRANSACTION_TYPE_LABELS[txn.txn_type]), day=p.day_words(txn.date)),
          '/notifications', slot=max(t.id for s in new for t in s.entries),
          until=p.now + timedelta(days=7), now=True)


def over_month(p):
    """The advances of a month came to more than the month is worth, and no owner
    was asked: a mukadam wrote it, or it had waited on a phone. The same day, and
    once a day for a week; after that stuck_work() goes on saying it."""
    new = [one for one in R.over_the_month() if one.since >= p.now - timedelta(days=7)]
    if not new:
        return
    one = new[0]
    said = '%(month)s: %(sum)s in advances. A month of pay: %(pay)s.' if one.pay else \
        '%(month)s: %(sum)s in advances. No pay rate is written.'
    p.add(p.today, p.now.time(),
          p.say('Advances above a month of pay: %(who)s', who=p.names(_theirs(new), 2)),
          p.say('Look at each, and say whether it is right.') if len(new) > 1 else
          p.say(said, month=i18n.format_date(one.day, '%B %Y', p.lang), sum=money.money(one.total), pay=money.money(one.pay)),
          '/notifications', slot=max(txn.id for one in new for txn in one.entries),
          until=p.now + timedelta(days=7), now=True)


def _theirs(cards):
    """Whose cards they are, each worker once."""
    return list(dict.fromkeys(one.worker.full_name for one in cards))


def backup(p):
    account = db.session.get(Account, current_user.account_id)
    last = account and account.last_backup_at
    since = account and (last or account.created_at)
    if not account or not Worker.query.first():
        return
    for day in p.days:
        age = (day - since.date()).days if since else R.BACKUP_DAYS
        if age >= R.BACKUP_DAYS:
            p.add(day, time(10, 0), p.say('No backup for %(n)s day(s)', n=age) if last
                  else p.say('No backup has been taken yet'),
                  p.say('If the server is lost, it is the only copy. Press and download it.'), '/notifications')


def database(p):
    """Render shuts a free database thirty days after it was made, and erases it
    a fortnight later (database_home.py). The plan is on the phone, so this is
    said after the server has gone silent too. While it answers it has not
    closed: the phone asks again before each message, and is given none."""
    days = R.database_closing()
    if not days:
        return
    for day in p.days:
        left = (days.shut - day).days
        if left in (14, 10, 7, 5, 3, 2, 1, 0):
            title = (p.say('In %(n)s days the database closes', n=left) if left > 1
                     else p.say('Tomorrow the database closes') if left else p.say('Today the database closes'))
            body = p.say('Take a backup, and a paid plan at Render. Otherwise every record is erased on %(day)s.',
                         day=p.day_words(days.erased))
        elif left < 0 and p.today < day < days.erased:
            title = p.say('The database has closed')
            body = p.say('Take a paid plan at Render before %(day)s. After that every record is erased.',
                         day=p.day_words(days.erased))
        else:
            continue
        p.add(day, time(10, 0), title, body, '/notifications')


def security(p):
    """A login from a new phone, or a password changed. See note_security()."""
    news = Notification.query.filter(Notification.category == 'security', Notification.is_read.is_(False),
                                     Notification.created_at >= p.now - timedelta(days=7)).order_by(
        Notification.id.desc()).all()
    if news:
        p.add(p.today, p.now.time(), p.say(news[0].title), i18n.say_months(news[0].body or '', p.lang) + (
            p.say(' and %(n)s more', n=len(news) - 1) if len(news) > 1 else '') + '\n'
            + p.say('If it was not you, change your password now.'), '/notifications', slot=news[0].id,
            until=p.now + timedelta(days=7), now=True)


def money_for_me(p):
    """To a worker with a login of his own: what was given in his name."""
    fresh = [t for t in WorkerTransaction.query.filter(
        WorkerTransaction.worker_id == current_user.worker_id, WorkerTransaction.status == 'active',
        WorkerTransaction.acknowledged_at.is_(None),
        WorkerTransaction.created_at >= p.now - timedelta(days=7)).order_by(WorkerTransaction.id.desc())
        if not t.is_earning]
    if fresh:
        p.add(p.today, p.now.time(), p.say('%(sum)s written as given to you',
                                           sum=money.money(sum(t.amount for t in fresh))),
              p.say('Open it and see that it is right.'), '/worker/%d/account' % current_user.worker_id,
              slot=fresh[0].id, until=p.now + timedelta(days=7), now=True)


# ---------------------------------------------------------------------------
# The list
# ---------------------------------------------------------------------------

Kind = namedtuple('Kind', 'key label who make channel')

WORK, MONEY, SAFETY = 'work', 'money', 'safety'

#: name, words on its switch, who gets it, its condition (which also says when,
#: in what words and which screen it opens), and its channel on the phone.
KINDS = [
    Kind('attendance', 'Attendance not marked', MARKER, attendance, WORK),
    Kind('still_here', '"Gone home" not pressed', MARKER, still_here, WORK),
    Kind('holidays', 'Closed days', MARKER, holidays, WORK),
    Kind('projects', 'Last day of a project', OWNER, projects, WORK),
    Kind('postings', 'End of a posting', OWNER, postings, WORK),
    Kind('new_men', 'New worker without a pay rate', OWNER, new_men, WORK),
    Kind('stuck_work', 'Work left half done', OWNER, stuck_work, WORK),
    Kind('last_month_pay', 'Last month\'s wages', OWNER, last_month_pay, MONEY),
    Kind('old_dues', 'Wages owed for 15, 30, 45, 60 days', OWNER, old_dues, MONEY),
    Kind('all_dues', 'All wages owed, every Monday', OWNER, all_dues, MONEY),
    Kind('day_account', 'The day\'s account, at 9 pm', OWNER, day_account, MONEY),
    Kind('week_account', 'The week\'s account, on Sunday', OWNER, week_account, MONEY),
    Kind('deposits', 'PF and ESI deposit', OWNER, deposits, MONEY),
    Kind('wage_floor', 'Minimum wage changes', OWNER, wage_floor, MONEY),
    Kind('twice', 'The same money written twice', OWNER, twice, MONEY),
    Kind('over_month', 'Advances above a month of pay', OWNER, over_month, MONEY),
    Kind('money_for_me', 'Money given to me', WORKER, money_for_me, MONEY),
    Kind('backup', 'Backup not taken', OWNER, backup, SAFETY),
    Kind('database', 'Database about to close', OWNER, database, SAFETY),
    Kind('security', 'New phone, password changed', OWNER, security, SAFETY),
    # Made on the phone itself (static/js/reminders.js): the server cannot know.
    Kind('on_phone', 'Entries waiting on this phone', MARKER, None, SAFETY),
]

CHANNELS = {WORK: 'Work', MONEY: 'Money', SAFETY: 'Safety and backup'}


def kinds_for(who):
    # No switch for a day that is not coming: most databases have none.
    return [k for k in KINDS if k.who in who and (k.key != 'database' or R.database_closing())]


def plan(now=None, off=()):
    """The next seven days for whoever is signed in, oldest first."""
    p = Plan(now)
    for kind in kinds_for(p.who):
        if kind.make and kind.key not in off:
            p.kind = kind
            kind.make(p)
    for item in p.items:
        at = datetime.fromtimestamp(item['at'] / 1000, IST).time()
        assert item['now'] or QUIET_TO <= at < QUIET_FROM or item['kind'] == 'day_account', item
    return p, sorted(p.items, key=lambda i: (i['at'], i['id']))


# ---------------------------------------------------------------------------
# To the phone
# ---------------------------------------------------------------------------

@app.route('/api/reminders')
def api_reminders():
    """The plan for the phone, for the page and for the alarm itself.

    Signed out is an answer too: the phone forgets everything it had."""
    if not current_user.is_authenticated:
        return jsonify({'success': False, 'signed_out': True}), 401
    if (current_user.status or 'active') != 'active':
        return jsonify({'success': False, 'signed_out': True}), 401
    off = {k for k in (request.args.get('off') or '').split(',') if k}
    if request.args.get('fresh'):
        _KEPT.pop(current_user.account_id, None)
    p, items = plan(off=off)
    if 'on_phone' in off:
        on_phone = None
    else:
        on_phone = {'title': p.say('Entries still on this phone: %n'),
                    'body': p.say('They go by themselves when the internet is back. Do not remove the app.'),
                    'back': p.say('The internet is back'),
                    'open': p.say('Open the app to send what is waiting: %n')}
    response = jsonify({
        'success': True, 'user': str(current_user.id), 'made': _ms(p.now), 'items': items,
        'on_phone': on_phone,
        'channels': {key: p.say(label) for key, label in CHANNELS.items()},
        # What a locked phone shows instead of names and sums.
        'locked': p.say('Something needs you. Unlock the phone to see it.'),
        'as_of': p.say('As known at %s'), 'test': {
            'title': p.say('This is how a reminder looks'),
            'body': p.say('Press it and the reminders screen opens.')}})
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.route('/reminders')
@login_required
def reminders_page():
    p = Plan()
    return render_template('reminders.html', kinds=kinds_for(p.who), channels=CHANNELS)


# ---------------------------------------------------------------------------
# Safety: a phone this login has not been used on
# ---------------------------------------------------------------------------

DEVICE_COOKIE = 'sw_known'


def _device_seal():
    from itsdangerous import URLSafeSerializer
    return URLSafeSerializer(str(app.secret_key), salt='known-logins')


def _known_here():
    try:
        return list(_device_seal().loads(request.cookies.get(DEVICE_COOKIE, '')))
    except Exception:
        return []


def note_security(title, user):
    """Kept on the owner's list, and sent to his phone. Never the password."""
    db.session.add(Notification(
        account_id=user.account_id, category='security', title=title,
        body='%s · %s' % (user.full_name, now_ist().strftime('%d %b, %I:%M %p'))))


def signed_in_here(user):
    """Called by every way of signing in, after login_user()."""
    if not user.account_id or user.id in _known_here():
        return
    g.new_here = user.id
    # Somebody registering is not a stranger on a new phone.
    if user.created_at and now_ist() - user.created_at < timedelta(minutes=10):
        return
    note_security('Signed in on a new phone', user)
    db.session.commit()


@app.after_request
def _remember_device(response):
    new = getattr(g, 'new_here', None)
    if new:
        response.set_cookie(DEVICE_COOKIE, _device_seal().dumps(([new] + _known_here())[:8]),
                            max_age=2 * 365 * 86400, httponly=True, samesite='Lax',
                            secure=request.is_secure)
    return response


# ---------------------------------------------------------------------------
# What was decided about everything the app keeps
# ---------------------------------------------------------------------------

#: table.field -> the reminder that uses it, or 'no: ' and why there is none.
#: Every table, and every field that is a date, a sum of money or a status.
#: tests/test_reminders.py fails when something is not here.
_SET = 'no: when the row was made; nothing is due on it'
_RULE = 'no: a rule the owner set; it does not come due'
_RATE = 'no: a rate; it is used, not owed'
DECIDED = {
    'accounts': 'backup', 'accounts.status': 'no: never changes by itself',
    'accounts.created_at': 'database', 'accounts.last_backup_at': 'backup',
    'attendance_records': 'attendance', 'attendance_records.date': 'attendance',
    'attendance_records.check_in_time': 'still_here', 'attendance_records.check_out_time': 'still_here',
    'attendance_records.status': 'day_account', 'attendance_records.created_at': _SET,
    'closure_days': 'holidays', 'closure_days.date': 'holidays', 'closure_days.created_at': _SET,
    'company_settings': 'no: the name and address of the business', 'company_settings.updated_at': _SET,
    'company_settings.absence_from': 'stuck_work',
    'company_settings.round_from': 'no: a rule of the owner; the payroll screen asks, beside a sum with paise in it',
    'company_settings.fine_stops_from': 'stuck_work',
    # Not written yet: a card behind the bell (bell_notices), not a sound.
    'company_settings.shift_start': 'no: a setting, and the bell asks for it until it is written',
    'company_settings.shift_end': 'no: a setting, and the bell asks for it until it is written',
    'departments': 'no: a list of names that nothing waits for; a new business is asked once, on signing up', 'departments.status': 'no: put away by hand',
    'departments.created_at': _SET,
    'leave_adjustments': 'no: a correction already made', 'leave_adjustments.effective_date':
        'no: a correction already made', 'leave_adjustments.created_at': _SET,
    'minimum_wages': 'wage_floor', 'minimum_wages.daily_amount': 'wage_floor',
    'minimum_wages.monthly_amount': 'wage_floor', 'minimum_wages.created_at': _SET,
    'notifications': 'security', 'notifications.created_at': 'security',
    'payroll_records': 'last_month_pay', 'payroll_records.gross_pay': 'last_month_pay',
    'payroll_records.deductions': 'last_month_pay', 'payroll_records.net_pay': 'last_month_pay',
    'payroll_records.paid_amount': 'last_month_pay', 'payroll_records.paid_on_account': 'stuck_work',
    'payroll_records.status': 'last_month_pay', 'payroll_records.created_at': _SET,
    'payroll_records.finalized_at': _SET,
    'project_assignments': 'postings', 'project_assignments.start_date': 'no: the day is already known to who set it',
    'project_assignments.end_date': 'postings', 'project_assignments.status': 'postings',
    'project_assignments.created_at': _SET,
    'projects': 'projects', 'projects.start_date': 'no: the start is planned, the end is what is missed',
    'projects.end_date': 'projects', 'projects.deadline': 'projects', 'projects.completion_date': 'projects',
    'projects.penalty_value': _RATE, 'projects.status': 'projects', 'projects.created_at': _SET,
    'projects.closed_on': 'no: written by the app when a project is closed, and nothing is due on it',
    'salary_policies': _RULE, 'salary_policies.created_at': _SET, 'salary_policies.updated_at': _SET,
    'salary_policy_audits': 'no: a record of changes the owner made himself',
    'salary_policy_audits.created_at': _SET,
    'sent_once': 'no: numbers of entries already saved', 'sent_once.created_at': _SET,
    'sites': 'no: a list of names', 'sites.status': 'no: put away by hand', 'sites.created_at': _SET,
    'statutory_deductions': 'deposits', 'statutory_deductions.ceiling': _RULE,
    'statutory_deductions.created_at': _SET,
    'users': 'security', 'users.recovery_made_at': 'stuck_work', 'users.status': 'no: the owner closed it himself',
    'users.created_at': 'security',
    'work_tasks': 'no: has no date of its own; its project does', 'work_tasks.status': 'no: closed by hand',
    'work_tasks.created_at': _SET,
    # Who was written down by a munshi. The rest is a record of changes already made.
    'worker_modifications': 'new_men',
    # The rates the days before a change are paid by. The one thing to be done,
    # old rates that were changed before these were kept, is behind the bell.
    'worker_terms': 'no: the owner has just written the change, and the day it begins',
    'worker_terms.until': 'no: the pay turns over by itself, and the worker page says from when',
    'worker_terms.created_at': _SET,
    'worker_modifications.effective_date': 'no: a record of changes already made',
    'worker_modifications.created_at': _SET,
    'worker_transactions': 'day_account', 'worker_transactions.amount': 'day_account',
    'worker_transactions.date': 'week_account', 'worker_transactions.status': 'day_account',
    'worker_transactions.acknowledged_at': 'stuck_work', 'worker_transactions.created_at': 'money_for_me',
    'worker_transactions.updated_at': _SET,
    'workers': 'stuck_work', 'workers.join_date': 'no: he is on the list from that day by himself',
    'workers.account_from': _RULE, 'workers.opening_balance': 'all_dues', 'workers.left_on': 'stuck_work',
    'workers.start_time': 'no: attendance has one hour for all', 'workers.end_time': 'still_here',
    'workers.daily_rate': 'stuck_work', 'workers.monthly_salary': 'stuck_work', 'workers.hourly_rate': 'stuck_work',
    'workers.project_rate': 'stuck_work', 'workers.overtime_rate': _RATE, 'workers.half_day_rate': 'stuck_work',
    'workers.late_deduction_per_day': _RATE, 'workers.leave_deduction_per_day': _RATE,
    'workers.status': 'stuck_work', 'workers.created_at': 'new_men', 'workers.updated_at': _SET,
}
