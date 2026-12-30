"""The app on the emulator talks to this: a business made up for the test."""
import os
import sys
import tempfile
from datetime import datetime, time, timedelta

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 't.db')
os.environ['SESSION_SECRET'] = 'test'
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'

import full_business  # noqa: E402
import main  # noqa: E402,F401
import bulk  # noqa: E402,F401
import models as m  # noqa: E402
import reminders  # noqa: E402
import timeutil  # noqa: E402
import routes as R  # noqa: E402
from flask import jsonify, request  # noqa: E402
from app import app, db, in_native_shell  # noqa: E402
from timeutil import now_ist, today_ist  # noqa: E402

TODAY = today_ist()
LAST = TODAY.replace(day=1) - timedelta(days=1)       # the end of last month
with app.app_context():
    owner = R.create_owner('Namuna Malik', '9811101501', 'Namuna Crusher', None, 'namuna12345')
    other = R.create_owner('Doosra Malik', '9811101502', 'Doosra', None, 'doosra12345')
    A = owner.account_id
    db.session.get(m.Account, A).created_at = datetime.now() - timedelta(days=60)
    owner.created_at = datetime.now() - timedelta(days=60)     # nobody who registered a minute ago
    old = TODAY.replace(day=1) - timedelta(days=40)
    for n, name in enumerate(('Ramesh Kumar', 'Suresh', 'Mohan Lal', 'Gopal Das', 'Imtiyaz')):
        w = m.Worker(account_id=A, worker_id='CO%03d' % (n + 1), full_name=name, phone='900000000%d' % n,
                     department='Crusher', position='Helper', pay_type='daily', daily_rate=500, status='active',
                     employee_type='Daily Wage', overtime_enabled=False, join_date=old)
        db.session.add(w)
        db.session.flush()
        for d in range(12):
            db.session.add(m.AttendanceRecord(account_id=A, worker_id=w.id, date=old + timedelta(days=d), status='present'))
    # Something for every kind of reminder there is.
    kamla = m.Worker(account_id=A, worker_id='CO006', full_name='Kamla Devi', phone='9000000009', department='Crusher',
                     position='Helper', pay_type='daily', daily_rate=450, status='active', employee_type='Daily Wage',
                     overtime_enabled=False, join_date=LAST.replace(day=1))
    db.session.add(kamla)
    db.session.flush()
    for d in range(5):
        db.session.add(m.AttendanceRecord(account_id=A, worker_id=kamla.id, date=LAST - timedelta(days=d), status='present'))
    here = TODAY + timedelta(days=5)
    db.session.add(m.AttendanceRecord(account_id=A, worker_id=2, date=here, status='present',
                                      check_in_time=datetime.combine(here, time(8, 5))))
    db.session.add(m.StatutoryDeduction(account_id=A, name='PF', percent=12, enabled=True))
    db.session.add(m.MinimumWage(account_id=A, category='Unskilled', daily_amount=400))
    bridge = m.Project(account_id=A, name='Pul Marammat', status='active')
    db.session.add(bridge)
    db.session.flush()
    db.session.add(m.ProjectAssignment(account_id=A, worker_id=3, project_id=bridge.id, start_date=TODAY,
                                       end_date=TODAY + timedelta(days=16), status='active'))
    db.session.add(m.Project(account_id=A, name='Sadak Kaam', status='active', deadline=TODAY + timedelta(days=2)))
    db.session.add(m.ClosureDay(account_id=A, date=TODAY + timedelta(days=4), reason='Mela', type='holiday',
                                scope='company', allow_attendance=False))
    login = m.User(username='ramesh', email='ramesh@x.test', phone='9811101503', full_name='Ramesh Kumar', role='worker',
                   account_id=A, worker_id=1)
    login.set_password('namuna12345')
    db.session.add(login)
    # The other business has a munshi, whose first day it is.
    for n, name in enumerate(('Rafiq', 'Dinesh')):
        db.session.add(m.Worker(account_id=other.account_id, worker_id='CO%03d' % (n + 1), full_name=name, phone='900000001%d' % n,
                                department='Crusher', position='Helper', pay_type='daily', daily_rate=500, status='active',
                                employee_type='Daily Wage', overtime_enabled=False, join_date=old))
    gate = m.User(username='gate', email='gate@x.test', phone='9811101504', full_name='Gate Munshi', role='attendance', account_id=other.account_id)
    gate.set_password('doosra12345')
    db.session.add(gate)
    db.session.add(m.WorkerTransaction(account_id=A, worker_id=1, txn_type='advance', amount=700, date=TODAY,
                                       created_at=now_ist()))
    db.session.commit()
    # And one with something on every screen, for english.py. Last, so that the
    # numbers of the workers above stay what run.py knows them by.
    full_business.make(m, R, db, TODAY, ('9811101511', '9811101512', '9811101513', '9811101514'))

app.config['WTF_CSRF_ENABLED'] = True


class Clock(datetime):
    """The server's clock, moved together with the phone's."""
    ahead = timedelta()

    @staticmethod
    def now(tz=None):
        return datetime.now(tz) + Clock.ahead


timeutil.datetime = Clock


@app.route('/_test/clock/<int:seconds>')
def move(seconds):
    Clock.ahead = timedelta(seconds=seconds)
    reminders._KEPT.clear()
    return timeutil.now_ist().isoformat()


