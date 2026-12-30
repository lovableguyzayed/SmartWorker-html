import secrets
from datetime import datetime
from timeutil import now_ist, today_ist
from app import db
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash


class Account(db.Model):
    """A tenant workspace. Every piece of business data belongs to exactly one
    Account. The user who registers owns the account; any staff they invite are
    Users that belong to the same account and share its data. Data is isolated
    between accounts (see tenancy.py)."""
    __tablename__ = 'accounts'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, default='My Workspace')
    # Supabase auth uid (UUID) of the account owner who created it.
    owner_uid = db.Column(db.String(64), nullable=True, index=True)
    status = db.Column(db.String(20), default='active')  # active, suspended
    created_at = db.Column(db.DateTime, default=now_ist)
    #: When a backup last reached somebody's phone. Written by the phone once
    #: the file is saved, not by the server when it is asked for one.
    last_backup_at = db.Column(db.DateTime, nullable=True)


class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    phone = db.Column(db.String(20), nullable=True)
    # Supabase Auth is the identity provider. Passwords live in Supabase, so the
    # local hash is now optional (kept for any legacy/local-only accounts).
    password_hash = db.Column(db.String(256), nullable=True)
    #: An owner's way back in when the password is forgotten: a hash of a code
    #: the app showed once, for writing down on paper. Many owners here have
    #: no email, and without this a forgotten password was the end of it.
    #: Used once and gone. See recover_with_code() in routes.py.
    recovery_hash = db.Column(db.String(256), nullable=True)
    recovery_made_at = db.Column(db.DateTime, nullable=True)
    # Links this app user to its Supabase Auth user (UUID). Unique when set.
    supabase_uid = db.Column(db.String(64), unique=True, nullable=True, index=True)
    # Workspace this user belongs to. Null only for legacy rows pre-migration.
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    full_name = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(20), default='attendance')  # admin, manager, attendance
    # Attendance-user scoping (comma-separated ids). Empty = all sites/projects.
    assigned_site_ids = db.Column(db.Text, nullable=True)
    assigned_project_ids = db.Column(db.Text, nullable=True)
    created_by = db.Column(db.Integer, nullable=True)
    status = db.Column(db.String(20), default='active')  # active, disabled
    profile_image = db.Column(db.Text, nullable=True)  # public URL or static path
    created_at = db.Column(db.DateTime, default=now_ist)

    #: Part of what the sign-in cookie says, and a new one with every change of
    #: password: a phone signed in with the old password is out from that
    #: moment. Changing it used to leave them all in, for thirty days and
    #: more. NULL until the first change, so that nobody was signed out by
    #: this having been written.
    session_key = db.Column(db.String(32), nullable=True)

    #: The logins that were signed out of, the newest first, each by the number
    #: it was given when it began (sign_in in routes.py). Signing out used to
    #: be something the phone did: it threw the cookie away. Android writes that
    #: down half a minute late, and an app closed sooner woke up with the cookie
    #: from before. The next person to open it was the owner.
    ended_logins = db.Column(db.Text, nullable=True)
    ENDED_KEPT = 60

    #: Which login this request came with. Not kept here: it is in the cookie.
    login_no = None

    def end_login(self):
        """This phone's login, for good. The other phones' go on.

        A login from before there were numbers was given one with a "u" (see
        load_user). The cookie without a number may still be what the phone wakes
        up with, so when such a one ends, those without a number, "-", do too."""
        if not self.login_no:
            return
        ended = (self.ended_logins or '').split()
        old = ['-'] if '-' in ended or self.login_no.startswith('u') else []
        others = [no for no in ended if no not in ('-', self.login_no)]
        self.ended_logins = ' '.join(([self.login_no] + others)[:self.ENDED_KEPT] + old)

    def has_ended(self, login_no):
        return (login_no or '-') in (self.ended_logins or '').split()

    def set_password(self, password):
        if self.password_hash:
            self.sign_out_everywhere()
        self.password_hash = generate_password_hash(password)

    def sign_out_everywhere(self):
        self.session_key = secrets.token_hex(8)

    def get_id(self):
        """What the cookie says: who, since which password, by which login."""
        return ('%d.%s.%s' % (self.id, self.session_key or '', self.login_no or '')).rstrip('.')

    def check_password(self, password):
        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, password)

    #: A worker's own login. Links a User to the Worker record it may see;
    #: nothing else in the app is reachable from that role.
    worker_id = db.Column(db.Integer, db.ForeignKey('workers.id'), nullable=True)

    @property
    def is_admin(self):
        return self.role in ('admin', 'manager')

    #: Workers this login may mark attendance for. Comma-separated ids, the
    #: same shape as assigned_site_ids. Granted by an administrator one
    #: person at a time; empty means nobody.
    assigned_worker_ids = db.Column(db.Text, nullable=True)
    #: Powers a worker's login can be given. Both default off: a login that
    #: can only look at its own pay is safe to hand out widely, and that is
    #: the whole point of it.
    can_mark_attendance = db.Column(db.Boolean, nullable=False, default=False)
    can_record_transactions = db.Column(db.Boolean, nullable=False, default=False)

    #: A munshi who may write down a new worker: the name and the mobile, never
    #: the pay (routes.new_man_by_munshi). Empty is no, and is what every login
    #: had until the owner said otherwise in Settings.
    can_add_workers = db.Column(db.Boolean, nullable=True)

    @property
    def worker_id_list(self):
        raw = (self.assigned_worker_ids or '').strip()
        return [int(t) for t in raw.split(',') if t.strip().isdigit()] if raw else []

    @property
    def is_supervisor(self):
        """A worker who also marks the roll for others — a mukadam.

        Not a separate role: the same person, with powers an administrator
        granted. Their own attendance is never theirs to mark; see
        supervisor_team_ids. Nor anybody's once they have left: the login
        stays, for their own account, and went on marking the old team and
        writing advances in their names.
        """
        if not (self.is_worker and self.can_mark_attendance):
            return False
        worker = db.session.get(Worker, self.worker_id) if self.worker_id else None
        return worker is None or worker.status == 'active'

    @property
    def supervisor_team_ids(self):
        """Who this supervisor may mark — never themselves.

        A mukadam marking his own attendance is the fraud this whole design
        exists to prevent, so the exclusion lives here, at the one place
        every caller has to come through, rather than in each view.
        """
        return [wid for wid in self.worker_id_list if wid != self.worker_id] if self.is_supervisor else []

    @property
    def is_worker(self):
        """A labourer looking at their own attendance and pay.

        Deliberately not folded into is_admin's negation: an attendance user
        is also 'not admin' but may see the whole roster for their site,
        whereas a worker may see exactly one record — their own.
        """
        return self.role == 'worker'

    @property
    def site_id_list(self):
        raw = (self.assigned_site_ids or '').strip()
        if not raw:
            return []
        ids = []
        for token in raw.split(','):
            token = token.strip()
            if token.isdigit():
                ids.append(int(token))
        return ids

    @property
    def project_id_list(self):
        raw = (self.assigned_project_ids or '').strip()
        if not raw:
            return []
        ids = []
        for token in raw.split(','):
            token = token.strip()
            if token.isdigit():
                ids.append(int(token))
        return ids

