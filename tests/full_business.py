"""A business with something of everything in it, so that no screen is empty.

Every kind of pay, somebody late, absent, on leave and gone after half a day,
advances with a note, a loan by bank, a worker who has left, a posting that
ends, a day the place is closed; and the longest names people really have.

For test_words_fit.py, and for the app on a real Android (android/serve.py).
"""
import random
from datetime import date, datetime, time, timedelta

PASSWORD = 'poora12345'
PEOPLE = [
    # name, department, position, type, pay, figure
    ('Ramesh Kumar', 'Crushing', 'Crusher Operator', 'Full Time', 'daily', 620),
    ('Mohammad Shahnawaz Ansari', 'Loading', 'Helper', 'Daily Wage', 'daily', 500),
    ('Sunita Devi', 'Cleaning', 'Cleaner', 'Part Time', 'monthly', 9000),
    ('Vikram Singh Rathore', 'Transport', 'Dumper Driver', 'Full Time', 'monthly', 18000),
    ('Abdul Rahman', 'Maintenance', 'Welder', 'Contract', 'hourly', 75),
    ('Gopal Das', 'Construction', 'Mason', 'Contract', 'project', 45000),
    ('Raju', 'Loading', 'Helper', 'Temporary', 'daily', 450),
    ('Lakshman Singh Bisht', 'Security', 'Night Guard', 'Full Time', 'monthly', 12000),
    ('Venkateshwara Subramaniam Iyer', 'Maintenance', 'Mechanical Fitter', 'Full Time', 'monthly', 22000),
    ('Salim Khan', 'Loading', 'Loader', 'Daily Wage', 'daily', 500),
]
PLACES = ('Crusher Plant, Haridwar', 'Quarry 1', 'NH-74 Road Widening', 'Ganga Bridge Foundation',
          'Stone Crushing', 'Himalaya Stone Works', 'Diwali', 'New Year', 'Belt repair', 'Arun Mehta', 'Senior')
#: What people typed. A word of theirs may be wider than any column.
TYPED = sorted({w.strip(',') for text in [p[i] for p in PEOPLE for i in range(3)] + list(PLACES) for w in text.split()})


