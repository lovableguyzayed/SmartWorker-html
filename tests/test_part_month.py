"""Part of a month is never worth more than the month.

With the month set to 26 days, a man on ₹15,000 who came on the 2nd was paid
₹17,310: thirty calendar days, each at a 26th. Who came on the 16th was paid
₹9,232 for sixteen days of thirty-one. 26 is the days worked in a month, and
the days counted had his weekly off among them.
"""
import calendar
import os
import re
import sys
import tempfile
from datetime import date

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')

import i18n  # noqa: E402
import salary  # noqa: E402

fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-58s %s' % (label, repr(got)[:40]))
    else:
        fails.append(label)
        print('  FAIL %-58s got=%r want=%r' % (label, got, want))


class Man:
    monthly_salary = 15000

    def __init__(self, came=date(2026, 1, 1), left=None, account=None):
        self.join_date, self.left_on, self.pay_start = came, left, account or came


class Mark:
    is_half_day = False

    def __init__(self, day, status='present'):
        self.date, self.status = day, status


def month(man, marks=(), y=2026, mo=10, **policy):
    last = calendar.monthrange(y, mo)[1]
    return salary.compute(man, dict({'salary_basis': 'fixed', 'basis_days': 26}, **policy),
                          list(marks), date(y, mo, 1), date(y, mo, last))


def pay(*args, **kw):
    return month(*args, **kw)['net_payable']


OCT = [Mark(date(2026, 10, d)) for d in range(2, 32)]
print('== 26 days to a month ==')
check('came on the 2nd', pay(Man(date(2026, 10, 2))), 14516.0)
check('came on the 16th: sixteen days of thirty-one', pay(Man(date(2026, 10, 16))), 7742.0)
check('left on the 20th', pay(Man(left=date(2026, 10, 20))), 9677.0)
check('the whole month', pay(Man()), 15000.0)
check('came and left', pay(Man(date(2026, 10, 6), date(2026, 10, 15))), 4839.0)
check('the account starts on the 16th', pay(Man(account=date(2026, 10, 16))), 7742.0)
check('one who comes and one who goes make one salary',
      pay(Man(left=date(2026, 10, 15))) + pay(Man(date(2026, 10, 16))), 15000.0)
check('a day absent still costs a 26th', pay(Man(date(2026, 10, 16)), [Mark(date(2026, 10, 20), 'absent')],
                                             absence_deduction_enabled=True,
                                             monthly_leave_allowance=0), 7742.0 - 577)
check('paid by the day attended: thirty days are the month and not more',
      pay(Man(date(2026, 10, 2)), OCT, joining_mode='attendance'), 15000.0)
check('and ten days are ten', pay(Man(date(2026, 10, 2)), OCT[:10], joining_mode='attendance'), 5770.0)

print('\n== 30 days, and the calendar: as they were ==')
check('came on the 6th', pay(Man(date(2026, 10, 6)), basis_days=30), 13000.0)
check('came on the 16th', pay(Man(date(2026, 10, 16)), basis_days=30), 8000.0)
check('by the calendar', pay(Man(date(2026, 10, 16)), salary_basis='calendar'), 16 * 484.0)

print('\n== every day, every basis ==')
over, order = [], []
for basis in list(range(20, 32)) + ['calendar']:
    policy = {'salary_basis': 'calendar'} if basis == 'calendar' else {'basis_days': basis}
    for y, mo in ((2026, 2), (2028, 2), (2026, 9), (2026, 10)):
        for rounding in ('none', 'up', 'down', 'nearest'):
            for stage in ('rate', 'total'):
                last, before = calendar.monthrange(y, mo)[1], None
                for d in range(1, last + 1):
                    got = pay(Man(date(y, mo, d)), y=y, mo=mo, rounding=rounding, rounding_stage=stage, **policy)
                    if got > 15000:
                        over.append((basis, y, mo, d, rounding, stage, got))
                    if before is not None and got > before:
                        order.append((basis, y, mo, d, rounding, stage, got, before))
                    before = got
check('nobody is paid more than the month', over[:3], [])
check('and coming later is never paid more', order[:3], [])

print('\n== said in Hindi, with the sum ==')
for man in (Man(date(2026, 10, 16)), Man(left=date(2026, 10, 16)), Man(account=date(2026, 10, 16))):
    line = month(man)['explanation'][0]
    hindi = i18n.translate_note(line, 'hi') if hasattr(i18n, 'translate_note') else i18n.translate_flash(line, 'hi')
    check(line[:34], ('/ 31 = ' in line, re.findall('[A-Za-z]{4,}', hindi.replace('Oct', ''))), (True, []))

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('ALL PASS')