class CompanySetting(db.Model):
    """Singleton row holding company identity shown on PDFs and reports."""
    __tablename__ = 'company_settings'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    name = db.Column(db.String(150), default='SmartWorker')
    address = db.Column(db.Text, nullable=True)
    phone = db.Column(db.String(30), nullable=True)
    email = db.Column(db.String(120), nullable=True)
    website = db.Column(db.String(150), nullable=True)
    gst_number = db.Column(db.String(50), nullable=True)
    registration_number = db.Column(db.String(50), nullable=True)
    logo = db.Column(db.Text, nullable=True)  # static path or data URI

    #: Where money handed over lands in a worker's running account.
    #:
    #:   'month'        against the month it is dated in
    #:   'oldest_first' against the oldest month still owed, spilling forward
    #:
    #: Both are real house rules and they give different answers. A crusher
    #: that owes August and pays ₹20,000 in October is usually clearing
    #: August; a contractor paying a month at a time is not. Defaults to
    #: 'month', which is what the app did before the choice existed.
    dues_allocation = db.Column(db.String(20), default='month')

    #: What a monthly worker's absence costs: 'cut' a day's salary, or 'full'
    #: salary all the same. Empty until the owner has been asked: nobody's
    #: figures move because the app guessed (routes.settings_absence).
    absence_rule = db.Column(db.String(8), nullable=True)
    #: The first day of the first month the answer is for. Months before it
    #: are worked out as they were.
    absence_from = db.Column(db.Date, nullable=True)
    #: Days a month that cost nothing, under 'cut'. They do not add up.
    absence_free_days = db.Column(db.Integer, nullable=True)

    #: How what is handed over for a month comes out in whole rupees: 'nearest',
    #: 'up' or 'down'. 'keep': as it comes. Empty until the owner has been asked,
    #: and until then too it is as it comes (routes.settings_round).
    round_last = db.Column(db.String(8), nullable=True)
    #: The first day of the first month that is worked out so.
    round_from = db.Column(db.Date, nullable=True)

    #: How much of a day the fine for coming late may take: 'day', not more than
    #: that day was worth, or 'keep', the whole fine. Empty until the owner has
    #: been asked, and until then it is as it always was (routes.settings_late_fine).
    fine_stops = db.Column(db.String(8), nullable=True)
    #: The first day of the first month that is worked out so.
    fine_stops_from = db.Column(db.Date, nullable=True)

    #: Are the app's six usual departments on the worker form as well? Empty
    #: until somebody has said so: then they are there while the business has
    #: none of its own, as it always was (routes.usual_shown).
    usual_departments = db.Column(db.Boolean, nullable=True)

    #: The hours most people here work, for the form of a new worker. Empty
    #: until the owner writes them. No worker's pay looks at these: the
    #: worker's own row does, and the owner puts them there (settings_shift).
    shift_start = db.Column(db.Time, nullable=True)
    shift_end = db.Column(db.Time, nullable=True)
    late_free_minutes = db.Column(db.Integer, nullable=True)
    late_fine_type = db.Column(db.String(10), nullable=True)   # minute, hour, day; empty: no fine
    late_fine = db.Column(db.Float, nullable=True)
    overtime_after_minutes = db.Column(db.Integer, nullable=True)
    #: On top of the day's pay for coming in on a closed day; empty: nothing.
    holiday_method = db.Column(db.String(20), nullable=True)   # daily_percent, hourly_percent
    holiday_percent = db.Column(db.Float, nullable=True)
    #: What the workers had before these were last put on them, to put it back.
    #: JSON, by the worker's own number (NSC001), which a restored backup keeps.
    shift_applied = db.Column(db.Text, nullable=True)

    updated_at = db.Column(db.DateTime, default=now_ist, onupdate=now_ist)

class Site(db.Model):
    __tablename__ = 'sites'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    name = db.Column(db.String(150), nullable=False)
    address = db.Column(db.Text, nullable=True)
    contact_person = db.Column(db.String(100), nullable=True)
    contact_phone = db.Column(db.String(30), nullable=True)
    status = db.Column(db.String(20), default='active')  # active, archived
    created_at = db.Column(db.DateTime, default=now_ist)