def make(m, R, db, today, mobiles):
    """The business. `mobiles`: owner, munshi, worker, head of a gang. Returns its account."""
    r = random.Random(11)
    owner = R.create_owner('Arun Mehta', mobiles[0], 'Himalaya Stone Works', None, PASSWORD)
    account = owner.account_id
    owner.created_at = datetime.now() - timedelta(days=90)
    company = m.CompanySetting.query.execution_options(include_all_tenants=True).filter_by(account_id=account).first()
    if not company:
        company = m.CompanySetting(account_id=account)
        db.session.add(company)
    company.name, company.phone, company.email = 'Himalaya Stone Works', mobiles[0], 'office@example.com'
    company.address, company.gst_number = 'Plot 14, Industrial Area, Haridwar, Uttarakhand 249403', '05ABCDE1234F1Z5'
    have = {d.name for d in m.Department.query.execution_options(include_all_tenants=True).filter_by(account_id=account)}
    for name in ('Crushing', 'Loading', 'Transport'):
        if name not in have:
            db.session.add(m.Department(account_id=account, name=name))
    plant = m.Site(account_id=account, name='Crusher Plant, Haridwar', address='Plot 14, Industrial Area', contact_person='Harpreet Kaur')
    quarry = m.Site(account_id=account, name='Quarry 1', address='Village Lal Dhang')
    db.session.add_all([plant, quarry])
    db.session.flush()
    road = m.Project(account_id=account, name='NH-74 Road Widening', site_id=quarry.id, start_date=today - timedelta(days=80),
                     deadline=today + timedelta(days=5), penalty_type='percent', penalty_value=2, description='Aggregate for 12 km')
    bridge = m.Project(account_id=account, name='Ganga Bridge Foundation', site_id=plant.id, start_date=today - timedelta(days=40),
                       deadline=today + timedelta(days=60))
    db.session.add_all([road, bridge])
    db.session.flush()
    task = m.WorkTask(account_id=account, name='Stone Crushing', project_id=road.id, category='Plant')
    db.session.add(task)
    db.session.flush()

    workers = []
    for i, (name, department, position, kind, pay, figure) in enumerate(PEOPLE):
        w = m.Worker(account_id=account, worker_id='HS%03d' % (i + 1), full_name=name, phone='97%s%02d' % (mobiles[0][2:8], i),
                     department=department, position=position, employee_type=kind, pay_type=pay, status='active',
                     join_date=today - timedelta(days=75 if i in (0, 4) else 300), start_time=time(9), end_time=time(18),
                     address='House %d, Shyampur, Haridwar' % (i + 11), qr_code=R.generate_qr_code('HS%03d' % (i + 1)))
        setattr(w, {'daily': 'daily_rate', 'monthly': 'monthly_salary', 'hourly': 'hourly_rate', 'project': 'project_rate'}[pay], figure)
        w.overtime_enabled, w.overtime_rate = i % 4 != 3, 90 if i % 4 != 3 else None
        w.late_policy_enabled = i % 2 == 0
        w.late_deduction_per_day, w.late_free_minutes = (50, 10) if i % 2 == 0 else (None, None)
        w.allowed_leaves_per_month, w.leave_deduction_per_day = 2, 300 if pay == 'monthly' else None
        if i in (0, 3):
            w.bank_account_name, w.bank_account_number, w.bank_ifsc = name, '50100234567890', 'HDFC0001234'
            w.upi_id, w.aadhaar_number, w.pan_number = name.split()[0].lower() + '@upi', '1234', 'ABCDE1234F'
        if i == 1:
            w.account_from, w.opening_balance = today - timedelta(days=70), 3500
        db.session.add(w)
        workers.append(w)
    db.session.flush()
    for w, project, site, of, end in ((0, road, quarry, task, None), (1, road, quarry, None, today + timedelta(days=3)),
                                      (3, road, plant, None, None), (5, bridge, plant, None, None)):
        db.session.add(m.ProjectAssignment(account_id=account, worker_id=workers[w].id, project_id=project.id, site_id=site.id,
                                           task_id=of and of.id, start_date=today - timedelta(days=30), end_date=end))
    db.session.add(m.ProjectAssignment(account_id=account, worker_id=workers[0].id, project_id=bridge.id, site_id=plant.id, status='completed',
                                       start_date=today - timedelta(days=60), end_date=today - timedelta(days=31)))
    shut = {today - timedelta(days=12): ('Belt repair', 'maintenance'), today - timedelta(days=43): ('Diwali', 'holiday'),
            today + timedelta(days=4): ('New Year', 'holiday')}
    for day, (reason, kind) in shut.items():
        db.session.add(m.ClosureDay(account_id=account, date=day, reason=reason, type=kind, scope='company'))

    def mark(w, day, status, came=None, went=None, **more):
        a = m.AttendanceRecord(account_id=account, worker_id=w.id, date=day, status=status, marked_by=owner.id, marked_via='manual', **more)
        a.check_in_time = came and datetime.combine(day, came)
        a.check_out_time = went and datetime.combine(day, went)
        db.session.add(a)

    for i, w in enumerate(workers):
        for d in range(1, 72):
            day = today - timedelta(days=d)
            if day in shut or day < w.join_date or (i == 9 and d < 35) or (i == 6 and d in (6, 11)):
                continue
            x = r.random()
            if x < .76:
                late_on = r.random() < .2 and w.overtime_enabled
                mark(w, day, 'present', time(9), time(20 if late_on else 18), overtime_minutes=120 if late_on else 0)
            elif x < .84:
                mark(w, day, 'late', time(9, 35), time(18), late_minutes=35)
            elif x < .88:
                mark(w, day, 'present', time(9), time(13, 30), leave_type=m.AttendanceRecord.HALF)
            elif x < .95:
                mark(w, day, 'absent')
            else:
                mark(w, day, 'leave', leave_type='sick')
    # Today: gone home, gone at noon, still here, late, away, on leave; two not marked.
    mark(workers[0], today, 'present', time(9), time(18))
    mark(workers[7], today, 'present', time(10, 15), time(12, 45), leave_type=m.AttendanceRecord.HALF)
    mark(workers[1], today, 'present', time(9))
    mark(workers[3], today, 'late', time(9, 40), time(18, 30), late_minutes=40)
    mark(workers[8], today, 'present', time(9), time(12, 30))
    mark(workers[2], today, 'absent')
    mark(workers[4], today, 'leave', leave_type='sick')

    def money(w, kind, amount, ago, note=None, mode=None, ref=None, **more):
        entry = m.WorkerTransaction(account_id=account, worker_id=workers[w].id, txn_type=kind, amount=amount, description=note,
                                    date=today - timedelta(days=ago), payment_mode=mode, reference_no=ref, created_by=owner.id, **more)
        db.session.add(entry)
        return entry

    money(0, 'advance', 2000, 5, "For son's school fees", 'cash')
    money(0, 'wage_payment', 5000, 12, None, 'upi', 'UTR436512998877')
    money(0, 'advance', 1000, 0, None, 'cash')
    money(1, 'advance', 1500, 3, None, 'cash')
    money(1, 'loan', 8000, 35, 'For the roof of the house', 'bank', 'N335221')
    money(1, 'bonus', 1000, 20, 'Diwali bonus for good work')
    money(3, 'deduction', 300, 9, 'Lost the safety helmet')
    money(2, 'refreshment', 250, 4)
    money(5, 'advance', 12000, 25, None, 'cheque', '004521')
    money(4, 'recovery', 600, 7)
    money(6, 'cash_advance', 34000, 1, None, 'cash')
    money(6, 'extra_payment', 700, 2, None, 'cash', status='cancelled')
    # The same money twice: from before the app asked (money_twice.html), and once
    # where nobody could be asked (behind the bell).
    before = datetime.combine(min(today - timedelta(days=13), date(2026, 12, 12)), time(10, 5))
    for minutes in (0, 262):
        money(8, 'wage_payment', 12500, 13, 'Half of the month', 'cash', created_at=before + timedelta(minutes=minutes))
    money(1, 'refreshment', 120, 0)
    second = money(1, 'refreshment', 120, 0, None, 'upi', '441233445566')
    db.session.flush()
    db.session.add(m.Notification(account_id=account, title='The same money written twice', body='', category='twice:%d' % second.id))
    for n, w in enumerate((workers[1], workers[3])):
        db.session.add(m.Notification(account_id=account, title='%s (%s) — Late' % (w.full_name, w.worker_id), body='Harpreet Kaur · 09:4%d' % n, category='attendance',
                                      created_at=datetime.combine(today, time(9, 40 + n))))
    workers[9].status, workers[9].left_on = 'inactive', today - timedelta(days=35)
    for mobile, name, role, more in (
            (mobiles[1], 'Harpreet Kaur', 'attendance', {}),
            (mobiles[2], workers[0].full_name, 'worker', {'worker_id': workers[0].id}),
            (mobiles[3], workers[3].full_name, 'worker', {
                'worker_id': workers[3].id, 'can_mark_attendance': True, 'can_record_transactions': True,
                'assigned_worker_ids': ','.join(str(workers[i].id) for i in (1, 5, 6))})):
        u = m.User(username=mobile, email=mobile + '@x.test', phone=mobile, full_name=name, role=role, account_id=account,
                   created_by=owner.id, created_at=datetime.now() - timedelta(days=60), **more)
        u.set_password(PASSWORD)
        db.session.add(u)
    db.session.commit()
    return account