@app.route('/_test/marks')
def marks():
    """Today in the first business: {worker: how many marks}."""
    return dict(db.session.execute(db.text('SELECT worker_id, COUNT(*) FROM attendance_records WHERE account_id = :a '
                                           'AND date = :d GROUP BY worker_id'), {'a': A, 'd': today_ist().isoformat()}).all())


@app.route('/_test/money/<int:after>')
def written(after):
    """What money was written after that number: [[number, worker, kind, sum, day]]"""
    return jsonify([[t.id, t.worker_id, t.txn_type, t.amount, t.date.isoformat()] for t in m.WorkerTransaction.query.execution_options(
        include_all_tenants=True).filter(m.WorkerTransaction.id > after).order_by(m.WorkerTransaction.id)])


@app.route('/_test/mukadam/<name>/<int:amount>')
def by_a_mukadam(name, amount):
    """An advance written by somebody else on another phone, whom no owner was asked by."""
    with app.test_client() as phone:
        worker = m.Worker.query.execution_options(include_all_tenants=True).filter_by(account_id=A, full_name=name).one()
        head = m.User.query.filter_by(username='tola').first()
        if not head:
            theirs = m.Worker.query.execution_options(include_all_tenants=True).filter_by(account_id=A, full_name='Mohan Lal').one()
            head = m.User(username='tola', email='tola@x.test', phone='9811101505', full_name='Mohan Lal', role='worker', account_id=A, worker_id=theirs.id,
                          can_mark_attendance=True, can_record_transactions=True, assigned_worker_ids=str(worker.id))
            head.set_password('namuna12345')
            db.session.add(head)
            db.session.commit()
        app.config['WTF_CSRF_ENABLED'] = False
        try:
            phone.post('/login', data={'username': '9811101505', 'password': 'namuna12345'})
            said = phone.post('/me/team/transaction', data={'worker_id': worker.id, 'txn_type': 'advance', 'amount': amount, 'date': today_ist().isoformat()})
        finally:
            app.config['WTF_CSRF_ENABLED'] = True
    return jsonify(said.status_code)


@app.route('/_test/late/<name>/<int:minutes>')
def came_late(name, minutes):
    """Fined ₹5 for each minute by the rule of before Step 39, and so late on the first of this month."""
    w = m.Worker.query.execution_options(include_all_tenants=True).filter_by(account_id=A, full_name=name).one()
    w.start_time, w.end_time, w.late_policy_enabled, w.late_deduction_type, w.late_deduction_per_day = time(9), time(18), True, 'minute', 5
    first = datetime.combine(today_ist().replace(day=1), time(9))
    db.session.add(m.AttendanceRecord(account_id=A, worker_id=w.id, date=first.date(), status='late', late_minutes=minutes,
                                      check_in_time=first + timedelta(minutes=minutes), check_out_time=first + timedelta(hours=9)))
    db.session.commit()
    return jsonify(w.id)


@app.route('/_test/job/<name>/<int:days>/<int:penalty>')
def late_job(name, days, penalty):
    """A job of ₹20,000 from before its penalty had a limit, so many days past its last day. More than a
    month past, it was called finished too, and nobody wrote on which day. [the worker, the job]"""
    began = today_ist() - timedelta(days=days + 10)
    w = m.Worker(account_id=A, worker_id='TH%d' % days, full_name=name, phone='90000001%02d' % days, department='Civil', position='Mistri', pay_type='project',
                 project_rate=20000, status='active', employee_type='Contract', overtime_enabled=False, join_date=began)
    job = m.Project(account_id=A, name=name + ' ka kaam', start_date=began, deadline=began + timedelta(days=10), penalty_type='fixed', penalty_value=penalty,
                    status='completed' if days > 31 else 'active')
    db.session.add_all([w, job])
    db.session.flush()
    job.closed_on = None
    db.session.add(m.ProjectAssignment(account_id=A, worker_id=w.id, project_id=job.id, start_date=began))
    db.session.commit()
    return jsonify([w.id, job.id])


@app.route('/_test/men/<int:after>')
def men(after):
    """Whoever was added after that number: [[number, name, mobile, rate, days marked]]"""
    everybody = {'include_all_tenants': True}
    return jsonify([[w.id, w.full_name, w.phone, w.pay_rate or 0, m.AttendanceRecord.query.execution_options(**everybody).filter_by(worker_id=w.id).count()]
                    for w in m.Worker.query.execution_options(**everybody).filter(m.Worker.id > after).order_by(m.Worker.id)])


@app.route('/_test/departments/<phone>')
def departments(phone):
    """Of the business of that login: its departments, whether the app's usual names
    are offered as well, and what its workers are in."""
    everybody, of = {'include_all_tenants': True}, m.User.query.filter_by(phone=phone).one().account_id
    company = m.CompanySetting.query.execution_options(**everybody).filter_by(account_id=of).first()
    return jsonify([[d.name for d in m.Department.query.execution_options(**everybody).filter_by(account_id=of, status='active').order_by(m.Department.id)],
                    company and company.usual_departments, [w.department for w in m.Worker.query.execution_options(**everybody).filter_by(account_id=of)]])


@app.after_request
def told(res):
    if res.mimetype == 'text/html':
        print('page', request.path, res.status_code, 'from the app' if in_native_shell() else 'NOT from the app: '
              + request.headers.get('User-Agent', ''), flush=True)
    return res


full_business.months(app, m, TODAY, '9811101511')         # after the routes above: it asks the app
app.run(host='127.0.0.1', port=5000, threaded=True)