class Department(db.Model):
    __tablename__ = 'departments'
    # Unique per workspace, not globally — two companies may both run a
    # "Civil" department.
    __table_args__ = (
        db.UniqueConstraint('account_id', 'name', name='uq_department_account_name'),
    )

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    name = db.Column(db.String(100), nullable=False)
    status = db.Column(db.String(20), default='active')  # active, archived
    created_at = db.Column(db.DateTime, default=now_ist)

class Project(db.Model):
    __tablename__ = 'projects'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    site_id = db.Column(db.Integer, db.ForeignKey('sites.id'), nullable=True)
    start_date = db.Column(db.Date, nullable=True)
    end_date = db.Column(db.Date, nullable=True)
    deadline = db.Column(db.Date, nullable=True)
    completion_date = db.Column(db.Date, nullable=True)
    # Delay penalty configuration (applies to project-based workers)
    penalty_type = db.Column(db.String(10), default='none')  # none, fixed, percent
    penalty_value = db.Column(db.Float, default=0.0)  # per delayed day: amount or % of project rate
    #: Cut for the days it has been late, and not more in all than the price of
    #: the job. Empty on a project of before there was such a thing: as it always
    #: was, until the owner has been asked (routes.late_jobs).
    penalty_stops = db.Column(db.Boolean, nullable=True)
    status = db.Column(db.String(20), default='active')  # active, completed, archived
    #: The day it was called finished or put away, for one nobody wrote a completion
    #: date on. Empty again when it goes on, and on one that was closed before.
    closed_on = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=now_ist)

    site = db.relationship('Site', backref='projects')

    @db.validates('status')
    def _close(self, _name, status):
        self.closed_on = (self.closed_on or today_ist()) if status in ('completed', 'archived') else None
        return status

    @property
    def delay_days(self):
        if not self.deadline:
            return 0
        reference = self.completion_date or self.closed_on or today_ist()
        return max((reference - self.deadline).days, 0)

class WorkTask(db.Model):
    __tablename__ = 'work_tasks'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    name = db.Column(db.String(150), nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=True)
    category = db.Column(db.String(100), nullable=True)
    status = db.Column(db.String(20), default='active')  # active, completed, archived
    created_at = db.Column(db.DateTime, default=now_ist)

    project = db.relationship('Project', backref='tasks')

class ProjectAssignment(db.Model):
    __tablename__ = 'project_assignments'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    worker_id = db.Column(db.Integer, db.ForeignKey('workers.id'), nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=True)
    site_id = db.Column(db.Integer, db.ForeignKey('sites.id'), nullable=True)
    task_id = db.Column(db.Integer, db.ForeignKey('work_tasks.id'), nullable=True)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=True)
    status = db.Column(db.String(20), default='active')  # active, completed, transferred
    notes = db.Column(db.Text, nullable=True)
    created_by = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=now_ist)

    project = db.relationship('Project', backref='assignments')
    site = db.relationship('Site', backref='assignments')
    task = db.relationship('WorkTask', backref='assignments')

    def worked_days(self, attendance_query=None):
        end = self.end_date or today_ist()
        return max((end - self.start_date).days + 1, 0)

class WorkerModification(db.Model):
    """Permanent audit log of every employment change (promotion, salary, category, etc.)."""
    __tablename__ = 'worker_modifications'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    worker_id = db.Column(db.Integer, db.ForeignKey('workers.id'), nullable=False)
    mod_type = db.Column(db.String(30), nullable=False)
    # promotion, salary_change, category_change, bonus, incentive, leave_grant, profile_edit, other
    field_name = db.Column(db.String(60), nullable=True)
    old_value = db.Column(db.Text, nullable=True)
    new_value = db.Column(db.Text, nullable=True)
    description = db.Column(db.Text, nullable=True)
    effective_date = db.Column(db.Date, nullable=True)
    created_by = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=now_ist)

class WorkerTerms(db.Model):
    """What a worker was paid by until a day, kept when it was changed.

    The worker row holds what is true now; a row here, what was true up to and
    including ``until``. None for a worker nobody has changed. See terms.py."""
    __tablename__ = 'worker_terms'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    worker_id = db.Column(db.Integer, db.ForeignKey('workers.id'), nullable=False, index=True)
    until = db.Column(db.Date, nullable=False)
    terms = db.Column(db.Text, nullable=False)          # JSON, the fields in terms.FIELDS
    created_by = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=now_ist)


class LeaveAdjustment(db.Model):
    """Manual HR/Admin credit or debit of a worker's accumulated leave balance."""
    __tablename__ = 'leave_adjustments'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    worker_id = db.Column(db.Integer, db.ForeignKey('workers.id'), nullable=False)
    days = db.Column(db.Float, nullable=False)  # positive = credit, negative = debit
    reason = db.Column(db.Text, nullable=True)
    effective_date = db.Column(db.Date, nullable=True)  # when the adjustment applies; None = from creation date
    created_by = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=now_ist)

TRANSACTION_EARNING_TYPES = ('bonus', 'extra_payment', 'incentive', 'refreshment')
TRANSACTION_DEDUCTION_TYPES = ('advance', 'loan', 'cash_advance', 'recovery', 'deduction')
#: Wages handed over. A third kind, because it is neither of the other two.
#: An advance is money taken before it is earned, so the month it belongs to
#: is short by that much and the payslip rightly deducts it. Wages paid are
#: the month's own money arriving, which does not change what the month was
#: worth — it changes what is still owed. Settling a month used to have to be
#: entered as an "advance", which came out right to the rupee and printed the
#: wrong word on the payslip.
TRANSACTION_SETTLEMENT_TYPES = ('wage_payment',)