def months(app, m, today, mobile):
    """What only the app itself makes: two months of payroll, some of it paid, a new rate and a promotion."""
    was, app.config['WTF_CSRF_ENABLED'] = app.config.get('WTF_CSRF_ENABLED'), False
    tab = app.test_client()
    assert tab.post('/login', data={'username': mobile, 'password': PASSWORD}).status_code in (302, 303)
    last = today.replace(day=1) - timedelta(days=1)
    for day in (last.replace(day=1) - timedelta(days=1), last):
        tab.post('/payroll/save', data={'month': day.month, 'year': day.year})
    with app.app_context():
        everybody = {'include_all_tenants': True}
        account = m.User.query.filter_by(username=mobile).first() or m.User.query.filter_by(phone=mobile).first()
        paid = [r.id for r in m.PayrollRecord.query.execution_options(**everybody).filter_by(account_id=account.account_id).order_by(m.PayrollRecord.id)][::3]
        ids = [w.id for w in m.Worker.query.execution_options(**everybody).filter_by(account_id=account.account_id).order_by(m.Worker.id)]
    for record in paid:
        tab.post('/payroll/%d/toggle_paid' % record)
    tab.post('/worker/%d/modify' % ids[0], data={'mod_type': 'salary_change', 'new_salary': '650', 'description': 'Good work this year',
                                                 'effective_date': (today - timedelta(days=10)).isoformat()})
    tab.post('/worker/%d/modify' % ids[3], data={'mod_type': 'promotion', 'new_position': 'Senior Dumper Driver',
                                                 'effective_date': (today - timedelta(days=20)).isoformat()})
    app.config['WTF_CSRF_ENABLED'] = was
    return ids
