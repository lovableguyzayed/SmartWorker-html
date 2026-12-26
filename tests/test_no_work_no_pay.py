"""A toggle in the monthly form did nothing, and said nothing about it.

"No Work, No Pay" sits in the worker form's Absence Policy box. It is read
in exactly one place — the daily-wage branch of the pay calculation — and
it was offered in BOTH the daily and the monthly section of the form, as
an identical working switch, saved to the database either way.

Measured, October, 21 days present and 5 days marked absent:

    DAY_OFF   daily    no_work_no_pay off   net ₹15,600
    DAY_ON    daily    no_work_no_pay on    net ₹12,600   <- it works
    MON_OFF   monthly  no_work_no_pay off   net ₹20,345
    MON_ON    monthly  no_work_no_pay on    net ₹20,345   <- identical

For the daily man the difference is exactly the five absent days,
5 x ₹600 = ₹3,000. For the monthly man there is no difference at all. So
an employer could open a monthly worker, switch the toggle off, watch it
save, see it still off next time, and believe he was paying ₹2,655 of
absence he was not paying.

A monthly man's absences are governed by the salary rule instead — the
paid leaves allowed each month and the cut for each extra day — and that
rule is both richer and the one that actually runs. The toggle was never
going to be consulted for him.

So the monthly section now says where the rule lives, and does not offer a
switch that is ignored. No pay changes: this is a form telling the truth,
not a new policy. The daily section is untouched and still works.

One trap worth recording. The route reads the field as
`'no_work_no_pay' in request.form`, so a hidden field that was present but
empty would read as TRUE. Emitting it unconditionally would therefore have
flipped a stored false to true on every save of a monthly worker — a
silent data change, from a fix meant to stop silent behaviour. It is
emitted only when the stored value is already true.

Run from the project root:  python3 tests/test_no_work_no_pay.py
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

MARK = 'ZZNoWorkPay'
made = {}


def scrub():
    with app.app_context():
        ids = [r[0] for r in db.session.execute(text(
            "select id from workers where full_name like :p"),
            {'p': MARK + '%'}).all()]
        for table in ('attendance_records', 'payroll_records',
                      'worker_transactions', 'project_assignments',
                      'worker_modifications', 'worker_terms', 'leave_adjustments'):
            for wid in ids:
                db.session.execute(
                    text('delete from %s where worker_id = :i' % table),
                    {'i': wid})
        if ids:
            m.Worker.query.filter(m.Worker.id.in_(ids)).delete(
                synchronize_session=False)
        db.session.commit()


scrub()

with app.app_context():
    admin = m.User.query.filter_by(role='admin').first()
    ACCOUNT = admin.account_id
    spec = [('MON_ON', 'monthly', True), ('MON_OFF', 'monthly', False),
            ('DAY_ON', 'daily', True), ('DAY_OFF', 'daily', False)]
    for n, (name, pay_type, flag) in enumerate(spec):
        w = m.Worker(account_id=ACCOUNT, worker_id='ZZNP%d' % n,
                     full_name=MARK + ' ' + name, phone='90000000%02d' % n,
                     position='Helper', department='Civil',
                     employee_type='permanent',
                     join_date=datetime.date(2026, 10, 1), pay_type=pay_type,
                     monthly_salary=23000 if pay_type == 'monthly' else None,
                     daily_rate=600 if pay_type == 'daily' else None,
                     no_work_no_pay=flag, status='active')
        db.session.add(w)
        db.session.commit()
        for d in range(1, 22):
            db.session.add(m.AttendanceRecord(
                account_id=ACCOUNT, worker_id=w.id,
                date=datetime.date(2026, 10, d), status='present'))
        for d in range(22, 27):
            db.session.add(m.AttendanceRecord(
                account_id=ACCOUNT, worker_id=w.id,
                date=datetime.date(2026, 10, d), status='absent'))
        db.session.commit()
        made[name] = w.id


def nets():
    with app.app_context():
        with app.test_request_context():
            admin = m.User.query.filter_by(role='admin').first()
            login_user(admin)
            flask.g.account_id = admin.account_id
            rows, _totals, _start = routes._build_payroll_rows(10, 2026)
            return {r['worker'].full_name.rsplit(' ', 1)[-1]: r['net_pay']
                    for r in rows
                    if r['worker'].full_name.startswith(MARK)}


try:
    net = nets()

    print('--- on a daily wage the toggle does its job ---')
    check('switched on, the five absent days are not paid',
          net['DAY_ON'], 12600.0)
    check('switched off, they are', net['DAY_OFF'], 15600.0)
    check('and the difference is exactly five days at Rs 600',
          round(net['DAY_OFF'] - net['DAY_ON'], 2), 3000.0)

    print('\n--- on a monthly salary it never did anything ---')
    check('switched on', net['MON_ON'], 20345.0)
    check('switched off, the very same figure', net['MON_OFF'], 20345.0)
    check('so the toggle changed nothing at all',
          round(net['MON_OFF'] - net['MON_ON'], 2), 0.0)

    print('\n--- so the monthly form no longer offers it ---')
    form = open(os.path.join(ROOT, 'templates', 'edit_worker.html'),
                encoding='utf-8').read()
    monthly = form[form.index('<div id="monthly-policy-settings"'):]
    daily = form[form.index('<div id="daily-policy-settings"'):
                 form.index('<div id="monthly-policy-settings"')]
    check('no checkbox for it in the monthly section',
          'type="checkbox" name="no_work_no_pay"' in monthly, False)
    check('but the daily section still has its working one',
          'type="checkbox" name="no_work_no_pay"' in daily, True)
    check('and the monthly section says where the rule lives',
          'absences follow the salary rule' in monthly, True)

    print('\n--- and saving a monthly worker does not flip the stored flag ---')
    # The route reads this as `'no_work_no_pay' in request.form`, so a
    # hidden field present but empty would read as TRUE and rewrite a
    # stored false. It must be emitted only when the value is already true.
    check('the hidden field is behind a condition',
          bool(re.search(
              r'\{% if not worker or worker\.no_work_no_pay %\}\s*\n\s*'
              r'<input type="hidden" name="no_work_no_pay" value="1">',
              monthly)), True)

    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        for name in ('MON_OFF', 'MON_ON'):
            page = client.get('/edit_worker/%d' % made[name])
            check('the form opens for %s' % name, page.status_code, 200)
            body = page.get_data(as_text=True)
            after = body[body.index('<div id="monthly-policy-settings"'):]
            emitted = 'name="no_work_no_pay"' in after
            with app.app_context():
                stored = db.session.get(m.Worker, made[name]).no_work_no_pay
            check('%s: field emitted matches the stored flag' % name,
                  emitted, bool(stored))

        # The guarantee that actually matters: a real save of a monthly
        # worker must leave the stored flag exactly as it was, in both
        # directions. Posting the form is the only way to prove it, because
        # the route reads the field's presence, not its value.
        for name, was in (('MON_OFF', False), ('MON_ON', True)):
            with app.app_context():
                w = db.session.get(m.Worker, made[name])
                fields = {
                    'full_name': w.full_name, 'phone': w.phone,
                    'position': w.position, 'department': w.department,
                    'employee_type': w.employee_type,
                    'join_date': w.join_date.isoformat(),
                    'pay_type': 'monthly',
                    'monthly_salary': str(int(w.monthly_salary or 0)),
                }
            # Whatever the monthly section actually renders for this field is
            # what a browser would send, so that is what gets posted. Deciding
            # it here instead would make this check agree with itself rather
            # than with the form: an unconditional hidden field would sail
            # through, which is the exact trap being guarded against.
            body = client.get('/edit_worker/%d' % made[name]).get_data(
                as_text=True)
            section = body[body.index('<div id="monthly-policy-settings"'):]
            rendered = re.search(
                r'<input type="hidden" name="no_work_no_pay"'
                r' value="([^"]*)">', section)
            if rendered:
                fields['no_work_no_pay'] = rendered.group(1)
            client.post('/edit_worker/%d' % made[name], data=fields,
                        follow_redirects=True)
            with app.app_context():
                now = db.session.get(m.Worker, made[name]).no_work_no_pay
            check('%s: saving the form leaves the flag alone' % name,
                  bool(now), was)

    print('\n--- in Hindi ---')
    sentence = ('For a monthly salary, absences follow the salary rule: the '
                'paid leaves allowed each month and the cut for each extra '
                'day. No Work, No Pay applies to daily wages only.')
    check('the explanation is translated',
          bool(i18n.TRANSLATIONS['hi'].get(sentence)), True)
finally:
    scrub()
    with app.app_context():
        print('\n--- and this test leaves nothing behind ---')
        check('its workers are gone', db.session.execute(text(
            "select count(*) from workers where full_name like :p"),
            {'p': MARK + '%'}).scalar(), 0)
        check('and no orphan rows', db.session.execute(text(
            'select count(*) from attendance_records where worker_id '
            'not in (select id from workers)')).scalar(), 0)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('The monthly form no longer offers a switch that is ignored.')