def payment_state_for(settled, due):
    """'paid', 'partial', 'pending' or 'drawn' for one month's figures.

    One rule with two callers: PayrollRecord.payment_state asks it about
    the row's own stored settlement, and the payroll screen asks it with
    wage payments recorded on the account added in. Two rules for one badge
    is the bug this app has already been bitten by, so there is only one.

    The half-rupee tolerance is there because net_pay is a float: 23000.0
    settled against 22999.999999 should read Paid.
    """
    settled = round(float(settled or 0), 2)
    due = round(float(due or 0), 2)
    # Below zero, not merely at it: what the work was worth has already
    # been drawn as advances. Calling that "pending" told an employer a
    # wage was still waiting to be handed over, and calling it "paid"
    # would say money changed hands that never did. What is left over is
    # a debt, and the running account is where a debt belongs — not on
    # a wage badge.
    #
    # A month of exactly zero is a different thing: nobody worked and
    # nobody drew anything. It keeps the plain reading it always had.
    if due < -0.005:
        return 'drawn'
    if settled <= 0.005:
        return 'pending'
    if settled + 0.005 >= due:
        return 'paid'
    return 'partial'

#: How the money was handed over. Empty on every row written before this
#: existed, so nothing may assume it is set.
PAYMENT_MODES = ('cash', 'upi', 'bank', 'cheque')

class WorkerTransaction(db.Model):
    __tablename__ = 'worker_transactions'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    worker_id = db.Column(db.Integer, db.ForeignKey('workers.id'), nullable=False)
    txn_type = db.Column(db.String(30), nullable=False)
    # advance, loan, cash_advance, recovery, deduction, bonus, extra_payment,
    # incentive, refreshment, wage_payment
    amount = db.Column(db.Float, nullable=False)
    date = db.Column(db.Date, nullable=False)
    description = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), default='active')  # active, cancelled
    created_by = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=now_ist)
    updated_at = db.Column(db.DateTime, default=now_ist, onupdate=now_ist)

    #: cash / upi / bank / cheque, and the UTR or cheque number. The app knew
    #: to the rupee what had been handed over and nothing about how, so a row
    #: could not be matched against a bank statement.
    payment_mode = db.Column(db.String(20), nullable=True)
    reference_no = db.Column(db.String(60), nullable=True)

    #: The worker's own confirmation that the money reached them. Until this
    #: is stamped the row is one person's word; the employer wrote it and the
    #: worker has not agreed to it.
    acknowledged_at = db.Column(db.DateTime, nullable=True)
    acknowledged_by = db.Column(db.Integer, nullable=True)

    worker = db.relationship('Worker', backref='transactions')

    @property
    def is_earning(self):
        return self.txn_type in TRANSACTION_EARNING_TYPES

    @property
    def is_deduction(self):
        """Money taken against wages not yet paid.

        Not the same as "not an earning": a wage payment is money out and
        still not a deduction, and anything summing deductions has to ask
        this rather than negate is_earning.
        """
        return self.txn_type in TRANSACTION_DEDUCTION_TYPES

    @property
    def is_settlement(self):
        return self.txn_type in TRANSACTION_SETTLEMENT_TYPES

    @property
    def is_acknowledged(self):
        return self.acknowledged_at is not None

class SentOnce(db.Model):
    """The numbers of entries already written, so none is written twice.

    A phone that loses the signal after the server has saved a payment never
    hears that it was saved, and sends it again. Each entry therefore carries
    a number the phone made up for it, the same on every attempt. The row here
    is written in the same transaction as the entry itself: both exist or
    neither does. See _write_only_once() in routes.py.
    """
    __tablename__ = 'sent_once'
    __table_args__ = (
        db.UniqueConstraint('account_id', 'ref', name='uq_sent_once_account_ref'),
    )

    id = db.Column(db.Integer, primary_key=True)
    # Not foreign keys: these rows must never stand in the way of anything.
    account_id = db.Column(db.Integer, nullable=False)
    ref = db.Column(db.String(64), nullable=False)
    path = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=now_ist, index=True)

class Notification(db.Model):
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, nullable=True)
    category = db.Column(db.String(30), default='attendance')  # attendance, system, sync
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=now_ist)

class Worker(db.Model):
    __tablename__ = 'workers'
    # Employee IDs are generated per workspace (CI001, CI002…), so they can
    # only be unique within one. A global constraint made the second workspace
    # to add a worker in a given department fail with an IntegrityError.
    __table_args__ = (
        db.UniqueConstraint('account_id', 'worker_id', name='uq_worker_account_worker_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    worker_id = db.Column(db.String(20), nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    email = db.Column(db.String(120), nullable=True)
    address = db.Column(db.Text, nullable=True)
    position = db.Column(db.String(100), nullable=False)
    department = db.Column(db.String(50), nullable=False)
    employee_type = db.Column(db.String(30), nullable=False)  # Daily Wage, Full Time, etc.
    join_date = db.Column(db.Date, nullable=False)

    #: The day this app starts counting his money, and what was already owed
    #: on that day: more than nothing if the employer owed him, less if he had
    #: taken more than he had earned. Both empty means "from the joining date,
    #: owing nothing", which is how every account worked before these existed.
    #: Without them, a man who joined years before the app did was shown years
    #: of wages as unpaid on the day he was added.
    account_from = db.Column(db.Date, nullable=True)
    opening_balance = db.Column(db.Float, nullable=True)

    # Payment settings
    pay_type = db.Column(db.String(20), nullable=False)  # daily, monthly, hourly, project
    daily_rate = db.Column(db.Float, nullable=True)
    monthly_salary = db.Column(db.Float, nullable=True)
    hourly_rate = db.Column(db.Float, nullable=True)
    project_rate = db.Column(db.Float, nullable=True)

    # Working hours (for daily workers)
    start_time = db.Column(db.Time, nullable=True)
    end_time = db.Column(db.Time, nullable=True)
    break_duration = db.Column(db.Integer, default=60)  # minutes

    # Overtime settings
    overtime_enabled = db.Column(db.Boolean, default=True)
    overtime_rate = db.Column(db.Float, nullable=True)
    overtime_type = db.Column(db.String(10), default='hour')  # hour, minute
    #: Staying on this long after the shift is not overtime; longer, all of it
    #: is, from the end of the shift. Empty on workers from before December
    #: 2026: every minute over the hours of the shift is, as it was.
    overtime_after_minutes = db.Column(db.Integer, nullable=True)

    # Late policy settings
    late_policy_enabled = db.Column(db.Boolean, default=False)
    late_deduction_per_day = db.Column(db.Float, nullable=True)
    late_deduction_type = db.Column(db.String(10), default='day')  # day, hour, minute
    late_grace_minutes = db.Column(db.Integer, default=10)
    #: So many minutes late, or early to go, cost nothing; after them the time
    #: is counted from the start of the shift, and one thing cuts and not two:
    #: the fine if there is one, the hours if there is none. Empty on every
    #: worker from before December 2026: his pay is worked out as it was, a
    #: cut for the first minute and the fine on top, until the owner says.
    late_free_minutes = db.Column(db.Integer, nullable=True)

    # Daily wage absence policy
    no_work_no_pay = db.Column(db.Boolean, default=True)
    half_day_rate = db.Column(db.Float, nullable=True)
    half_day_grace_minutes = db.Column(db.Integer, default=20)

    # Monthly worker rate derivation helpers
    #: Shift counting, not salary pricing. The salary basis is the salary
    #: policy's `basis_days` — a monthly salary is divided by 30 whatever the
    #: length of the month — and this field is no longer read as that basis.
    #: It defaulted to 26 and silently priced every monthly worker's day at
    #: salary/26.
    monthly_working_days = db.Column(db.Integer, default=30)
    standard_working_hours = db.Column(db.Integer, default=8)

    # Closure day payment settings
    closure_extra_pay_enabled = db.Column(db.Boolean, default=False)
    closure_calculation_method = db.Column(db.String(20), default='daily_percent')
    closure_extra_percentage = db.Column(db.Float, default=0.0)
    #: The percentage on hours worked goes by an hour of his own shift. Empty
    #: on settings from before December 2026: by the standard hours a day
    #: above, eight, whatever the shift was, until the owner writes it anew.
    closure_by_shift = db.Column(db.Boolean, nullable=True)

    # Leave policy (for salaried employees)
    allowed_leaves_per_month = db.Column(db.Integer, default=2)
    leave_deduction_per_day = db.Column(db.Float, nullable=True)
    leave_policy_enabled = db.Column(db.Boolean, default=True)

    # Status and metadata
    status = db.Column(db.String(20), default='active')  # active, inactive
    profile_image = db.Column(db.Text, nullable=True)
    qr_code = db.Column(db.Text, nullable=True)

    # --- how this worker actually gets paid --------------------------------
    # Held so a payment can be made and recorded against the figure the app
    # computes. Nothing here is used in any calculation.
    bank_account_name = db.Column(db.String(120), nullable=True)
    bank_account_number = db.Column(db.String(34), nullable=True)
    bank_ifsc = db.Column(db.String(11), nullable=True)
    upi_id = db.Column(db.String(100), nullable=True)
    aadhaar_number = db.Column(db.String(12), nullable=True)
    pan_number = db.Column(db.String(10), nullable=True)
    created_at = db.Column(db.DateTime, default=now_ist)
    updated_at = db.Column(db.DateTime, default=now_ist, onupdate=now_ist)

    # Relationships
    attendance_records = db.relationship('AttendanceRecord', backref='worker', lazy=True)
    assignments = db.relationship('ProjectAssignment', backref='worker', lazy=True,
                                  order_by='ProjectAssignment.start_date.desc()')
    modifications = db.relationship('WorkerModification', backref='worker', lazy=True,
                                    order_by='WorkerModification.created_at.desc()')
    leave_adjustments = db.relationship('LeaveAdjustment', backref='worker', lazy=True,
                                        order_by='LeaveAdjustment.created_at.desc()')

    #: Which rate column actually pays this worker, per pay_type.
    PAY_RATE_FIELD = {
        'daily': 'daily_rate',
        'monthly': 'monthly_salary',
        'hourly': 'hourly_rate',
        'project': 'project_rate',
    }

    #: The last day he worked here, or None while he does. Nothing is earned
    #: after it: a monthly salary went on being added every month to the
    #: account of a man who had gone.
    left_on = db.Column(db.Date, nullable=True)

    @property
    def salary_still_runs(self):
        """Marked as left, with no last day: his salary has nowhere to stop."""
        return self.status != 'active' and self.pay_type == 'monthly' and not self.left_on

    @property
    def pay_start(self):
        """The first day whose work this app pays for."""
        if self.account_from and self.join_date:
            return max(self.account_from, self.join_date)
        return self.join_date

    @property
    def masked_aadhaar(self):
        """The last four digits, written in the shape of the card.

        Only the last four are kept. A full Aadhaar number is not needed
        to pay a man — a bank account and IFSC, or a UPI id, is what moves
        the money — and it was being held only to recognise which card he
        showed at the gate. Four digits do that. Twelve, if they ever got
        out, are somebody's identity.

        A row saved before that changed may still hold all twelve, which
        is why this does not assume a length: it is not this application's
        place to quietly rewrite data an employer put in. Either way, only
        four are ever shown, and none are printed on a payslip.
        """
        value = ''.join(ch for ch in (self.aadhaar_number or '')
                        if ch.isdigit())
        if len(value) not in (4, 12):
            return None
        return 'XXXX XXXX ' + value[-4:]

    @property
    def has_payment_details(self):
        """True once there is some way to actually send this worker money."""
        return bool((self.bank_account_number and self.bank_ifsc) or self.upi_id)

    @property
    def pay_rate(self):
        """The rate this worker is paid at, whatever their pay type."""
        field = self.PAY_RATE_FIELD.get(self.pay_type)
        return getattr(self, field, None) if field else None

    @property
    def has_pay_rate(self):
        """False for a worker nobody has given a rate yet.

        An empty rate field is stored as 0.0 rather than rejected — an
        employer may well add someone before the rate is agreed. But a
        worker in that state earns ₹0 every month, so everywhere that shows
        money needs to be able to say so out loud.
        """
        rate = self.pay_rate
        return rate is not None and rate > 0

    @property
    def current_assignment(self):
        for assignment in self.assignments:
            if assignment.status == 'active':
                return assignment
        return None

    @property
    def current_site(self):
        assignment = self.current_assignment
        return assignment.site if assignment else None

    @property
    def current_project(self):
        assignment = self.current_assignment
        return assignment.project if assignment else None

class AttendanceRecord(db.Model):
    __tablename__ = 'attendance_records'
    __table_args__ = (
        db.UniqueConstraint('worker_id', 'date', name='uq_attendance_worker_date'),
    )

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    worker_id = db.Column(db.Integer, db.ForeignKey('workers.id'), nullable=False)
    date = db.Column(db.Date, nullable=False)
    check_in_time = db.Column(db.DateTime, nullable=True)
    check_out_time = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(20), nullable=False)  # present, absent, late, leave
    overtime_minutes = db.Column(db.Integer, default=0)
    late_minutes = db.Column(db.Integer, default=0)
    leave_type = db.Column(db.String(30), nullable=True)  # casual, sick, paid, unpaid, other
    shift = db.Column(db.String(30), nullable=True)
    site_id = db.Column(db.Integer, nullable=True)
    marked_by = db.Column(db.Integer, nullable=True)  # user id who marked it
    marked_via = db.Column(db.String(15), default='manual')  # manual, qr, worker_id, bulk
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=now_ist)

    #: In leave_type, on a day that is not leave: somebody said "half a day".
    #: Worked out from the hours alone it was lost on a worker with no shift
    #: written, who was paid the whole day, and on every monthly one.
    HALF = 'half'

    @property
    def is_half_day(self):
        return self.leave_type == self.HALF and self.status in ('present', 'late')

    @property
    def day_name(self):
        """The day in a word, for a screen to translate."""
        return 'Half Day' if self.is_half_day else (self.status or '').capitalize()

    @property
    def worked_minutes(self):
        if not self.check_in_time or not self.check_out_time:
            return 0
        if self.check_out_time <= self.check_in_time:
            return 0
        return int((self.check_out_time - self.check_in_time).total_seconds() // 60)

class ClosureDay(db.Model):
    __tablename__ = 'closure_days'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    date = db.Column(db.Date, nullable=False)
    reason = db.Column(db.String(200), nullable=False)
    type = db.Column(db.String(20), nullable=False)  # holiday, site, project, emergency, maintenance
    scope = db.Column(db.String(20), default='company')  # company, site, project
    site_id = db.Column(db.Integer, db.ForeignKey('sites.id'), nullable=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=True)
    allow_attendance = db.Column(db.Boolean, nullable=False, default=True)
    # The office works half the day and shuts. Attendance stays open, a
    # monthly salary is not cut for that day whether the person came or
    # not, and a daily-wage worker who came is paid the full day.
    half_day = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=now_ist)

    site = db.relationship('Site', backref='closures')
    project = db.relationship('Project', backref='closures')

class PayrollRecord(db.Model):
    __tablename__ = 'payroll_records'
    __table_args__ = (
        db.UniqueConstraint('worker_id', 'year', 'month', name='uq_payroll_worker_month'),
    )

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    worker_id = db.Column(db.Integer, db.ForeignKey('workers.id'), nullable=False)
    month = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    total_days = db.Column(db.Integer, nullable=False)
    present_days = db.Column(db.Integer, nullable=False)
    overtime_hours = db.Column(db.Float, default=0)
    gross_pay = db.Column(db.Float, nullable=False)
    deductions = db.Column(db.Float, default=0)
    net_pay = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(20), default='pending')  # pending, partial, paid
    created_at = db.Column(db.DateTime, default=now_ist)

    #: How much of this month has actually been handed over. Status used to be
    #: the only answer and it has two values, so a month was either settled in
    #: full or not at all — there was nowhere to say that ₹10,000 of a ₹23,000
    #: September had been paid, which on a site is the normal case.
    #:
    #: NULL on every row written before this column existed. Read it through
    #: settled_amount, never directly.
    paid_amount = db.Column(db.Float, nullable=True)

    #: How much of paid_amount was already on the worker's account as wage
    #: payments when the month was marked paid. paid_amount stays the whole
    #: sum the man received, because that is what freezes the month and what
    #: his payslip prints; this says which part of it the account must not
    #: count a second time. NULL on a month marked before this column existed:
    #: nobody was asked then, and its figures stay as they were until the
    #: owner has looked at it (/payroll/twice).
    paid_on_account = db.Column(db.Float, nullable=True)

    #: Frozen copy of the salary breakdown and the policy that produced it,
    #: written when the row is finalised. Payroll used to be recomputed live
    #: from current settings every time it was displayed, so changing a rule
    #: silently rewrote months that had already been paid. Once this is set,
    #: the stored figures are shown instead of recalculating.
    breakdown_json = db.Column(db.Text, nullable=True)
    policy_json = db.Column(db.Text, nullable=True)
    finalized_at = db.Column(db.DateTime, nullable=True)

    worker = db.relationship('Worker', backref='payroll_records')

    @property
    def settled_amount(self):
        """What has been handed over for this month, in rupees.

        A row from before paid_amount existed carries the answer only in its
        status, so a legacy 'paid' month means its whole net_pay was handed
        over. Without this fallback, every month settled before the upgrade
        would reopen as unpaid and the outstanding total would jump.

        Never negative. A month where the advances already drawn exceed
        what the work was worth has a negative net, and "mark this month
        paid" used to write that negative straight into paid_amount —
        which the running account then read as money handed over, so
        ``closing = opening + earned - drawn - settled`` ADDED the
        shortfall back and the debt disappeared. A man who had drawn
        ₹12,000 against an ₹8,000 month owed ₹4,000, and one tap made it
        ₹0. Clamped here as well as refused at the route, so a row already
        written that way cannot go on corrupting the account.
        """
        if self.paid_amount is not None:
            return max(0.0, round(float(self.paid_amount), 2))
        if self.status == 'paid':
            return max(0.0, round(float(self.net_pay or 0), 2))
        return 0.0

    @property
    def own_settled(self):
        """The part of settled_amount that is written nowhere else, which is
        the part the running account adds."""
        return max(0.0, round(self.settled_amount - float(self.paid_on_account or 0), 2))

    @property
    def payment_state(self):
        """'paid', 'partial' or 'pending', worked out from the money.

        Derived rather than stored so the badge cannot disagree with the
        figures beside it. This reads the row's OWN settled figure; the
        payroll screen asks payment_state_for() with wage payments added,
        for the reason written there.
        """
        return payment_state_for(self.settled_amount, self.net_pay)


class SalaryPolicy(db.Model):
    """How a fixed monthly salary turns into a payable amount.

    One row per account is the company-wide default (worker_id NULL); a row
    with a worker_id overrides it for that worker only. Resolution is
    worker row -> company row -> salary.DEFAULT_POLICY, so an employer can
    set a house rule once and depart from it for individuals.

    The columns mirror salary.POLICY_FIELDS exactly; the engine reads this
    object through salary.normalise_policy, so an unexpected value degrades
    to the default rather than failing a pay run.
    """
    __tablename__ = 'salary_policies'
    __table_args__ = (
        db.UniqueConstraint('account_id', 'worker_id', name='uq_salary_policy_scope'),
    )

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    #: NULL = the company-wide default for this account
    worker_id = db.Column(db.Integer, db.ForeignKey('workers.id'), nullable=True, index=True)

    salary_basis = db.Column(db.String(12), default='fixed')        # fixed | calendar
    basis_days = db.Column(db.Integer, default=30)
    rounding = db.Column(db.String(10), default='nearest')          # none|nearest|up|down
    #: WHERE that rounding lands: 'rate' rounds the daily rate and then
    #: multiplies, 'total' multiplies the exact rate and rounds the month's
    #: figure once. See salary.ROUNDING_STAGE. 'rate' is what the engine did
    #: before this column existed.
    rounding_stage = db.Column(db.String(8), default='rate')        # rate | total
    joining_mode = db.Column(db.String(12), default='calendar')     # calendar | attendance
    paid_leave_enabled = db.Column(db.Boolean, default=True)
    monthly_leave_allowance = db.Column(db.Float, default=0.0)
    leave_carry_forward = db.Column(db.Boolean, default=False)
    absence_deduction_enabled = db.Column(db.Boolean, default=False)
    calculation_method = db.Column(db.String(28), default='salary_minus_deductions')
    #: What a day with no attendance row at all is worth: 'paid' or
    #: 'absent'. See salary.UNMARKED_DAYS. Defaults to 'paid', which is what
    #: the app did before this column existed, so no account's figures move
    #: until an employer chooses otherwise.
    unmarked_days = db.Column(db.String(8), default='paid')

    created_at = db.Column(db.DateTime, default=now_ist)
    updated_at = db.Column(db.DateTime, default=now_ist, onupdate=now_ist)
    updated_by = db.Column(db.Integer, nullable=True)

    worker = db.relationship('Worker', backref='salary_policy_rows')


class StatutoryDeduction(db.Model):
    """A percentage taken off a wage by law — ESI, EPF, a welfare cess.

    There was nothing of the kind in this application, and for an Indian
    employer that is the first thing an accountant asks for. ESI applies
    at ten or more employees, EPF at twenty, and both are a percentage of
    wages with a figure attached that behaves in one of two different
    ways:

      ceiling_mode 'eligibility'  ESI. Wages up to ₹21,000 a month are
                                  covered; above that the man is out of
                                  the scheme and nothing is deducted at
                                  all.
      ceiling_mode 'cap'          EPF. 12% of wages, but only of the
                                  first ₹15,000 — ₹1,800 whatever he
                                  earns above it.

    Getting those two the same way round is the whole difficulty, and
    deducting ESI from somebody earning ₹30,000 — or capping it instead of
    exempting him — is a real amount of somebody's money.

    One row per deduction per account. The rates are not hardcoded
    anywhere: they change by notification, and an employer who is not
    registered should be able to turn the whole thing off, which is the
    default.
    """
    __tablename__ = 'statutory_deductions'

    CEILING_MODES = ('eligibility', 'cap', 'none')

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'),
                           nullable=True, index=True)
    #: What the payslip calls it: 'ESI', 'EPF', 'Labour welfare fund'.
    name = db.Column(db.String(40), nullable=False)
    #: The worker's own share, as a percentage of the wage.
    percent = db.Column(db.Float, nullable=False, default=0.0)
    #: The employer's share. Not deducted from the worker — recorded so the
    #: employer knows the cost and the payslip can be honest about it.
    employer_percent = db.Column(db.Float, nullable=False, default=0.0)
    ceiling = db.Column(db.Float, nullable=True)
    ceiling_mode = db.Column(db.String(12), default='none')
    enabled = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=now_ist)

    def applies_to(self, wage):
        """Whether this deduction touches a wage of this size at all."""
        if not self.enabled or not self.percent:
            return False
        if self.ceiling_mode == 'eligibility' and self.ceiling:
            return float(wage) <= float(self.ceiling) + 0.005
        return True

    def base_for(self, wage):
        """The part of the wage the percentage is taken of."""
        wage = float(wage or 0)
        if self.ceiling_mode == 'cap' and self.ceiling:
            return min(wage, float(self.ceiling))
        return wage


class MinimumWage(db.Model):
    """The floor the law puts under a wage, in the employer's own words.

    Minimum wages in India are notified by the state government, by skill
    category, and they move twice a year with the variable dearness
    allowance. Uttarakhand's unskilled daily rate is not a figure this
    application can know, and it certainly cannot know which category a
    man at a stone crusher falls into.

    So the figure is the employer's to enter, against the position names
    he already uses on his own workers, and a blank one checks nothing.
    The hours a day stands for is his too: eight is the statutory norm,
    but a crusher that runs a ten-hour shift should be able to say so
    rather than be measured against somebody else's day.

    One floor per category per account. An empty category is the floor
    for everybody, and a floor named for his own position beats it.
    """
    __tablename__ = 'minimum_wages'

    #: What an hourly rate is multiplied by to reach a day, when the
    #: employer has not said otherwise. The statutory working day.
    DEFAULT_HOURS_PER_DAY = 8.0

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'),
                           nullable=True, index=True)
    #: Matched against the worker's position, ignoring case and spacing.
    #: Empty means every worker.
    category = db.Column(db.String(60), nullable=False, default='')
    #: Either may be left blank, and a blank one is simply not checked.
    daily_amount = db.Column(db.Float, nullable=True)
    monthly_amount = db.Column(db.Float, nullable=True)
    hours_per_day = db.Column(db.Float, nullable=True)
    created_at = db.Column(db.DateTime, default=now_ist)

    @staticmethod
    def normalize_category(text):
        """'  Senior  Operator ' and 'senior operator' are one category."""
        return ' '.join((text or '').split()).lower()

    @property
    def hours(self):
        return float(self.hours_per_day or self.DEFAULT_HOURS_PER_DAY)

    def floor_for(self, worker):
        """The floor this man's wage is measured against, and what it is.

        Returns (floor, wage, what the comparison took a day to be), or
        None when this floor says nothing about a man paid his way.
        """
        pay_type = (worker.pay_type or '').strip()
        if pay_type == 'monthly':
            if not self.monthly_amount:
                return None
            return (float(self.monthly_amount),
                    float(worker.monthly_salary or 0), None)
        if not self.daily_amount:
            return None
        if pay_type == 'daily':
            return (float(self.daily_amount),
                    float(worker.daily_rate or 0), None)
        if pay_type == 'hourly':
            return (float(self.daily_amount),
                    float(worker.hourly_rate or 0) * self.hours, self.hours)
        # Piece rate. A project figure is not a wage for a day or a month,
        # so there is nothing here to compare and no warning to give.
        return None


class SalaryPolicyAudit(db.Model):
    """Who changed which salary rule, when, and what it was before.

    Salary policy decides what people are paid, so a change to it needs the
    same traceability as a change to a worker's rate.
    """
    __tablename__ = 'salary_policy_audits'

    id = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.Integer, db.ForeignKey('accounts.id'), nullable=True, index=True)
    worker_id = db.Column(db.Integer, nullable=True)   # NULL = company-wide policy
    field = db.Column(db.String(40), nullable=False)
    old_value = db.Column(db.String(60), nullable=True)
    new_value = db.Column(db.String(60), nullable=True)
    changed_by = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=now_ist)


class TooLong(ValueError):
    """Text longer than the column it was meant for."""

    def __init__(self, field, limit):
        super().__init__('%s is longer than %d' % (field, limit))
        self.field, self.limit = field, limit


@db.event.listens_for(db.Model, 'before_insert', propagate=True)
@db.event.listens_for(db.Model, 'before_update', propagate=True)
def _fits_its_column(mapper, connection, row):
    """SQLite, which development runs on, keeps any length in a column of
    thirty. Postgres, which is live, refuses the row and with it everything
    that was on the form. Asked here, so that both say the same."""
    for column in mapper.columns:
        limit = getattr(column.type, 'length', None)
        value = getattr(row, mapper.get_property_by_column(column).key, None) if limit else None
        if isinstance(value, str) and len(value) > limit:
            raise TooLong(column.name, limit)
