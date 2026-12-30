import os
import qrcode
import io
import base64
import csv
import hashlib
import hmac
import json
import logging
import re
import secrets
import tempfile
import time
import unicodedata
import calendar as _cal
from collections import Counter, namedtuple
from datetime import datetime, date, timedelta
from decimal import Decimal
from functools import wraps
from types import SimpleNamespace
from urllib.parse import urlparse
from flask import render_template, request, redirect, url_for, flash, session, jsonify, make_response, g, get_flashed_messages, has_app_context, abort
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from sqlalchemy import func, or_
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import selectinload, joinedload
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from PIL import Image as PILImage, ImageOps as PILImageOps
from flask_wtf.csrf import CSRFError, generate_csrf

from app import app, db, csrf, GIT_COMMIT
from timeutil import IST, now_ist, today_ist, ISTDate
import sms
import storage
import supabase_auth
import authguard
import tenancy
import salary
import terms
import i18n
import money
import excel
import ledger
import backup
import database_home
import restore
import account_delete
from models import (
    Account, User, Worker, AttendanceRecord, ClosureDay, PayrollRecord,
    CompanySetting, Department, Site, Project, WorkTask, ProjectAssignment,
    WorkerModification, WorkerTerms, LeaveAdjustment, WorkerTransaction, Notification,
    SalaryPolicy, SalaryPolicyAudit, StatutoryDeduction, MinimumWage,
    TRANSACTION_EARNING_TYPES, TRANSACTION_DEDUCTION_TYPES,
    TRANSACTION_SETTLEMENT_TYPES, PAYMENT_MODES, payment_state_for,
    SentOnce, TooLong,
)

# Initialize Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please log in to access this page.'


@app.before_request
def _pin_tenant_account():
    # Pin the current request to the logged-in user's workspace so every
    # tenant query/insert is automatically isolated (see tenancy.py).
    tenancy.set_request_account()


def _provision_from_supabase(supa_user, full_name=None, phone=None,
                             make_account=False, account_name=None):
    """Find or create the local User row backing a Supabase auth user.

    Idempotent. A brand-new user (or a legacy/local user with the same email)
    becomes the owner/admin of a workspace Account; that is also how the
    designated admin 'claims' the migrated legacy data on first Supabase login.
    """
    uid = supa_user.get('id')
    email = (supa_user.get('email') or '').lower()

    user = User.query.filter_by(supabase_uid=uid).first()
    if not user and email:
        user = User.query.filter_by(email=email).first()

    def _new_account():
        acc = Account(name=account_name or full_name or (email.split('@')[0] if email else 'My Workspace'),
                      owner_uid=uid)
        db.session.add(acc)
        db.session.flush()
        return acc

    if user:
        # Link the local row to Supabase and ensure it has a workspace.
        user.supabase_uid = uid
        if user.account_id is None:
            user.account_id = _new_account().id
        db.session.commit()
        return user

    # Brand-new: create the workspace + its owner/admin user.
    acc = _new_account()
    user = User(
        username=generate_unique_username(full_name, email),
        email=email,
        phone=phone,
        full_name=full_name or (email or 'User'),
        role='admin',
        supabase_uid=uid,
        account_id=acc.id,
        status='active',
    )
    db.session.add(user)
    db.session.commit()
    return user

ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
WORKER_IMAGE_UPLOAD_DIR = os.path.join(app.static_folder, 'uploads', 'workers')
# The code itself is never kept here, only a keyed hash of it: the session is
# a signed cookie the user can read. See authguard.py.
REGISTER_OTP_SESSION_KEYS = (
    'register_otp_hash',
    'register_otp_nonce',
    'register_otp_mobile',
    'register_otp_expires_at',
    'register_otp_sent_at',
    'register_otp_verified',
    'register_otp',            # the old plaintext key, cleared on sight
)
LOGIN_OTP_SESSION_KEYS = (
    'login_otp_hash',
    'login_otp_nonce',
    'login_otp_mobile',
    'login_otp_expires_at',
    'login_otp_sent_at',
    'login_otp_user_id',
    'login_otp',               # the old plaintext key, cleared on sight
)


def allowed_image_file(filename):
    if not filename or '.' not in filename:
        return False
    extension = filename.rsplit('.', 1)[1].lower()
    return extension in ALLOWED_IMAGE_EXTENSIONS

def _compress_image(file_storage, max_px=640, quality=80, preserve_alpha=False):
    """Resize + recompress an uploaded image before storing it.

    - Fixes phone-camera EXIF rotation (photos otherwise appear sideways).
    - Shrinks multi-megabyte camera photos to a web-sized JPEG/PNG so pages
      load fast and Supabase uploads don't time out.
    Returns (bytes, mimetype, extension), or raises ValueError with what to say
    when it is no picture.
    """
    try:
        data = file_storage.read()
        img = PILImage.open(io.BytesIO(data))
        img = PILImageOps.exif_transpose(img)  # honor camera orientation
        has_alpha = img.mode in ('RGBA', 'LA', 'PA') or (
            img.mode == 'P' and 'transparency' in img.info
        )
        if preserve_alpha and has_alpha:
            img = img.convert('RGBA')
            if max(img.size) > max_px:
                img.thumbnail((max_px, max_px), PILImage.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format='PNG', optimize=True)
            return buf.getvalue(), 'image/png', 'png'
        img = img.convert('RGB')
        if max(img.size) > max_px:
            img.thumbnail((max_px, max_px), PILImage.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format='JPEG', quality=quality, optimize=True)
        return buf.getvalue(), 'image/jpeg', 'jpg'
    except Exception:
        # Kept as it came, it was a broken picture on every screen from then on.
        raise ValueError('That file is not a picture the app can open. Choose another one.')


def save_worker_profile_image(file_storage, worker_id):
    filename = secure_filename(file_storage.filename or '')
    if not allowed_image_file(filename):
        raise ValueError('Please upload a valid image (JPG, JPEG, PNG, GIF, or WEBP).')

    image_data, image_mime, image_ext = _compress_image(file_storage, max_px=640)
    unique_filename = f"{worker_id}_{now_ist().strftime('%Y%m%d%H%M%S%f')}.{image_ext}"

    # Supabase Storage when configured (persists across Render deploys);
    # local static/uploads fallback otherwise. A storage/network failure is
    # surfaced as a friendly ValueError instead of a 500 crash.
    if storage.storage_enabled():
        try:
            return storage.upload_image(f'acc{current_user.account_id}/workers/{unique_filename}', image_data, image_mime)
        except Exception as exc:
            app.logger.warning('Supabase image upload failed: %s', exc)
            raise ValueError('Could not upload the image right now. Please try again.')

    os.makedirs(WORKER_IMAGE_UPLOAD_DIR, exist_ok=True)
    destination = os.path.join(WORKER_IMAGE_UPLOAD_DIR, unique_filename)
    with open(destination, 'wb') as fh:
        fh.write(image_data)
    return url_for('static', filename=f'uploads/workers/{unique_filename}')

def parse_float(value, default=0.0):
    if value is None or value == '':
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    # "nan" and "1e999" are numbers to Python, and not above or below anything:
    # one advance of "nan" passed every check, and from then on the payroll
    # and the transactions of the whole business did not open.
    return number if abs(number) < 1e12 else default

def parse_int(value, default=0):
    if value is None or value == '':
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    # No row, day or minute is numbered past what the database can hold.
    return number if abs(number) <= BIGGEST_INT else default


BIGGEST_INT = 2 ** 31 - 1

# Column widths from models.Worker. SQLite ignores VARCHAR limits, but the
# production database is Postgres, which rejects an over-long value outright —
# so a 300-character name saves fine in dev and 500s in production. Trim to the
# column width at the boundary instead.
WORKER_TEXT_LIMITS = {
    'full_name': 100, 'phone': 20, 'email': 120,
    'position': 100, 'department': 50, 'employee_type': 30,
}

# A pay rate above this is certainly a typo (a mis-keyed extra digit), and a
# negative one would produce negative payroll.
MAX_PAY_RATE = 10_000_000


def clean_text(value, field, required=False):
    """Trim, collapse whitespace and cut to the column width."""
    text = ' '.join((value or '').split())
    limit = WORKER_TEXT_LIMITS.get(field)
    if limit:
        text = text[:limit]
    return text if (text or not required) else ''


# --- payment details ------------------------------------------------------
# Format checks only. A correctly shaped account number can still be the
# wrong account, so these catch typing mistakes, not fraud.
IFSC_RE = re.compile(r'^[A-Z]{4}0[A-Z0-9]{6}$')
PAN_RE = re.compile(r'^[A-Z]{5}[0-9]{4}[A-Z]$')
UPI_RE = re.compile(r'^[\w.\-]{2,60}@[A-Za-z]{2,20}$')
ACCOUNT_RE = re.compile(r'^\d{9,18}$')


def clean_payment_details(form):
    """Read the payment fields off a form. Returns (values, errors).

    Every field is optional — an employer may know a worker's UPI id long
    before their bank details, and refusing the whole save over a blank
    field would just mean nobody fills any of them in.
    """
    def squash(name, upper=False):
        raw = (form.get(name) or '').strip()
        raw = re.sub(r'[\s-]', '', raw) if name != 'bank_account_name' else raw
        return raw.upper() if upper and raw else raw

    values = {
        'bank_account_name': (form.get('bank_account_name') or '').strip()[:120],
        'bank_account_number': squash('bank_account_number'),
        'bank_ifsc': squash('bank_ifsc', upper=True),
        'upi_id': (form.get('upi_id') or '').strip(),
        'pan_number': squash('pan_number', upper=True),
    }
    errors = []
    checks = (
        ('bank_account_number', ACCOUNT_RE, 'Bank account number should be 9 to 18 digits.'),
        ('bank_ifsc', IFSC_RE, 'IFSC should look like HDFC0001234.'),
        ('upi_id', UPI_RE, 'UPI id should look like name@bank.'),
        ('pan_number', PAN_RE, 'PAN should look like ABCDE1234F.'),
    )
    for field, pattern, message in checks:
        if values[field] and not pattern.match(values[field]):
            errors.append(message)
            values[field] = None
    # An empty string and "not provided" are the same thing here; storing ''
    # would make "has details" checks lie.
    return {k: (v or None) for k, v in values.items()}, errors


def apply_aadhaar(worker, form):
    """Keep the last four digits of an Aadhaar, and only those.

    A full Aadhaar number is not needed to pay anybody: a bank account and
    IFSC, or a UPI id, is what moves the money. It was held only to
    recognise which card a man showed, and four digits do that, so four is
    what is stored from here on. Twelve, leaked, are somebody's identity.

    Two things this has to get right, both of them about not losing data:

      * the box on the form is empty, because there is no full number left
        to show in it. An empty box therefore means "leave what is on
        file", NOT "delete it" — otherwise an employer who opens a worker
        to change his wage and presses Save has just erased his Aadhaar.
      * so there has to be a way to actually remove one, which is the
        checkbox, said out loud rather than inferred from a blank.

    Returns any errors, like the other payment fields.
    """
    raw = ''.join(ch for ch in (form.get('aadhaar_number') or '')
                  if ch.isdigit())
    if form.get('aadhaar_remove') == '1' and not raw:
        worker.aadhaar_number = None
        return []
    if not raw:
        return []
    # Twelve as printed on the card, or four if that is all he has to hand.
    if len(raw) not in (4, 12):
        return ['Aadhaar number should be 12 digits, or just the last 4.']
    worker.aadhaar_number = raw[-4:]
    return []


def apply_payment_details(worker, form):
    """Copy validated payment details onto a worker. Returns any errors."""
    values, errors = clean_payment_details(form)
    for field, value in values.items():
        setattr(worker, field, value)
    return errors + apply_aadhaar(worker, form)


def clean_rate(value):
    """Non-negative, sanely bounded money. Returns (amount, error_or_None)."""
    if value is None or str(value).strip() == '':
        return 0.0, None
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return 0.0, 'Enter a valid number for the pay rate.'
    if amount != amount:                    # "nan"
        return 0.0, 'Enter a valid number for the pay rate.'
    if amount < 0:
        return 0.0, 'Pay rate cannot be negative.'
    if amount > MAX_PAY_RATE:
        return 0.0, f'Pay rate looks wrong — it cannot exceed {money.money(MAX_PAY_RATE)}.'
    return amount, None


def parse_date_or(value, default=None):
    """Parse an ISO date, falling back instead of raising.

    Every date that reaches a view comes from a query string or a form field,
    so it is user input and can be anything. Calling datetime.strptime on it
    directly turns a typo or a stale bookmark into a 500.
    """
    try:
        day = datetime.strptime((value or '').strip(), '%Y-%m-%d').date()
    except (TypeError, ValueError, AttributeError):
        return default
    # "26" typed for the year on a computer is the year 26. Money and days
    # written there were on no screen anybody would open.
    return day if date(1950, 1, 1) <= day <= date(2100, 12, 31) else default

def parse_time_or(value, default=None):
    """Same contract as parse_date_or, for HH:MM shift times."""
    try:
        return datetime.strptime((value or '').strip(), '%H:%M').time()
    except (TypeError, ValueError, AttributeError):
        return default

def calculate_scheduled_minutes_for_day(worker, attendance_date):
    return _scheduled_minutes(terms.on(worker, attendance_date), attendance_date)


def _scheduled_minutes(worker, attendance_date):
    if not worker.start_time or not worker.end_time:
        return 0

    start_at = datetime.combine(attendance_date, worker.start_time)
    end_at = datetime.combine(attendance_date, worker.end_time)
    if end_at <= start_at:
        end_at += timedelta(days=1)
    return max(int((end_at - start_at).total_seconds() // 60), 0)

def calculate_worked_minutes_for_record(attendance_record):
    if (
        not attendance_record
        or not attendance_record.check_in_time
        or not attendance_record.check_out_time
        or attendance_record.check_out_time <= attendance_record.check_in_time
    ):
        return 0
    return int((attendance_record.check_out_time - attendance_record.check_in_time).total_seconds() // 60)

def get_half_day_grace_minutes(worker):
    grace = parse_int(getattr(worker, 'half_day_grace_minutes', 20), 20)
    return min(max(grace, 15), 25)

def calculate_daily_wage_for_record(worker, attendance_record):
    return _daily_wage(terms.on(worker, attendance_record and attendance_record.date), attendance_record)


# This one and the ones below it with a line before their name are for a worker
# who is as of that day already. The month's pay asks them for every day of it,
# and looking up each time which terms held was a third of its work.

def _half_of(worker):
    """Half a day of a daily worker: half of the rate, unless something else was agreed."""
    return float(worker.half_day_rate if worker.half_day_rate is not None else (worker.daily_rate or 0) / 2.0)


def _daily_wage(worker, attendance_record):
    daily_rate = float(worker.daily_rate or 0)
    half_day_rate = _half_of(worker)

    if not attendance_record or attendance_record.status not in ('present', 'late'):
        return 0.0, 'none'

    # The office shut at half day: whoever came is paid the day, not the
    # half-day rate their short hours would otherwise earn.
    if on_half_day_closure(worker, attendance_record.date):
        return daily_rate, 'full_day'

    # Somebody said so. The hours are only a guess at it, and there are none
    # to go by for a worker whose shift was never written.
    if getattr(attendance_record, 'is_half_day', False):
        return half_day_rate, 'half_day'

    scheduled_minutes = _scheduled_minutes(worker, attendance_record.date)
    worked_minutes = calculate_worked_minutes_for_record(attendance_record)

    if scheduled_minutes <= 0 or worked_minutes <= 0:
        return daily_rate, 'full_day'

    half_day_limit = (scheduled_minutes / 2.0) + get_half_day_grace_minutes(worker)
    if worked_minutes <= half_day_limit:
        return half_day_rate, 'half_day'

    # What is forgiven, and what the fine is taken for, is not cut here too.
    if worker.late_free_minutes is not None:
        late, early = _late_and_early(worker, attendance_record)
        if late <= worker.late_free_minutes or worker.late_policy_enabled:
            worked_minutes += late
        if early <= worker.late_free_minutes:
            worked_minutes += early

    if worked_minutes >= scheduled_minutes:
        return daily_rate, 'full_day'

    # After grace window, pay should follow exact minute-based pro-rata.
    prorated_pay = (worked_minutes / float(scheduled_minutes)) * daily_rate
    return prorated_pay, 'pro_rata'

def is_half_day_record(worker, attendance_record):
    worker = terms.on(worker, attendance_record and attendance_record.date)
    if worker.pay_type != 'daily':
        return False

    return _daily_wage(worker, attendance_record)[1] == 'half_day'

def calculate_overtime_minutes_for_record(worker, attendance_record):
    return _overtime_minutes(terms.on(worker, attendance_record and attendance_record.date), attendance_record)


def _overtime_minutes(worker, attendance_record):
    """By the very shift given: ``worker`` is as of that day already."""
    if not worker.overtime_enabled or not attendance_record:
        return 0

    worked_minutes = calculate_worked_minutes_for_record(attendance_record)
    if worked_minutes <= 0:
        return 0
    scheduled_minutes = _scheduled_minutes(worker, attendance_record.date)
    if scheduled_minutes <= 0:
        # No shift configured — fall back to standard working hours
        scheduled_minutes = int(worker.standard_working_hours or 8) * 60
    if worker.overtime_after_minutes is None:
        return max(worked_minutes - scheduled_minutes, 0)

    # By the clock, from the end of the shift: coming early is not overtime.
    # Time made up for a late start is not either, unless the lateness was
    # forgiven or has been fined: then it is not owed any more.
    extra, clock = worked_minutes - scheduled_minutes, _against_the_shift(worker, attendance_record)
    if clock:
        late, _, extra = clock
        settled = worker.late_free_minutes is not None and (
            late <= worker.late_free_minutes or worker.late_policy_enabled)
        extra -= 0 if settled else late
    return extra if extra > worker.overtime_after_minutes else 0

def get_late_grace_minutes(worker):
    if worker.late_free_minutes is not None:
        return worker.late_free_minutes
    return max(parse_int(getattr(worker, 'late_grace_minutes', 10), 10), 0)

def worked_a_night_shift(attendance_record):
    """Did this day's shift run past midnight?

    A worker record carries exactly one shift — start_time and end_time —
    and a crusher runs two. So for anybody on nights, that one shift is the
    wrong thing to measure against, and the app needs to notice before it
    measures.

    Two ways to tell, because only one of them is ever filled in. The
    attendance row has a `shift` column that the seeder writes ('day' or
    'night') and nothing else in the app does, so a row marked through the
    screens carries None; a check-out at or before the check-in on the
    clock means the shift crossed midnight, which is true whoever wrote
    the row.
    """
    if not attendance_record:
        return False
    if (attendance_record.shift or '').strip().lower() == 'night':
        return True
    check_in = attendance_record.check_in_time
    check_out = attendance_record.check_out_time
    if not check_in or not check_out:
        return False
    return check_out.time() <= check_in.time()


def _against_the_shift(worker, record):
    """(minutes late, minutes gone early, minutes stayed on), by the clock.

    None for a day worked on another shift than the worker's own: there is
    nothing to measure it against."""
    if not worker.start_time or not worker.end_time or not record.check_in_time:
        return None
    overnight = worker.end_time <= worker.start_time
    if not overnight and (worked_a_night_shift(record) or _another_shift(worker, record.check_in_time)):
        return None
    begins = datetime.combine(record.date, worker.start_time)
    ends = datetime.combine(record.date + timedelta(days=1 if overnight else 0), worker.end_time)
    late = int((record.check_in_time - begins).total_seconds() // 60)
    out = record.check_out_time
    early = int((ends - out).total_seconds() // 60) if out else 0
    over = int((out - ends).total_seconds() // 60) if out else 0
    return max(late, 0), max(early, 0), max(over, 0)


def _late_and_early(worker, record):
    return (_against_the_shift(worker, record) or (0, 0))[:2]


def fined_minutes(worker, record):
    """How late a day was, for the fine. Where the owner has said how much is
    forgiven, that much is nought, and so is a day that is paid as half: one
    thing cuts, not two."""
    return _fined(terms.on(worker, record.date), record)


def _fined(worker, record):
    minutes = _late_minutes(worker, record)
    if (minutes and worker.late_free_minutes is not None and worker.pay_type == 'daily'
            and _daily_wage(worker, record)[1] == 'half_day'):
        return 0
    return minutes


def fined_days(worker, records):
    """The days a fine by the day is taken for. By the clock where there is
    one, so that a day inside what is forgiven costs nothing whatever it was
    marked; as it was marked where nobody wrote a time."""
    days = 0
    for record in records:
        if worker.late_free_minutes is None or not record.check_in_time or not worker.start_time:
            days += record.status == 'late'
        elif record.status in ('present', 'late'):
            days += fined_minutes(worker, record) > 0
    return days


def _both_times(records):
    return [r for r in records if r.status in ('present', 'late') and r.check_in_time and r.check_out_time
            and r.check_out_time > r.check_in_time]


def _worked_in(records):
    return sum(int((r.check_out_time - r.check_in_time).total_seconds() // 60) for r in _both_times(records))


def _late_in(worker, records):
    return sum(_fined(worker, r) for r in _both_times(records))


def _fine_of(worker, record):
    """The fine for one day, by the minute, the hour or the day, however much that is."""
    kind = (worker.late_deduction_type or 'day').lower()
    return float(worker.late_deduction_per_day or 0) * (
        _late_in(worker, [record]) / (60.0 if kind == 'hour' else 1.0) if kind in ('minute', 'hour')
        else fined_days(worker, [record]))


def _worth_of(worker, record, basis_days, halves=False):
    """What one day at work came to by itself, for its fine to be held against: the
    wage of that day, the hours of it, or a day of the salary. `halves`: a day that
    is marked half costs a monthly worker half a day, so it was worth the other."""
    if worker.pay_type == 'hourly':
        return _worked_in([record]) / 60.0 * float(worker.hourly_rate or 0)
    if worker.pay_type != 'monthly':
        return _daily_wage(worker, record)[0]
    day = float(worker.monthly_salary or 0) / (basis_days or 30)
    return day / 2 if halves and record.is_half_day and not on_half_day_closure(worker, record.date) else day


def calculate_late_minutes_for_record(worker, attendance_record):
    return _late_minutes(terms.on(worker, attendance_record and attendance_record.date), attendance_record)


def _late_minutes(worker, attendance_record):
    if (
        not attendance_record
        or attendance_record.status not in ('present', 'late')
        or not attendance_record.check_in_time
        or not worker.start_time
    ):
        return 0

    # A night is not twelve hours of lateness.
    #
    # This measured the check-in against worker.start_time whatever shift
    # was worked. Javed is on 08:00-20:00 and moved to nights on 21
    # October, clocking in at 20:00 — so every night came out 720 minutes
    # late, and his October read 2,160. Nothing was deducted only because
    # his late policy happens to be off; with late deduction set per hour
    # the same month lost ₹1,800, measured.
    #
    # There is no night-shift start anywhere to measure against — a worker
    # holds one shift — so the honest answer is that lateness is unknown
    # for that day, not that it was half a day. Giving a worker a second
    # shift to be judged against is the real fix and is a larger change
    # than this.
    if worker.late_free_minutes is not None and worker.end_time:
        late, _ = _late_and_early(worker, attendance_record)
        return late if late > worker.late_free_minutes else 0
    if worked_a_night_shift(attendance_record):
        return 0
    if _another_shift(worker, attendance_record.check_in_time):
        return 0

    shift_start = datetime.combine(attendance_record.date, worker.start_time)
    late_minutes = int((attendance_record.check_in_time - shift_start).total_seconds() // 60)
    return max(late_minutes, 0)


def started_another_shift(worker, check_in_time):
    """Is this check-in for a later shift rather than a late arrival?

    Somebody clocking in at 20:00 against an 08:00-20:00 shift has not
    turned up twelve hours late for the day shift; the day shift is over
    and they are starting the night one. Lateness is about arriving after
    your shift began, and this is a check-in after it ended.

    This is the live half of the same problem worked_a_night_shift covers
    retrospectively: at the gate there is no check-out yet, and nothing in
    the app writes the shift column, so a tap at 20:00 has only the clock
    to go on.

    Only for a shift that lies inside one day. A worker whose own shift is
    the night one (start 20:00, end 08:00) has start after end, and every
    check-in would look like it came after the end.
    """
    return _another_shift(terms.on(worker, check_in_time and check_in_time.date()), check_in_time)


def _another_shift(worker, check_in_time):
    if not worker.start_time or not worker.end_time or not check_in_time:
        return False
    if worker.end_time <= worker.start_time:
        return False          # the worker's own shift already crosses midnight
    return check_in_time.time() >= worker.end_time

def is_late_check_in(worker, attendance_date, check_in_time):
    """True when a check-in falls after shift start plus grace time.

    A check-in that lands after the shift has ended is somebody starting
    the next shift, not arriving late for the one that finished — see
    started_another_shift. Without that test, moving a crusher hand onto
    nights marked them Late every single night.
    """
    worker = terms.on(worker, attendance_date)
    if not worker.start_time or not check_in_time:
        return False
    if started_another_shift(worker, check_in_time):
        return False
    shift_start = datetime.combine(attendance_date, worker.start_time)
    if worker.late_free_minutes is not None:
        # 9:10 and some seconds is ten minutes, as the pay counts it.
        return int((check_in_time - shift_start).total_seconds() // 60) > worker.late_free_minutes
    return check_in_time > shift_start + timedelta(minutes=get_late_grace_minutes(worker))

def _months_in_range(start_date, end_date):
    """Whole months from start_date's month through end_date's month, inclusive."""
    if end_date < start_date:
        return 0
    return (end_date.year - start_date.year) * 12 + (end_date.month - start_date.month) + 1

def _leave_adjustment_window(period_end):
    """Adjustments that count towards a period ending on period_end.

    A NULL effective_date means "applies from creation", so those rows are
    bounded by created_at instead — otherwise an adjustment entered later
    leaks backwards into an already-closed payroll month.
    """
    period_end_ts = datetime.combine(period_end, datetime.max.time())
    return db.or_(
        db.and_(
            LeaveAdjustment.effective_date == None,
            LeaveAdjustment.created_at <= period_end_ts,
        ),
        LeaveAdjustment.effective_date <= period_end,
    )


def prefetch_leave_ledgers(worker_ids, period_start, period_end):
    """Three grouped queries for the whole roster instead of three per worker.

    calculate_leave_balance reads this cache when it is primed and falls back
    to its own per-worker queries when it is not, so the numbers are produced
    by the same expressions either way.
    """
    if not has_app_context():
        return
    cache = getattr(g, '_leave_ledger_cache', None)
    if cache is None:
        cache = g._leave_ledger_cache = {}

    ledgers = {wid: {'manual_adjustment': 0.0, 'used_before': 0, 'used_this_month': 0}
               for wid in worker_ids}
    if worker_ids:
        rows = db.session.query(
            LeaveAdjustment.worker_id,
            func.coalesce(func.sum(LeaveAdjustment.days), 0.0),
        ).filter(
            LeaveAdjustment.worker_id.in_(worker_ids),
            _leave_adjustment_window(period_end),
        ).group_by(LeaveAdjustment.worker_id).all()
        for worker_id, total in rows:
            ledgers[worker_id]['manual_adjustment'] = float(total or 0.0)

        leave_counts = db.session.query(
            AttendanceRecord.worker_id,
            func.count(AttendanceRecord.id),
        ).filter(
            AttendanceRecord.worker_id.in_(worker_ids),
            AttendanceRecord.status == 'leave',
            AttendanceRecord.date < period_start,
        ).group_by(AttendanceRecord.worker_id).all()
        for worker_id, count in leave_counts:
            ledgers[worker_id]['used_before'] = int(count)

        month_counts = db.session.query(
            AttendanceRecord.worker_id,
            func.count(AttendanceRecord.id),
        ).filter(
            AttendanceRecord.worker_id.in_(worker_ids),
            AttendanceRecord.status == 'leave',
            AttendanceRecord.date >= period_start,
            AttendanceRecord.date <= period_end,
        ).group_by(AttendanceRecord.worker_id).all()
        for worker_id, count in month_counts:
            ledgers[worker_id]['used_this_month'] = int(count)

    cache[(period_start, period_end)] = ledgers


def _leave_ledger_for(worker_id, period_start, period_end):
    """One worker's leave counters, from the prefetch cache when it holds them."""
    if has_app_context():
        cached = getattr(g, '_leave_ledger_cache', {}).get((period_start, period_end))
        if cached is not None and worker_id in cached:
            return cached[worker_id]

    manual_adjustment = db.session.query(
        func.coalesce(func.sum(LeaveAdjustment.days), 0.0)
    ).filter(
        LeaveAdjustment.worker_id == worker_id,
        _leave_adjustment_window(period_end),
    ).scalar() or 0.0

    used_before = AttendanceRecord.query.filter(
        AttendanceRecord.worker_id == worker_id,
        AttendanceRecord.status == 'leave',
        AttendanceRecord.date < period_start,
    ).count()

    used_this_month = AttendanceRecord.query.filter(
        AttendanceRecord.worker_id == worker_id,
        AttendanceRecord.status == 'leave',
        AttendanceRecord.date >= period_start,
        AttendanceRecord.date <= period_end,
    ).count()

    return {
        'manual_adjustment': float(manual_adjustment),
        'used_before': used_before,
        'used_this_month': used_this_month,
    }


def calculate_leave_balance(worker, period_start, period_end):
    """Full leave ledger from the joining date through the given payroll month.

    Unused monthly quota accumulates automatically. Extra leaves first consume
    the accumulated balance; only leaves beyond quota + accumulated balance are
    chargeable against salary. Manual HR adjustments (LeaveAdjustment) are
    credited/debited on top."""
    everything = terms.kept(worker)
    worker = terms.on(worker, period_end)
    policy = resolve_salary_policy(worker, period_start)
    quota = int(worker.allowed_leaves_per_month or 0)
    if policy.get('house_absence'):
        quota = int(policy['monthly_leave_allowance'])
    join_date = worker.join_date or period_start
    # Whether the accrued days can actually be SPENT is a salary-policy
    # question, and the answer is no by default: leave_carry_forward is off
    # unless an employer turns it on. salary.compute honours that and
    # ignores the carried balance; this function used to accrue and report
    # the balance as though it were always spendable, and three screens
    # printed it -- the payslip among them.
    #
    # Measured, a man on ₹23,000 with 2 paid leaves a month, joined in
    # January, 21 days of leave taken in October:
    #
    #   the screens said   carried 18 days, chargeable 1 day
    #   the payslip said   unpaid leave 19 days, deduction ₹16,815
    #
    # 18 days apart, ₹15,930 at his own rate, on one payslip that printed
    # "Carried 18" beside a deduction for 19.
    carry_forward = bool(policy['leave_carry_forward'])

    months_total = _months_in_range(join_date, period_end)
    months_before = max(months_total - 1, 0)
    accrued_before = months_before * quota
    if everything and not policy.get('house_absence'):
        # Each month gave what was allowed in that month.
        accrued_before, first = 0, join_date.replace(day=1)
        for _ in range(months_before):
            following = (first + timedelta(days=32)).replace(day=1)
            accrued_before += int(terms.on(worker, following - timedelta(days=1)).allowed_leaves_per_month or 0)
            first = following
    accrued_total = accrued_before + quota if months_total else 0

    ledger = _leave_ledger_for(worker.id, period_start, period_end)
    manual_adjustment = ledger['manual_adjustment']
    used_before = ledger['used_before']
    used_this_month = ledger['used_this_month']

    balance_before = accrued_before + manual_adjustment - used_before
    # What this month can actually cover, and what it will therefore charge
    # for, both under the rule that really runs. With carry-forward off the
    # quota is all a man has, however much he has accrued, so these two
    # figures now agree with the payslip instead of contradicting it.
    spendable_before = max(balance_before, 0) if carry_forward else 0.0
    available_this_month = spendable_before + quota
    chargeable_days = max(used_this_month - available_this_month, 0)
    balance_after = balance_before + quota - used_this_month

    return {
        'monthly_quota': quota,
        # The accrued figure is still reported in full, because an employer
        # who turns carry-forward on wants the history to have been kept.
        # This says whether it is a balance or only a record.
        'carry_forward': carry_forward,
        'spendable_before': round(spendable_before, 2),
        'months_accrued': months_total,
        'accrued_total': accrued_total,
        'manual_adjustment': round(manual_adjustment, 2),
        'used_before': used_before,
        'used_this_month': used_this_month,
        'balance_before': round(balance_before, 2),
        'available_this_month': round(available_this_month, 2),
        'chargeable_days': chargeable_days,
        'balance_after': round(balance_after, 2),
    }

def prefetch_period_transactions(worker_ids, period_start, period_end):
    """Load one period's transactions for a whole roster in a single query.

    Payroll asks for these worker by worker; priming this cache first lets
    get_period_transactions answer from memory instead of re-querying.
    """
    if not has_app_context():
        return
    cache = getattr(g, '_txn_period_cache', None)
    if cache is None:
        cache = g._txn_period_cache = {}
    bucket = {wid: [] for wid in worker_ids}
    if worker_ids:
        for txn in WorkerTransaction.query.filter(
            WorkerTransaction.worker_id.in_(worker_ids),
            WorkerTransaction.status == 'active',
            WorkerTransaction.date >= period_start,
            WorkerTransaction.date <= period_end,
        ).order_by(WorkerTransaction.date).all():
            bucket[txn.worker_id].append(txn)
    cache[(period_start, period_end)] = bucket


def get_period_transactions(worker, period_start, period_end):
    bucket = None
    if has_app_context():
        bucket = getattr(g, '_txn_period_cache', {}).get((period_start, period_end))
    if bucket is not None and worker.id in bucket:
        found = bucket[worker.id]
    else:
        found = WorkerTransaction.query.filter(
            WorkerTransaction.worker_id == worker.id,
            WorkerTransaction.status == 'active',
            WorkerTransaction.date >= period_start,
            WorkerTransaction.date <= period_end,
        ).order_by(WorkerTransaction.date).all()
    if worker.pay_start and period_end < worker.pay_start:
        return []                       # it is in his first month, below
    if worker.pay_start and period_start <= worker.pay_start:
        found = _money_before(worker, period_start) + found
    return _since_account_start(worker, found)


def _money_before(worker, first):
    """What he was given before the month he joined in. It counts in that
    month, his first one.

    An advance is often what brings a man here, handed over in his village a
    week before. It was saved, the screen said "payroll updates by itself", and
    it was in no month at all: not on his payslip, not in his account, not in
    what he was still owed. One question for the whole company, asked once."""
    if not has_app_context():
        return []
    if not hasattr(g, '_money_before_joining'):
        g._money_before_joining = {}
        for txn in WorkerTransaction.query.join(Worker, Worker.id == WorkerTransaction.worker_id).filter(
                WorkerTransaction.status == 'active', WorkerTransaction.date < Worker.join_date,
        ).order_by(WorkerTransaction.date, WorkerTransaction.id).all():
            g._money_before_joining.setdefault(txn.worker_id, []).append(txn)
    return [t for t in g._money_before_joining.get(worker.id, []) if t.date < first]


def pay_month(worker, on_date):
    """The first day of the month in which money or work of this day counts."""
    return max(on_date, worker.pay_start or on_date).replace(day=1)


def _since_account_start(worker, transactions):
    """Leave out money from before the account starts: the opening balance
    already contains it, and ledger.build leaves it out too."""
    if not worker or not worker.account_from:
        return transactions
    return [t for t in transactions if t.date >= worker.account_from]


def before_account_start(worker, on_date):
    """Why money dated on this day cannot be recorded, or None.

    It would be on the Transactions screen and in nobody's account, the way a
    payment dated next year was.
    """
    if not worker.account_from or on_date >= worker.account_from:
        return None
    return (f'The account of {worker.full_name} starts on '
            f'{worker.account_from.strftime("%d %B %Y")}. Money from before '
            f'that day belongs in the old balance.')

def _penalty_answer():
    """{project: does its penalty stop}, put here by a screen to see what an answer
    would do. Empty otherwise: the project says so itself."""
    if not hasattr(g, '_penalty_answer'):
        g._penalty_answer = {}
    return g._penalty_answer


def _penalty_that_stops(worker, jobs, period_start, period_end):
    """What some late projects cost in a period: each of the days there have been, while
    the worker was at it, and in all not more than the price of the job.

    [{'project', 'days', 'per_day', 'amount', 'full'}]; `full` is what the days
    come to by themselves."""
    price, begins = float(terms.latest_contract(worker) or 0), _contract_begins(worker, period_end) or date.min

    def late_days(job, until):
        ends = min(day for day in (until, today_ist(), job.completion_date or job.closed_on, worker.left_on) if day)
        days = set()                    # posted there twice, a day is one day
        for posting in worker.assignments:
            if posting.project_id == job.id:
                first = max(job.deadline + timedelta(days=1), posting.start_date, begins)
                days.update(range(first.toordinal(), min(ends, posting.end_date or ends).toordinal() + 1))
        return len(days)

    eve, found, before = period_start - timedelta(days=1), [], 0.0
    for job in jobs:
        per_day = float(job.penalty_value) * (price / 100.0 if job.penalty_type == 'percent' else 1.0)
        earlier = late_days(job, eve)
        before += earlier * per_day
        found.append({'project': job.name, 'days': late_days(job, period_end) - earlier, 'per_day': round(per_day, 2)})
        found[-1]['full'] = round(found[-1]['days'] * per_day, 2)
    room = max(round(price - before, 2), 0.0)
    for part in found:
        part['amount'] = min(part['full'], room)
        room = round(room - part['amount'], 2)
    return [part for part in found if part['days']]


def calculate_delay_penalty(worker, period_start, period_end, paid=None):
    """Per-day project delay penalty for project-based workers. Only overdue
    days falling inside this payroll period are charged, so a delay spanning
    months is never double-billed.

    (the sum, what it is made of, the projects whose penalty stops). One that does
    not say so is from before there was a limit, and is cut as it always was until
    the owner has said (late_jobs): the whole month from its first day on, and
    without end. `paid`: the row of a month paid in full, which goes on as it was
    paid, but for a project that was not there yet."""
    worker = terms.on(worker, period_end)
    if worker.pay_type != 'project':
        return 0.0, [], []
    tried = _penalty_answer() if has_app_context() else {}
    kept = _kept_with(paid).get('penalty_stops', []) if paid else []

    def stopped(job):
        if paid and not (paid.finalized_at and job.created_at and job.created_at > paid.finalized_at):
            return job.id in kept
        return tried.get(job.id, job.penalty_stops)
    jobs = {a.project.id: a.project for a in worker.assignments if a.project and a.project.deadline
            and a.project.penalty_type in ('fixed', 'percent') and a.project.penalty_value}
    stops = [key for key, job in sorted(jobs.items()) if stopped(job)]
    breakdown = _penalty_that_stops(worker, [jobs[key] for key in stops], period_start, period_end) if stops else []
    penalty_total = sum(part['amount'] for part in breakdown)
    seen_projects = set(stops)
    for assignment in worker.assignments:
        assignment_start = assignment.start_date
        assignment_end = assignment.end_date or period_end
        if assignment_start > period_end or assignment_end < period_start:
            continue
        project = assignment.project
        if not project or project.id in seen_projects:
            continue
        seen_projects.add(project.id)
        if not project.deadline or project.penalty_type not in ('fixed', 'percent'):
            continue
        if not project.penalty_value:
            continue
        overdue_start = project.deadline + timedelta(days=1)
        overdue_end = project.completion_date or period_end
        charge_start = max(overdue_start, period_start, assignment_start)
        if worker.account_from:
            # Days late before the account starts are in the old balance.
            charge_start = max(charge_start, worker.account_from)
        charge_end = min(overdue_end, period_end, assignment_end)
        if charge_end < charge_start:
            continue
        days = (charge_end - charge_start).days + 1
        if project.penalty_type == 'fixed':
            per_day = float(project.penalty_value)
        else:
            per_day = (float(project.penalty_value) / 100.0) * float(worker.project_rate or 0)
        amount = round(days * per_day, 2)
        if amount > 0:
            penalty_total += amount
            breakdown.append({
                'project': project.name,
                'days': days,
                'per_day': round(per_day, 2),
                'amount': amount, 'full': amount,
            })
    return round(penalty_total, 2), breakdown, stops

def normalize_mobile_number(value):
    """Ten digits of an Indian mobile, or '' if it is not one. '+91 98765
    43210', '09876543210' and '919876543210' are all the same person."""
    return authguard.indian_mobile(value)

def is_valid_mobile_number(value):
    return bool(normalize_mobile_number(value))

def user_by_mobile(mobile):
    """The login holding this number, however an older row stored it."""
    forms = authguard.stored_forms(normalize_mobile_number(mobile))
    if not forms:
        return None
    user = User.query.filter(User.phone.in_(forms)).first()
    if user:
        return user
    # Rows written with spaces or dashes ('+91 98765 43210'): a short list on
    # the last four digits, compared properly, so this is no table scan.
    digits = forms[0]
    for candidate in (User.query.filter(User.phone.isnot(None))
                      .filter(User.phone.like('%' + digits[-4:])).limit(50).all()):
        if normalize_mobile_number(candidate.phone) == digits:
            return candidate
    return None

find_user_by_mobile = user_by_mobile

def mobile_taken(mobile):
    return user_by_mobile(mobile) is not None

def _say(text):
    """A JSON message in the language the page is showing."""
    return i18n.translate_flash(text, session.get('lang', i18n.DEFAULT_LANGUAGE))

def _too_many(seconds):
    return _say('Too many attempts. Please try again in %d minute(s).'
                % authguard.minutes(seconds))

def _issue_otp(purpose, mobile):
    """Make a code, keep only its hash in the session, hand back the code."""
    code = f"{secrets.randbelow(1000000):06d}"
    nonce = secrets.token_urlsafe(12)
    now = now_ist().timestamp()
    session[f'{purpose}_otp_hash'] = authguard.otp_digest(purpose, mobile, code, nonce)
    session[f'{purpose}_otp_nonce'] = nonce
    session[f'{purpose}_otp_mobile'] = mobile
    session[f'{purpose}_otp_expires_at'] = now + authguard.OTP_TTL_SECONDS
    session[f'{purpose}_otp_sent_at'] = now
    session.modified = True
    return code

def _otp_send_gate(purpose, mobile):
    """None if a code may be sent now, else the (json, status) refusal."""
    sent_at = session.get(f'{purpose}_otp_sent_at')
    if sent_at and session.get(f'{purpose}_otp_mobile') == mobile:
        wait = int(float(sent_at) + authguard.OTP_RESEND_SECONDS - now_ist().timestamp())
        if wait > 0:
            return jsonify({'success': False, 'retry_after': wait,
                            'message': _say('Please wait %d second(s) before asking for a new OTP.' % wait)}), 429
    for bucket, key in (('otp_send_mobile', mobile), ('otp_send_ip', authguard.client_ip())):
        wait = authguard.blocked_for(bucket, key)
        if wait:
            return jsonify({'success': False, 'retry_after': wait, 'message': _too_many(wait)}), 429
    return None

def _otp_check(purpose, mobile, code):
    """None if the code is right, else the (json, status) refusal. Counts
    every wrong code against the number and the address, on the server."""
    ip = authguard.client_ip()
    for bucket, key in (('otp_fail_mobile', mobile), ('otp_fail_ip', ip)):
        wait = authguard.blocked_for(bucket, key)
        if wait:
            return jsonify({'success': False, 'retry_after': wait, 'message': _too_many(wait)}), 429

    stored_mobile = session.get(f'{purpose}_otp_mobile')
    digest = session.get(f'{purpose}_otp_hash')
    nonce = session.get(f'{purpose}_otp_nonce')
    expires_at = session.get(f'{purpose}_otp_expires_at')
    if not (stored_mobile and digest and nonce and expires_at) or authguard.was_used(nonce):
        return jsonify({'success': False,
                        'message': _say('OTP expired. Please request a new OTP.')}), 400
    if now_ist().timestamp() > float(expires_at):
        return jsonify({'success': False,
                        'message': _say('OTP expired. Please request a new OTP.')}), 400
    if mobile != stored_mobile:
        return jsonify({'success': False,
                        'message': _say('Please verify OTP for the same mobile number.')}), 400
    if not authguard.otp_matches(purpose, mobile, code, nonce, digest):
        authguard.record('otp_fail_mobile', mobile)
        authguard.record('otp_fail_ip', ip)
        left = authguard.remaining('otp_fail_mobile', mobile)
        if not left:
            wait = authguard.blocked_for('otp_fail_mobile', mobile)
            return jsonify({'success': False, 'retry_after': wait, 'message': _too_many(wait)}), 429
        # Say what to do and how many goes are left, not just "invalid".
        return jsonify({'success': False, 'tries_left': left,
                        'message': _say('That code is not right. Check the SMS and try again - %d try(s) left.' % left)}), 400
    authguard.mark_used(nonce)
    authguard.clear('otp_fail_mobile', mobile)
    return None

def sms_enabled():
    """Whether a one-time code can actually reach a phone.

    No SMS provider is connected yet (audit decision D1). Until one is, OTP
    sign-in is off and the sign-in screen leads with the password; it used
    to offer OTP anyway and write the codes to the server log, which meant
    nobody could sign up. SMS_DEV_LOG=1 turns the OTP flow on with codes in
    the log, for trying it out locally - never set it on the live server.
    """
    return sms.is_configured() or os.environ.get('SMS_DEV_LOG') == '1'

def _deliver_otp(purpose, mobile, code):
    """Send the code through sms.py; True if it reached a provider, or the
    log with SMS_DEV_LOG (sms.py writes it there only with no provider)."""
    delivered, detail = sms.send_otp(mobile, code, purpose)
    if delivered or (not sms.is_configured() and os.environ.get('SMS_DEV_LOG') == '1'):
        return True
    app.logger.error('OTP for %s could not be sent: %s', mobile, detail)
    return False

#: How long a verified number may be used to finish creating an account.
SIGNUP_WINDOW_SECONDS = 15 * 60

def placeholder_email(mobile):
    """users.email is required and unique, and not everybody has one. The
    .invalid domain is reserved (RFC 2606) so it can never reach anyone;
    worker logins already use the same pattern."""
    return '%s@phone.invalid' % mobile

def create_owner(full_name, mobile, business_name=None, email=None, password=None):
    """A new business: its workspace and its admin login, in one place for
    both ways of signing up."""
    acc = Account(name=business_name or f"{full_name}'s Workspace")
    db.session.add(acc)
    db.session.flush()
    user = User()
    user.email = email or placeholder_email(mobile)
    user.username = generate_unique_username(full_name, email)
    user.phone = mobile
    user.full_name = full_name
    user.role = 'admin'
    user.account_id = acc.id
    # Signed up by OTP: no password until they set one in Profile. An
    # unguessable one stands in, because the column means "has a password".
    user.set_password(password or secrets.token_urlsafe(24))
    db.session.add(user)
    db.session.commit()
    return user

def clear_register_otp_session():
    for key in REGISTER_OTP_SESSION_KEYS + ('signup_mobile', 'signup_verified_at'):
        session.pop(key, None)

def clear_login_otp_session():
    for key in LOGIN_OTP_SESSION_KEYS:
        session.pop(key, None)


def generate_unique_username(full_name, email):
    base_source = (email.split('@')[0] if email else full_name or 'user').strip().lower()
    normalized = ''.join(char if char.isalnum() else '_' for char in base_source).strip('_')
    base = (normalized or 'user')[:24]

    candidate = base
    index = 1
    while User.query.filter_by(username=candidate).first():
        candidate = f"{base}{index:02d}"
        index += 1
    return candidate

@login_manager.user_loader
def load_user(user_id):
    """Whoever the cookie says, if he may still come in.

    Asked on every request, so a munshi switched off in Settings is out with
    the next thing he presses. Only the sign-in screen used to ask, and his
    phone, which was past it, went on marking attendance.

    `login_of` is which login this phone was let in as, and when that login was
    made. A server that has lost its database starts again from number 1, and
    a phone from before must not come in as whoever has its number now. Nor was
    it put out: that day the copies it keeps may be all that is left.

    A login that was signed out of is over, whatever cookie the phone comes
    with (User.ended_logins). It is not put out either: they did it themselves."""
    number, _, rest = str(user_id).partition('.')
    key, _, login_no = rest.partition('.')
    user = User.query.get(int(number)) if number.isdigit() else None
    if user is None or user.has_ended(login_no):
        return None
    mine, said = '%d %s' % (user.id, user.created_at), session.get('login_of') or ''
    if said != mine and said.startswith('%d ' % user.id):
        return None
    if (user.status or 'active') != 'active' or key != (user.session_key or ''):
        g.turned_out = said == mine
        return None
    g.turned_out = False                    # asked twice: the session, then the cookie that lasts longer
    if said != mine:
        session['login_of'] = mine
    session.pop('put_out', None)
    user.login_no = login_no
    if not login_no:
        # Signed in before logins had numbers. It gets one now, so that it can be
        # signed out of like the others, and nobody has to sign in again for it.
        user.login_no = 'u' + secrets.token_hex(5)
        session['_user_id'], session['_remember'] = user.get_id(), 'set'
    return user


def sign_in(user):
    """What every way of signing in ends with. Each login has a number of its
    own, by which it can be ended: see sign_out()."""
    user.login_no = secrets.token_hex(5)
    login_user(user, remember=True)
    reminders.signed_in_here(user)


def sign_out():
    """This phone, and on the server too: see User.ended_logins."""
    user = current_user._get_current_object()
    # Locked, or of two phones signing out at once only one would be.
    db.session.refresh(user, with_for_update=True)
    user.end_login()
    db.session.commit()
    logout_user()


@app.after_request
def _say_turned_out(response):
    """This phone was signed in and may not be any more: the password was
    changed, or the login switched off. The phone then drops the copies of the
    business it keeps as well, which it does not when a session merely ends."""
    if getattr(g, 'turned_out', False):
        response.headers['X-Signed-Out'] = '1'
    return response

# Everything a worker's own login may reach. Deny-by-default on purpose:
# the alternative is auditing every one of the app's routes and hoping none
# is missed now or later, and the cost of a miss here is one labourer seeing
# the whole company's wages.
WORKER_ENDPOINTS = frozenset({
    'worker_home',          # their own attendance and pay
    'sign_out_heard',
    'worker_payslip',       # their own payslip
    'worker_account',       # their own running account, and what is owed
    # Confirming they received a payment. The only write a plain worker
    # login may make, and it can only ever add their agreement to a row
    # somebody else wrote — see may_acknowledge.
    'transactions_acknowledge',
    'worker_logout_note',   # the "what can I do here" page
    'logout',
    'set_language',
    'session_state',        # who is signed in, for entries kept on the phone
    'api_reminders',        # what their own phone reminds them of
    'reminders_page',
    'static',
})

# Opened only for a worker an administrator has made a supervisor. Kept
# separate from the set above so the plain worker login stays read-only by
# construction rather than by remembering to check a flag in each view.
SUPERVISOR_ENDPOINTS = frozenset({
    'supervisor_team',
    'supervisor_mark',
    'supervisor_transaction',
    # The gate scanner, which is four endpoints and not one: the screen, the
    # lookup behind a scan, and the two things the card can then do. Every
    # one of them scopes to the mukadam's own list through
    # worker_visible_to_user / may_record_transaction_for — adding a name
    # here does not grant anything on its own, but it does mean those checks
    # are now the only thing standing between a mukadam and the roster.
    'scan',
    'api_worker_lookup',
    'api_mark_attendance',
    'api_worker_transaction',
    'api_transaction_ack',
})


@app.before_request
def _confine_worker_logins():
    """Hold a worker login inside its own screens.

    A worker is not a cut-down admin: there is exactly one record they may
    see. Anything outside the allowlist goes back to their own page rather
    than 403ing, because a worker who taps a stale bookmark has not done
    anything wrong.
    """
    if not current_user.is_authenticated or not getattr(current_user, 'is_worker', False):
        return None
    endpoint = request.endpoint
    if endpoint is None or endpoint in WORKER_ENDPOINTS:
        return None
    if endpoint in SUPERVISOR_ENDPOINTS and current_user.is_supervisor:
        return None
    g.turned_away = True
    return redirect(url_for('worker_home'))


#: The number a phone gives an entry, the same on every attempt to send it.
#: static/js/offline-sync.js adds it.
ONCE_HEADER = 'X-Once'

#: On a first attempt at an entry the phone can keep and send again.
CAN_WAIT_HEADER = 'X-Can-Wait'

#: On an entry somebody is standing over: they can be asked before it is
#: written (before_writing). Not on one that waited on a phone. A phone that can
#: be asked about the month's advances too says so in it: 'month'. One that has
#: the scripts of before 30 December 2026 would ask that without end.
CAN_ASK_HEADER = 'X-Can-Ask'


@app.before_request
def _said_before_this():
    if request.method == 'POST':
        g.said_before = list(session.get('_flashes', ()))


def _said_now():
    """[{category, text}] of what this request has said, for an answer that is
    not a screen. What was waiting to be said on the next screen is about
    something else, and goes on waiting for it.

    A mark or a payment that had been written was called "not saved" because of
    a message about another one, and that message was then never read."""
    before = g.get('said_before', [])
    said = get_flashed_messages(with_categories=True)[len(before):]
    if before:
        session['_flashes'] = before
    return [{'category': category, 'text': text} for category, text in said]


@app.before_request
def _write_only_once():
    """Refuse to write the same entry a second time.

    The number goes into the session here and is committed by the view, along
    with whatever the view writes. So a refused or failed request leaves no
    number behind and can be sent again, and a saved one cannot. Two copies
    arriving together are settled by the unique constraint: the database makes
    the second wait for the first and then turns it away.
    """
    if request.method != 'POST' or not current_user.is_authenticated:
        return None
    ref = request.headers.get(ONCE_HEADER, '')
    account = current_user.account_id
    if not account or not re.fullmatch(r'[A-Za-z0-9-]{8,64}', ref):
        return None
    if SentOnce.query.filter_by(account_id=account, ref=ref).first() is None:
        db.session.add(SentOnce(account_id=account, ref=ref,
                                path=request.path[:200]))
        try:
            db.session.flush()
            return None
        except IntegrityError:
            db.session.rollback()

    app.logger.info('Already saved, not written again: %s', request.path)
    if _wants_json() or 'text/html' not in request.headers.get('Accept', ''):
        answer = {'success': True, 'duplicate': True, 'messages': [
            {'category': 'info',
             'text': 'This was already saved. It was not recorded twice.'}]}
        if request.endpoint == 'add_worker':
            row = SentOnce.query.filter_by(account_id=account, ref=ref).first()
            made = re.fullmatch(r'/worker/([0-9]+)#([0-9]+)', (row and row.path) or '')
            worker = made and Worker.query.filter_by(id=int(made[1])).first()
            answer['worker'] = _new_man(worker) if worker else None
            answer['change'] = int(made[2]) if made else 0
        on_date = parse_iso_date(request.form.get('date'))
        if request.endpoint == 'api_attendance_transaction' and on_date \
                and current_user.is_admin:
            answer['day'] = _day_payload(on_date)
        return jsonify(answer)
    flash('This was already saved. It was not recorded twice.', 'info')
    back = urlparse(request.referrer or '')
    return redirect(safe_redirect_target(
        request.form.get('redirect_to') or back.path, home_for(current_user)),
        code=303)


def _new_man(worker):
    """Who the server made of a worker added on a phone with no signal. What was
    marked and paid for him there goes by the phone's own number for him, until
    it knows this one (settle in static/js/offline-sync.js)."""
    return {'id': worker.id, 'code': worker.worker_id, 'name': worker.full_name}


def _remember_made(worker):
    """Beside the number of the entry, whom it made: the phone may not hear
    the answer, and asks again. And as he was after which change made there: if
    he has been put right on the phone since, that did not come here."""
    ref = request.headers.get(ONCE_HEADER)
    if ref:
        db.session.flush()
        change = parse_int(request.headers.get('X-Change'), 0)
        SentOnce.query.filter_by(account_id=current_user.account_id, ref=ref).update({'path': '/worker/%d#%d' % (worker.id, max(change, 0))})
    g.new_man = worker


def worker_login_required(view):
    """A view only a worker's own login may open."""
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_worker or not current_user.worker_id:
            return redirect(url_for('dashboard'))
        return view(*args, **kwargs)
    return wrapped


def home_for(user):
    """Where this login belongs after signing in.

    One rule in one place: there are three ways into the app (password, OTP
    and registration) and a worker must not land on the company dashboard
    from any of them. The before_request guard would bounce them anyway, but
    a redirect that lands correctly first time is not the same as one that
    corrects itself.
    """
    if getattr(user, 'is_worker', False):
        return url_for('worker_home')
    return url_for('dashboard')


def admin_required(view):
    """Restrict a view to admin/manager accounts. Authorized attendance users
    are bounced back with the standard contact-administrator popup."""
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            flash('Please ask the owner to make changes.', 'restricted')
            return redirect(url_for('attendance'))
        return view(*args, **kwargs)
    return wrapped

@app.context_processor
def inject_globals():
    # Only load workspace-scoped company settings for an authenticated user;
    # on public pages (login/splash) there is no account context, and querying
    # would otherwise expose another workspace's company row.
    company = None
    unread = 0
    if current_user.is_authenticated:
        company = CompanySetting.query.first()
        if current_user.is_admin:
            unread = listed_notes().filter_by(is_read=False).count()
    return dict(company=company, unread_notifications=unread, ask_above_for=ask_above, backup_mark=backup_mark,
                may_add_workers=may_add_workers, money_lately=money_lately, money_this_month=money_this_month,
                written_by=written_by, writer_of=writer_of, marks_of=marks_of)


def backup_mark():
    """Whose the copies on this phone are (static/js/backupcopy.js), or nothing
    for anybody but the owner. Made of the mobile number and not of the row's
    own: in a new account, after the database is lost, it has to be the same."""
    if not current_user.is_authenticated or not current_user.is_admin:
        return ''
    number = normalize_mobile_number(current_user.phone or '') or current_user.username
    return hashlib.sha256(('smartworker-backup|' + str(number)).encode()).hexdigest()[:32]

def roster_query(status='active'):
    """Workers with their assignments (and each assignment's site/project/task)
    already loaded.

    Every roster screen walks `worker.assignments` and then reads
    `assignment.site` / `.project` / `.task`, so a plain query costs four extra
    round-trips per worker. Loading them up front turns that into four queries
    for the whole page.
    """
    return (
        Worker.query.filter_by(status=status)
        .options(
            selectinload(Worker.assignments).options(
                joinedload(ProjectAssignment.site),
                joinedload(ProjectAssignment.project),
                joinedload(ProjectAssignment.task),
            )
        )
        .order_by(Worker.full_name)
    )


def assignment_active_on(assignment, on_date):
    if assignment.start_date and assignment.start_date > on_date:
        return False
    if assignment.end_date and assignment.end_date < on_date:
        return False
    if not assignment.end_date and assignment.status not in ('active',):
        # Ended assignments without an explicit end date only cover their start day
        return assignment.start_date == on_date
    return True

def closure_applies_to_worker(closure, worker, on_date=None):
    """Company closures hit everyone; site/project closures only workers
    assigned to that site/project on the closure date."""
    if closure.scope in (None, '', 'company'):
        return True
    check_date = on_date or closure.date
    for assignment in worker.assignments:
        if not assignment_active_on(assignment, check_date):
            continue
        if closure.scope == 'site' and closure.site_id and assignment.site_id == closure.site_id:
            return True
        if closure.scope == 'project' and closure.project_id and assignment.project_id == closure.project_id:
            return True
    return False

def closure_for_worker_on_date(worker, on_date, closures=None):
    if closures is None:
        closures = ClosureDay.query.filter_by(date=on_date).all()
    applicable = [c for c in closures if closure_applies_to_worker(c, worker, on_date)]
    if not applicable:
        return None
    # A locked closure takes precedence over an attendance-allowed one
    locked = [c for c in applicable if not c.allow_attendance]
    return locked[0] if locked else applicable[0]

def month_has_started(month, year):
    """Has the first day of that month arrived?

    A monthly man's pay is his salary minus the absences somebody marked.
    In a month nobody has marked, that is the whole salary — which is right
    for a month in progress and fiction for a month that has not begun.

    Measured on 7 December 2026, asking the payroll screen for January
    2027, which the year dropdown offers: every monthly worker showed his
    full salary, the roster total came to ₹1,24,000, /payroll/save wrote a
    row for all eleven of them without a word, and the row could then be
    marked paid — settled_amount ₹23,000 on a month nobody had worked a day
    of. His own account never saw it, because a statement stops at the end
    of the current month. June 2027 behaved the same, and so would any
    month up to 2099.

    The current month IS allowed, and must be: wages are worked out before
    the month ends, and /payroll/preview exists for exactly that.

    Named rather than written inline because three places need it — the
    screen, /payroll/save and bulk's generate action — and the last bug of
    this kind came from a rule that lived inside one helper while the
    callers that mattered never asked it.
    """
    try:
        return date(int(year), int(month), 1) <= today_ist()
    except (TypeError, ValueError):
        # An unreadable month is somebody else's error to report, not a
        # reason to claim the month has started.
        return False


def employed_on(worker, on_date):
    """Was this worker on the payroll on that date?

    A joining date in the future is a normal thing to type: the employer
    hires a man in December who starts on the 1st. What is not normal is
    the gate screen listing him before he starts, which is what happened —
    the rule lived inside _visible_active_workers, documented there as the
    "single enforcement point", and the two screens that actually mark
    attendance did not call it. /api/mark_attendance did, and refused him,
    so the phone and the browser disagreed about the same man.

    Measured on a daily man at ₹600 hired on 7 December to start 1 January,
    marked present for the first seven days of December: the payroll screen
    paid him ₹4,200 and his own account showed ₹0 and no months at all,
    because the statement spans his joining month onwards and December is
    before it. Money out of one screen that the other cannot see.

    A worker with no joining date recorded is treated as employed, which is
    what every other date rule in this file does with a missing date.
    """
    if not on_date or not worker.join_date:
        return True
    return worker.join_date <= on_date


def may_see_pay(worker):
    """Whose wages may this login see? The owner everybody's, a worker his own.

    Not a munshi, who marks attendance, nor a mukadam his team's: Settings
    tells the owner so when he makes the login. Being allowed to see a worker
    (worker_visible_to_user) is something else."""
    return bool(current_user.is_admin
                or (current_user.is_worker and current_user.worker_id == worker.id))


def may_add_workers():
    """The owner, and a munshi the owner has allowed it in Settings."""
    return bool(current_user.is_admin or (current_user.role == 'attendance' and current_user.can_add_workers))


def worker_visible_to_user(worker, user, on_date=None):
    """Attendance users only see workers assigned to their sites/projects.

    Args:
        worker: Worker to check
        user: User to check access for
        on_date: Date context for historical assignment lookup. If None, uses current assignment.
    """
    if user.is_admin:
        return True

    # A worker login is scoped by name, not by site: a mukadam is given a
    # list of people, and a plain labourer is given nobody. This has to come
    # before the site rule below, which reads an empty site list as "no
    # restriction" and would otherwise hand a mukadam the whole company —
    # harmless while worker logins could not reach any screen that asks this
    # question, and not harmless the moment one can.
    if user.is_worker:
        return worker.id in set(user.supervisor_team_ids)

    site_ids = user.site_id_list
    project_ids = user.project_id_list
    if not site_ids and not project_ids:
        return True

    if on_date:
        assignment = next((a for a in worker.assignments if assignment_active_on(a, on_date)), None)
    else:
        assignment = worker.current_assignment

    if not assignment:
        return False
    if site_ids and assignment.site_id in site_ids:
        return True
    if project_ids and assignment.project_id in project_ids:
        return True
    return False

def notify_admin(title, body, category='attendance'):
    db.session.add(Notification(title=title, body=body, category=category))

def safe_redirect_target(value, fallback):
    """Only allow same-app relative paths; reject external/protocol-relative URLs."""
    if value and value.startswith('/') and not value.startswith('//') and '\\' not in value:
        return value
    return fallback

# ------------------------------------------------------------------
# Tenant-safe primary-key lookups.
#
# tenancy.py's automatic filter (with_loader_criteria) rewrites SELECT
# queries, but it does NOT apply to Query.get()/get_or_404() — SQLAlchemy
# documents that get() consults the identity map / issues an unfiltered
# PK lookup regardless of loader criteria. Every by-id lookup of a tenant
# model MUST go through these helpers instead of .get()/.get_or_404(),
# or a user could reach another workspace's row just by knowing its id.
# ------------------------------------------------------------------
from werkzeug.exceptions import abort as _abort


def asked_state(now, one, other):
    """The state a button asks for, or None if it is so already.

    The button says which (`to`). These used to turn over whatever was there,
    so the same press sent twice, or from a screen the phone had kept, undid
    what it was pressed for. A form drawn before that says nothing, and turns
    it over as it always did."""
    to = request.form.get('to')
    if to not in (one, other):
        return other if now == one else one
    return None if to == now else to


ALREADY_SO = 'It was so already. Nothing was changed.'


def tenant_get_or_404(model, entity_id):
    return tenant_get(model, entity_id) or _abort(404)


def staff_login_or_404(user_id):
    if user_id > BIGGEST_INT:
        _abort(404)
    return User.query.filter_by(id=user_id, account_id=current_user.account_id).first_or_404()


def one_of_mine(model, typed):
    """The number of a site, project or task off a form, if this business has
    it. One deleted since the form was drawn took the whole save down."""
    found = tenant_get(model, parse_int(typed, 0) or None)
    return found.id if found else None


def tenant_get(model, entity_id):
    if entity_id is None or not -BIGGEST_INT <= entity_id <= BIGGEST_INT:
        return None
    account_id = tenancy.current_account_id()
    return model.query.filter_by(id=entity_id, account_id=account_id).first()

# Authentication Routes
def logins_named(identifier):
    """The logins somebody could mean by this: a username, email or mobile.

    The phone is only compared when the identifier is one: a username
    normalises to '', and '' must not match a row with an empty phone.
    """
    normalized_phone = normalize_mobile_number(identifier)
    clauses = [User.username == identifier, User.email == identifier.lower()]
    if normalized_phone:
        clauses.append(User.phone.in_(authguard.stored_forms(normalized_phone)))
    return User.query.filter(db.or_(*clauses))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        identifier = request.form['username'].strip()
        password = request.form['password']

        # Guessing passwords used to be free: forty wrong tries in a row and
        # the forty-first still went through. Count them on the server.
        ip = authguard.client_ip()
        id_key = identifier.lower()
        wait = max(authguard.blocked_for('pw_fail_id', id_key),
                   authguard.blocked_for('pw_fail_ip', ip))
        if wait:
            flash('Too many attempts. Please try again in %d minute(s).'
                  % authguard.minutes(wait), 'error')
            return render_template('login.html'), 429

        # Resolve any local user matching the identifier (username/email/phone).
        local = logins_named(identifier).first()

        # Supabase is the identity provider for owner/admin accounts (anyone
        # with a Supabase uid) and for logging in by email. Local-only staff
        # (attendance users created by an admin) keep their local password.
        use_supabase = supabase_auth.enabled() and (local is None or local.supabase_uid)

        if use_supabase:
            email = local.email if local else identifier.lower()
            result = supabase_auth.sign_in(email, password)
            if not result['ok']:
                authguard.record('pw_fail_id', id_key)
                authguard.record('pw_fail_ip', ip)
                flash(result.get('error') or 'Invalid email or password', 'error')
                return render_template('login.html')
            user = _provision_from_supabase(result['user'])
        else:
            user = local if (local and local.check_password(password)) else None
            if not user:
                authguard.record('pw_fail_id', id_key)
                authguard.record('pw_fail_ip', ip)
                flash('Invalid username or password', 'error')
                return render_template('login.html')

        if (user.status or 'active') != 'active':
            flash('This account has been disabled. Please ask the owner.', 'error')
            return render_template('login.html')
        authguard.clear('pw_fail_id', id_key)
        sign_in(user)
        clear_login_otp_session()
        first = session.pop('new_owner', None) == user.id
        next_page = safe_redirect_target(request.args.get('next'), url_for('first_departments') if first else home_for(user))
        return redirect(next_page, code=303)
    else:
        clear_login_otp_session()
        if getattr(g, 'turned_out', False):
            logout_user()
            session['put_out'] = True
        if session.get('put_out'):
            # A phone asks for this screen more than once as it leaves. The
            # reason is on every answer, and alone, until somebody is in again.
            g.turned_out = True
            session.pop('_flashes', None)
            flash('The password was changed, or this login was switched off. Sign in again.', 'info')

    return render_template('login.html')

@app.route('/login/send-otp', methods=['POST'])
@csrf.exempt
def login_send_otp():
    payload = request.get_json(silent=True) or request.form
    mobile = normalize_mobile_number(payload.get('mobile'))

    if not mobile:
        return jsonify({
            'success': False,
            'message': _say('Please enter a valid 10-digit mobile number.')
        }), 400

    if not sms_enabled():
        return jsonify({
            'success': False,
            'message': _say('Sign-in by OTP is not available yet. Please use your password.')
        }), 503

    refused = _otp_send_gate('login', mobile)
    if refused:
        return refused
    authguard.record('otp_send_mobile', mobile)
    authguard.record('otp_send_ip', authguard.client_ip())

    # One way in for everyone: a number with no account gets a code too, and
    # becomes a new business once it is verified. Nobody has to know in
    # advance whether to "sign in" or "sign up".
    user = user_by_mobile(mobile)
    clear_login_otp_session()
    code = _issue_otp('login', mobile)
    session['login_otp_user_id'] = user.id if user else None
    if not _deliver_otp('login', mobile, code):
        clear_login_otp_session()
        return jsonify({
            'success': False,
            'message': _say('The code could not be sent just now. Please try again, or sign in with your password.')
        }), 503

    return jsonify({
        'success': True,
        'message': _say('OTP has been sent to your mobile number.'),
        'expires_in': authguard.OTP_TTL_SECONDS,
        'resend_after': authguard.OTP_RESEND_SECONDS,
    })

@app.route('/login/verify-otp', methods=['POST'])
@csrf.exempt
def login_verify_otp():
    payload = request.get_json(silent=True) or request.form
    mobile = normalize_mobile_number(payload.get('mobile'))
    otp_code = str(payload.get('otp', '')).strip()

    refused = _otp_check('login', mobile, otp_code)
    if refused:
        return refused

    user_id = session.get('login_otp_user_id')
    clear_login_otp_session()
    if not user_id:
        # A new number, now proven to belong to whoever holds the phone.
        # They have a few minutes to give a name; nothing is created before.
        session['signup_mobile'] = mobile
        session['signup_verified_at'] = now_ist().timestamp()
        session.modified = True
        return jsonify({
            'success': True,
            'new_user': True,
            'message': _say('Mobile number verified successfully.'),
        })
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({
            'success': False,
            'message': _say('Account not found for this OTP.')
        }), 404
    if (user.status or 'active') != 'active':
        return jsonify({
            'success': False,
            'message': _say('This account has been disabled. Please ask the owner.')
        }), 403

    sign_in(user)

    return jsonify({
        'success': True,
        'message': _say('OTP verified. Login successful.'),
        'redirect_url': home_for(user),
    })

@app.route('/register/details', methods=['POST'])
@csrf.exempt
def register_details():
    """The last step of OTP sign-up: a verified number gives its name."""
    payload = request.get_json(silent=True) or request.form
    mobile = session.get('signup_mobile')
    verified_at = session.get('signup_verified_at')
    if not mobile or not verified_at or \
            now_ist().timestamp() - float(verified_at) > SIGNUP_WINDOW_SECONDS:
        return jsonify({'success': False,
                        'message': _say('OTP expired. Please request a new OTP.')}), 400
    full_name = ' '.join((payload.get('full_name') or '').split())
    business = ' '.join((payload.get('business_name') or '').split())
    email = (payload.get('email') or '').strip().lower()
    if not full_name:
        return jsonify({'success': False, 'field': 'full_name',
                        'message': _say('Please enter your name.')}), 400
    if email and not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
        return jsonify({'success': False, 'field': 'email',
                        'message': _say('That email does not look right. Leave it empty if you have none.')}), 400
    if email and User.query.filter_by(email=email).first():
        return jsonify({'success': False, 'field': 'email',
                        'message': _say('Email already registered')}), 409
    if mobile_taken(mobile):
        return jsonify({'success': False,
                        'message': _say('Mobile number already registered')}), 409

    user = create_owner(full_name[:100], mobile, business[:120] or None, email or None)
    clear_register_otp_session()
    sign_in(user)
    return jsonify({'success': True, 'redirect_url': url_for('first_departments')})


@app.route('/register', methods=['GET', 'POST'])
def register():
    """Sign-up with a password, for while OTP sign-in is off.

    Five fields, two of them optional. It used to be nine: confirm-password
    is replaced by a show-password eye, and email is optional because many
    of the people this is for do not use one.
    """
    if sms_enabled() and request.method == 'GET':
        # With SMS on, the sign-in screen signs people up too.
        return redirect(url_for('login'))

    if request.method == 'POST':
        full_name = ' '.join((request.form.get('full_name') or '').split())
        mobile = normalize_mobile_number(request.form.get('mobile'))
        password = request.form.get('password') or ''
        workspace = ' '.join((request.form.get('business_name') or '').split())
        email = (request.form.get('email') or '').strip().lower()

        def again(message):
            flash(message, 'error')
            return render_template('register.html', form=request.form), 400

        if not full_name:
            return again('Please enter your name.')
        if not mobile:
            return again('Please enter a valid 10-digit mobile number.')
        if len(password) < 8:
            return again('Password must be at least 8 characters')
        if email and not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
            return again('That email does not look right. Leave it empty if you have none.')
        if mobile_taken(mobile):
            return again('Mobile number already registered')
        if email and User.query.filter_by(email=email).first():
            return again('Email already registered')

        if supabase_auth.enabled() and email:
            # With an email, Supabase keeps the password and can send a
            # reset link. Without one, the account is local, like staff.
            result = supabase_auth.sign_up(email, password, full_name)
            if not result['ok']:
                return again(result.get('error') or 'Could not complete registration. Please try again.')
            user = _provision_from_supabase(
                result['user'], full_name=full_name, phone=mobile,
                make_account=True, account_name=workspace or f"{full_name}'s Workspace",
            )
            if result.get('needs_confirmation'):
                session['new_owner'] = user.id      # login() asks for the departments then
                flash('Registration successful! Check your email to confirm your account, then log in.', 'success')
                return redirect(url_for('login'))
        else:
            user = create_owner(full_name[:100], mobile, workspace[:120] or None,
                                email or None, password)

        clear_register_otp_session()
        sign_in(user)
        return redirect(url_for('first_departments'), code=303)

    return render_template('register.html', form={})


@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        if 'code' in request.form:
            return recover_with_code()
        email = request.form.get('email', '').strip().lower()
        if not supabase_auth.enabled():
            # It used to say a link had been sent. Nothing sends any.
            flash('Password reset by email is not switched on in this app.', 'error')
            return redirect(url_for('forgot_password'))
        if email:
            redirect_to = url_for('reset_password', _external=True)
            supabase_auth.send_recovery(email, redirect_to)
        # Always report success so we never reveal which emails are registered.
        flash('If an account exists for that email, a password reset link has been sent.', 'success')
        return redirect(url_for('login'))
    return render_template('forgot_password.html',
                           email_reset=supabase_auth.enabled())


def owned_by_supabase(user):
    return bool(user.supabase_uid and supabase_auth.enabled())


def is_my_password(given):
    """Asked again before something a phone left lying signed in must not
    be enough for."""
    if owned_by_supabase(current_user):
        return supabase_auth.sign_in(current_user.email, given)['ok']
    return current_user.check_password(given)


def may_have_recovery_code(user):
    """An owner or manager whose password this server is able to change.

    Not staff: a munshi's or a mukadam's password is set by the owner, and a
    second way in for them would be one the owner does not know of.
    """
    return bool(user.is_authenticated and user.is_admin and (
        not owned_by_supabase(user) or supabase_auth.can_set_password()))


#: Compared against when nobody matches, so that a wrong number takes as long
#: as a wrong code and the time says nothing.
_NO_CODE = generate_password_hash(secrets.token_urlsafe(24))


def recover_with_code():
    """A new password for whoever holds the code written down on paper."""
    def again(message):
        flash(message, 'error')
        return render_template('forgot_password.html',
                               email_reset=supabase_auth.enabled())

    identifier = (request.form.get('username') or '').strip()
    code = authguard.plain_code(request.form.get('code'))
    password = request.form.get('new_password') or ''
    ip, id_key = authguard.client_ip(), identifier.lower()
    wait = max(authguard.blocked_for('rc_fail_id', id_key),
               authguard.blocked_for('rc_fail_ip', ip))
    if wait:
        return again('Too many attempts. Please try again in %d minute(s).'
                     % authguard.minutes(wait)), 429
    # Said before the code is looked at, so that a slip in the new password
    # does not cost the one use of the code.
    if len(password) < 8:
        return again('Password must be at least 8 characters long')
    if password != request.form.get('confirm_password'):
        return again('New passwords do not match')

    user = next((u for u in logins_named(identifier).all()
                 if u.is_admin and u.recovery_hash and u.status != 'disabled'), None) \
        if identifier else None
    right = check_password_hash(user.recovery_hash if user else _NO_CODE, code)
    if not user or not right:
        authguard.record('rc_fail_id', id_key)
        authguard.record('rc_fail_ip', ip)
        return again('That number and recovery code do not match.')

    if owned_by_supabase(user):
        result = supabase_auth.admin_set_password(user.supabase_uid, password)
        if not result['ok']:
            return again('Could not change password. Please try again.')
        user.sign_out_everywhere()
    else:
        user.set_password(password)
    user.recovery_hash = None
    user.recovery_made_at = None
    # Seen by whoever runs the business, should it not have been them.
    db.session.add(Notification(
        account_id=user.account_id, category='security',
        title='Password changed with the recovery code', body=user.full_name))
    db.session.commit()
    for bucket in ('rc_fail_id', 'pw_fail_id'):
        authguard.clear(bucket, id_key)
    flash('Password changed. Sign in with it, then make a new recovery code '
          'in Profile: the old one is used up.', 'success')
    return redirect(url_for('login'), code=303)


@app.route('/reset-password', methods=['GET'])
def reset_password():
    # The recovery link lands here with the token in the URL fragment; the
    # page's JS reads it and posts the new password to reset_password_submit.
    return render_template('reset_password.html')


@app.route('/reset-password', methods=['POST'])
@csrf.exempt
def reset_password_submit():
    data = request.get_json(silent=True) or request.form
    token = (data.get('access_token') or '').strip()
    new_password = data.get('password', '')
    if not token or len(new_password) < 8:
        return jsonify({'success': False, 'message': 'Invalid link or password too short (min 8 characters).'}), 400
    if not supabase_auth.enabled():
        return jsonify({'success': False, 'message': 'Password recovery is not available.'}), 400
    result = supabase_auth.update_password(token, new_password)
    if not result['ok']:
        return jsonify({'success': False, 'message': result.get('error') or 'Could not reset password. The link may have expired.'}), 400
    uid = (result.get('user') or {}).get('id')
    user = User.query.filter_by(supabase_uid=uid).first() if uid else None
    if user:
        user.sign_out_everywhere()
        db.session.commit()
    return jsonify({'success': True, 'message': 'Password updated. You can now log in.'})

@app.route('/logout', methods=['GET', 'POST'])
@login_required
def logout():
    # Signing out is a POST with the CSRF token. As a plain link, any other
    # site could sign a user out with an <img src=".../logout">. A GET (an
    # old bookmark, a stale page) just goes home instead.
    if request.method != 'POST':
        return redirect(home_for(current_user))
    sign_out()
    return redirect(url_for('login'), code=303)


@app.route('/api/sign_out', methods=['POST'])
@csrf.exempt
def sign_out_heard():
    """A sign-out as the phone tells of it (sw.js), at once or when there is a
    signal again. The screen it was pressed on may be from yesterday and its form
    token no good, so it comes without. What stands for it is a header, which
    another site cannot send here; nor does the cookie come with its requests."""
    if request.headers.get('X-Sign-Out') != '1':
        abort(400)
    if current_user.is_authenticated:
        sign_out()
    return jsonify({'success': True})

# Main Routes
@app.route('/')
def splash():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'), code=303)
    # Put out, and not somebody new: the front page would offer them an account.
    if getattr(g, 'turned_out', False) or session.get('put_out'):
        return redirect(url_for('login'))
    return render_template('splash.html', language_chosen=(
        session.get('lang') in i18n.LANGUAGES or request.cookies.get(LANGUAGE_COOKIE) in i18n.LANGUAGES))


@app.route('/privacy')
def privacy():
    """The privacy policy, public and without a login.

    Google Play will not publish an app without a privacy policy at a URL
    that opens for anybody, so it is served from the app itself: the URL
    exists the moment the server does, at https://<domain>/privacy, and it
    cannot drift out of step with a copy pasted onto some other site.

    ``?lang=hi`` / ``?lang=en`` picks the language for this page only and
    does not change the session, so the link Google is given always shows
    English however the reader's app is set.
    """
    lang = (request.args.get('lang') or '').strip().lower()
    updated = date(2026, 12, 25).strftime('%d %B %Y')
    # Set on the server, not written here: this repository keeps every address
    # it was ever given. Until they are set the page shows what is missing.
    publisher = {
        'name': os.environ.get('PUBLISHER_NAME') or '[COMPANY NAME]',
        'email': os.environ.get('PUBLISHER_EMAIL') or '[CONTACT EMAIL]',
        'address': os.environ.get('PUBLISHER_ADDRESS') or '[ADDRESS]',
    }
    if lang in ('hi', 'en'):
        # Rendered directly rather than through the session language, so the
        # two links at the foot of the page each show one language.
        return render_template('privacy.html', updated=updated, publisher=publisher,
                               current_lang=lang)
    return render_template('privacy.html', updated=updated, publisher=publisher)

def day_by_status(on_date):
    """{'present': 3, 'late': 1, ...} for that day.

    Only the workers "Total Workers" counts, so that present can never be
    more than the total.
    """
    return dict(db.session.query(AttendanceRecord.status, func.count()).join(
        Worker, AttendanceRecord.worker_id == Worker.id
    ).filter(
        AttendanceRecord.date == on_date,
        Worker.status == 'active',
    ).group_by(AttendanceRecord.status).all())


def present_today_count(on_date, by_status=None):
    """How many came to work. Someone who came late came."""
    by_status = by_status or day_by_status(on_date)
    return by_status.get('present', 0) + by_status.get('late', 0)


def still_to_mark(on_date):
    """How many workers nobody has marked for that day.

    Not the same as absent. Home called them absent, every morning until the
    register was filled, while payroll was paying the monthly ones for the
    day. Those who have not joined yet, and those whose site is shut, are not
    waiting to be marked. A munshi is told of his own workers.
    """
    marked = {worker_id for (worker_id,) in db.session.query(
        AttendanceRecord.worker_id).filter(AttendanceRecord.date == on_date)}
    return _waiting_for_a_mark(_visible_active_workers(on_date), marked, on_date)


def _waiting_for_a_mark(workers, marked, on_date):
    closures = ClosureDay.query.filter_by(date=on_date).all()
    count = 0
    for worker in workers:
        if worker.id not in marked:
            closure = closure_for_worker_on_date(worker, on_date, closures) if closures else None
            count += not (closure and not closure.allow_attendance)
    return count


#: After this many days without a backup, Home says so.
BACKUP_DAYS = 7


def backup_due():
    """What Home tells the owner about his backup, or None if all is well.

    {'days': 12} when the last one is that old, {'days': None} when the app
    knows of none. A business with nothing in it yet, or one that is only a
    few days old, is left alone. Staff cannot take one, so are not told.
    """
    if not current_user.is_admin or not current_user.account_id:
        return None
    account = db.session.get(Account, current_user.account_id)
    since = account and (account.last_backup_at or account.created_at)
    days = (today_ist() - since.date()).days if since else BACKUP_DAYS
    if not account or days < BACKUP_DAYS or not Worker.query.first():
        return None
    return {'days': days if account.last_backup_at else None}


#: Worked out once: the address does not change while the app runs.
DATABASE = database_home.home(app.config['SQLALCHEMY_DATABASE_URI'])

#: The business that runs the server, and when to look again.
_SERVER_OF = {'account': None, 'until': 0.0}


def runs_the_server():
    """Whether it is this owner's: the business with the most attendance
    written. Somebody who only has an account here can do nothing about the
    database, and is not frightened with it."""
    if not current_user.is_admin:
        return False
    if time.time() > _SERVER_OF['until']:
        # Not through the models: those see one business only (tenancy.py).
        whose = AttendanceRecord.__table__.c.account_id
        _SERVER_OF.update(until=time.time() + 3600, account=db.session.execute(
            db.select(whose).group_by(whose).order_by(func.count().desc(), whose).limit(1)).scalar())
    return _SERVER_OF['account'] in (None, current_user.account_id)


def database_since():
    """When it was made. Its name says so at Render; elsewhere it is at least
    as old as the first business in it."""
    return DATABASE.made or db.session.query(func.min(Account.created_at)).scalar()


def _database_mark():
    return '%s · %s' % (DATABASE.company, database_since().strftime('%d %b %Y'))


def database_paid_for():
    """The owner has said so, of this very database."""
    return Notification.query.filter_by(category='database', body=_database_mark()).first() is not None


def database_closing():
    """(shut, erased) if a free one would be shut some day soon, for whoever
    runs the server, until he says that it is paid for. Or None."""
    if DATABASE.company != 'Render' or not runs_the_server() or not database_since():
        return None
    days = database_home.closing(database_since(), today_ist())
    return days if days and not database_paid_for() else None


def about_the_database():
    """For Settings, to whoever runs the server. Never its address: that has
    the password in it."""
    if not runs_the_server() or not database_since():
        return None
    closing = database_closing()
    return {'company': DATABASE.company, 'since': database_since(), 'closing': closing,
            'outlived': not closing and not database_paid_for()}


@app.route('/settings/database_paid', methods=['POST'])
@admin_required
def database_paid():
    """A paid plan was taken at Render, which cannot be seen from here."""
    if database_closing():
        db.session.add(Notification(category='database', title='A paid plan was taken for the database',
                                    body=_database_mark(), is_read=True))
        db.session.commit()
        flash('Written down. The app will not remind you of the database again.', 'success')
    return redirect(url_for('notifications'))


def bell_notices():
    """What the owner should do some day, kept behind the bell and off Home."""
    return {'database_closing': database_closing(),
            'written_twice': written_twice(),
            'written_before': len(written_before()),
            'over_the_month': over_the_month(),
            'new_men': new_men_to_price(),
            'backup_due': backup_due(),
            'needs_recovery_code': (may_have_recovery_code(current_user)
                                    and not current_user.recovery_hash),
            'absence_not_asked': absence_not_asked(),
            'rates_changed': len(rates_changed_before()),
            'half_days_left': len(half_days_left()),
            'late_fine_not_asked': len(late_fine_not_asked()),
            'late_jobs': len(late_jobs()),
            'shift_not_written': (not company_shift().kept and Worker.query.filter(
                Worker.pay_type.in_(('daily', 'monthly')), Worker.status == 'active').first() is not None)}


#: What the owner has marked as read of the cards above: a note for each, which is
#: in no list, with how much there was of it. They stay where they are until they
#: are done. The bell counts one again when there is something new in it, or
#: after so many days.
SEEN, SEEN_DAYS = 'seen:', 7


def _newest(due):
    """A number that is higher when there is something new in a card: the newest
    of a list, or how many. A card that is only there or not is one."""
    if isinstance(due, list):
        return max(entry.id for one in due for entry in getattr(one, 'entries', [one]))
    return due if type(due) is int else 1


def cards_to_read():
    """{card: how much there is of it} for those the owner has not marked as read."""
    seen = {note.category: parse_int(note.body, 0) for note in Notification.query.filter(
        Notification.category.startswith(SEEN), Notification.created_at > now_ist() - timedelta(days=SEEN_DAYS))}
    due = {card: _newest(what) for card, what in bell_notices().items() if what}
    return {card: much for card, much in due.items() if much > seen.get(SEEN + card, 0)}


def waiting_behind_the_bell():
    if not current_user.is_admin:
        return 0
    return listed_notes().filter_by(is_read=False).count() + len(cards_to_read())


@app.route('/dashboard')
@login_required
def dashboard():
    today = today_ist()
    
    # Get statistics
    total_workers = Worker.query.filter_by(status='active').count()
    by_status = day_by_status(today)
    present_today = present_today_count(today, by_status)
    here = [w.id for w in _visible_active_workers(today)]
    
    # Today's attendance, most recent check-in first (absent/no-time rows last)
    recent_attendance = db.session.query(AttendanceRecord, Worker).join(
        Worker, AttendanceRecord.worker_id == Worker.id
    ).filter(AttendanceRecord.date == today).order_by(
        AttendanceRecord.check_in_time.desc().nullslast()
    ).limit(10).all()
    
    # Get upcoming closure days
    upcoming_closures = ClosureDay.query.filter(
        ClosureDay.date >= today
    ).order_by(ClosureDay.date).limit(5).all()
    
    return render_template('dashboard.html',
                         bell_count=waiting_behind_the_bell(),
                         total_workers=total_workers,
                         nobody_yet=not total_workers and Worker.query.first() is None,
                         present_today=present_today,
                         absent_today=by_status.get('absent', 0),
                         leave_today=by_status.get('leave', 0),
                         to_mark=still_to_mark(today),
                         day_marks=_day_marks(AttendanceRecord.query.filter_by(
                             date=today).all(), here),
                         attendance_percentage=round((present_today/total_workers*100) if total_workers > 0 else 0, 1),
                         recent_attendance=recent_attendance,
                         upcoming_closures=upcoming_closures,
                         today=today)

@app.route('/workers')
@login_required
def workers():
    search = (request.args.get('search') or '').strip()
    department = request.args.get('department', '')
    # Those who have left. They were on no list at all: "keeps all records",
    # and nowhere to open them from.
    left = current_user.is_admin and request.args.get('left') == '1'
    
    query = Worker.query.filter_by(status='inactive' if left else 'active')
    
    if search:
        # icontains, not contains: on the live database, which is not the one
        # the tests run on, "ramu" did not find "Ramu" nor "co001" CO001.
        query = query.filter(
            db.or_(
                Worker.full_name.icontains(search, autoescape=True),
                Worker.worker_id.icontains(search, autoescape=True),
                Worker.phone.icontains(search, autoescape=True)
            )
        )
    
    if department:
        query = query.filter_by(department=department)
    
    # Paged. Rendering the whole roster produced a 15.8MB page at 5,000
    # workers and took 825ms server-side before the phone had drawn anything;
    # a supervisor scrolling for one name does not need the other 4,999.
    # Site-restricted users are filtered after the query, so the page is
    # filled to size rather than trusting the database count.
    page = max(1, parse_int(request.args.get('page'), 1))
    visible = []
    scanned = 0
    batch = WORKERS_PER_PAGE * 4
    ordered = query.order_by(Worker.full_name)
    while True:
        chunk = ordered.limit(batch).offset(scanned).all()
        if not chunk:
            break
        scanned += len(chunk)
        visible.extend(w for w in chunk if worker_visible_to_user(w, current_user))
        if len(visible) >= page * WORKERS_PER_PAGE + 1:
            break
        if len(chunk) < batch:
            break

    # A page past the end used to render the "No Workers Found" empty state —
    # "Start by adding your first worker to the system" on a roster of 58 —
    # and the pager is inside that same branch, so there was no Previous
    # link and no way back. Reachable by a stale bookmark, or by deleting
    # enough workers while standing on the last page. Land on the last real
    # page instead; somebody asking for page 9 of 2 wants the workers.
    if page > 1 and visible and (page - 1) * WORKERS_PER_PAGE >= len(visible):
        page = (len(visible) + WORKERS_PER_PAGE - 1) // WORKERS_PER_PAGE

    start = (page - 1) * WORKERS_PER_PAGE
    workers_list = visible[start:start + WORKERS_PER_PAGE]
    has_next = len(visible) > start + WORKERS_PER_PAGE
    departments = db.session.query(Worker.department).distinct().all()

    # What each has had this month, said in the box where the next is written:
    # the sum Transactions calls "Advances", of one worker.
    had, today = {}, today_ist()
    if current_user.is_admin and workers_list and not left:
        had = {worker_id: round(float(total), 2) for worker_id, total in db.session.query(
            WorkerTransaction.worker_id, func.sum(WorkerTransaction.amount)).filter(
                WorkerTransaction.worker_id.in_([w.id for w in workers_list]),
                WorkerTransaction.txn_type.in_(TRANSACTION_DEDUCTION_TYPES),
                WorkerTransaction.status == 'active',
                WorkerTransaction.date >= today.replace(day=1),
                WorkerTransaction.date <= today).group_by(WorkerTransaction.worker_id)}

    return render_template('workers.html',
                         workers=[terms.on(w, today) for w in workers_list],
                         had=had, today=today,
                         departments=[d[0] for d in departments],
                         search=search,
                         selected_department=department,
                         left=left,
                         here_count=Worker.query.filter_by(status='active').count(),
                         left_count=(Worker.query.filter_by(status='inactive').count()
                                     if current_user.is_admin else 0),
                         page=page,
                         has_next=has_next,
                         has_prev=page > 1,
                         shown_from=start + 1 if workers_list else 0,
                         shown_to=start + len(workers_list))

def _ledger_month(worker, year, month, records):
    """One month's figures for the ledger, from the payroll code itself.

    Deliberately the same calculate_pay_summary the payroll screen uses:
    a statement that did its own arithmetic could disagree with the payslip
    it is summarising, and the worker would be right to trust neither.
    """
    start = date(year, month, 1)
    end = date(year, month, _cal.monthrange(year, month)[1])
    summary = calculate_pay_summary(worker, records, start, end, hours=False)
    gross = round(summary['base_pay'] + summary['overtime_pay']
                  + summary['transaction_earnings'], 2)
    # What the month's wage is reduced by before anybody is owed anything:
    # PF, ESI, a late-policy cut, an unpaid leave cut, a project delay
    # penalty. These come off the wage itself, so the statement has to know
    # about them or it says a man is owed more than his own payslip does.
    #
    # Transaction deductions — an advance, a loan, a recovery — are
    # deliberately NOT in this figure, even though calculate_pay_summary
    # reports them under 'deductions' as well. The ledger allocates every
    # advance against the months it belongs to itself, as money already
    # handed over. Counting them here too would take the same ₹5,000 off
    # twice: once off what the month was worth, and again as a payment made.
    deductions = round(summary['deductions'], 2)
    return gross, deductions, summary['estimated_pay'], summary['round_how'], summary['paise']


def worker_ledger(worker, upto=None, allocation=None, money=None):
    """The running account for one worker. See ledger.py for the rules."""
    upto = upto or today_ist()
    how, first = _round_answer()
    return ledger.build(worker, upto=upto,
                        compute_month=_ledger_month,
                        allocation=allocation or _dues_allocation(), money=money,
                        whole=how if how and upto >= first else None)


@app.route('/worker/<int:worker_id>/account')
@login_required
def worker_account(worker_id):
    """What this worker has earned, drawn and is still owed.

    Separate from the payslip on purpose. A payslip answers "what was this
    month worth"; this answers "how much is still mine", which is the
    question asked at the gate and the one an unpaid month makes impossible
    to answer from the monthly screens alone.
    """
    worker = tenant_get_or_404(Worker, worker_id)
    # Their own account, checked in may_see_pay and not in worker_visible_to_user.
    # A worker login is scoped through supervisor_team_ids, which excludes
    # the person themselves on purpose — that is what stops a mukadam
    # marking their own attendance — so a labourer asking for their own
    # statement would otherwise be refused their own page. Widening the
    # shared helper would also have widened the attendance screens.
    if not may_see_pay(worker):
        flash('Please ask the owner to make changes.', 'restricted')
        return redirect(url_for('workers'))
    statement = worker_ledger(worker)
    return render_template('worker_account.html', worker=worker,
                           statement=statement, today=today_ist(),
                           type_labels=TRANSACTION_TYPE_LABELS,
                           mode_labels=PAYMENT_MODE_LABELS,
                           allocation_labels=ALLOCATION_LABELS,
                           ack_of=_ack_describer(),
                           may_ack=lambda t: may_acknowledge(current_user, t),
                           month_names=MONTH_NAMES)


#: Building one statement means a payroll calculation per month per worker,
#: so the cost is per worker-month and not per worker. Measured on this
#: machine: 10ms per worker over a three-month history, so 300 workers three
#: months in is about 3 seconds, and the same 300 two years in would be far
#: worse. Capped, oldest-joined first, with the screen saying plainly when
#: it has stopped counting — better than a page that quietly truncates.
#: If this becomes the slow screen, the fix is to stop recomputing settled
#: months rather than to raise the cap.
DUES_WORKER_CAP = 300


def _prefetch_dues_months(workers, upto):
    """Warm the per-month caches for the whole roster, once per month.

    The dues screen walks every worker's whole employment month by month,
    and each of those months ran calculate_pay_summary, which asks the
    database for that one worker's transactions and leave counters. Twelve
    workers over seven months came to 494 queries — 41 each — and only
    19ms of that was the database. The rest was the round trips.

    prefetch_period_transactions and prefetch_leave_ledgers already load a
    month for a whole roster in one query each; the payroll screen has
    called them since it was paged. This screen never did, so it asked for
    the same month twelve times over. Priming them per month turns
    workers x months lookups into months, and every later call answers
    from memory.

    Nothing about the figures changes: the caches are what the per-worker
    helpers read first, and they hold exactly what those helpers would
    have fetched.
    """
    if not workers:
        return
    starts = [w.pay_start for w in workers if w.join_date]
    if not starts:
        return
    worker_ids = [w.id for w in workers]
    span = list(ledger.months_between(min(starts), upto))
    if not span:
        return
    months = [(date(y, mo, 1), date(y, mo, _cal.monthrange(y, mo)[1]))
              for y, mo in span]
    earliest, latest = months[0][0], months[-1][1]

    # Three queries for the whole span, not three per month.
    #
    # Calling the per-month prefetches in a loop was the first cut and it
    # halved the screen, but then became the largest thing on it: 31 months
    # x 4 queries, and the cost was not the database — 14ms of SQL against
    # 230ms of wall time — it was building 124 SQLAlchemy queries. So the
    # span is fetched once and bucketed in Python, and the same two caches
    # are filled for every month, which is all the per-worker helpers read.

    txn_cache = getattr(g, '_txn_period_cache', None)
    if txn_cache is None:
        txn_cache = g._txn_period_cache = {}
    by_month_txns = {key: {wid: [] for wid in worker_ids} for key in months}
    for txn in WorkerTransaction.query.filter(
        WorkerTransaction.worker_id.in_(worker_ids),
        WorkerTransaction.status == 'active',
        WorkerTransaction.date >= earliest,
        WorkerTransaction.date <= latest,
    ).order_by(WorkerTransaction.date).all():
        key = (date(txn.date.year, txn.date.month, 1),
               date(txn.date.year, txn.date.month,
                    _cal.monthrange(txn.date.year, txn.date.month)[1]))
        if key in by_month_txns:
            by_month_txns[key][txn.worker_id].append(txn)
    txn_cache.update(by_month_txns)

    # Leave: one row per adjustment and one per leave day, counted here.
    # used_before is cumulative, so the months are walked in order and the
    # running total carried forward rather than re-counted per month.
    adjustments = db.session.query(
        LeaveAdjustment.worker_id, LeaveAdjustment.days,
        LeaveAdjustment.effective_date, LeaveAdjustment.created_at,
    ).filter(LeaveAdjustment.worker_id.in_(worker_ids)).all()

    leave_days = db.session.query(
        AttendanceRecord.worker_id, AttendanceRecord.date,
    ).filter(
        AttendanceRecord.worker_id.in_(worker_ids),
        AttendanceRecord.status == 'leave',
    ).all()

    # Leave taken before the span starts counts towards used_before for
    # every month in it, so it is seeded rather than ignored.
    carried = {wid: 0 for wid in worker_ids}
    in_month = {key: {wid: 0 for wid in worker_ids} for key in months}
    for worker_id, taken in leave_days:
        if taken < earliest:
            carried[worker_id] = carried.get(worker_id, 0) + 1
            continue
        key = (date(taken.year, taken.month, 1),
               date(taken.year, taken.month,
                    _cal.monthrange(taken.year, taken.month)[1]))
        if key in in_month:
            in_month[key][worker_id] = in_month[key].get(worker_id, 0) + 1

    # Closures, for both of the caches that hold them. These are keyed by
    # period like the others but are not per worker, so they were the one
    # group left that grew with the length of somebody's employment rather
    # than with the size of the roster — 31 of the 73 remaining queries.
    all_closures = ClosureDay.query.filter(
        ClosureDay.date >= earliest, ClosureDay.date <= latest).all()
    by_month_closures = {key: [] for key in months}
    for closure in all_closures:
        key = (date(closure.date.year, closure.date.month, 1),
               date(closure.date.year, closure.date.month,
                    _cal.monthrange(closure.date.year, closure.date.month)[1]))
        if key in by_month_closures:
            by_month_closures[key].append(closure)

    closure_cache = getattr(g, '_closure_period_cache', None)
    if closure_cache is None:
        closure_cache = g._closure_period_cache = {}
    all_closure_cache = getattr(g, '_all_closure_period_cache', None)
    if all_closure_cache is None:
        all_closure_cache = g._all_closure_period_cache = {}
    for key, found in by_month_closures.items():
        # _attendance_closures_in_period holds only the ones that still
        # allow attendance; _closures_in_period holds every one. Same rows,
        # two different questions.
        closure_cache.setdefault(key, [c for c in found if c.allow_attendance])
        all_closure_cache.setdefault(key, found)

    leave_cache = getattr(g, '_leave_ledger_cache', None)
    if leave_cache is None:
        leave_cache = g._leave_ledger_cache = {}
    running = dict(carried)
    for key in months:
        period_start, period_end = key
        period_end_ts = datetime.combine(period_end, datetime.max.time())
        ledgers = {}
        for wid in worker_ids:
            # The same window _leave_adjustment_window builds in SQL: an
            # adjustment with no effective date is bounded by when it was
            # entered, so one typed in later cannot leak into a month that
            # has already closed.
            manual = sum(
                float(days or 0.0) for a_wid, days, eff, created in adjustments
                if a_wid == wid and (
                    eff <= period_end if eff is not None
                    else (created is not None and created <= period_end_ts))
            )
            ledgers[wid] = {
                'manual_adjustment': manual,
                'used_before': running.get(wid, 0),
                'used_this_month': in_month[key].get(wid, 0),
            }
        leave_cache[key] = ledgers
        for wid in worker_ids:
            running[wid] = running.get(wid, 0) + in_month[key].get(wid, 0)


def workers_with_accounts():
    """(workers, whether there were too many): those at work and those who left.

    Counted apart, those who left last first: everybody who ever worked here
    was in the one count, oldest first, so after some years of men coming
    and going it was the ones at work today who fell off the end of it."""
    here = Worker.query.filter_by(status='active').order_by(
        Worker.join_date, Worker.id).limit(DUES_WORKER_CAP + 1).all()
    left = Worker.query.filter(Worker.status == 'inactive').order_by(
        func.coalesce(Worker.left_on, Worker.join_date).desc(), Worker.id.desc()).limit(DUES_WORKER_CAP + 1).all()
    return here[:DUES_WORKER_CAP] + left[:DUES_WORKER_CAP], max(len(here), len(left)) > DUES_WORKER_CAP


def _company_dues(upto=None, allocation=None):
    """Every active worker's arrears, worst first.

    The running account already existed and was reachable from exactly one
    place: one worker's own page. An owner with forty people had to open
    forty screens to learn what the payroll liability was, which means
    nobody did, which means the number nobody knew was the most important
    one in the business.
    """
    upto = upto or today_ist()
    allocation = allocation or _dues_allocation()

    # Everybody on the roll, and everybody who has left — not only the
    # active ones.
    #
    # This screen exists to answer "who is still owed money". Listing only
    # active workers answered a different question, and got the first one
    # exactly backwards on the case that matters most: a man who is let go
    # in the middle of a month, holding three months of arrears, is marked
    # inactive and his debt disappears from the one screen that is supposed
    # to show debts. Nobody is reminded of it again.
    #
    # Someone who has left and is square is dropped below, after the
    # arithmetic, because there is no cheap way to ask the database for it
    # — the outstanding figure comes out of the ledger, not a column. So
    # they cost a statement each and then go. Worth it: the alternative is
    # a screen that quietly forgets people the day they stop coming in.
    workers, capped = workers_with_accounts()

    _prefetch_dues_months(workers, upto)
    given = ledger.money_of(workers, upto)

    rows = []
    for worker in workers:
        statement = worker_ledger(worker, upto=upto, allocation=allocation, money=given[worker.id])
        rows.append({
            'worker': worker,
            'worker_id': worker.worker_id,
            'full_name': worker.full_name,
            'department': worker.department or '',
            'phone': worker.phone or '',
            'opening': statement['opening'],
            'earned': statement['earned'],
            'drawn': statement['drawn'],
            'settled': statement['settled'],
            'round_off': statement['round_off'],
            'outstanding': statement['outstanding'],
            'open_months': statement['open_months'],
            'oldest_open': statement['oldest_open'] or '',
            # Where to send it, if anywhere. An amount owed with no way to
            # pay it is the pair of facts an owner needs together.
            'has_payment_details': worker.has_payment_details,
            # So the screen can say so rather than listing him as though
            # he turned up this morning.
            'has_left': worker.status != 'active',
            'no_last_day': worker.salary_still_runs,
        })

    # Who has had more than he has earned, gone or still here. That is the
    # owner's own money, and it was on no list; it only made the sum owed to
    # the others look smaller.
    took_more = sorted((r for r in rows if r['outstanding'] < -ledger.EPSILON), key=lambda r: r['outstanding'])
    # A worker who has left and is owed nothing is not news. One who has
    # left owing nothing to nobody but who is still owed stays, in red,
    # until he is paid.
    rows = [r for r in rows
            if not r['has_left'] or r['outstanding'] > ledger.EPSILON]

    # Worst first: the question is who to pay next, and that is whoever is
    # owed most and has been waiting longest.
    rows.sort(key=lambda r: (-r['outstanding'], -r['open_months'],
                             r['full_name'] or ''))
    owed = [r for r in rows if r['outstanding'] > ledger.EPSILON]
    return {
        'rows': rows,
        'owed': owed,
        # What has to be paid: the sum of the list the screen shows.
        'total_to_pay': round(sum(r['outstanding'] for r in owed), 2),
        'took_more': took_more,
        'total_took_more': round(-sum(r['outstanding'] for r in took_more), 2),
        'total_outstanding': round(sum(r['outstanding'] for r in rows), 2),
        'total_opening': round(sum(r['opening'] for r in rows), 2),
        'total_earned': round(sum(r['earned'] for r in rows), 2),
        'total_drawn': round(sum(r['drawn'] for r in rows), 2),
        'total_settled': round(sum(r['settled'] for r in rows), 2),
        'total_round_off': round(sum(r['round_off'] for r in rows), 2),
        'owed_count': len(owed),
        'worker_count': len(rows),
        'no_details': sum(1 for r in owed if not r['has_payment_details']),
        'allocation': allocation,
        'capped': capped,
        'cap': DUES_WORKER_CAP,
    }


@app.route('/dues')
@admin_required
def dues():
    """What the company owes its workers, on one screen."""
    summary = _company_dues()
    return render_template('dues.html', summary=summary, today=today_ist(),
                           allocation_labels=ALLOCATION_LABELS)


DUES_COLUMNS = [
    ('Worker ID', 'worker_id', None, 12),
    ('Full Name', 'full_name', None, 26),
    ('Department', 'department', None, 16),
    ('Phone', 'phone', None, 14),
    ('Old Balance', 'opening', 'money', 14),
    ('Earned', 'earned', 'money', 14),
    ('Advances Taken', 'drawn', 'money', 15),
    ('Wages Paid', 'settled', 'money', 14),
    ('Still Owed', 'outstanding', 'money', 14),
    ('Months Open', 'open_months', 'int', 12),
    ('Oldest Unpaid', 'oldest_open', None, 16),
    ('Payment Details', 'payment_details_text', None, 16),
]


TOOK_MORE_COLUMNS = [
    ('Worker ID', 'worker_id', None, 12), ('Full Name', 'full_name', None, 26), ('Phone', 'phone', None, 14),
    ('Took More By', 'more', 'money', 14), ('Now', 'here', None, 14),
]


@app.route('/dues/export.xlsx')
@admin_required
def dues_export_xlsx():
    """The arrears sheet, for the person who signs the cheques."""
    summary = _company_dues()
    rows = []
    for row in summary['rows']:
        rows.append(dict(row,
                         payment_details_text=('On file'
                                               if row['has_payment_details']
                                               else 'Missing')))
    totals = {
        'full_name': i18n.counted('TOTAL — %d worker(s)' % summary['worker_count']),
        'opening': summary['total_opening'],
        'earned': summary['total_earned'],
        'drawn': summary['total_drawn'],
        'settled': summary['total_settled'],
        'round_off': summary['total_round_off'],
        'outstanding': summary['total_outstanding'],
        'oldest_open': '%d owed' % summary['owed_count'],
    }
    wb = excel.new_workbook()
    ws = wb.create_sheet('Dues')
    excel.write_sheet(
        ws, _with_round_off(DUES_COLUMNS, rows, 'outstanding'), rows,
        title='Wages Still Owed — as at %s' % today_ist().strftime('%d %b %Y'),
        subtitle='Generated %s · %s'
                 % (now_ist().strftime('%d %b %Y, %I:%M %p'),
                    ALLOCATION_LABELS[summary['allocation']]['sheet']),
        company=_company_name(), totals=totals)
    if summary['took_more']:
        excel.write_sheet(
            wb.create_sheet('Took more'), TOOK_MORE_COLUMNS,
            [dict(row, more=-row['outstanding'], here='Has left' if row['has_left'] else 'Works here')
             for row in summary['took_more']],
            title='Took more than they earned — as at %s' % today_ist().strftime('%d %b %Y'),
            subtitle='What is to come back, or to be worked off',
            company=_company_name(),
            totals={'full_name': i18n.counted('TOTAL — %d worker(s)' % len(summary['took_more'])),
                    'more': summary['total_took_more']})
    return _xlsx_response(
        wb, 'wages_owed_%s.xlsx' % today_ist().strftime('%Y_%m_%d'))


@app.route('/worker/<int:worker_id>')
@login_required
def worker_profile(worker_id):
    worker = tenant_get_or_404(Worker, worker_id)

    if not worker_visible_to_user(worker, current_user):
        flash('Please ask the owner to make changes.', 'restricted')
        return redirect(url_for('attendance'))

    # Get recent attendance
    recent_attendance = AttendanceRecord.query.filter_by(
        worker_id=worker_id
    ).order_by(AttendanceRecord.date.desc()).limit(30).all()

    # Calculate statistics
    today = today_ist()
    worker = terms.on(worker, today)
    this_month = today.replace(day=1)
    month_attendance = AttendanceRecord.query.filter(
        AttendanceRecord.worker_id == worker_id,
        AttendanceRecord.date >= this_month,
        AttendanceRecord.status == 'present'
    ).count()

    # Leave ledger (salaried workers)
    _, month_days = _cal.monthrange(today.year, today.month)
    leave_balance = None
    if worker.pay_type == 'monthly' and worker.leave_policy_enabled:
        leave_balance = calculate_leave_balance(worker, this_month, this_month.replace(day=month_days))

    recent_transactions = WorkerTransaction.query.filter_by(
        worker_id=worker_id, status='active'
    ).order_by(WorkerTransaction.date.desc()).limit(10).all()

    projects = Project.query.filter(Project.status != 'archived').order_by(Project.name).all()
    sites = Site.query.filter_by(status='active').order_by(Site.name).all()
    tasks = WorkTask.query.filter(WorkTask.status != 'archived').order_by(WorkTask.name).all()

    # Salary policy pane: only meaningful for a fixed monthly salary, and the
    # screen needs to say whether this worker departs from the company rule.
    salary_override = SalaryPolicy.query.filter_by(worker_id=worker.id).first()
    effective_policy = resolve_salary_policy(worker)
    salary_preview = None
    if worker.pay_type == 'monthly' and may_see_pay(worker):
        _today = today_ist()
        _ps = date(_today.year, _today.month, 1)
        _pe = date(_today.year, _today.month,
                   _cal.monthrange(_today.year, _today.month)[1])
        _recs = AttendanceRecord.query.filter(
            AttendanceRecord.worker_id == worker.id,
            AttendanceRecord.date >= _ps, AttendanceRecord.date <= _pe).all()
        salary_preview = _salary_of_month(worker, _recs, _ps, _pe)

    # What a permanent delete would actually destroy. "This will erase all
    # their records" is true and tells an employer nothing he can weigh;
    # 64 attendance rows and 2 paid months is a fact that stops a hand.
    # Three counts on an indexed foreign key, on a screen for one worker.
    return render_template('worker_profile.html',
                         worker=worker,
                         coming=terms_coming(worker), spells=past_terms(worker) if may_see_pay(worker) else [],
                         first_rate=may_see_pay(worker) and terms.never_priced(worker),
                         history=worker_history(worker),
                         last_day_guess=last_day_guess(worker), today_iso=today_ist().isoformat(),
                         worker_login=User.query.filter_by(
                             worker_id=worker.id, role='worker').first(),
                         salary_override=salary_override,
                         effective_policy=effective_policy,
                         effective_policy_rows=salary.describe(dict(effective_policy, round_last=_round_answer()[0])),
                         salary_preview=salary_preview,
                         salary_labels=salary.LABELS,
                         recent_attendance=recent_attendance,
                         month_attendance=month_attendance,
                         leave_balance=leave_balance,
                         recent_transactions=recent_transactions,
                         see_pay=may_see_pay(worker), ask_above=ask_above(worker),
                         projects=projects,
                         sites=sites,
                         tasks=tasks,
                         txn_earning_types=TRANSACTION_EARNING_TYPES,
                         txn_deduction_types=TRANSACTION_DEDUCTION_TYPES)

def generate_worker_id(department):
    """Next free employee ID for this department, within this workspace.

    IDs are unique per workspace (see the composite constraint on Worker), so
    the scan below runs through the tenant filter and two workspaces can both
    hold a CI001. Malformed legacy IDs are skipped rather than resetting the
    sequence to 1 and colliding.
    """
    # English letters and digits only: the ID is typed at the gate, where the
    # keyboard has nothing else. निर्माण used to give नि001.
    letters = re.sub('[^A-Za-z0-9]', '', department or '')
    dept_prefix = letters[:2].upper() if len(letters) > 1 else 'GN'
    taken = {
        w.worker_id for w in
        Worker.query.filter(Worker.worker_id.like(f'{dept_prefix}%')).all()
    }

    next_num = 1
    for worker_id in taken:
        try:
            next_num = max(next_num, int(worker_id[2:]) + 1)
        except (ValueError, TypeError):
            continue

    candidate = f"{dept_prefix}{next_num:03d}"
    while candidate in taken:
        next_num += 1
        candidate = f"{dept_prefix}{next_num:03d}"
    return candidate

def generate_qr_code(worker_id):
    """Generate QR code for worker"""
    qr = qrcode.QRCode(version=1, box_size=10, border=5)
    qr.add_data(f"SMARTWORKER:{worker_id}")
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="black", back_color="white")
    
    # Convert to base64 string
    buffered = io.BytesIO()
    img.save(buffered, format="PNG")
    img_str = base64.b64encode(buffered.getvalue()).decode()
    
    return f"data:image/png;base64,{img_str}"

def calculate_attendance_summary(attendance_records):
    summary = {
        'present_days': 0,
        'absent_days': 0,
        'late_days': 0,
        'leave_days': 0,
        'total_marked_days': 0,
    }
    for record in attendance_records:
        if record.status == 'present':
            summary['present_days'] += 1
        elif record.status == 'absent':
            summary['absent_days'] += 1
        elif record.status == 'late':
            summary['late_days'] += 1
        elif record.status == 'leave':
            summary['leave_days'] += 1
    summary['total_marked_days'] = (
        summary['present_days']
        + summary['absent_days']
        + summary['late_days']
        + summary['leave_days']
    )
    return summary

def _attendance_closures_in_period(period_start, period_end):
    """Closure days that still allow attendance, cached per request.

    Payroll asks for this once per worker with the same month boundaries every
    time, so the cache turns a per-worker query into a single one.
    """
    cache = getattr(g, '_closure_period_cache', None)
    if cache is None:
        cache = g._closure_period_cache = {}
    key = (period_start, period_end)
    if key not in cache:
        cache[key] = ClosureDay.query.filter(
            ClosureDay.date >= period_start,
            ClosureDay.date <= period_end,
            ClosureDay.allow_attendance == True,
        ).all()
    return cache[key]


def _closures_in_period(period_start, period_end):
    """Every closure in the period, cached per request.

    _attendance_closures_in_period above returns only the ones that still
    allow attendance, because that is what closure bonus pay is about.
    Counting days nobody marked needs the other kind too — a day the plant
    was shut is the one day nobody can be charged for.
    """
    cache = getattr(g, '_all_closure_period_cache', None)
    if cache is None:
        cache = g._all_closure_period_cache = {}
    key = (period_start, period_end)
    if key not in cache:
        cache[key] = ClosureDay.query.filter(
            ClosureDay.date >= period_start,
            ClosureDay.date <= period_end,
        ).all()
    return cache[key]


def half_day_closure_dates(worker, period_start, period_end):
    """The days in this period the office shut at half day for this worker.

    A half-day closure is the employer sending everybody home early. Nobody
    is charged for it: a monthly salary is not cut for the day, marked
    absent or not marked at all, and a daily-wage worker who came in is
    paid the full day rather than the half-day rate their hours would give.
    """
    if not has_app_context():
        return set()
    return {
        c.date for c in _closures_in_period(period_start, period_end)
        if getattr(c, 'half_day', False) and closure_applies_to_worker(c, worker)
    }


def on_half_day_closure(worker, on_date):
    if not on_date:
        return False
    start = on_date.replace(day=1)
    end = start.replace(day=_cal.monthrange(start.year, start.month)[1])
    return on_date in half_day_closure_dates(worker, start, end)


def count_unmarked_days(worker, records, period_start, period_end):
    """Days of this period that went by with no attendance row at all.

    Counted here rather than in salary.py because it needs today's date
    and the closure calendar, and that module is deliberately kept clear
    of both. What it answers is "how many days did nobody record", which
    is a fact about the month whatever the employer then does with it.

    Three kinds of day are never counted, and each one would be unfair in
    a different way:

      * days still to come. Docking somebody on the 12th for the 20th is
        not a policy, it is a bug. The window stops at today.
      * days before they joined. They were not employed.
      * days the plant was shut with attendance locked. Nobody could come
        in, so nobody can be marked absent for it. A closure that still
        allows attendance is an ordinary working day here, because work
        was possible on it.
    """
    start = period_start
    if worker.pay_start and worker.pay_start > start:
        start = worker.pay_start
    end = min(period_end, today_ist(), getattr(worker, 'left_on', None) or period_end)
    if end < start:
        return 0

    marked = {r.date for r in (records or []) if r.date}
    shut = {
        c.date for c in _closures_in_period(period_start, period_end)
        if not c.allow_attendance and closure_applies_to_worker(c, worker)
    }
    # A half-day closure is not charged either: the employer shut early.
    shut |= half_day_closure_dates(worker, period_start, period_end)

    unmarked = 0
    day = start
    while day <= end:
        if day not in marked and day not in shut:
            unmarked += 1
        day += timedelta(days=1)
    return unmarked


def _absence_answer():
    """(rule, first day, free days): what the owner said an absence costs.

    Once per request. The screen that asks puts an answer that is not saved
    yet in its place, to show what it would do."""
    if not hasattr(g, '_absence_answer'):
        row = CompanySetting.query.first()
        g._absence_answer = ((row.absence_rule, row.absence_from, row.absence_free_days)
                             if row and row.absence_rule in ('cut', 'full') else (None, None, None))
    return g._absence_answer


def _round_answer():
    """(how, first day): the way the owner wants the last sum of a month in whole
    rupees (salary.WHOLE), and the month it starts with. (None, None) while there
    is no answer, or when it was to leave it as it comes.

    Once per request, as _absence_answer: a screen may put its own in its place."""
    if not hasattr(g, '_round_answer'):
        row = CompanySetting.query.first()
        g._round_answer = ((row.round_last, row.round_from)
                           if row and row.round_last in salary.WHOLE and row.round_from else (None, None))
    return g._round_answer


def _fine_answer():
    """(how much of a day the fine for coming late may take, first day): 'day', not
    more than that day was worth, or 'keep', the whole fine. (None, None) while the
    owner has not said, and then it is the whole fine too.

    Once per request, as _absence_answer: a screen may put its own in its place."""
    if not hasattr(g, '_fine_answer'):
        row = CompanySetting.query.first()
        g._fine_answer = (row.fine_stops, row.fine_stops_from) if row and row.fine_stops else (None, None)
    return g._fine_answer


def _fined_above_from(then):
    """Who comes before this minute of the day cannot be fined more than the day is
    worth, on these terms: no day at work is worth less than half of one. 0: it may be
    on any day. None: on none."""
    fine, kind = float(then.late_deduction_per_day or 0), (then.late_deduction_type or 'day').lower()
    if (not then.late_policy_enabled or not fine or then.pay_type == 'project'
            or then.pay_type == 'daily' and then.late_free_minutes is not None):      # it stops by itself
        return None
    least = {'daily': min(float(then.daily_rate or 0) / 2, _half_of(then)),
             'monthly': float(then.monthly_salary or 0) / 31 / 2}.get(then.pay_type, 0)
    if kind not in ('minute', 'hour'):
        return 0 if fine > least else None
    if not then.start_time:
        return None
    if not least or not then.end_time or then.end_time <= then.start_time:            # past midnight
        return 0
    return then.start_time.hour * 60 + then.start_time.minute + least / (fine / 60 if kind == 'hour' else fine)


def fines_above_pay(since):
    """[(worker, [(day, its fine, what the day was worth)])] since a day: a man paid
    ₹389 for it was fined ₹600. By the worker's own rule, whatever the owner has said
    (settings_late_fine), and not in a month that is paid: that is as it was paid.

    Home asks each time it is opened, so only the days on which somebody came late
    enough for it are read."""
    fined, any_day, soonest = [], [], []
    for worker in Worker.query.filter(db.or_(
            db.and_(Worker.late_policy_enabled.is_(True), Worker.late_deduction_per_day > 0),
            Worker.id.in_(db.session.query(WorkerTerms.worker_id).filter(WorkerTerms.until >= since)))).order_by(
                Worker.full_name, Worker.id):
        above = [_fined_above_from(then) for then, _, _ in terms.spans(worker, since, today_ist())]
        above = [minute for minute in above if minute is not None]
        if not above:
            continue
        fined.append(worker)
        if min(above) > 0:
            soonest.append(min(above))
        else:
            any_day.append(worker.id)
    if not fined:
        return []
    day, came = AttendanceRecord, AttendanceRecord.check_in_time
    late_enough = [func.extract('hour', came) * 60 + func.extract('minute', came) >= min(soonest)] if soonest else []
    marked = {}
    for who, *row in day.query.with_entities(day.worker_id, *(getattr(day, name) for name in ledger.Day.__slots__)).filter(
            day.worker_id.in_([w.id for w in fined]), day.date >= since, day.status.in_(('present', 'late')),
            db.or_(day.worker_id.in_(any_day), *late_enough)).order_by(day.date):
        marked.setdefault(who, []).append(ledger.Day(*row))
    found = []
    for worker in fined:
        above, first, last = [], worker.pay_start, worker.left_on
        for record in marked.get(worker.id, []):
            then = terms.on(worker, record.date)
            if (not then.late_policy_enabled or then.pay_type == 'project'
                    or not (first or record.date) <= record.date <= (last or record.date)):
                continue
            fine = _fine_of(then, record)
            if fine < ledger.EPSILON:
                continue
            month, policy = record.date.replace(day=1), None
            if then.pay_type == 'monthly':
                policy = resolve_salary_policy(then, month)
            basis = policy and salary.basis_days_for(policy, month, month)
            if then.late_free_minutes is not None and then.pay_type in ('daily', 'monthly'):
                fine = min(fine, _worth_of(then, record, basis))
            worth = _worth_of(then, record, basis, policy and policy['absence_deduction_enabled'])
            if fine > worth + ledger.EPSILON and not _paid_in_full(worker, month):
                above.append((record.date, fine, worth))
        if above:
            found.append((worker, above))
    return found


def late_fine_not_asked():
    """Whose fine took more than the day was worth, this month or the last, until the
    owner has said whether it may."""
    if _fine_answer()[0]:
        return []
    return fines_above_pay((today_ist().replace(day=1) - timedelta(days=1)).replace(day=1))


def late_jobs():
    """[(project, its workers who are paid by the job)]: those whose delay penalty is
    from before it had a limit, and costs somebody more than the days it has been late:
    the rest of this month as well, a time after they had left, or above the whole
    price. For the owner to say which is right.

    Home asks each time it is opened, so only the penalty is counted, for the months
    that each account has, and not the accounts themselves."""
    today, found = today_ist(), []
    _, month_ends = ledger._month_range(today.year, today.month)
    posted = selectinload(Project.assignments).joinedload(ProjectAssignment.worker)
    late = {job: sorted({posting.worker for posting in job.assignments if posting.worker
                         and posting.worker.pay_start and posting.worker.pay_start <= today
                         and 'project' in [posting.worker.pay_type] + [held.get('pay_type') for _, held in terms.kept(posting.worker)]},
                        key=lambda w: (w.full_name, w.id))
            for job in Project.query.filter(
                Project.penalty_stops.is_(None), Project.penalty_type.in_(('fixed', 'percent')), Project.penalty_value > 0,
                Project.deadline < month_ends).options(posted.selectinload(Worker.assignments).joinedload(
                    ProjectAssignment.project)).order_by(Project.name, Project.id)}
    left = {w for people in late.values() for w in people if w.left_on}
    gone = ledger.money_of(list(left), today) if left else {}

    def cut(worker, job, answer):
        g._penalty_answer = answer
        upto = min(ledger.last_day(worker, today, *gone.get(worker.id, ((), ()))), job.completion_date or today)
        months = [ledger._month_range(*month) for month in ledger.months_between(max(job.deadline, worker.pay_start), upto)]
        return sum(calculate_delay_penalty(worker, *month, _paid_in_full(worker, month[0]))[0] for month in months)
    for job, people in late.items():
        if any(cut(worker, job, {}) - cut(worker, job, {job.id: True}) >= 1 for worker in people):
            found.append((job, people))
    g._penalty_answer = {}
    return found


def _settled_months(worker):
    """{(worker, year, month): what was paid for it, and by which rules}, for every
    month of this business with money in it. Asked once."""
    if not hasattr(g, '_settled_months'):
        g._settled_months = {(r.worker_id, r.year, r.month): r for r in db.session.query(
            PayrollRecord.id, PayrollRecord.worker_id, PayrollRecord.year, PayrollRecord.month,
            PayrollRecord.policy_json, PayrollRecord.net_pay, PayrollRecord.paid_amount,
            PayrollRecord.paid_on_account, PayrollRecord.finalized_at).filter(
                PayrollRecord.account_id == worker.account_id,
                db.or_(PayrollRecord.paid_amount > 0,
                       db.and_(PayrollRecord.paid_amount.is_(None), PayrollRecord.status == 'paid')))}
    return g._settled_months


def _marked(worker, on):
    """(all that was marked as handed over for the month of this day, the part of
    it that is on the account as well, its row), or None if nothing was."""
    row = _settled_months(worker).get((worker.id, on.year, on.month)) if on and has_app_context() else None
    if row is None:
        return None
    had = row.net_pay if row.paid_amount is None else row.paid_amount
    return float(had or 0), float(row.paid_on_account or 0), row


def _paid_in_full(worker, on):
    """The row of the month of this day, if all of it is marked as handed over."""
    marked = _marked(worker, on)
    if marked and payment_state_for(marked[0], marked[2].net_pay) == 'paid':
        return marked[2]
    return None


def _kept_with(row):
    """The rules that were kept with a month when it was paid."""
    try:
        return json.loads(row.policy_json or 'null') or {}
    except ValueError:
        return {}


def fine_stops(worker, on):
    """Does a fine stop at what its day was worth, in the month of this day, for a
    worker whose own rule does not see to it? As the owner said (settings_late_fine);
    and a month that is paid goes on as it was paid."""
    if on is None or not has_app_context():
        return False
    paid = _paid_in_full(worker, on)
    if paid:
        return bool(_kept_with(paid).get('fine_stops'))
    how, first = _fine_answer()
    return how == 'day' and on >= first


def round_rule(worker, on, left):
    """How what is `left` to hand over for the month of this day is made whole
    rupees ('nearest', 'up', 'down'), or None: as it comes.

    A month that is paid keeps the way it was paid by, and if that was none it
    is left alone, until there is more to hand over for it: days worked since."""
    if on is None or not has_app_context():
        return None
    paid = _paid_in_full(worker, on)
    if paid:
        kept = re.search(r'"round_last": "(\w+)"', paid.policy_json or '')
        if kept or left < ledger.EPSILON:
            return kept and kept.group(1)
    how, first = _round_answer()
    return how if how and on >= first else None


def _rules_when_paid(worker, on, now):
    """The rules a month was settled by, or None if nothing was paid for it.

    The account works every month out afresh, so that a day marked late is not
    lost. It did so by today's rules, and a rule changed later turned a month
    paid in full into money owed one way or the other.

    `now`: the policy without the owner's answer about absence, for a month
    settled before a copy of the rules was kept with it."""
    if on is None:
        return None
    hit = _settled_months(worker).get((worker.id, on.year, on.month))
    if hit is None:
        return None
    kept = _kept_with(hit)
    rules = salary.normalise_policy(kept or now)
    if not kept or 'part_month' not in kept:
        # From before the share of the month was thought of, unless the
        # sentence kept with it says "x 16 / 31".
        said = db.session.query(PayrollRecord.breakdown_json).filter_by(id=hit.id).scalar()
        rules['part_month'] = 'share' if re.search(r' x \d+ / \d+ = ', said or '') else 'rate'
    if not kept or 'closure_half' not in kept:
        rules['closure_half'] = 'whole'     # as it was paid
    return rules


def absence_not_asked():
    """Monthly workers, and nobody has said whether an absence costs them."""
    if _absence_answer()[0]:
        return False
    company = SalaryPolicy.query.filter_by(worker_id=None).first()
    if company and company.absence_deduction_enabled:
        return False
    return Worker.query.filter_by(pay_type='monthly', status='active').first() is not None


def resolve_salary_policy(worker, on=None):
    """The salary policy in force for one worker, cached per request.

    Company default plus any per-worker override. Payroll asks for this once
    per worker, and the company row is the same for all of them, so both
    lookups are cached for the life of the request.

    `on`: a day of the month it is for; today if not said. The owner's
    answer about absence has a month it starts from, and a month already paid
    keeps the rules it was paid by.
    """
    if not has_app_context():
        return salary.normalise_policy(None)

    cache = getattr(g, '_salary_policy_cache', None)
    if cache is None:
        cache = g._salary_policy_cache = {}

    if 'company' not in cache:
        # One query loads the company default and every per-worker override at
        # once. Looking each override up on demand cost one query per monthly
        # worker, which measured as 179 queries on a 500-worker payroll run.
        cache['company'] = None
        for row in SalaryPolicy.query.all():
            if row.worker_id is None:
                cache['company'] = row
            else:
                cache[('worker', row.worker_id)] = row

    key = ('worker', worker.id)
    override = cache.get(key)

    company = cache['company']
    if company is None:
        # No company policy configured yet: start from what this worker's own
        # record already says, so switching the feature on does not re-rate
        # anybody. Once an employer saves a company policy, that wins.
        base = salary.seed_from_worker(worker)
    else:
        base = company
    policy = salary.resolve_policy(worker, base, override)
    paid_by = _rules_when_paid(worker, on, policy)
    if paid_by:
        return paid_by
    rule, first, free = _absence_answer()
    if override is None and rule and (not first or (on or today_ist()) >= first):
        policy = salary.with_house_rule(policy, rule, free)
    return policy


def contracted_monthly_wage(worker, period_start, period_end):
    """What this worker is engaged at for a month, or None if unknowable.

    Not what he earned — what he is on. The two differ in his joining
    month, in the month he leaves, and in any month he was away, and the
    difference decides whether a wage ceiling covers him.

    A daily or hourly rate is converted with the same basis the month is
    priced at, so the answer matches the payslip's own arithmetic rather
    than a second idea of how long a month is. A piece rate has no monthly
    wage at all, so this returns None and the caller falls back to what was
    earned, which is the behaviour this app always had.
    """
    worker = terms.on(worker, period_end)
    pay_type = getattr(worker, 'pay_type', None)
    if pay_type == 'monthly':
        return float(worker.monthly_salary or 0) or None
    policy = resolve_salary_policy(worker, period_start)
    basis = salary.basis_days_for(policy, period_start, period_end)
    if pay_type == 'daily':
        rate = float(worker.daily_rate or 0)
        return (rate * basis) or None
    if pay_type == 'hourly':
        rate = float(worker.hourly_rate or 0)
        hours = float(getattr(worker, 'standard_working_hours', 0) or 8)
        return (rate * hours * basis) or None
    return None


def _statutory_rules():
    """The account's statutory deductions, once per request.

    Read through the ordinary query so the tenancy layer scopes them, and
    cached because payroll asks for them once per worker and the answer is
    the same for all of them.
    """
    if not has_app_context():
        return []
    rules = getattr(g, '_statutory_rules', None)
    if rules is None:
        rules = g._statutory_rules = (
            StatutoryDeduction.query.filter_by(enabled=True)
            .order_by(StatutoryDeduction.id).all())
    return rules


def _changed_within(spans):
    """In words, for a payslip whose month had two rates in it."""
    said = []
    for (was, _, _, until), (now, _, since, _) in zip(spans, spans[1:]):
        old, new = (was.pay_type, was.pay_rate), (now.pay_type, now.pay_rate)
        if old != new:
            said.append('Until %s: %s %s.' % (until.strftime('%d %b %Y'), money.money(old[1] or 0), PER[old[0]]))
            said.append('From %s: %s %s.' % (since.strftime('%d %b %Y'), money.money(new[1] or 0), PER[new[0]]))
        elif terms.differ(was, now) == {'half_day_rate'}:
            said.append('Half a day: %s until %s, %s from %s.' % (
                money.money(_half_of(was)), until.strftime('%d %b %Y'), money.money(_half_of(now)), since.strftime('%d %b %Y')))
        else:
            said.append('The shift or the rules changed from %s.' % since.strftime('%d %b %Y'))
    return said


#: What a rate is for, in the notes under a payslip.
PER = {'daily': 'a day', 'monthly': 'a month', 'hourly': 'an hour', 'project': 'for the job'}


def _on_salary(spans, rounding):
    """[(worker, records, from, to)] for the parts of a period on a monthly
    salary, neighbours joined.

    A month is one salary, however many times it changed: leave is allowed once
    and an absence is cut at one rate. So two salaries in a month become the
    one they come to, each for the days it held: 15,000 to the 15th and 18,000
    from the 16th of a month of 30 is 16,500."""
    found = []
    for then, records, first, last in spans:
        if then.pay_type != 'monthly':
            continue
        if found and found[-1][3] + timedelta(days=1) == first:
            found[-1][0].append((then, first, last))
            found[-1][1].extend(records)
            found[-1][3] = last
        else:
            found.append([[(then, first, last)], list(records), first, last])
    whole = spans[0][2], spans[-1][3]
    joined = []
    for parts, records, first, last in found:
        then = parts[-1][0]
        said = {}
        if len(parts) > 1:
            begins, left = then.pay_start or first, getattr(then, 'left_on', None) or last
            held = [(p.monthly_salary or 0, max((min(b, left) - max(a, begins)).days + 1, 0)) for p, a, b in parts]
            days = sum(d for _, d in held)
            if days:
                said['monthly_salary'] = float(salary.apply_rounding(
                    salary._dec(sum(s * d for s, d in held) / days), rounding))
        if first > whole[0] and first > (then.pay_start or first):
            said['pay_start'] = said['salary_from'] = first
        if last < whole[1] and last < (getattr(then, 'left_on', None) or whole[1]):
            said['left_on'] = said['salary_until'] = last
        joined.append((terms.Then(then, dict(terms.now(then), **said)) if said else then, records, first, last))
    return joined


def _contract_begins(worker, period_end):
    """The day the price for the whole job is counted on: when his account
    starts, or when he went over to being paid by the job."""
    begins = getattr(worker, 'pay_start', None) or worker.join_date
    if not begins:
        return begins
    for then, first, _ in reversed(terms.spans(worker, begins, max(period_end, begins))):
        if then.pay_type != 'project':
            break
        begins = first
    return begins


def calculate_pay_summary(worker, attendance_records, period_start=None, period_end=None, hours=True):
    """What one month is worth. ``hours``: with the minutes worked and late in
    it, which the screens show and an account over two years has no use for."""
    # A day before he joined is not a working day, and must not be paid for
    # even if a row exists for it. Stopping it at the gate (employed_on) is
    # the cause fix; this is the money fix, and it is needed separately
    # because a joining date can be edited to a later date AFTER days were
    # marked, which leaves rows nobody will go back and delete.
    #
    # count_unmarked_days already states this rule for its own counting —
    # "days before they joined. They were not employed." — but pay never
    # applied it. Measured: a daily man at ₹600 with seven December days
    # marked before a 1 January joining date was paid ₹4,200 by the payroll
    # screen while his own statement showed ₹0, because the statement starts
    # at his joining month. Now both say ₹0.
    #
    # Records only. The period is left alone, because mid-month proration
    # for a joiner is worked out elsewhere from the same joining date and
    # clamping here as well would charge him for it twice.
    if worker is not None and getattr(worker, 'join_date', None):
        _first, _last = worker.pay_start, getattr(worker, 'left_on', None)
        attendance_records = [r for r in (attendance_records or [])
                              if not r.date or _first <= r.date <= (_last or r.date)]

    # Derive the payroll month when the caller doesn't pass it explicitly.
    if period_start is None or period_end is None:
        if attendance_records:
            anchor = min(r.date for r in attendance_records)
        else:
            anchor = today_ist()
        period_start = anchor.replace(day=1)
        _, _pdays = _cal.monthrange(period_start.year, period_start.month)
        period_end = period_start.replace(day=_pdays)

    # ---- whole rupees are part of the calculation, not a setting ---------
    #
    # Rounding started as a dropdown on the salary policy, and a dropdown
    # left alone pays people in paise. Worse, it only ever governed the
    # salary: an hourly worker at ₹118.75 an hour and a daily worker on
    # ₹512.33 came out with paise whatever the dropdown said, because their
    # pay never went through the salary engine at all. ₹22,712.50 is not an
    # amount anybody hands over at a crusher gate.
    #
    # So every figure this function WORKS OUT is rounded here, by the same
    # rule the policy states, and the rounding is no longer optional. What
    # is NOT rounded is every figure somebody TYPED IN — an advance, a
    # bonus, a wage payment. Those are records of money that changed hands;
    # rounding ₹2,250.50 to ₹2,251 would not tidy the books, it would
    # misstate what was paid.
    #
    # 'No rounding' still means no rounding. An employer who picks it is
    # asking for the paise, and gets them.
    _round_mode = 'nearest'
    try:
        _round_mode = resolve_salary_policy(worker)['rounding']
    except Exception:                      # no app context, no policy table
        pass

    def _whole(amount):
        """One computed amount, rounded by the policy's own rule."""
        return float(salary.apply_rounding(
            salary._dec(amount or 0), _round_mode))

    # What the lines have lost or won by being rounded one by one. The sum that
    # is handed over is made whole rupees at the end, the way the owner chose
    # (settings_round), and that is asked of the exact sum.
    paise = 0.0

    # What he was paid by over the period: one span, unless his rate or his
    # shift was changed inside it. Every part below is worked out span by span.
    # `worker` from here on is as at the end of the period.
    spans = [(then, [r for r in attendance_records if first <= r.date <= last], first, last)
             for then, first, last in terms.spans(worker, period_start, period_end)]
    worker = spans[-1][0]

    attendance_summary = calculate_attendance_summary(attendance_records)
    present_days = attendance_summary['present_days']
    absent_days = attendance_summary['absent_days']
    late_days = attendance_summary['late_days']
    leave_days = attendance_summary['leave_days']
    paid_days = present_days + late_days
    
    overtime_minutes = sum(max(record.overtime_minutes or 0, 0) for record in attendance_records)
    overtime_units = 0.0
    overtime_pay = 0.0
    for then, records, _, _ in spans:
        extra = sum(max(record.overtime_minutes or 0, 0) for record in records)
        if then.overtime_enabled and then.overtime_rate and extra > 0:
            units = float(extra) if then.overtime_type == 'minute' else extra / 60.0
            overtime_units += units
            overtime_pay += units * float(then.overtime_rate)

    worked_minutes = _worked_in(attendance_records) if hours else None
    late_minutes = sum(_late_in(then, records) for then, records, _, _ in spans) if hours else None

    base_pay = 0.0
    deductions = 0.0
    leave_deductions = 0.0
    late_deductions = 0.0
    late_units = 0.0
    late_unit_label = 'day'
    half_day_days = 0
    full_day_days = 0
    prorated_days = 0
    paid_absent_days = 0
    extra_leave_days = 0
    policy_notes = []
    
    policy_notes.extend(_changed_within(spans))
    absent_paid = absent_unpaid = False
    forgiven = {}                     # {minutes allowed: days}
    for then, records, _, _ in spans:
        if then.pay_type != 'daily':
            continue
        for record in records:
            if record.status not in ('present', 'late'):
                continue

            day_pay, pay_mode = _daily_wage(then, record)
            base_pay += day_pay
            if then.late_free_minutes and pay_mode == 'full_day':
                if any(0 < x <= then.late_free_minutes for x in _late_and_early(then, record)):
                    forgiven[then.late_free_minutes] = forgiven.get(then.late_free_minutes, 0) + 1

            if pay_mode == 'half_day':
                half_day_days += 1
            elif pay_mode == 'pro_rata':
                prorated_days += 1
            else:
                full_day_days += 1

        away = calculate_attendance_summary(records)['absent_days']
        if not then.no_work_no_pay and away > 0:
            paid_absent_days += away
            base_pay += float(then.daily_rate or 0) * away
            absent_paid = True
        elif away > 0:
            absent_unpaid = True
    if absent_paid:
        policy_notes.append('Absent days are paid because no-work-no-pay is disabled.')
    if absent_unpaid:
        policy_notes.append('No-work-no-pay applied for absent days.')
    if half_day_days > 0:
        policy_notes.append(
            f'Half-day rate applied for {half_day_days} day(s) '
            f'(half-shift + {get_half_day_grace_minutes(worker)} min grace window).'
        )
    for allowed, days in forgiven.items():
        policy_notes.append(f'Up to {allowed} minutes late or early: not cut on {days} day(s).')
    if prorated_days > 0:
        policy_notes.append(
            f'Pro-rata minute-based daily wage applied for {prorated_days} day(s) after grace window.'
        )
    leave_balance = None
    salary_breakdown = None
    for salaried, records, first, last in _on_salary(spans, _round_mode):
        if salaried.leave_policy_enabled:
            leave_balance = calculate_leave_balance(salaried, period_start, period_end)
        # The configurable engine in salary.py owns this calculation now. It
        # derives a daily rate from the salary, honours the joining date, and
        # applies the employer's own absence and paid-leave rules. With the
        # default policy (absence deduction off) it pays the full monthly
        # salary, which is what this branch did before, so no existing
        # worker's pay changes until an employer turns a rule on.
        policy = resolve_salary_policy(salaried, period_start)
        carried = leave_balance['balance_before'] if leave_balance else 0.0
        # Absent on a day the office shut at half day is not an absence to
        # charge for: those rows are left out of the salary calculation.
        half_days = half_day_closure_dates(salaried, first, last)
        # A half day marked then is the office's half day, not the worker's.
        salary_records = [SimpleNamespace(date=r.date, status=r.status)
                          if r.date in half_days else r
                          for r in records
                          if not (r.status == 'absent' and r.date in half_days)]
        excused = len(records) - len(salary_records)
        salary_breakdown = salary.compute(
            salaried, policy, salary_records, period_start, period_end,
            carried_leave_balance=carried,
            unmarked_days=count_unmarked_days(salaried, records, first, last))

        base_pay += salary_breakdown['gross_eligible_salary']
        leave_deductions += salary_breakdown['deduction_amount']
        paise += (salary_breakdown['exact'] - salary_breakdown['gross_eligible_salary']
                  + salary_breakdown['deduction_amount'])
        extra_leave_days += salary_breakdown['deduction_days']
        policy_notes.extend(salary_breakdown['explanation'])
        if excused:
            policy_notes.append(
                'No salary cut for %d absent day(s) when the office closed at half day.' % excused)
    for then, records, _, _ in spans:
        if then.pay_type == 'hourly':
            base_pay += (_worked_in(records) / 60.0) * float(then.hourly_rate or 0)
    if any(then.pay_type == 'hourly' for then, _, _, _ in spans):
        policy_notes.append('Hourly wage is based on check-in/check-out duration.')
    if any(then.pay_type == 'project' for then, _, _, _ in spans):
        # One price for the whole job, so it is earned once and not once a
        # month: Rs 50,000 agreed in September used to be Rs 2,00,000 by
        # December. It is counted in the month the worker's account starts,
        # or the one the job was agreed in if he was paid otherwise before,
        # from where every instalment comes off it and what is left of it is
        # his balance. Any other month is worth nothing by itself.
        begins = _contract_begins(worker, period_end)
        if not begins or period_start <= begins <= period_end:
            job = next((then for then, _, first, last in spans
                        if then.pay_type == 'project' and (not begins or begins <= last)), worker)
            base_pay += float(terms.latest_contract(job) or 0)
            policy_notes.append('The contract is one amount for the whole job, counted once, in this month.')
        else:
            policy_notes.append('The contract is one amount for the whole job, counted once, in %s %d.'
                                % (MONTH_NAMES[begins.month - 1], begins.year))

    stops, stopped_days = None, 0
    for then, records, _, _ in spans:
        if not then.late_policy_enabled or then.late_deduction_per_day is None:
            continue
        if stops is None:
            stops = fine_stops(worker, period_start)
        late_deduction_type = (then.late_deduction_type or 'day').lower()
        minutes = _late_in(then, records)
        if late_deduction_type == 'minute':
            units = float(minutes)
            late_unit_label = 'minute'
        elif late_deduction_type == 'hour':
            units = minutes / 60.0
            late_unit_label = 'hour'
        else:
            units = float(fined_days(then, records))
            late_unit_label = 'day'
        late_units += units
        fine = units * float(then.late_deduction_per_day or 0)
        newer = then.late_free_minutes is not None and then.pay_type in ('daily', 'monthly')
        if newer or stops and then.pay_type != 'project':
            # Three hours at Rs 5 a minute is more than the day was worth.
            basis = salary_breakdown and salary_breakdown['basis_days']
            halves = stops and salary_breakdown and salary_breakdown['policy']['absence_deduction_enabled']
            days = [(_fine_of(then, r), _worth_of(then, r, basis, halves))
                    for r in records if r.status in ('present', 'late')]
            over = sum(cut > worth + ledger.EPSILON for cut, worth in days)
            stopped_days += over
            # Where no day is over, the sum stays the one it was, to the last paisa.
            if newer or over:
                fine = sum(min(day) for day in days)
        late_deductions += fine
    if late_deductions > 0:
        policy_notes.append(f'Late policy deduction applied per {late_unit_label}.')
    if stopped_days:
        policy_notes.append('On %d day(s) the late fine was more than the day\'s pay, so only the day\'s pay was cut.' % stopped_days)
        if salary_breakdown:            # the payslip of a salary prints these, and not the notes
            salary_breakdown['explanation'].append(policy_notes[-1])

    deductions = leave_deductions + late_deductions
    if overtime_pay > 0:
        policy_notes.append('Overtime policy added extra pay.')

    # Closure day extra pay
    closure_extra_pay = 0.0
    closure_day_breakdown = []  # [{'date': date, 'reason': str, 'amount': float}]
    for then, records, first, last in spans:
        if not getattr(then, 'closure_extra_pay_enabled', False) or not records:
            continue
        closure_day_info = {
            c.date: c.reason for c in _attendance_closures_in_period(period_start, period_end)
            if closure_applies_to_worker(c, then)
        }
        if not closure_day_info:
            continue
        pct = float(getattr(then, 'closure_extra_percentage', 0) or 0) / 100.0
        method = (getattr(then, 'closure_calculation_method', 'daily_percent') or 'daily_percent')
        mwd = int(getattr(then, 'monthly_working_days', 30) or 30) or 30
        swh = int(getattr(then, 'standard_working_hours', 8) or 8) or 8

        if then.pay_type == 'daily':
            _daily_base = float(then.daily_rate or 0)
        elif then.pay_type == 'monthly':
            # The salary policy's basis, not the worker's own field: a
            # closure day is priced off the same daily rate the salary
            # is, or the same worker is worth ₹766.67 a day to the
            # payroll and ₹884.62 a day to a closure bonus.
            _daily_base = (float(then.monthly_salary or 0)
                           / (salary_breakdown['basis_days'] or mwd))
        elif then.pay_type == 'hourly':
            _daily_base = float(then.hourly_rate or 0) * swh
        else:
            _daily_base = 0.0


        # Half a day of a monthly worker: marked so, or by the hours, the
        # way a daily worker's is told. The form has always said the extra
        # is then on half a day; it was on the whole of it.
        halves = bool(then.pay_type == 'monthly'
                      and salary_breakdown['policy'].get('closure_half') == 'half')

        span_extra = 0.0
        for record in records:
            if record.date not in closure_day_info:
                continue
            if record.status not in ('present', 'late'):
                continue
            day_bonus = 0.0
            # What a minute is worth: of his own shift that day, once the
            # extra has been written since December 2026. It was of eight
            # hours for a shift of nine, and 50% of 500 came to 281.
            whole = (then.closure_by_shift and _scheduled_minutes(then, record.date)) or swh * 60
            half = halves and _daily_wage(then, record)[1] == 'half_day'
            if method == 'daily_percent':
                if then.pay_type == 'daily':
                    day_pay, _ = _daily_wage(then, record)
                else:
                    day_pay = _daily_base / 2 if half else _daily_base
                day_bonus = day_pay * pct
            else:
                if record.check_in_time and record.check_out_time and record.check_out_time > record.check_in_time:
                    rec_mins = int((record.check_out_time - record.check_in_time).total_seconds() // 60)
                else:
                    rec_mins = whole / 2 if half or (then.closure_by_shift and record.is_half_day) else whole
                day_bonus = rec_mins * _daily_base / whole * pct
            if day_bonus > 0:
                span_extra += day_bonus
                closure_day_breakdown.append({
                    'date': record.date,
                    'reason': closure_day_info[record.date],
                    'amount': round(day_bonus, 2),
                    'half': half,
                })

        closure_extra_pay += span_extra
        if span_extra > 0:
            policy_notes.append(
                f'Closure day extra pay ({getattr(then, "closure_extra_percentage", 0)}% via {method.replace("_", " ")}) applied.'
            )

    paise += closure_extra_pay - _whole(closure_extra_pay)
    closure_extra_pay = _whole(closure_extra_pay)
    base_pay += closure_extra_pay

    # Transactions (advances, loans, bonuses, recoveries, ...) for this period
    period_transactions = get_period_transactions(worker, period_start, period_end)
    transaction_earnings = sum(t.amount for t in period_transactions if t.is_earning)
    # Deductions only, asked explicitly rather than as "not an earning".
    # Wages handed over are money out and still not a deduction: they settle
    # what the month was worth, they do not reduce it. Counted here, October
    # would compute as ₹3,000 instead of ₹23,000 and the running account
    # would then subtract the same ₹20,000 a second time.
    transaction_deductions = sum(t.amount for t in period_transactions
                                 if t.is_deduction)
    transaction_settlements = sum(t.amount for t in period_transactions
                                  if t.is_settlement)
    if transaction_earnings > 0:
        policy_notes.append('Bonus/extra payment transactions added to pay.')
    if transaction_deductions > 0:
        policy_notes.append('Advance/loan/deduction transactions recovered from pay.')

    # Project delay penalty
    paid = _paid_in_full(worker, period_start) if worker.pay_type == 'project' and has_app_context() else None
    delay_penalty, delay_breakdown, jobs_stop = calculate_delay_penalty(worker, period_start, period_end, paid)
    if delay_penalty > 0:
        policy_notes.append('Project delay penalty applied.')
    if any(part['amount'] < part['full'] for part in delay_breakdown):
        policy_notes.append('The delay penalty has reached the price of the job (%s), so no more is cut.'
                            % money.money(terms.latest_contract(worker) or 0))

    # Every computed figure, in whole rupees, before anything is added up:
    # the total is then the sum of the parts exactly as the payslip prints
    # them. The transaction amounts are left alone — see _whole above.
    paise += base_pay + overtime_pay - leave_deductions - late_deductions - delay_penalty
    base_pay = _whole(base_pay)
    overtime_pay = _whole(overtime_pay)
    leave_deductions = _whole(leave_deductions)
    late_deductions = _whole(late_deductions)
    delay_penalty = _whole(delay_penalty)
    paise -= base_pay + overtime_pay - leave_deductions - late_deductions - delay_penalty

    # ---- what the law takes off, if the employer is registered --------
    #
    # ESI at ten or more employees, EPF at twenty, a welfare cess in some
    # states. None of it was here, and it is the first thing an accountant
    # asks for. The rates are not written into the code: they change by
    # notification, and an employer who is not registered leaves them off,
    # which is the default.
    #
    # The wage these are taken of is the month's gross before anything the
    # employer has handed over in advance — an advance is not a reduction
    # in wages, and treating it as one would understate the contribution.
    statutory_deductions = 0.0
    employer_statutory = 0.0
    statutory_breakdown = []
    wage_for_statutory = base_pay + overtime_pay
    # Whether a ceiling covers this man is a question about his WAGE, not
    # about what this particular month happened to pay him. ESI is the case
    # that matters: coverage stops above the ceiling, so a man on ₹25,000
    # who joined on the 25th and earned ₹6,734 was being pulled into ESI
    # for his joining month and dropped out of it the next.
    #
    # Measured, same man, same contract, ceiling ₹21,000:
    #
    #   joined the 1st, earned ₹25,000    no ESI          (right)
    #   joined the 25th, earned ₹6,734    ESI ₹51 + ₹219  (wrong)
    #
    # Both the deduction off his wage and the employer's ₹219 share were
    # money neither of them owed. Overtime is left out of this for the same
    # reason: it is wages for the contribution but not for deciding cover,
    # and including it could push a man who IS covered out.
    #
    # What the percentage is taken OF does not change — that is the month's
    # own gross, which is what EPF is rightly charged on and what the ₹808
    # above was. Only the question of cover is asked of the wage.
    wage_for_cover = (contracted_monthly_wage(worker, period_start, period_end)
                      or wage_for_statutory)
    for rule in _statutory_rules():
        if not rule.applies_to(wage_for_cover):
            continue
        rule_base = rule.base_for(wage_for_statutory)
        own = _whole(rule_base * float(rule.percent or 0) / 100.0)
        theirs = _whole(rule_base * float(rule.employer_percent or 0) / 100.0)
        if own <= 0 and theirs <= 0:
            continue
        statutory_deductions += own
        employer_statutory += theirs
        statutory_breakdown.append({
            'name': rule.name,
            'percent': float(rule.percent or 0),
            'employer_percent': float(rule.employer_percent or 0),
            'base': rule_base,
            'amount': own,
            'employer_amount': theirs,
        })
    if statutory_breakdown:
        policy_notes.append('Statutory deductions applied.')

    deductions = (leave_deductions + late_deductions + delay_penalty
                  + statutory_deductions)
    estimated_pay = base_pay + overtime_pay + transaction_earnings - deductions - transaction_deductions
    # Of what is still to be handed over: a month whose ₹3,249.50 were paid to
    # the paisa is paid, and is not ₹3,250 with fifty paise owed.
    all_marked, on_account, _ = _marked(worker, period_start) or (0.0, 0.0, None)
    left = estimated_pay - transaction_settlements - max(0.0, all_marked - on_account)
    round_off, paise = 0.0, round(paise, 2)
    round_how = round_rule(worker, period_start, left)
    if round_how and abs(left) >= ledger.EPSILON:
        round_off = round(float(salary.whole_rupees(left + paise, round_how)) - left, 2)
        estimated_pay += round_off
    # Kept with the month when it is saved (rules_to_keep), and on the payslip.
    policy = None
    if round_how or salary_breakdown or stops or jobs_stop:
        policy = dict((salary_breakdown or {}).get('policy') or resolve_salary_policy(worker, period_start), round_last=round_how,
                      fine_stops=bool(stops), penalty_stops=jobs_stop)
    if salary_breakdown:
        salary_breakdown['policy'] = policy
    policy_note = ' '.join(policy_notes)

    return {
        'pay_type': worker.pay_type,
        'base_pay': round(base_pay, 2),
        'overtime_pay': round(overtime_pay, 2),
        # What the law took, line by line, and what it cost the employer
        # on top — which is not deducted from anybody but is money the
        # business owes and should be able to see.
        'statutory_deductions': round(statutory_deductions, 2),
        'statutory_breakdown': statutory_breakdown,
        'employer_statutory': round(employer_statutory, 2),
        'leave_deductions': round(leave_deductions, 2),
        'late_deductions': round(late_deductions, 2),
        'delay_penalty': delay_penalty,
        'delay_breakdown': delay_breakdown,
        'transaction_earnings': round(transaction_earnings, 2),
        'transaction_deductions': round(transaction_deductions, 2),
        # Wages already handed over inside this month. Shown on the payslip
        # below the net figure — it does not change what the month was worth,
        # it says how much of it has arrived.
        'transaction_settlements': round(transaction_settlements, 2),
        'transactions': period_transactions,
        'leave_balance': leave_balance,
        'salary_breakdown': salary_breakdown,
        'deductions': round(deductions, 2),
        'estimated_pay': round(estimated_pay, 2),
        # What that was rounded by, and how ('up', ...), or None: as it comes.
        'round_off': round_off,
        'round_how': round_how,
        'paise': paise,
        'paid_days': paid_days,
        'full_day_days': full_day_days,
        'half_day_days': half_day_days,
        'prorated_days': prorated_days,
        'paid_absent_days': paid_absent_days,
        'half_day_grace_minutes': get_half_day_grace_minutes(worker),
        'worked_minutes': worked_minutes,
        'overtime_minutes': overtime_minutes,
        'overtime_units': round(overtime_units, 2),
        'late_minutes': late_minutes,
        'late_units': round(late_units, 2),
        'late_unit_label': late_unit_label,
        # Days whose fine was more than the day was worth, and was cut short.
        'late_stopped_days': stopped_days,
        'leave_days': leave_days,
        'extra_leave_days': extra_leave_days,
        'policy_note': policy_note,
        'closure_extra_pay': round(closure_extra_pay, 2),
        'closure_day_breakdown': closure_day_breakdown,
        'policy': policy,
    }

def warn_if_phone_is_shared(phone, exclude_id=None):
    """Say so when this number already belongs to somebody else.

    A warning and not a refusal, deliberately. Two labourers on one number
    is normal on a site — a family has one phone, and the younger brother
    gives his father's. Blocking it would make an honest employer invent a
    fake number, which is worse than the truth.

    But it was accepted in silence, and silence is wrong twice over: the
    number is how an employer rings a man, and it is the username of the
    worker's own login, so only the first of the two can ever have one —
    and that only surfaces much later, on a different screen, as a message
    about a mobile number he thought was free.
    """
    digits = normalize_mobile_number(phone)
    if not digits or not is_valid_mobile_number(digits):
        return
    others = Worker.query.filter(Worker.phone == digits)
    if exclude_id:
        others = others.filter(Worker.id != exclude_id)
    other = others.first()
    if other:
        flash('This number is already saved for %s (%s). Two workers can '
              'share a phone, but only one of them can have a login.'
              % (other.full_name, other.worker_id), 'warning')


def wage_floor_for(worker):
    """The floor that applies to this man: his own position's, else all.

    A floor entered against his position beats the one entered for
    everybody, because that is what entering it meant.
    """
    rules = MinimumWage.query.all()
    if not rules:
        return None
    wanted = MinimumWage.normalize_category(worker.position)
    general = None
    for rule in rules:
        category = MinimumWage.normalize_category(rule.category)
        if category and category == wanted:
            return rule
        if not category:
            general = rule
    return general


def warn_if_below_minimum_wage(worker):
    """Say so when a wage is under the floor the employer entered.

    A warning and not a refusal, and the third reason is the real one:

      * a floor the application enforced would be a floor from the wrong
        year the moment a notification lapsed, and an employer would be
        locked out of saving a correct wage by a stale figure;
      * apprentices, part days, piece work and a man kept on his old rate
        pending arrears are all real, and none of them are a form error;
      * refused, an employer types in a figure he does not mean in order
        to get past the screen, and then the rate on record is a lie. A
        warning he reads and overrides leaves the truth in the database.
    """
    rule = wage_floor_for(worker)
    if rule is None:
        return
    found = rule.floor_for(worker)
    if found is None:
        return
    floor, wage, hours = found
    # No rate at all is a different matter, and already said elsewhere.
    if wage <= 0 or wage >= floor:
        return
    # Three separate sentences rather than one with the day, the month and
    # the category slotted into it. A flash is translated whole, by its
    # shape, and whatever sits inside a slot is copied across untouched —
    # so "a day" or "for Operator" built into a slot would come out as
    # English in the middle of a Hindi warning.
    who = _wage_category_label(rule.category)
    if hours:
        flash('%s is on %s an hour, which is %s for a day of %s hours, '
              'below the %s a day minimum wage you have set for %s. Saved '
              'as entered; change it if that is not what you meant.'
              % (worker.full_name, money.money0(worker.hourly_rate or 0),
                 money.money0(wage), ('%g' % hours), money.money0(floor),
                 who), 'warning')
    elif (worker.pay_type or '') == 'monthly':
        flash('%s is on %s a month, below the %s a month minimum wage you '
              'have set for %s. Saved as entered; change it if that is not '
              'what you meant.'
              % (worker.full_name, money.money0(wage), money.money0(floor),
                 who), 'warning')
    else:
        flash('%s is on %s a day, below the %s a day minimum wage you have '
              'set for %s. Saved as entered; change it if that is not what '
              'you meant.'
              % (worker.full_name, money.money0(wage), money.money0(floor),
                 who), 'warning')


def _wage_category_label(category):
    """'Operator', or 'every worker' in the reader's own language.

    A flash is translated by its shape and whatever sits in a slot is
    copied across untouched, so this has to be Hindi before it goes in.
    """
    category = (category or '').strip()
    if category:
        return category
    return i18n.translate('every worker', _current_lang())


#: The app's own names, for a business that has not said which departments it
#: has, or wants these as well (settings_departments).
USUAL_DEPARTMENTS = ('Construction', 'Administration', 'Security',
                     'Maintenance', 'Cleaning', 'Other')


def usual_shown(made):
    """Are the six usual names on the worker form? As the owner said; and where
    nothing was said, as it always was: while there is none of their own."""
    company = CompanySetting.query.first()
    if company and company.usual_departments is not None:
        return company.usual_departments
    return all(d.status == 'archived' for d in made)


def department_choices(worker=None):
    """[(name kept, name shown)] for the worker form.

    The owner's own departments, any that a worker is already in, and the six
    usual names where they are shown. An archived one is not offered. The
    department of the worker being edited always is, letter for letter:
    without it the box opened empty, and he had to be put somewhere else
    before anything about him could be saved.
    """
    made = Department.query.all()
    hidden = {d.name.casefold() for d in made if d.status == 'archived'}
    names = [d.name for d in made if d.status != 'archived']
    if usual_shown(made):
        names += [n for n in USUAL_DEPARTMENTS if n.casefold() not in hidden]
    used = db.session.query(Worker.department).distinct()
    names += sorted(n for (n,) in used if n and n.casefold() not in hidden)

    found = {}
    if worker is not None and worker.department:
        found[worker.department.casefold()] = worker.department
    for name in names:
        found.setdefault(name.casefold(), name)
    return [(n, _ldept(n))
            for n in sorted(found.values(), key=lambda n: (n == 'Other', n.casefold()))]


def as_it_is_kept(name):
    """A department by the name it has already. SECURITY and सुरक्षा are the app's own
    Security, and "khadan" is the Khadan that is there: written once more, it
    stood in the list twice. With or without the dot under a Hindi letter, which
    not every keyboard has."""
    def plain(text):
        return unicodedata.normalize('NFD', text).replace('\u093c', '').casefold()

    # Whole as well: one from before there was a limit is longer than a box holds.
    whole, name = plain(name or ''), clean_text(name, 'department')
    there = [d.name for d in Department.query.order_by(Department.id)]
    there += [n for (n,) in db.session.query(Worker.department).distinct() if n]
    return next((known for known in there if plain(known) in (plain(name), whole)), None) or next(
        (usual for usual in USUAL_DEPARTMENTS if plain(name) in (plain(usual), plain(i18n.translate(usual, 'hi')))), name)


def add_department(name):
    """Put a department (as_it_is_kept) on the list of the business, which is held
    (one_at_a_time): 'added', 'back' if it had been taken off, or 'there' if it is
    on it already."""
    made = Department.query.all()
    row = next((d for d in made if d.name == name), None)
    if row is not None:
        was, row.status = row.status, 'active'
        return 'back' if was == 'archived' else 'there'
    if usual_shown(made):
        # The first department of their own took the six usual names away. They
        # stay now, until the owner takes them off.
        company_row().usual_departments = True
    db.session.add(Department(name=name))
    return 'added'


def department_on_form(was=None):
    """The department a worker form came with. One that was written there, because it
    was in no list, is on the list from now on. `was`: what the worker is in now."""
    name = clean_text(request.form.get('department'), 'department')
    if not name or name == was or name in dict(department_choices()):
        return name
    one_at_a_time()
    name = as_it_is_kept(name)
    if name not in dict(department_choices()):
        add_department(name)
    return name


def company_row():
    """The settings of this business, made if there were none."""
    row = CompanySetting.query.first()
    if row is None:
        row = CompanySetting()
        db.session.add(row)
    return row


@app.route('/add_worker', methods=['GET', 'POST'])
@login_required
def add_worker():
    if not may_add_workers():
        flash('Please ask the owner to make changes.', 'restricted')
        return redirect(url_for('attendance'))
    if not current_user.is_admin:
        return new_man_by_munshi()
    if request.method == 'POST':
        # Two people adding a worker at one moment were given the same number,
        # and one of the two had everything to type again.
        one_at_a_time()
        department = department_on_form()
        worker_id = generate_worker_id(department or 'GEN')
        
        # Create new worker
        worker = Worker()
        worker.worker_id = worker_id
        worker.full_name = clean_text(request.form.get('full_name'), 'full_name')
        worker.phone = (normalize_mobile_number(request.form.get('phone'))
                        or clean_text(request.form.get('phone'), 'phone'))
        warn_if_phone_is_shared(worker.phone)
        worker.email = clean_text(request.form.get('email'), 'email') or None
        worker.address = (request.form.get('address') or '').strip() or None
        worker.position = clean_text(request.form.get('position'), 'position')
        worker.department = department
        worker.employee_type = clean_text(request.form.get('employee_type'), 'employee_type')
        missing = [label for label, value in (
            ('name', worker.full_name), ('phone', worker.phone),
            ('designation', worker.position), ('department', worker.department)) if not value]
        if missing:
            flash('Please fill in the ' + ', '.join(missing) + '.', 'error')
            return redirect(request.url)
        join_date = parse_date_or(request.form.get('join_date'))
        if not join_date:
            flash('Enter a valid joining date.', 'error')
            return redirect(request.url)
        worker.join_date = join_date
        account_error = read_account_start(worker, request.form)
        if account_error:
            flash(account_error, 'error')
            return redirect(request.url)
        pay_error = read_pay(worker, request.form)
        if pay_error:
            flash(pay_error, 'error')
            return redirect(request.url)

        # Optional profile photo upload
        profile_image = request.files.get('profile_image')
        if profile_image and profile_image.filename:
            try:
                worker.profile_image = save_worker_profile_image(profile_image, worker_id)
            except ValueError as exc:
                flash(str(exc), 'error')
                # From a phone, later: his attendance and money are waiting
                # behind him there. The photo can be taken again.
                if 'X-Waited' not in request.headers:
                    return redirect(url_for('add_worker'))
        
        # Generate QR code
        worker.qr_code = generate_qr_code(worker_id)
        
        db.session.add(worker)

        # Payment details: optional, format-checked. A bad format is
        # reported and that one field left unset rather than losing the
        # whole save.
        for payment_error in apply_payment_details(worker, request.form):
            flash(payment_error, 'error')
        _remember_made(worker)
        db.session.commit()
        
        flash(f'Worker {worker.full_name} added successfully with ID: {worker_id}', 'success')
        say_account_balance(worker)
        # A worker with no rate is accepted on purpose (the rate may not be
        # agreed yet) but they would earn nothing, so say so rather than
        # letting it pass in silence.
        if not worker.has_pay_rate:
            flash(f'{worker.full_name} has no pay rate yet, so payroll will '
                  f'show ₹0 for them until one is set.', 'warning')
        warn_if_below_minimum_wage(worker)

        return redirect(url_for('workers'))
    
    # Counting from the first of this month suits a business that pays by the
    # month. Whoever wants another day, or the joining date, changes it.
    return render_template('edit_worker.html', worker=None, absence=_absence_answer(), shift=company_shift(),
                           departments=department_choices(), today=today_ist(),
                           first_of_month=today_ist().replace(day=1))

#: The line in a worker's list of changes that says a munshi wrote them down.
#: new_men_to_price() goes by it.
WRITTEN_DOWN = 'added'


def new_man_by_munshi():
    """A new worker from a munshi who may add one: the name, the mobile and,
    where the munshi looks after more than one place, which. Nothing else is
    read, whatever was sent: the pay, the account and the papers are for the
    owner to write.

    The rest is as on the owner's form for a daily worker with only the boxes on
    top filled in, and no rate. Nothing is earned until the owner writes one,
    and then it counts from the first day (terms_begin)."""
    places = places_of(current_user)
    if request.method != 'POST':
        return render_template('new_man.html', places=places, today=today_ist())

    one_at_a_time()
    name = clean_text(request.form.get('full_name'), 'full_name')
    phone = (normalize_mobile_number(request.form.get('phone'))
             or clean_text(request.form.get('phone'), 'phone'))
    place = next((one for one in places if len(places) == 1 or one.key == request.form.get('place')), None)
    missing = [label for label, value in (
        ('name', name), ('phone', phone), ('site', place or not places)) if not value]
    if missing:
        flash('Please fill in the ' + ', '.join(missing) + '.', 'error')
        return redirect(url_for('add_worker'))

    known = known_by(name, phone)
    if known is not None and known.status != 'active':
        said = f'{known.full_name} ({known.worker_id}){NOTE_DASH}came back'
        # Undone first: with the number of this entry kept, sent again it would
        # be told that it was saved (_write_only_once).
        db.session.rollback()
        if not Notification.query.filter_by(title=said, is_read=False).first():
            notify_admin(said, f'{current_user.full_name} · Open "Have left" in Workers and take them back')
        db.session.commit()
        flash('This person worked here before and has left. Please ask the owner to take them back.', 'error')
        return redirect(url_for('add_worker'))
    if known is not None:
        if not worker_visible_to_user(known, current_user):
            flash('This person is in the app already, at another site. Please ask the owner.', 'error')
            return redirect(url_for('add_worker'))
        # Added on another phone meanwhile. What was marked on this one is theirs.
        flash(f'{known.full_name} is on the list already, with ID {known.worker_id}.', 'warning')
        _remember_made(known)
        db.session.commit()
        return redirect(url_for('attendance'))

    worker = Worker(full_name=name, phone=phone, department=usual_department(), employee_type='Daily Wage',
                    position=i18n.translate('Worker', _current_lang()), join_date=_pressed_at().date())
    worker.worker_id = generate_worker_id(worker.department)
    worker.qr_code = generate_qr_code(worker.worker_id)
    read_pay(worker, as_the_form_comes(company_shift()))
    db.session.add(worker)
    db.session.flush()
    if place:
        db.session.add(ProjectAssignment(worker_id=worker.id, site_id=place.site, project_id=place.project,
                                         start_date=worker.join_date, status='active', created_by=current_user.id))
    db.session.add(WorkerModification(worker_id=worker.id, mod_type=WRITTEN_DOWN,
                                      description=f'Added by {current_user.full_name}',
                                      effective_date=worker.join_date, created_by=current_user.id))
    # Read already: the card behind the bell asks for the rate, and one thing
    # is counted once.
    db.session.add(Notification(title=f'{worker.full_name} ({worker.worker_id}){NOTE_DASH}new worker',
                                body=' · '.join([current_user.full_name] + ([place.name] if place else [])),
                                category='attendance', is_read=True))
    _remember_made(worker)
    others = [w for w in Worker.query.filter(Worker.phone == phone, Worker.id != worker.id, Worker.status == 'active')
              if worker_visible_to_user(w, current_user)]
    db.session.commit()
    flash(f'Worker {worker.full_name} added successfully with ID: {worker.worker_id}', 'success')
    if others:
        flash(f'This number is also saved for {others[0].full_name} ({others[0].worker_id}). '
              f'If it is the same person, tell the owner.', 'warning')
    return redirect(url_for('attendance'))


def places_of(user):
    """The sites and projects a munshi is kept to, for a worker added by them.
    Without one of these the new worker would not be on their list. None for a
    munshi who sees everybody."""
    sites = [SimpleNamespace(key='site-%d' % s.id, name=s.name, site=s.id, project=None, open=s.status == 'active')
             for s in Site.query.filter(Site.id.in_(user.site_id_list)).order_by(Site.name)]
    projects = [SimpleNamespace(key='project-%d' % p.id, name=p.name, site=p.site_id, project=p.id, open=p.status == 'active')
                for p in Project.query.filter(Project.id.in_(user.project_id_list)).order_by(Project.name)]
    return [one for one in sites + projects if one.open] or sites + projects


def known_by(name, phone):
    """Whoever has this name and this number, those who work here first. Two
    brothers on one phone have two names, and are two."""
    same = [w for w in Worker.query.filter(Worker.phone.in_(authguard.stored_forms(phone))).order_by(Worker.id)
            if ' '.join(w.full_name.split()).casefold() == name.casefold()]
    return next((w for w in same if w.status == 'active'), same[-1] if same else None)


def usual_department():
    """Where most of those working here are. The owner has it on the form the
    rate is written on, and puts it right there."""
    found = (db.session.query(Worker.department).filter(Worker.status == 'active', Worker.department != '')
             .group_by(Worker.department).order_by(func.count().desc(), Worker.department).first())
    return found[0] if found else 'Other'


def as_the_form_comes(shift):
    """What the owner's form of a new daily worker sends by itself (the first
    values in edit_worker.html), for read_pay."""
    form = {'pay_type': 'daily', 'no_work_no_pay': 'on', 'start_time': shift.start, 'end_time': shift.end,
            'late_free_minutes': str(shift.free),
            'closure_calculation_method': shift.holiday.closure_calculation_method,
            'closure_extra_percentage': str(shift.holiday.closure_extra_percentage)}
    if shift.holiday.closure_extra_pay_enabled:
        form['closure_extra_pay_enabled'] = 'on'
    if shift.fined.late_policy_enabled:
        form.update(late_policy_enabled='on', late_deduction_type=shift.fined.late_deduction_type,
                    late_deduction=str(shift.fined.late_deduction_per_day or ''))
    return form


def new_men_to_price():
    """Whom a munshi has written down and nobody has written a rate for, the
    latest first. They work, and earn nothing until it is written."""
    if not current_user.is_admin:
        return []
    bare = {w.id: w for w in Worker.query.filter(
        Worker.status == 'active', *[func.coalesce(getattr(Worker, rate), 0) == 0 for rate in terms.RATES.values()])}
    if not bare:
        return []
    said = WorkerModification.query.filter(
        WorkerModification.mod_type == WRITTEN_DOWN, WorkerModification.worker_id.in_(list(bare))).all()
    return [bare[key] for key in sorted({change.worker_id for change in said}, reverse=True)]


def read_pay(worker, form):
    """How he is paid, off the form of a worker. What is wrong with it, or None.

    What belongs to another way of being paid is emptied. An absent or
    unreadable time leaves the shift unset rather than raising."""
    kind = form.get('pay_type') or 'daily'
    if kind not in terms.RATES:
        return 'Choose how this worker is paid.'
    worker.pay_type = kind
    worker.daily_rate = worker.monthly_salary = worker.hourly_rate = worker.project_rate = None
    worker.start_time = worker.end_time = None
    worker.break_duration = 0
    worker.allowed_leaves_per_month = 2
    worker.leave_deduction_per_day = None
    worker.leave_policy_enabled = False
    worker.overtime_enabled = False
    worker.overtime_rate = None
    worker.overtime_type = 'hour'
    worker.late_policy_enabled = False
    worker.late_deduction_per_day = None
    worker.late_deduction_type = 'day'
    worker.no_work_no_pay = True
    worker.half_day_rate = None
    worker.half_day_grace_minutes = 20

    # Every sum on the form is read by one rule. Only the main rate was: an
    # overtime rate of "-80" or of eleven digits went in as it was typed.
    wrong = []

    def rate(field):
        amount, problem = clean_rate(form.get(field))
        if problem:
            wrong.append(problem)
        return amount

    main = terms.RATES[kind]
    setattr(worker, main, rate(main))
    if kind in ('daily', 'monthly'):
        worker.start_time = parse_time_or(form.get('start_time'))
        worker.end_time = parse_time_or(form.get('end_time'))
        worker.overtime_enabled = 'overtime_enabled' in form
        if worker.overtime_enabled and form.get('overtime_rate'):
            worker.overtime_rate = rate('overtime_rate')
            worker.overtime_type = 'minute' if form.get('overtime_type') == 'minute' else 'hour'
        worker.late_policy_enabled = 'late_policy_enabled' in form
        if worker.late_policy_enabled and form.get('late_deduction'):
            worker.late_deduction_per_day = rate('late_deduction')
        late_type = form.get('late_deduction_type', 'day')
        worker.late_deduction_type = late_type if late_type in LATE_KINDS else 'day'
        worker.no_work_no_pay = 'no_work_no_pay' in form
        read_late_allowed(worker, form)
        read_holiday_extra(worker, form)
        if form.get('half_day_rate'):
            worker.half_day_rate = rate('half_day_rate')
        elif kind == 'daily' and worker.daily_rate:
            worker.half_day_rate = worker.daily_rate / 2.0
        worker.half_day_grace_minutes = min(max(parse_int(form.get('half_day_grace_minutes'), 20), 15), 25)
    if kind == 'monthly':
        worker.monthly_working_days = min(max(parse_int(form.get('monthly_working_days'), 30), 1), 31)
        worker.allowed_leaves_per_month = min(max(parse_int(form.get('allowed_leaves'), 2), 0), 31)
        if form.get('leave_deduction'):
            worker.leave_deduction_per_day = rate('leave_deduction')
        worker.leave_policy_enabled = 'leave_policy_enabled' in form
    if kind in ('monthly', 'hourly'):
        worker.standard_working_hours = min(max(parse_int(form.get('standard_working_hours'), 8), 1), 24)
    return wrong[0] if wrong else None


def worker_has_more(worker):
    """Is there anything under "More details" that somebody filled in?

    The form fills some of it by itself (two leaves, say): those figures alone
    do not open it.
    """
    filled = [worker.email, worker.address, worker.bank_account_name, worker.bank_account_number,
              worker.bank_ifsc, worker.upi_id, worker.masked_aadhaar, worker.pan_number,
              worker.opening_balance,
              worker.employee_type not in ('Full Time', 'Daily Wage')]
    if worker.pay_type in ('daily', 'monthly'):
        half = worker.half_day_rate
        if worker.pay_type == 'daily' and half == (worker.daily_rate or 0) / 2:
            half = None
        filled += [worker.overtime_enabled, worker.late_policy_enabled, worker.closure_extra_pay_enabled, half is not None,
                   (worker.half_day_grace_minutes or 20) != 20]
    if worker.pay_type == 'daily':
        filled.append(not worker.no_work_no_pay)
    if worker.pay_type == 'monthly':
        filled += [(worker.monthly_working_days or 30) != 30,
                   (worker.standard_working_hours or 8) != 8,
                   worker.allowed_leaves_per_month not in (None, 2),
                   worker.leave_deduction_per_day not in (None, 500),
                   not worker.leave_policy_enabled]
    return any(filled)


def read_late_allowed(worker, form):
    """How many minutes late cost nothing, and how many after the shift are not
    overtime. A form that does not ask leaves it
    alone. Empty is the old way for a worker who is on it, and none for a new
    one: nobody is put on the old way any more."""
    if 'late_free_minutes' in form:
        minutes = parse_int(form.get('late_free_minutes'), None if worker.id else 0)
        worker.late_free_minutes = None if minutes is None else min(max(minutes, 0), 120)
    if 'overtime_after_minutes' in form:
        minutes = parse_int(form.get('overtime_after_minutes'), None if worker.id else 0)
        worker.overtime_after_minutes = None if minutes is None else min(max(minutes, 0), 120)


def read_holiday_extra(worker, form):
    """The extra for a closed day off the form. A form that does not ask leaves
    it alone. Written anew it goes by the worker's own shift, and left as it
    was it goes by what it did."""
    if 'closure_extra_percentage' not in form:
        return
    method = form.get('closure_calculation_method')
    new = ('closure_extra_pay_enabled' in form, method if method in HOLIDAY_METHODS else 'daily_percent',
           min(max(parse_float(form.get('closure_extra_percentage'), 0.0) or 0.0, 0.0), 500.0))
    had = (bool(worker.closure_extra_pay_enabled), worker.closure_calculation_method or 'daily_percent',
           float(worker.closure_extra_percentage or 0))
    if new != had:
        worker.closure_by_shift = True
    worker.closure_extra_pay_enabled, worker.closure_calculation_method, worker.closure_extra_percentage = new


HOLIDAY_METHODS = ('daily_percent', 'hourly_percent', 'minute_percent')


def company_shift():
    """What the form of a new worker starts with: the owner's own hours, or
    nine to six and ten minutes until he has written them."""
    with db.session.no_autoflush:          # asked while a day is half written
        row = CompanySetting.query.first()
    kept = bool(row and row.shift_start and row.shift_end)
    kind = row.late_fine_type if row and row.late_fine_type in LATE_KINDS else None
    return SimpleNamespace(
        kept=kept, row=row,
        start=row.shift_start.strftime('%H:%M') if kept else '09:00',
        end=row.shift_end.strftime('%H:%M') if kept else '18:00',
        free=row.late_free_minutes if row and row.late_free_minutes is not None else 10,
        over=row.overtime_after_minutes if row and row.overtime_after_minutes is not None else 15,
        fined=SimpleNamespace(late_policy_enabled=bool(kind), late_deduction_type=kind or 'day',
                              late_deduction_per_day=row.late_fine if kind else None),
        holiday=SimpleNamespace(
            closure_extra_pay_enabled=bool(row and row.holiday_percent),
            closure_calculation_method=(row and row.holiday_method) or 'daily_percent',
            closure_extra_percentage=(row and row.holiday_percent) or 0))


#: What a fine for lateness can be counted by.
LATE_KINDS = ('minute', 'hour', 'day')


def read_account_start(worker, form):
    """Take the account's starting day and old balance off the form.

    Returns the reason it cannot, or None. A form drawn before these fields
    existed does not send them, and must not wipe them.
    """
    if 'account_from' not in form:
        return None
    raw_date = (form.get('account_from') or '').strip()
    raw_amount = (form.get('opening_amount') or '').strip()
    starts = parse_date_or(raw_date)
    if raw_date and not starts:
        return 'Enter a valid date for when the account starts.'
    if starts and starts > today_ist():
        return 'The account cannot start on a day that has not come yet.'
    try:
        amount = float(raw_amount or 0)
    except ValueError:
        return 'Enter the old balance as a number.'
    # The comparison is written so that "nan" fails it as well.
    if not 0 <= amount <= MAX_PAY_RATE:
        return 'Enter the old balance as a number.'
    if amount and not starts:
        return ('Enter the day the old balance is up to. Without it the app '
                'counts from the joining date and that money is counted twice.')
    if form.get('opening_side') == 'worker_owes':
        amount = -amount
    worker.account_from = starts
    worker.opening_balance = round(amount, 2) or None
    return None


def say_account_balance(worker):
    """After the start of an account is set, what it now comes to. The figure
    is the check: a wrong date shows here as a sum nobody owes."""
    if worker.account_from or worker.opening_balance:
        owed = worker_ledger(worker)['outstanding']
        flash(f'{worker.full_name}: {money.money(owed)} owed as of today.', 'info')


WORKER_TRACKED_FIELDS = (
    ('account_from', 'Account Starts'),
    ('opening_balance', 'Old Balance'),
    ('position', 'Designation'),
    ('department', 'Department'),
    ('employee_type', 'Worker Category'),
    ('pay_type', 'Pay Type'),
    ('daily_rate', 'Daily Rate'),
    ('monthly_salary', 'Monthly Salary'),
    ('hourly_rate', 'Hourly Rate'),
    ('project_rate', 'Project Rate'),
    ('allowed_leaves_per_month', 'Allowed Leaves / Month'),
    ('start_time', 'Start Time'),
    ('end_time', 'End Time'),
    ('overtime_rate', 'Overtime Rate'),
    ('late_deduction_per_day', 'Late Fine Rate'),
    ('late_free_minutes', 'Minutes late that cost nothing'),
    ('overtime_after_minutes', 'Overtime after how many minutes'),
    ('closure_extra_percentage', 'Extra on a closed day (%)'),
)

def _was_paid():
    """A month something was paid for, whole or in part."""
    return db.or_(PayrollRecord.paid_amount > 0,
                  db.and_(PayrollRecord.paid_amount.is_(None), PayrollRecord.status == 'paid'))


def last_paid_day(worker):
    """The last day of the last month anything was paid for, or None."""
    last = PayrollRecord.query.filter(
        PayrollRecord.worker_id == worker.id, _was_paid()
    ).order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc()).first()
    return last and date(last.year, last.month, _cal.monthrange(last.year, last.month)[1])


def terms_begin(worker, choice, day=None, before=None):
    """(first day of the new rate or shift, what is wrong with it).

    A day of a month that is paid is not priced again: what was handed over is
    what it was worth. From today on is always open, that month's too.

    A first rate counts from the first day, unless the owner says otherwise.
    Somebody added on Monday whose rate was written on Wednesday was paid
    nothing for the two days between. `before`: terms.of(worker) from ahead of
    the change, for a worker who has it already."""
    today, paid = today_ist(), last_paid_day(worker)
    earliest = worker.pay_start or today
    if paid:
        earliest = max(earliest, min(paid + timedelta(days=1), today))
    added_today = worker.created_at and worker.created_at.date() == today
    if choice == 'start' or (not choice and (
            added_today and not terms.kept(worker) or terms.never_priced(worker, before))):
        return earliest, None
    start = {'month': today.replace(day=1), 'date': day}.get(choice, today)
    if not start:
        return None, 'Choose the day the change begins.'
    if start > today + timedelta(days=366):
        return None, 'That day is too far ahead.'
    if start < earliest and paid and start <= paid:
        return None, (f'{MONTH_NAMES[paid.month - 1]} {paid.year} is paid and does not change. '
                      f'Choose {earliest.strftime("%d %b %Y")} or later.')
    return max(start, earliest) if paid else start, None


def change_terms(worker, before, begins):
    """terms.change(), and the overtime of the days it reaches back to: those
    minutes are written on the day when a worker goes home, by the shift he
    had then. Only where they are what that shift gave; a figure from anywhere
    else is left. True if anything was changed."""
    days = AttendanceRecord.query.filter(
        AttendanceRecord.worker_id == worker.id, AttendanceRecord.date >= begins,
        AttendanceRecord.status.in_(('present', 'late')), AttendanceRecord.check_out_time.isnot(None)).all()
    counted = [day for day in days if not day.is_half_day
               and (day.overtime_minutes or 0) == _overtime_minutes(terms.was(worker, before, day.date), day)]
    if not terms.change(worker, before, begins, by=current_user.id):
        return False
    for day in counted:
        day.overtime_minutes = calculate_overtime_minutes_for_record(worker, day)
    return True


def log_worker_changes(worker, before_values, begins=None):
    """Write a permanent WorkerModification row for each tracked field change."""
    for field, label in WORKER_TRACKED_FIELDS:
        old = before_values.get(field)
        new = getattr(worker, field)
        if str(old if old is not None else '') == str(new if new is not None else ''):
            continue
        if field in ('pay_type', 'employee_type'):
            mod_type = 'category_change'
        elif field == 'position':
            mod_type = 'promotion' if before_values.get('position') else 'profile_edit'
        elif field in ('daily_rate', 'monthly_salary', 'hourly_rate', 'project_rate'):
            mod_type = 'salary_change'
        else:
            mod_type = 'profile_edit'
        db.session.add(WorkerModification(
            worker_id=worker.id,
            mod_type=mod_type,
            field_name=label,
            old_value=str(old) if old is not None else None,
            new_value=str(new) if new is not None else None,
            description=f'{label} changed',
            effective_date=begins or today_ist(),
            created_by=current_user.id,
        ))

@app.route('/edit_worker/<int:worker_id>', methods=['GET', 'POST'])
@admin_required
def edit_worker(worker_id):
    worker = tenant_get_or_404(Worker, worker_id)

    if request.method == 'POST':
        before_values = {field: getattr(worker, field) for field, _ in WORKER_TRACKED_FIELDS}
        paid_by = terms.of(worker)
        first_rate = terms.never_priced(worker)
        joined, began = worker.join_date, worker.pay_start
        department = department_on_form(was=worker.department)
        # Update worker details
        worker.full_name = clean_text(request.form.get('full_name'), 'full_name')
        worker.phone = (normalize_mobile_number(request.form.get('phone'))
                        or clean_text(request.form.get('phone'), 'phone'))
        warn_if_phone_is_shared(worker.phone, exclude_id=worker.id)
        worker.email = clean_text(request.form.get('email'), 'email') or None
        worker.address = (request.form.get('address') or '').strip() or None
        worker.position = clean_text(request.form.get('position'), 'position')
        worker.department = department
        worker.employee_type = clean_text(request.form.get('employee_type'), 'employee_type')
        missing = [label for label, value in (
            ('name', worker.full_name), ('phone', worker.phone),
            ('designation', worker.position), ('department', worker.department)) if not value]
        if missing:
            flash('Please fill in the ' + ', '.join(missing) + '.', 'error')
            return redirect(request.url)
        join_date = parse_date_or(request.form.get('join_date'))
        if not join_date:
            flash('Enter a valid joining date.', 'error')
            return redirect(request.url)
        worker.join_date = join_date
        account_error = read_account_start(worker, request.form)
        if account_error:
            flash(account_error, 'error')
            return redirect(request.url)
        pay_error = read_pay(worker, request.form)
        if pay_error:
            flash(pay_error, 'error')
            return redirect(request.url)
        # The half-day box comes filled in with half of the old rate, and folded
        # away. Left as it came, it is half of the new one.
        if worker.half_day_rate == paid_by['half_day_rate']:
            keep_half_day_in_step(worker, paid_by['daily_rate'])
        by_hand = (worker.pay_type == paid_by['pay_type'] == 'daily' and worker.half_day_rate != paid_by['half_day_rate']
                   and not (_half_in_step(paid_by['daily_rate'], paid_by['half_day_rate'])
                            and _half_in_step(worker.daily_rate, worker.half_day_rate)))

        begins = None
        if terms.of(worker) != paid_by:
            begins, wrong = terms_begin(worker, request.form.get('terms_from'),
                                        parse_date_or(request.form.get('terms_day')), paid_by)
            if wrong:
                db.session.rollback()
                flash(wrong, 'error')
                return redirect(url_for('edit_worker', worker_id=worker_id))
            change_terms(worker, paid_by, begins)

        # Optional profile photo upload (replaces existing photo)
        profile_image = request.files.get('profile_image')
        if profile_image and profile_image.filename:
            try:
                worker.profile_image = save_worker_profile_image(profile_image, worker.worker_id)
            except ValueError as exc:
                flash(str(exc), 'error')
                return redirect(url_for('edit_worker', worker_id=worker_id))
        
        worker.updated_at = now_ist()

        log_worker_changes(worker, before_values, begins)
        if by_hand:
            _half_day_written(worker, paid_by['half_day_rate'], worker.half_day_rate, begins)

        # Payment details: optional, format-checked. A bad format is
        # reported and that one field left unset rather than losing the
        # whole save.
        for payment_error in apply_payment_details(worker, request.form):
            flash(payment_error, 'error')
        db.session.commit()
        flash(f'Worker {worker.full_name} updated successfully', 'success')
        # Said to whoever was asked. A name put right is not a new rate.
        if begins and request.form.get('terms_from') and begins > (worker.pay_start or begins):
            flash(f'The new rate or shift counts from {begins.strftime("%d %b %Y")}. '
                  f'The days before it stay as they were.', 'info')
        elif begins and first_rate and worker.has_pay_rate and begins < today_ist():
            flash(f'The rate counts from {begins.strftime("%d %b %Y")}, the first day.', 'info')
        if (before_values['account_from'], before_values['opening_balance']) != (
                worker.account_from, worker.opening_balance):
            say_account_balance(worker)
        # Days before the joining day are not paid. Today's date left in the box
        # by mistake took a month of work off his account without a word.
        if joined and worker.join_date > joined:
            lost = AttendanceRecord.query.filter(
                AttendanceRecord.worker_id == worker.id, AttendanceRecord.status.in_(('present', 'late')),
                AttendanceRecord.date >= began, AttendanceRecord.date < worker.pay_start).count()
            if lost:
                flash(f'{worker.full_name} was marked present on {lost} day(s) before '
                      f'{worker.join_date.strftime("%d %B %Y")}. No pay is added for that now. '
                      f'If that is not right, put the old joining date back.', 'warning')
        # A worker with no rate is accepted on purpose (the rate may not be
        # agreed yet) but they would earn nothing, so say so rather than
        # letting it pass in silence.
        if not worker.has_pay_rate:
            flash(f'{worker.full_name} has no pay rate yet, so payroll will '
                  f'show ₹0 for them until one is set.', 'warning')
        warn_if_below_minimum_wage(worker)

        return redirect(url_for('worker_profile', worker_id=worker_id))

    paid = last_paid_day(worker)
    written_by = WorkerModification.query.filter_by(worker_id=worker.id, mod_type=WRITTEN_DOWN).first()
    return render_template('edit_worker.html', worker=worker, absence=_absence_answer(), shift=company_shift(),
                           more_open=worker_has_more(worker), today=today_ist(),
                           first_rate=terms.never_priced(worker), written_by=written_by,
                           ask_from=(worker.pay_start or today_ist()) < today_ist(),
                           paid_until=paid and min(paid, today_ist() - timedelta(days=1)),
                           coming=terms_coming(worker),
                           departments=department_choices(worker))

@app.route('/attendance')
@login_required
def attendance():
    # A bad ?date= (stale bookmark, hand-edited URL) must not take the screen
    # down — fall back to today rather than raising.
    selected_date = parse_date_or(request.args.get('date'), today_ist())
    # And not past today. The date picker on this screen is already capped
    # at today; the "next day" arrow beside it is not, so one tap landed on
    # tomorrow and a few more on next February. Nothing on a future day
    # works — attendance is refused there by six separate guards and the
    # money endpoint now refuses it too — so the day was a screen where the
    # only thing that still functioned was the thing that should not have.
    # Clamped the way the supervisor's team screen already clamps, rather
    # than by removing the arrow: a planned shutdown is still entered on
    # the closures screen, which takes a future date on purpose.
    if selected_date > today_ist():
        selected_date = today_ist()
    site_filter = parse_int(request.args.get('site'), 0)
    marker_filter = parse_int(request.args.get('marked_by'), 0)
    search = (request.args.get('search') or '').strip().lower()

    # Get all workers and their attendance for the selected date.
    # Paged: rendering every worker took 8.6s on a 5,000-worker roster. The
    # counters above come from _scan_stats, which works over the whole
    # visible set, so paging the list below does not change any number the
    # user reads — and bulk actions run server-side over everyone, not over
    # the page.
    page = max(1, parse_int(request.args.get('page'), 1))
    # A man who starts on the 1st is not on the gate list in December. Same
    # rule the day API enforces; it was missing here, which is how a day
    # before his joining date got marked and paid at all.
    workers = [w for w in roster_query().all()
               if employed_on(w, selected_date)]
    closures_today = ClosureDay.query.filter_by(date=selected_date).all()

    # One query for the whole day's records instead of one per worker.
    records_today = {}
    if workers:
        records_today = {
            r.worker_id: r
            for r in AttendanceRecord.query.filter(
                AttendanceRecord.date == selected_date,
                AttendanceRecord.worker_id.in_([w.id for w in workers]),
            ).all()
        }

    attendance_data = []
    visible_rows = []

    for worker in workers:
        # Attendance users only see workers on their assigned sites/projects
        if not worker_visible_to_user(worker, current_user, on_date=selected_date):
            continue

        # Resolve the assignment active on the viewed date so historical
        # filtering/display reflects where the worker was then, not today.
        assignment = next((a for a in worker.assignments if assignment_active_on(a, selected_date)), None)
        if site_filter and (not assignment or assignment.site_id != site_filter):
            continue

        if search and search not in worker.full_name.lower() and search not in worker.worker_id.lower():
            continue

        attendance = records_today.get(worker.id)

        if marker_filter and (not attendance or attendance.marked_by != marker_filter):
            continue

        # Only the filters run for every worker. Wage, overtime and the
        # status line are worked out after the slice below, so a 5,000-worker
        # roster costs fifty calculations rather than five thousand.
        visible_rows.append((worker, attendance, assignment))

    # On last evening's shift still, when it is this morning. Written on
    # yesterday, so this list had him as a man nobody has marked.
    nights = {}
    if selected_date == today_ist():
        eve = {r.worker_id: r for r in AttendanceRecord.query.filter(
            AttendanceRecord.date == selected_date - timedelta(days=1),
            AttendanceRecord.check_in_time.isnot(None), AttendanceRecord.check_out_time.is_(None))}
        for worker, attendance, _assignment in visible_rows:
            if worker.id in eve and not _at_work(attendance):
                nights[worker.id] = last_night(worker, eve)

    # Whom nobody has marked comes first (the owner, step 47): it is what the
    # screen is opened for, and with those at work on top the men still to
    # come were further down each time it was opened again. Then whoever is
    # at work, checked in and not out, whose shift has still to be closed.
    # Then the rest. Whoever is still on last night's shift leads his group.
    #
    # Sorted here rather than in the template because the list is paged.
    # sort() is stable, so inside each group the roster's own ordering
    # (roster_query) is untouched.
    def _group(row):
        record = row[1]
        if record is None:
            return 'left'
        return 'at_work' if record.check_in_time and not record.check_out_time else 'marked'

    order = {'left': 0, 'at_work': 1, 'marked': 2}
    # And whoever started today leads those still to be marked: they were added a
    # minute ago, and are standing there. As on the phone, with no signal (waiting.js).
    visible_rows.sort(key=lambda row: (order[_group(row)], not nights.get(row[0].id),
                                       not (row[1] is None and row[0].join_date == selected_date)))
    groups = Counter(_group(row) for row in visible_rows)

    # Where this page begins, and not its number: whoever has been marked on it
    # since it came is at the end of the list by now, so the next one begins
    # that much earlier (#ep-next in the template). By number it would have
    # stepped over as many who still have to be marked.
    total_rows = len(visible_rows)
    start = parse_int(request.args.get('start'), (page - 1) * ATTENDANCE_PER_PAGE)
    if not 0 <= start < total_rows:
        start = 0
    page_rows = visible_rows[start:start + ATTENDANCE_PER_PAGE]

    for worker, attendance, assignment in page_rows:
        wage = 0.0
        pay_mode = 'none'
        overtime_pay = 0.0
        if attendance:
            wage, pay_mode = calculate_daily_wage_for_record(worker, attendance)
            # calculate overtime pay if any
            then = terms.on(worker, selected_date)
            if then.overtime_enabled and then.overtime_rate and attendance.overtime_minutes:
                if then.overtime_type == 'minute':
                    units = float(attendance.overtime_minutes)
                else:
                    units = attendance.overtime_minutes / 60.0
                overtime_pay = units * float(then.overtime_rate)

        attendance_data.append({
            'worker': worker,
            'attendance': attendance,
            'assignment': assignment,
            'closure': closure_for_worker_on_date(worker, selected_date, closures_today),
            # The same as the sort above used, so a heading can never land on
            # the wrong row.
            'group': _group((worker, attendance)),
            'wage': wage,
            'pay_mode': pay_mode,
            'overtime_pay': overtime_pay,
            # Single combined status line, built by the same helper the API
            # uses, so server render and in-place updates can't drift.
            'meta': attendance_row_meta(worker, attendance),
            'last_night': nights.get(worker.id),
        })

    # Company-wide closure banner (per-worker closures shown inline)
    closure = next((c for c in closures_today if c.scope in (None, '', 'company')), None)

    sites = Site.query.filter_by(status='active').order_by(Site.name).all()
    attendance_users = User.query.filter(User.role == 'attendance', User.account_id == current_user.account_id).order_by(User.full_name).all()

    # Month grid for the interactive calendar, keyed by day-of-month like the
    # other calendar hosts. Records/closures for the *whole* month, not just
    # the selected day, so the grid is colour-coded before anything is clicked.
    month_start = selected_date.replace(day=1)
    month_end = date(selected_date.year, selected_date.month,
                     _cal.monthrange(selected_date.year, selected_date.month)[1])
    visible_ids = [w.id for w in _visible_active_workers(selected_date)]
    # The grid only needs one status per day, and the partial reads nothing
    # but `.status` off it. Loading every record to work that out meant
    # hydrating 155,000 ORM objects on a 5,000-worker month — which was the
    # single biggest cost on this screen. Let the database reduce it instead:
    # at most one row per (day, status).
    _priority = {'present': 3, 'late': 2, 'leave': 1, 'absent': 0}
    calendar_data = {}
    if visible_ids:
        day_statuses = db.session.query(
            AttendanceRecord.date, AttendanceRecord.status
        ).filter(
            AttendanceRecord.date >= month_start,
            AttendanceRecord.date <= month_end,
            AttendanceRecord.worker_id.in_(visible_ids),
        ).group_by(AttendanceRecord.date, AttendanceRecord.status).all()

        best_rank = {}
        for rec_date, status in day_statuses:
            rank = _priority.get(status, -1)
            if rec_date.day not in best_rank or rank > best_rank[rec_date.day]:
                best_rank[rec_date.day] = rank
                calendar_data[rec_date.day] = CalendarDay(status)
    closure_days = {
        c.date.day: c for c in ClosureDay.query.filter(
            ClosureDay.date >= month_start, ClosureDay.date <= month_end).all()
    }

    day_marks = {}
    return render_template('attendance.html',
                         attendance_data=attendance_data,
                         prev_start=max(0, start - ATTENDANCE_PER_PAGE) if start else None,
                         next_start=start + ATTENDANCE_PER_PAGE if start + ATTENDANCE_PER_PAGE < total_rows else None,
                         shown_from=start + 1 if attendance_data else 0,
                         shown_to=start + len(attendance_data),
                         total_rows=total_rows,
                         groups=groups,
                         selected_date=selected_date,
                         today=today_ist(),
                         stats=_scan_stats(selected_date, day_marks),
                         day_marks=day_marks,
                         calendar_data=calendar_data,
                         closure_days=closure_days,
                         month_start=month_start,
                         closure=closure,
                         sites=sites,
                         attendance_users=attendance_users,
                         site_filter=site_filter,
                         marker_filter=marker_filter,
                         search=search,
                         timedelta=timedelta)

#: What a closed day can be written down as: the choices on the Closures screen.
CLOSURE_TYPES = ('holiday', 'national', 'company', 'emergency', 'maintenance', 'other')


@app.route('/closures', methods=['GET', 'POST'])
@admin_required
def closures():
    if request.method == 'POST':
        closure_date = parse_date_or(request.form.get('date'))
        if not closure_date:
            flash('Enter a valid date for the closed day.', 'error')
            return redirect(url_for('closures'))
        reason = request.form.get('reason', '').strip()
        if not reason:
            flash('A closed day needs a reason.', 'error')
            return redirect(url_for('closures'))
        closure_type = request.form.get('type', 'holiday').strip().lower()
        if closure_type not in CLOSURE_TYPES:
            closure_type = 'holiday'
        allow_attendance = 'allow_attendance' in request.form
        # Half day: the office is open for part of it, so attendance is.
        half_day = request.form.get('duration') == 'half'
        if half_day:
            allow_attendance = True
        scope = request.form.get('scope', 'company')
        if scope not in ('company', 'site', 'project'):
            scope = 'company'
        site_id = one_of_mine(Site, request.form.get('site_id'))
        project_id = one_of_mine(Project, request.form.get('project_id'))
        if scope == 'site' and not site_id:
            scope = 'company'
        if scope == 'project' and not project_id:
            scope = 'company'
        if scope != 'site':
            site_id = None
        if scope != 'project':
            project_id = None

        existing = ClosureDay.query.filter_by(
            date=closure_date, scope=scope, site_id=site_id, project_id=project_id
        ).first()
        if existing:
            existing.reason = reason
            existing.type = closure_type
            existing.allow_attendance = allow_attendance
            existing.half_day = half_day
            flash('Closed day updated successfully', 'success')
        else:
            closure = ClosureDay()
            closure.date = closure_date
            closure.reason = reason
            closure.type = closure_type
            closure.scope = scope
            closure.site_id = site_id
            closure.project_id = project_id
            closure.allow_attendance = allow_attendance
            closure.half_day = half_day
            db.session.add(closure)
            flash('Closed day added successfully', 'success')

        db.session.commit()
        return redirect(url_for('closures'))

    upcoming_closures = ClosureDay.query.filter(
        ClosureDay.date >= today_ist()
    ).order_by(ClosureDay.date).all()

    sites = Site.query.filter_by(status='active').order_by(Site.name).all()
    projects = Project.query.filter(Project.status != 'archived').order_by(Project.name).all()

    return render_template('closures.html', closures=upcoming_closures, date=ISTDate,
                           sites=sites, projects=projects)

def last_day_guess(worker):
    """The day he was last at work, or today if nobody ever marked him."""
    last = db.session.query(func.max(AttendanceRecord.date)).filter(
        AttendanceRecord.worker_id == worker.id,
        AttendanceRecord.status.in_(('present', 'late'))).scalar()
    return max(last or today_ist(), worker.join_date)


def _last_day_problem(worker, day):
    """Why this cannot be his last day, or None."""
    if not day:
        return 'Enter a valid last day.'
    if day > today_ist():
        return 'The last day cannot be in the future.'
    if day < worker.pay_start:
        return 'The last day cannot be before %s.' % worker.pay_start.strftime('%d %B %Y')
    last = last_day_guess(worker)
    if last > day and AttendanceRecord.query.filter_by(worker_id=worker.id, date=last).first():
        return '%s is marked present on %s, so the last day cannot be before it.' % (
            worker.full_name, last.strftime('%d %B %Y'))
    return None


def _note_change(worker, label, old, new, day):
    db.session.add(WorkerModification(
        worker_id=worker.id, mod_type='other', field_name=label,
        old_value=old.strftime('%d %b %Y') if old else None,
        new_value=new.strftime('%d %b %Y') if new else None,
        effective_date=day, created_by=current_user.id))


def set_last_day(worker, day):
    if worker.left_on != day:
        _note_change(worker, 'Last Day', worker.left_on, day, day)
    worker.status = 'inactive'
    worker.left_on = day


def take_back(worker, back):
    """He is working here again from `back`.

    A monthly salary must not be paid for the time he was away. What was owed
    when he left becomes the old balance, and his account starts again on the
    day he is back: the same two boxes as on the worker form.
    """
    left = worker.left_on
    if left and (back - left).days > 1 and 'monthly' in (
            worker.pay_type, terms.on(worker, left).pay_type):
        owed = worker_ledger(worker)['outstanding']
        # Money given since he came back is counted in the new account.
        for txn in WorkerTransaction.query.filter(
                WorkerTransaction.worker_id == worker.id, WorkerTransaction.date >= back,
                WorkerTransaction.status != 'cancelled'):
            owed += float(txn.amount or 0) * (-1 if txn.is_earning else 1)
        worker.opening_balance = round(owed, 2) or None
        worker.account_from = back
    _note_change(worker, 'Back at Work', left, back, back)
    worker.left_on = None
    worker.status = 'active'


@app.route('/worker/<int:worker_id>/deactivate', methods=['POST'])
@admin_required
def deactivate_worker(worker_id):
    """He has left, or he is back. Either way, since which day."""
    worker = tenant_get_or_404(Worker, worker_id)
    here = redirect(url_for('worker_profile', worker_id=worker_id))
    if asked_state('active' if worker.status == 'active' else 'inactive', 'active', 'inactive') is None:
        # The same press again would have read his last day as the day he came back.
        flash(ALREADY_SO, 'info')
        return here
    if worker.status == 'active':
        day = (parse_date_or(request.form.get('day')) if 'day' in request.form
               else last_day_guess(worker))
        problem = _last_day_problem(worker, day)
        if problem:
            flash(problem, 'error')
            return here
        set_last_day(worker, day)
        msg = f'{worker.full_name} has been deactivated.'
    else:
        back = parse_date_or(request.form.get('day')) if 'day' in request.form else today_ist()
        if worker.salary_still_runs:
            flash('Write their last day first, or their salary will be paid for the time they were away.',
                  'error')
            return here
        # The same day is a button pressed by mistake.
        if not back or back > today_ist() or (worker.left_on and back < worker.left_on):
            flash('Enter the day they came back. It must not be before their last day, nor in the future.',
                  'error')
            return here
        take_back(worker, back)
        msg = f'{worker.full_name} has been reactivated.'
    db.session.commit()
    flash(msg, 'success')
    return here


@app.route('/worker/<int:worker_id>/last_day', methods=['POST'])
@admin_required
def worker_last_day(worker_id):
    """Write or correct the last day of somebody who has left."""
    worker = tenant_get_or_404(Worker, worker_id)
    here = redirect(url_for('worker_profile', worker_id=worker_id))
    if worker.status == 'active':
        return here
    day = parse_date_or(request.form.get('day'))
    problem = _last_day_problem(worker, day)
    if problem:
        flash(problem, 'error')
        return here
    before = worker_ledger(worker)['outstanding']
    set_last_day(worker, day)
    db.session.flush()
    after = worker_ledger(worker)['outstanding']
    db.session.commit()
    if abs(after - before) > 0.005:
        flash('Last day saved. Still owed: %s, it was %s.'
              % (money.money(after), money.money(before)), 'success')
    else:
        flash('Last day saved.', 'success')
    return here

def keep_half_day_in_step(worker, old_rate):
    """Half a day was half of the old rate, so it is half of the new one. One
    that was agreed apart stays."""
    if worker.pay_type == 'daily' and worker.half_day_rate is not None and worker.half_day_rate == (old_rate or 0) / 2:
        worker.half_day_rate = worker.daily_rate / 2


def _half_in_step(rate, half):
    return half is None or abs(half - (rate or 0) / 2) < 0.01


def _half_day_written(worker, old, new, begins):
    """What half a day is worth from a day on, as a line in the list of changes."""
    db.session.add(WorkerModification(
        worker_id=worker.id, mod_type='salary_change', field_name=HALF_PAY, old_value=None if old is None else str(old),
        new_value=str(new), description=HALF_PAY + ' changed',
        effective_date=begins or today_ist(), created_by=current_user.id))


def _salary_of_month(worker, records, start, end):
    """The month's salary with its reasons, days nobody marked left out of it
    as this screen always has."""
    spans = [(then, [r for r in records if first <= r.date <= last], first, last)
             for then, first, last in terms.spans(worker, start, end)]
    found = None
    for salaried, mine, _, _ in _on_salary(spans, resolve_salary_policy(worker)['rounding']):
        carried = calculate_leave_balance(salaried, start, end)['balance_before']
        found = salary.compute(salaried, resolve_salary_policy(salaried, start), mine, start, end,
                               carried_leave_balance=carried)
    return found


def past_terms(worker):
    """[(from, to, terms)] of what is over or has not begun yet, latest first,
    and the ones that hold now. Empty when nothing was ever changed."""
    kept = terms.kept(worker)
    if not kept:
        return []
    first = worker.pay_start or kept[0][0]
    return [(a, b, then) for then, a, b in reversed(
        terms.spans(worker, min(first, kept[0][0]), max(kept[-1][0] + timedelta(days=1), today_ist())))]


#: Fields the list of changes has always held, by the name it gave them.
LOGGED = {label: field for field, label in WORKER_TRACKED_FIELDS if field in terms.FIELDS}
#: Written when the owner says a rate was right from the beginning.
RATE_SEEN = 'Rate checked'


def rates_changed_before():
    """Workers whose rate was changed before a change had a day to begin on.

    The new rate was paid for every day before it as well, paid months among
    them. What the rate was is in the list of changes, so the owner is shown
    both and says which is right. [(worker, rows to keep, [(day, old, new)])]"""
    if not current_user.is_authenticated or not current_user.is_admin:
        return []
    logs = {}
    for change in WorkerModification.query.filter(
            WorkerModification.field_name.in_(list(LOGGED) + [RATE_SEEN])).order_by(
            WorkerModification.effective_date, WorkerModification.id).all():
        if change.field_name == RATE_SEEN:
            logs[change.worker_id] = []
        elif change.effective_date:
            logs.setdefault(change.worker_id, []).append(change)
    # From the first kept row on, a change has had its day: older ones only.
    kept = {}
    for row in WorkerTerms.query.order_by(WorkerTerms.until).all():
        kept.setdefault(row.worker_id, []).append(row)
    for key, rows in kept.items():
        first = min(row.created_at or datetime.min for row in rows)
        logs[key] = [change for change in logs.get(key, []) if (change.created_at or datetime.min) < first]
    logs = {key: log for key, log in logs.items() if log}
    found = []
    for worker in Worker.query.filter(Worker.id.in_(list(logs) or [0])).order_by(Worker.full_name).all():
        past, shown, usable = [], [], True
        rows = kept.get(worker.id, [])
        held = json.loads(rows[0].terms) if rows else terms.of(worker)
        for change in logs[worker.id]:
            field, old = LOGGED[change.field_name], change.old_value
            if field in terms.TIMES:
                continue
            if field != 'pay_type' and old is not None:
                old = parse_float(old, None)
                if old is not None and field == 'allowed_leaves_per_month':
                    old = int(old)
            if worker.pay_start and change.effective_date <= worker.pay_start:
                continue
            past.append((change.effective_date, field, old))
            if field in terms.RATES.values() and old and parse_float(change.new_value, 0.0):
                shown.append((change.effective_date, old, parse_float(change.new_value, 0.0)))
            elif field in terms.RATES.values() and not old and field == terms.RATES.get(worker.pay_type) and not any(
                    f == 'pay_type' for _, f, _ in past):
                usable = False            # a rate written for the first time
        if shown and usable:
            found.append((worker, [row for row in terms.from_log(past, held)
                                   if not rows or row[0] < rows[0].until], shown))
    return found


#: The name of the half-day rate in the list of changes, and of a line that says
#: the owner was asked and left it as it is. Both end with the sum that was
#: said, and while half a day is still that sum it is not asked about.
HALF_PAY, HALF_SEEN = 'Half Day Rate', 'Half-day rate checked'


def half_days_left():
    """Workers whose rate was changed while half a day stayed at half of the old
    one: 600 to 700, and half a day still 300. The form left it so until
    December 2026. [(worker, {the rate before: the day it ended})], for the
    owner to say which is right (/payroll/half-days)."""
    if not current_user.is_authenticated or not current_user.is_admin:
        return []
    apart = Worker.query.filter(
        Worker.pay_type == 'daily', Worker.daily_rate > 0,
        func.abs(Worker.half_day_rate - Worker.daily_rate / 2.0) >= 0.01).order_by(Worker.full_name).all()
    older, said = {w.id: {} for w in apart}, {}

    def ended(key, rate, day):
        older[key][rate] = min(day, older[key].get(rate, day))

    if apart:
        for change in WorkerModification.query.filter(
                WorkerModification.worker_id.in_(list(older)),
                WorkerModification.field_name.in_(('Daily Rate', HALF_PAY, HALF_SEEN))).order_by(WorkerModification.id):
            if change.field_name == 'Daily Rate':
                ended(change.worker_id, parse_float(change.old_value, 0.0), change.effective_date or date.max)
            else:
                said[change.worker_id] = parse_float(change.new_value, None)
        for row in WorkerTerms.query.filter(WorkerTerms.worker_id.in_(list(older))):
            ended(row.worker_id, json.loads(row.terms).get('daily_rate') or 0.0, row.until + timedelta(days=1))
    left = [(w, older[w.id]) for w in apart
            if said.get(w.id) != w.half_day_rate and terms.half_left_behind(terms.of(w), older[w.id])]
    # Of somebody who has left, only days that are still to be paid.
    worked = _open_days_of([w for w, _ in left if w.status != 'active'])
    return [(w, rates) for w, rates in left
            if w.status == 'active' or w.id in worked and half_day_plan(w, rates, worked[w.id]).days]


def _open_days_of(workers):
    """{worker id: days at work in months nothing was paid for}, in one question
    for all of them: Home asks each time it is opened."""
    if not workers:
        return {}
    ids, found = [w.id for w in workers], {}
    paid = db.session.query(
        PayrollRecord.worker_id.label('who'), func.max(PayrollRecord.year * 12 + PayrollRecord.month).label('month')).filter(
        PayrollRecord.worker_id.in_(ids), _was_paid()).group_by(PayrollRecord.worker_id).subquery()
    for record in AttendanceRecord.query.outerjoin(paid, paid.c.who == AttendanceRecord.worker_id).filter(
            AttendanceRecord.worker_id.in_(ids), AttendanceRecord.status.in_(('present', 'late')),
            func.extract('year', AttendanceRecord.date) * 12 + func.extract('month', AttendanceRecord.date)
            > func.coalesce(paid.c.month, 0)):
        found.setdefault(record.worker_id, []).append(record)
    return found


def half_day_plan(worker, older, worked=None):
    """Half a day put back to half of the rate: from which day, what every spell
    would then be (terms.half_days_mended), how many half days that touches,
    and how many were in months that are paid, which nothing touches.

    ``worked``: the days of _open_days_of(), when all that is asked is whether
    there is any."""
    open_from = terms_begin(worker, 'start')[0]
    begins = worker.pay_start
    for until, found in terms.kept(worker) + [(None, terms.now(worker))]:
        if (until is None or until >= open_from) and terms.half_left_behind(found, older):
            break
        begins = until and until + timedelta(days=1)
    begins = max(open_from, begins or open_from)
    # The day the rate went away from it, and what it was until then.
    raised, was = min((day, rate) for rate, day in older.items() if abs(worker.half_day_rate - rate / 2) < 0.01)
    plan = SimpleNamespace(begins=begins, half=worker.half_day_rate, was=was, days=0, paid_days=0, paid_less=0.0)
    for record in worked if worked is not None else AttendanceRecord.query.filter(
            AttendanceRecord.worker_id == worker.id, AttendanceRecord.date >= min(raised, begins),
            AttendanceRecord.status.in_(('present', 'late'))):
        then = terms.on(worker, record.date)
        if _daily_wage(then, record)[1] == 'half_day' and terms.half_left_behind(terms.now(then), older):
            if record.date >= begins:
                plan.days += 1
                if worked is not None:
                    break
            else:
                plan.paid_days += 1
                plan.paid_less += then.daily_rate / 2 - then.half_day_rate
    if worked is not None:
        return plan
    plan.spells = terms.half_days_mended(worker, begins, older)
    # [(the day it begins, half a day)]: one, or two when the rate was changed
    # twice since.
    plan.halves, first = [], begins
    for _, until, held, left in plan.spells:
        if left:
            plan.halves.append((max(first, begins), held['half_day_rate']))
        first = until and until + timedelta(days=1)
    plan.right = ', '.join(money.money(half) for _, half in plan.halves)
    # Sent back with the answer: it is for what was on the screen.
    plan.mark = ' '.join(['%s' % plan.half] + ['%s:%s' % (day, half) for day, half in plan.halves])
    return plan


def terms_coming(worker):
    """The day a change already written begins, if it is still ahead."""
    ahead = [until for until, _ in terms.kept(worker) if until >= today_ist()]
    return ahead[-1] + timedelta(days=1) if ahead else None


def worker_history(worker):
    """What is on record for him: days, months of wages, money entries.

    A month nobody marked and that came to nothing is not a record: "generate
    payroll" writes one for everybody, also for a name typed by mistake.
    """
    return {
        'attendance': AttendanceRecord.query.filter_by(worker_id=worker.id).count(),
        'payroll': PayrollRecord.query.filter(
            PayrollRecord.worker_id == worker.id,
            db.or_(PayrollRecord.gross_pay != 0, PayrollRecord.net_pay != 0,
                   PayrollRecord.paid_amount != 0)).count(),
        'transactions': WorkerTransaction.query.filter_by(worker_id=worker.id).count(),
    }


def erase_worker(worker):
    """Remove a worker who has no history, and what hangs on him.

    Only after worker_history() said there is none. The caller commits. His
    salary rule goes too: left behind it lost its worker, and a rule with no
    worker is the whole company's.
    """
    for model in (PayrollRecord, ProjectAssignment, WorkerModification,
                  LeaveAdjustment, SalaryPolicy, WorkerTerms):
        model.query.filter_by(worker_id=worker.id).delete()
    User.query.filter_by(worker_id=worker.id, role='worker').delete()
    User.query.filter_by(worker_id=worker.id).update({'worker_id': None})
    db.session.expire(worker)
    db.session.delete(worker)


@app.route('/worker/<int:worker_id>/delete', methods=['POST'])
@admin_required
def delete_worker(worker_id):
    worker = tenant_get_or_404(Worker, worker_id)
    name = worker.full_name
    # An unsettled account is not deleted. The dialog already lists what the
    # delete erases, with counts, but a count is not a rupee figure: "64
    # attendance day(s)" does not read as "₹6,08,225 that nobody will ever
    # be able to prove again", which is what it was on a real roster here.
    # And it cuts both ways — a worker who has drawn ₹4,000 of peshgi more
    # than he has earned is a debt the employer wants to keep, and deleting
    # him is how the employer loses it.
    #
    # Nor is one who ever worked here, settled or not. His days and his wages
    # are the register the law wants for three years, and the only answer to
    # "you never paid me". Only a name typed by mistake can be deleted; for
    # the rest there is the button above it, which keeps everything.
    balance = worker_ledger(worker)['outstanding']
    if balance > 0.005:
        flash(f'{name} cannot be deleted while {money.money(balance)} is still owed. '
              f'Settle the account or mark the worker inactive instead — '
              f'inactive keeps every record.', 'error')
        return redirect(url_for('worker_profile', worker_id=worker.id))
    if balance < -0.005:
        flash(f'{name} cannot be deleted while {money.money(-balance)} drawn in '
              f'advance has not been earned back. Recover it or mark the '
              f'worker inactive instead — inactive keeps every record.',
              'error')
        return redirect(url_for('worker_profile', worker_id=worker.id))
    history = worker_history(worker)
    if any(history.values()):
        flash('%s cannot be deleted. On record: %d day(s) of attendance, %d month(s) of '
              'wages, %d money entry(s). If they have left, press "Deactivate Worker". '
              'Every record stays.'
              % (name, history['attendance'], history['payroll'],
                 history['transactions']), 'error')
        return redirect(url_for('worker_profile', worker_id=worker.id))
    erase_worker(worker)
    db.session.commit()
    flash(f'{name} has been permanently deleted.', 'success')
    return redirect(url_for('workers'))

@app.route('/closures/<int:closure_id>/delete', methods=['POST'])
@admin_required
def delete_closure(closure_id):
    closure = tenant_get_or_404(ClosureDay, closure_id)
    db.session.delete(closure)
    db.session.commit()
    flash('Closed day deleted successfully', 'success')
    return redirect(url_for('closures'))

@app.route('/worker_attendance/<int:worker_id>')
@admin_required
def worker_attendance(worker_id):
    worker = tenant_get_or_404(Worker, worker_id)
    
    # Month and year from the query string. Clamped the same way every other
    # month view clamps them: ?month=0&year=0 used to reach date(0, 0, 1) and
    # take the screen down with a 500, and ?month=abc crashed in int().
    today = today_ist()
    try:
        month = max(1, min(12, int(request.args.get('month', today.month))))
        year = max(2020, min(2099, int(request.args.get('year', today.year))))
    except (TypeError, ValueError):
        month, year = today.month, today.year
    
    # Get attendance records for the month
    start_date = date(year, month, 1)
    if month == 12:
        end_date = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        end_date = date(year, month + 1, 1) - timedelta(days=1)
    
    attendance_records = AttendanceRecord.query.filter(
        AttendanceRecord.worker_id == worker_id,
        AttendanceRecord.date >= start_date,
        AttendanceRecord.date <= end_date
    ).order_by(AttendanceRecord.date).all()
    
    # Create calendar data
    calendar_data = {}
    for record in attendance_records:
        calendar_data[record.date.day] = record
    
    attendance_summary = calculate_attendance_summary(attendance_records)
    pay_summary = calculate_pay_summary(worker, attendance_records, start_date, end_date)

    # Closure days for the month — keyed by day-of-month for easy template lookup
    closure_days_list = ClosureDay.query.filter(
        ClosureDay.date >= start_date,
        ClosureDay.date <= end_date,
    ).all()
    closure_days = {
        c.date.day: c for c in closure_days_list
        if closure_applies_to_worker(c, worker)
    }

    return render_template('worker_attendance.html',
                         worker=terms.on(worker, end_date),
                         calendar_data=calendar_data,
                         attendance_summary=attendance_summary,
                         pay_summary=pay_summary,
                         closure_days=closure_days,
                         month=month,
                         year=year,
                         # The month grid outlines today, like every other
                         # host of _calendar.html. This screen was the one
                         # that did not pass it.
                         today=today,
                         start_date=start_date,
                         end_date=end_date,
                         timedelta=timedelta,
                         date=ISTDate)

@app.route('/id_card/<int:worker_id>', methods=['GET', 'POST'])
@admin_required
def id_card(worker_id):
    worker = tenant_get_or_404(Worker, worker_id)
    
    if request.method == 'POST':
        if 'regenerate_qr' in request.form:
            # Generate new QR code
            worker.qr_code = generate_qr_code(worker.worker_id)
            worker.updated_at = now_ist()
            db.session.commit()
            flash('New QR code generated successfully', 'success')
            return redirect(url_for('id_card', worker_id=worker_id))
    
    # Generate QR code if not exists
    if not worker.qr_code:
        worker.qr_code = generate_qr_code(worker.worker_id)
        db.session.commit()
    
    return render_template('id_card.html', worker=worker, date=ISTDate, timedelta=timedelta)

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'update_profile':
            current_user.full_name = request.form['full_name']
            # Left empty by someone who signed up without an email: keep the
            # stand-in address rather than storing nothing (the column is
            # required). Another login's address is refused, not stolen.
            email = (request.form.get('email') or '').strip().lower()
            if email and email != current_user.email:
                if User.query.filter(User.email == email, User.id != current_user.id).first():
                    flash('Email already registered', 'error')
                    return redirect(url_for('profile'))
                current_user.email = email
            db.session.commit()
            flash('Profile updated successfully', 'success')
            
        elif action == 'change_password':
            current_password = request.form['current_password']
            new_password = request.form['new_password']
            confirm_password = request.form['confirm_password']

            if new_password != confirm_password:
                flash('New passwords do not match', 'error')
            elif len(new_password) < 8:
                flash('Password must be at least 8 characters long', 'error')
            elif current_user.supabase_uid and supabase_auth.enabled():
                # Supabase owns this user's credentials. Re-authenticate with the
                # current password to obtain a fresh access token, then use it to
                # set the new one — this doubles as the "current password" check.
                verify = supabase_auth.sign_in(current_user.email, current_password)
                if not verify['ok']:
                    flash('Current password is incorrect', 'error')
                else:
                    result = supabase_auth.update_password(
                        verify['session']['access_token'], new_password)
                    if result['ok']:
                        current_user.sign_out_everywhere()
                        reminders.note_security('Password changed', current_user)
                        db.session.commit()
                        stay_signed_in()
                        flash('Password changed. Every other phone has been signed out.', 'success')
                    else:
                        flash(result.get('error') or 'Could not change password. Please try again.', 'error')
            elif current_user.check_password(current_password):
                current_user.set_password(new_password)
                reminders.note_security('Password changed', current_user)
                db.session.commit()
                stay_signed_in()
                flash('Password changed. Every other phone has been signed out.', 'success')
            else:
                flash('Current password is incorrect', 'error')

        elif action == 'make_recovery_code' and may_have_recovery_code(current_user):
            if not is_my_password(request.form.get('current_password') or ''):
                flash('Current password is incorrect', 'error')
                return redirect(url_for('profile'))
            code = authguard.new_recovery_code()
            current_user.recovery_hash = generate_password_hash(authguard.plain_code(code))
            current_user.recovery_made_at = now_ist()
            db.session.commit()
            # Drawn on this answer and nowhere else. A flash would have put it
            # in the session cookie, which anybody holding it can read.
            return profile_screen(recovery_code=code)

        return redirect(url_for('profile'))

    return profile_screen()


def stay_signed_in():
    """This phone, and no other, after the password was changed on it."""
    login_user(current_user._get_current_object(), remember=True)


def profile_screen(**more):
    return render_template('profile.html', Worker=Worker,
                           present_today=present_today_count(today_ist()),
                           last_backup=last_backup(), can_recover=may_have_recovery_code(current_user),
                           **more)


def last_backup():
    """When this business last saved a backup, or None if the app knows of none."""
    account = db.session.get(Account, current_user.account_id or 0)
    return account.last_backup_at if account else None


def _delete_number():
    """Four digits to copy off the screen. The same all day for one login:
    the phone may fetch the screen twice, and either copy has to be right."""
    said = 'delete-%d-%s' % (current_user.id, today_ist().isoformat())
    seal = hmac.new(str(app.secret_key).encode(), said.encode(), 'sha256').hexdigest()
    return '%04d' % (int(seal, 16) % 10000)


@app.route('/account/delete', methods=['GET', 'POST'])
@admin_required
def delete_account():
    """Delete this business and everything in it.

    It cannot be undone, so the screen says what goes, in numbers and in
    rupees, and asks for two things: the password, so that it is the owner,
    and a number copied from the screen, so that it is not a slip of the thumb.
    """
    if current_user.role != 'admin':
        flash('Only the owner can delete the account.', 'restricted')
        return redirect(url_for('profile'))

    if request.method == 'POST':
        key = 'delete-%d' % current_user.id
        wait = authguard.blocked_for('pw_fail_id', key)
        if wait:
            flash('Too many attempts. Please try again in %d minute(s).'
                  % authguard.minutes(wait), 'error')
        elif (request.form.get('number') or '').strip() != _delete_number():
            flash('The number did not match. Nothing was deleted.', 'error')
        elif not is_my_password(request.form.get('current_password') or ''):
            authguard.record('pw_fail_id', key)
            flash('The password is wrong. Nothing was deleted.', 'error')
        else:
            me, account = current_user.id, current_user.account_id
            try:
                account_delete.delete(db, account, me, app.static_folder)
            except (account_delete.CouldNotDelete, SQLAlchemyError) as exc:
                app.logger.error('Account %s not deleted: %s', account,
                                 exc if isinstance(exc, account_delete.CouldNotDelete)
                                 else type(exc).__name__)
                flash('It could not be deleted just now. Nothing was deleted. '
                      'Please try again later.', 'error')
                return redirect(url_for('delete_account'))
            lang = _current_lang()
            logout_user()
            forgotten = {k: v for k, v in session.items() if k.startswith('_remember')}
            session.clear()
            session.update(forgotten, lang=lang)
            return render_template('account_deleted.html', gone=me)
        return redirect(url_for('delete_account'))

    owed = [row['outstanding'] for row in _company_dues()['rows'] if row['outstanding'] > 0.005]
    return render_template(
        'account_delete.html', number=_delete_number(),
        workers=Worker.query.count(), attendance=AttendanceRecord.query.count(),
        payments=WorkerTransaction.query.count(), months=PayrollRecord.query.count(),
        others=User.query.filter(User.account_id == current_user.account_id,
                                 User.id != current_user.id).count(),
        owed=sum(owed), owed_to=len(owed))


USER_AVATAR_UPLOAD_DIR = os.path.join(app.static_folder, 'uploads', 'avatars')


def save_user_avatar(file_storage, user_id):
    """Compress + store a user's profile photo (Supabase or local)."""
    filename = secure_filename(file_storage.filename or '')
    if not allowed_image_file(filename):
        raise ValueError('Please upload a valid image (JPG, JPEG, PNG, GIF, or WEBP).')
    image_data, image_mime, image_ext = _compress_image(file_storage, max_px=256)
    unique_filename = f"user{user_id}_{now_ist().strftime('%Y%m%d%H%M%S%f')}.{image_ext}"
    if storage.storage_enabled():
        try:
            return storage.upload_image(f'acc{current_user.account_id}/avatars/{unique_filename}', image_data, image_mime)
        except Exception as exc:
            app.logger.warning('Avatar upload failed: %s', exc)
            raise ValueError('Could not upload the photo right now. Please try again.')
    os.makedirs(USER_AVATAR_UPLOAD_DIR, exist_ok=True)
    with open(os.path.join(USER_AVATAR_UPLOAD_DIR, unique_filename), 'wb') as fh:
        fh.write(image_data)
    return url_for('static', filename=f'uploads/avatars/{unique_filename}')


@app.route('/profile/avatar', methods=['POST'])
@login_required
def profile_upload_avatar():
    photo = request.files.get('avatar')
    if not photo or not photo.filename:
        flash('Please choose an image to upload.', 'error')
        return redirect(url_for('profile'))
    try:
        current_user.profile_image = save_user_avatar(photo, current_user.id)
        db.session.commit()
        flash('Profile photo updated.', 'success')
    except ValueError as exc:
        flash(str(exc), 'error')
    return redirect(url_for('profile'))


@app.route('/profile/avatar/remove', methods=['POST'])
@login_required
def profile_remove_avatar():
    current_user.profile_image = None
    db.session.commit()
    flash('Profile photo removed.', 'success')
    return redirect(url_for('profile'))

VALID_ATTENDANCE_STATUSES = ('present', 'absent', 'late', 'leave')

def _waited_on_phone():
    """How long ago the button was pressed, for an entry kept on the phone.

    offline-sync.js sends it in seconds. Without it a man marked at eight whose
    entry arrived at two was written down as having come at two: late, and on
    half a day's pay. Anything that is not a sensible number counts as none.
    """
    raw = request.headers.get('X-Waited', '')
    if not re.fullmatch(r'[0-9]{1,7}', raw) or int(raw) > 60 * 86400:
        return timedelta(0)
    return timedelta(seconds=int(raw))


def _pressed_at():
    """When the button was pressed, for an entry that waited on the phone."""
    return now_ist() - _waited_on_phone()


def _attendance_timestamp(attendance_date):
    """Wall-clock time anchored to the selected attendance date, so backdated
    entries never mix today's date into check-in/out timestamps."""
    return datetime.combine(attendance_date,
                            (now_ist() - _waited_on_phone()).time())

#: Marks made with the man standing there. Anything else comes off a list.
AT_THE_GATE = ('qr', 'worker_id')

#: A mark off the list this long after the shift began is the register being
#: filled, not somebody arriving.
REGISTER_AFTER = timedelta(hours=1)


def _shift_hours(worker, on_date):
    """(start, end) of his own shift that day; None for what is not set."""
    worker = terms.on(worker, on_date)
    if not worker.start_time:
        return None, None
    start = datetime.combine(on_date, worker.start_time)
    if not worker.end_time:
        return start, None
    end = datetime.combine(on_date, worker.end_time)
    return start, end if end > start else end + timedelta(days=1)


def _clocks_in_after_hours(worker, on_date):
    """His last arrival was for another shift than his own: he is on nights."""
    last = AttendanceRecord.query.filter(
        AttendanceRecord.worker_id == worker.id, AttendanceRecord.date < on_date,
        AttendanceRecord.check_in_time.isnot(None),
    ).order_by(AttendanceRecord.date.desc()).first()
    return bool(last and started_another_shift(worker, last.check_in_time))


def arrival(worker, on_date, status, via):
    """(came, left, written) for somebody marked present or late just now.

    The time a button is pressed is the time he came only if somebody was
    watching him come. A register filled at six in the evening had everybody
    arriving at six: 501 minutes late, or, past the end of the shift, starting
    a new one that "gone home" then closed at half a day's pay.

    So a mark off the list long after the shift began, or for a day gone by,
    takes the hours of his own shift, ``written`` is True, and the screen says
    so. Once the shift is over the day is written whole. "Late" during the
    shift is somebody pointing at a man who has just come, so it takes the
    time now; after the shift nobody knows when he came, and it asks.
    """
    now = _attendance_timestamp(on_date)
    start, end = _shift_hours(worker, on_date)
    pressed = now_ist() - _waited_on_phone()
    if start is None:
        return now, None, False
    if pressed.date() == on_date:
        if via in AT_THE_GATE or pressed <= start + REGISTER_AFTER:
            return now, None, False
        if status == 'late' and (end is None or pressed < end):
            return now, None, False
        if end and pressed >= end and _clocks_in_after_hours(worker, on_date):
            return now, None, False
    return start, end if end and pressed >= end else None, True


REGISTER_NOTE = ('It is long after the shift began, so the hours of each shift were written, '
                 'not the time now.')


def _said_of(worker, record):
    """What was written for him when it was not the time of the button."""
    came, left = _fmt_clock(record.check_in_time), _fmt_clock(record.check_out_time)
    if left:
        said = f'{worker.full_name}: the whole shift was written, {came} to {left}.'
    else:
        said = f'{worker.full_name}: the start of the shift was written, {came}.'
    if not current_user.is_admin:
        return said + ' If that is not right, tell the owner.'
    if record.status == 'late':
        return said + ' Write the time they came in Adjust times.'
    if left:
        return said + ' If that is not right, use Adjust times.'
    return said + ' If they came just now, press Late.'


def leave_kind(typed):
    """One of the kinds of leave the app knows, or None."""
    return typed if typed in ('casual', 'sick', 'paid', 'unpaid', 'other') else None


#: What the "Gone home" button sends. It is not a status a day can have.
GONE_HOME = 'gone'


def _at_work(record):
    """He came that day, whether or not he has left since."""
    return bool(record and record.status in ('present', 'late') and record.check_in_time)


def _shift_is_open(record):
    return _at_work(record) and not record.check_out_time


def _not_going_home(worker, record):
    """Why "gone home" was not written, as flash() takes it."""
    if _at_work(record):
        return f'{worker.full_name} has already gone home. Nothing was changed.', 'info'
    return f'{worker.full_name} is not marked present that day, so gone home was not saved.', 'error'


#: Nobody is at work longer than this. "Gone home" pressed later is about a
#: shift that ended some time before, and hours that come to more were typed wrong.
LONGEST_SHIFT = timedelta(hours=16)


def _on_nights(worker, record):
    """Did he come that day for a shift that runs past midnight? His own does,
    or he came when his own was over, or, with no hours written, in the evening."""
    then = terms.on(worker, record.date)
    if not then.start_time or not then.end_time:
        return record.check_in_time.hour >= 15
    return then.end_time <= then.start_time or started_another_shift(worker, record.check_in_time)


def last_night(worker, records=None):
    """His shift of last evening, if he is still on it: came at eight, and it
    is eight in the morning now. The day it is written on is yesterday, and at
    the gate this morning he was taken for a man just arriving: three nights
    became four days, with the hours he was at home."""
    now = _pressed_at()
    eve = now.date() - timedelta(days=1)
    record = (records or {}).get(worker.id) if records is not None else AttendanceRecord.query.filter_by(
        worker_id=worker.id, date=eve).first()
    if (_shift_is_open(record) and record.date == eve and now <= record.check_in_time + LONGEST_SHIFT
            and _on_nights(worker, record)):
        return record
    return None


def left_at(worker, record):
    """(when he went home, True if that is the end of his shift and not now).

    The time of the button only while it can be the time he left. Pressed the
    next morning for the day before, it said he had gone at half past nine,
    half an hour after he came, and a whole day was paid as half."""
    now, came = _pressed_at(), record.check_in_time
    if now.date() == record.date or (came < now <= came + LONGEST_SHIFT and _on_nights(worker, record)):
        return now, False
    end = _shift_hours(worker, record.date)[1]
    if end is None:
        end = datetime.combine(record.date, parse_time_or(company_shift().end))
    return (end, True) if end > came else (None, True)


def close_shift(worker, record, via):
    """Write when he went home. 'now', 'end' of his shift, or None if nobody can say."""
    at, written = left_at(worker, record)
    if at is None:
        return None
    record.check_out_time = at
    record.overtime_minutes = calculate_overtime_minutes_for_record(worker, record)
    record.marked_by = current_user.id
    record.marked_via = via
    return 'end' if written else 'now'


def _go_home(worker, record, via):
    """Close the shift, and say what it comes to: (message, category)."""
    wrote = close_shift(worker, record, via)
    if wrote is None:
        return (f'{worker.full_name}: nobody knows any more when they left. '
                f'Write the time in Adjust times.', 'error')
    worker = terms.on(worker, record.date)
    if wrote == 'end':
        said = f'{worker.full_name}: the end of the shift was written, {_fmt_clock(record.check_out_time)}.'
        return said + (' If that is not right, use Adjust times.' if current_user.is_admin else
                       ' If that is not right, tell the owner.'), 'success'

    message = 'Shift closed successfully.'
    if record.overtime_minutes > 0:
        overtime_pay = 0.0
        if worker.overtime_enabled and worker.overtime_rate:
            units = (float(record.overtime_minutes) if worker.overtime_type == 'minute'
                     else record.overtime_minutes / 60.0)
            overtime_pay = units * float(worker.overtime_rate)
        message = (f'Shift closed. Overtime: {record.overtime_minutes} minute(s) '
                   f'(₹{round(overtime_pay, 2)}).' if may_see_pay(worker) else
                   f'Shift closed. Overtime: {record.overtime_minutes} minute(s).')

    _, pay_mode = calculate_daily_wage_for_record(worker, record)
    if pay_mode == 'half_day':
        message += (f' Half-day rate will apply '
                    f'(includes {get_half_day_grace_minutes(worker)} min grace window).')
    elif pay_mode == 'pro_rata':
        message += (f' Minute-based pro-rata daily wage will apply '
                    f'(after {get_half_day_grace_minutes(worker)} min grace window).')
    return message, 'success'


def shifts_closed_later(ends, unknown):
    """What to say of several at once, when it was not for today."""
    said = []
    if ends:
        said.append({'category': 'info', 'text': 'It was for a day gone by, so the end of each shift was written, '
                                                 'not the time now.'})
    if unknown:
        said.append({'category': 'warning', 'text': f'{unknown} worker(s) not closed: nobody knows any more when they '
                                                    f'left. Write the time in Adjust times.'})
    return said


def too_long(came, left):
    """Why these two times cannot be one shift, or None. A six typed for
    eighteen was read as six the next morning: twenty-one hours, twelve of
    them overtime."""
    if came and left and left - came > LONGEST_SHIFT:
        return (f'From {_fmt_clock(came)} to {_fmt_clock(left)} is '
                f'{int((left - came).total_seconds() // 3600)} hours of work. Check the times.')
    return None


#: What the "Half day" button sends.
HALF_DAY = 'half'


def write_half_day(worker, record, on_date):
    """Half his shift, from its start, and the word of whoever said so."""
    scheduled = calculate_scheduled_minutes_for_day(worker, on_date) or 480
    # No hours written for him: those of the place. It was the moment of the
    # press, and one at eleven at night went home at three in the morning.
    begin = _shift_hours(worker, on_date)[0] or datetime.combine(on_date, parse_time_or(company_shift().start))
    record.status = 'present'
    record.leave_type = AttendanceRecord.HALF
    record.check_in_time = begin
    record.check_out_time = begin + timedelta(minutes=int(scheduled / 2))
    record.late_minutes = 0
    record.overtime_minutes = 0


def _said_of_half_day(worker, record):
    """What the half day does to his pay, as flash() takes it. On a monthly
    salary it may do nothing, and a button that quietly does nothing is how
    somebody is paid for a day he was not there."""
    worker = terms.on(worker, record.date)
    name = worker.full_name
    if worker.pay_type == 'daily':
        pay = calculate_daily_wage_for_record(worker, record)[0]
        return f'{name}: half day written, {money.money(pay)}.', 'success'
    if worker.pay_type == 'monthly':
        if resolve_salary_policy(worker, record.date)['absence_deduction_enabled']:
            return f'{name}: half day written. It counts as half a day absent.', 'success'
        return (f'{name}: half day written, but no pay is cut. The cut for absence is '
                f'switched off in Settings.', 'warning')
    if worker.pay_type == 'project':
        return f'{name}: half day written. The contract amount does not change.', 'success'
    return f'{name}: half day written.', 'success'


@app.route('/mark_attendance', methods=['POST'])
@login_required
def mark_attendance():
    attendance_date = parse_date_or(request.form.get('date'))
    if not attendance_date:
        flash('Invalid attendance date.', 'error')
        return redirect(url_for('attendance'))
    closures_today = ClosureDay.query.filter_by(date=attendance_date).all()
    marked_via = request.form.get('marked_via')
    if marked_via not in ('qr', 'worker_id'):
        marked_via = 'manual'
    redirect_target = safe_redirect_target(request.form.get('redirect_to'), url_for('attendance', date=attendance_date.isoformat()))

    one_worker = 'bulk_action' not in request.form
    if request.form.get('status') not in VALID_ATTENDANCE_STATUSES and not (
            one_worker and request.form.get('status') in (GONE_HOME, HALF_DAY)):
        flash('Invalid attendance status.', 'error')
        return redirect(redirect_target)

    # A date the client believes is "today" is not evidence. Attendance can
    # never be recorded ahead of the IST calendar day.
    if attendance_date > today_ist():
        flash('That date is in the future — attendance cannot be marked yet.', 'error')
        return redirect(redirect_target)

    # Authorized attendance users only record check-ins/check-outs; absent and
    # leave classifications are administrator decisions.
    if not current_user.is_admin and request.form.get('status') not in ('present', 'late', GONE_HOME):
        flash('Please ask the owner to mark absences or leaves.', 'restricted')
        return redirect(redirect_target)

    company_lock = next(
        (c for c in closures_today if c.scope in (None, '', 'company') and not c.allow_attendance),
        None,
    )
    if company_lock:
        flash(
            f"Attendance is locked on this closed day ({company_lock.reason}).",
            'error'
        )
        return redirect(redirect_target)

    if 'bulk_action' in request.form:
        if not current_user.is_admin:
            flash('Please ask the owner to make changes.', 'restricted')
            return redirect(url_for('attendance', date=attendance_date.isoformat()))
        # Bulk attendance marking
        one_at_a_time()
        status = request.form['status']

        # This is the one a mukadam taps, and it walks the whole roster rather
        # than the page. Anybody who had not joined on that date is not on the
        # roster for it.
        #
        # It is about the others: whoever nobody has marked yet. Three men
        # marked as they came and then "all absent" for the rest made those
        # three absent as well, and the time they came was gone; two marked
        # absent and then "all present" paid the two. Several marked men are
        # changed by choosing them (bulk.py).
        workers = [w for w in roster_query().all() if employed_on(w, attendance_date)]
        marked = {worker_id for (worker_id,) in db.session.query(AttendanceRecord.worker_id).filter(
            AttendanceRecord.date == attendance_date)}
        written = done = left = 0
        for worker in workers:
            worker_closure = closure_for_worker_on_date(worker, attendance_date, closures_today)
            if worker_closure and not worker_closure.allow_attendance:
                continue
            if worker.id in marked:
                left += 1
                continue
            # site_id must reflect the assignment active on the marked date
            assignment = next((a for a in worker.assignments if assignment_active_on(a, attendance_date)), None)
            attendance = AttendanceRecord()
            attendance.worker_id = worker.id
            attendance.date = attendance_date
            attendance.status = status
            if status in ('present', 'late'):
                attendance.check_in_time, attendance.check_out_time, wrote = arrival(
                    worker, attendance_date, status, 'bulk')
                written += wrote
            attendance.overtime_minutes = 0
            attendance.marked_by = current_user.id
            attendance.marked_via = 'bulk'
            attendance.site_id = assignment.site_id if assignment else None
            db.session.add(attendance)
            done += 1

        db.session.commit()
        if not done:
            flash('Everybody is marked already. Nothing was changed.', 'info')
        else:
            flash(f'{done} worker(s) marked as {status}.', 'success')
            if left:
                flash(f'{left} worker(s) were marked already. Nothing was changed for them.', 'info')
        if written:
            flash(REGISTER_NOTE, 'info')
    else:
        # Individual attendance marking
        worker_id = parse_int(request.form.get('worker_id'))
        status = request.form['status']
        leave_type = leave_kind(request.form.get('leave_type'))
        feedback_message = None
        feedback_category = 'success'

        worker = tenant_get_or_404(Worker, worker_id)

        if not worker_visible_to_user(worker, current_user, on_date=attendance_date):
            flash('Please ask the owner to make changes.', 'restricted')
            return redirect(url_for('attendance', date=attendance_date.isoformat()))

        # He had not joined yet on that date, so there is no day to mark.
        if not employed_on(worker, attendance_date):
            flash(f'{worker.full_name} joins on '
                  f'{worker.join_date.strftime("%d %B %Y")}. '
                  f'Attendance cannot be marked before someone starts.',
                  'error')
            return redirect(redirect_target)

        worker_closure = closure_for_worker_on_date(worker, attendance_date, closures_today)
        if worker_closure and not worker_closure.allow_attendance:
            flash(
                f"Attendance is locked for {worker.full_name} on this closed day ({worker_closure.reason}).",
                'error'
            )
            return redirect(redirect_target)

        # Check if attendance already exists
        existing = AttendanceRecord.query.filter_by(
            worker_id=worker_id,
            date=attendance_date
        ).first()

        if status == GONE_HOME:
            if not _shift_is_open(existing):
                flash(*_not_going_home(worker, existing))
                return redirect(redirect_target)
            feedback_message, feedback_category = _go_home(worker, existing, marked_via)
        elif status == HALF_DAY:
            # The owner only: refused above to everybody else.
            record = existing
            if record is None:
                assignment = next((a for a in worker.assignments
                                   if assignment_active_on(a, attendance_date)), None)
                record = AttendanceRecord(worker_id=worker_id, date=attendance_date,
                                          site_id=assignment.site_id if assignment else None)
                db.session.add(record)
            write_half_day(worker, record, attendance_date)
            record.marked_by = current_user.id
            record.marked_via = marked_via
            db.session.flush()
            feedback_message, feedback_category = _said_of_half_day(worker, record)
        elif _at_work(existing) and not (existing.is_half_day and current_user.is_admin):
            # A half day the owner marks present is a correction: see below.
            # Pressing "present" again on a man who is here used to send him
            # home, at half a day's pay if it was still morning. Now the mark
            # stands. Late for a man marked present is a real change.
            if status in (existing.status, 'present'):
                flash(f'{worker.full_name} is already marked. Nothing was changed.', 'info')
                return redirect(redirect_target)
            if not current_user.is_admin:
                flash('Please ask the owner to make changes.', 'restricted')
                return redirect(redirect_target)
            existing.status = status
            existing.marked_by = current_user.id
            existing.marked_via = marked_via
            if status == 'late':
                # Written as on time from his shift, and he has just come.
                if existing.check_in_time == _shift_hours(worker, attendance_date)[0]:
                    came, left, wrote = arrival(worker, attendance_date, status, marked_via)
                    if not wrote and not existing.check_out_time:
                        existing.check_in_time = came
                existing.late_minutes = calculate_late_minutes_for_record(worker, existing)
            else:
                existing.leave_type = leave_type if status == 'leave' else None
                existing.check_in_time = None
                existing.check_out_time = None
                existing.overtime_minutes = 0
                existing.late_minutes = 0
            feedback_message = 'Attendance status updated successfully.'
        elif existing and not current_user.is_admin:
            # What the office wrote is the office's to change.
            flash('Please ask the owner to make changes.', 'restricted')
            return redirect(redirect_target)
        elif existing:
            existing.status = status
            existing.marked_by = current_user.id
            existing.marked_via = marked_via
            existing.leave_type = leave_type if status == 'leave' else None

            if status in ('present', 'late'):
                existing.check_in_time, existing.check_out_time, wrote = arrival(
                    worker, attendance_date, status, marked_via)
                existing.overtime_minutes = 0
                # Grace-time aware auto-late detection
                if status == 'present' and is_late_check_in(worker, attendance_date,
                                                            existing.check_in_time):
                    existing.status = 'late'
                existing.late_minutes = calculate_late_minutes_for_record(worker, existing)
                if wrote:
                    feedback_message = _said_of(worker, existing)
                elif existing.status == 'late' and existing.late_minutes > 0:
                    feedback_message = f'Check-in captured — {existing.late_minutes} min late.'
                else:
                    feedback_message = 'Check-in captured successfully.'
            else:
                existing.check_in_time = None
                existing.check_out_time = None
                existing.overtime_minutes = 0
                existing.late_minutes = 0
                feedback_message = 'Attendance marked successfully.'
        else:
            # site_id must reflect the assignment active on the marked date
            assignment = next((a for a in worker.assignments if assignment_active_on(a, attendance_date)), None)
            attendance = AttendanceRecord()
            attendance.worker_id = worker_id
            attendance.date = attendance_date
            attendance.status = status
            wrote = False
            if status in ('present', 'late'):
                attendance.check_in_time, attendance.check_out_time, wrote = arrival(
                    worker, attendance_date, status, marked_via)
            attendance.overtime_minutes = 0
            attendance.leave_type = leave_type if status == 'leave' else None
            attendance.marked_by = current_user.id
            attendance.marked_via = marked_via
            attendance.site_id = assignment.site_id if assignment else None
            if status == 'present' and is_late_check_in(worker, attendance_date, attendance.check_in_time):
                attendance.status = 'late'
            attendance.late_minutes = calculate_late_minutes_for_record(worker, attendance)
            db.session.add(attendance)
            if wrote:
                feedback_message = _said_of(worker, attendance)
            elif attendance.status == 'late' and attendance.late_minutes > 0:
                feedback_message = f'Check-in captured — {attendance.late_minutes} min late.'
            elif status in ('present', 'late'):
                feedback_message = 'Check-in captured successfully.'
            else:
                feedback_message = 'Attendance marked successfully.'

        # Notify admins when a site attendance user records attendance
        if not current_user.is_admin:
            site = worker.current_site
            # The title said the worker and the status; the body then said
            # the worker and the status again, with the date that the
            # timestamp underneath already carries. The body now holds only
            # what the title does not: who marked it, where, and how.
            where = [current_user.full_name]
            if site:
                where.append(site.name)
            if marked_via != 'manual':
                where.append(marked_via.replace('_', ' '))
            notify_admin(
                f'{worker.full_name} ({worker.worker_id}){NOTE_DASH}'
                f'{"checked out" if status == GONE_HOME else status}',
                ' · '.join(where),
            )

        db.session.commit()
        if feedback_message:
            flash(feedback_message, feedback_category)
        if worker.account_from and attendance_date < worker.account_from:
            flash('This day is before the account starts, so it adds no pay.',
                  'warning')

    return redirect(redirect_target)

def _paid_extra(first, last):
    """Ids of the workers with a bonus, or other money added to their pay, that
    counts in this month. Which month that is get_period_transactions says:
    given before he joined it is in his first one, and from before his account
    starts it is in the old balance already."""
    return (db.session.query(WorkerTransaction.worker_id)
            .join(Worker, Worker.id == WorkerTransaction.worker_id)
            .filter(WorkerTransaction.status == 'active',
                    WorkerTransaction.txn_type.in_(TRANSACTION_EARNING_TYPES),
                    WorkerTransaction.date <= last,
                    db.or_(WorkerTransaction.date >= first, Worker.join_date >= first),
                    db.or_(Worker.account_from.is_(None), WorkerTransaction.date >= Worker.account_from)))


def _build_payroll_rows(month, year):
    workers = roster_query().all()
    _, days_in_month = _cal.monthrange(year, month)
    start_date = date(year, month, 1)
    end_date = date(year, month, days_in_month)

    # A man who leaves mid-month is still owed that month, and the payroll
    # screen was the one place he vanished from the moment his status
    # changed — while his own running account went on saying he was owed.
    # Measured: worked the 10th to the 20th of October, marked inactive,
    # and the account said ₹9,735 owed while this screen showed nothing to
    # pay him with.
    #
    # Only the months he was actually part of: a worker who left in April
    # has no business cluttering December. Either he has attendance in this
    # period, or a payroll row was already saved for it, or there is something
    # in it to be handed to him.
    on_roster = {w.id for w in workers}
    departed = (Worker.query
                .filter(Worker.status != 'active')
                .filter(Worker.id.notin_(on_roster) if on_roster else True)
                .filter(db.or_(
                    Worker.id.in_(
                        db.session.query(AttendanceRecord.worker_id)
                        .filter(AttendanceRecord.date >= start_date,
                                AttendanceRecord.date <= end_date)),
                    Worker.id.in_(
                        db.session.query(PayrollRecord.worker_id)
                        .filter(PayrollRecord.month == month,
                                PayrollRecord.year == year)),
                    # On a monthly salary and never marked: the month is his
                    # all the same, up to the day he left.
                    db.and_(db.or_(Worker.pay_type == 'monthly',
                                   Worker.id.in_(db.session.query(WorkerTerms.worker_id))),
                            Worker.left_on >= start_date, Worker.join_date <= end_date),
                    # A job for one price is worth it in the month it began,
                    # and is seldom marked day by day.
                    db.and_(Worker.pay_type == 'project',
                            func.coalesce(Worker.account_from, Worker.join_date) >= start_date,
                            func.coalesce(Worker.account_from, Worker.join_date) <= end_date),
                    # A bonus written after he had gone. His account and the
                    # wages owed had it, and the screen it is paid from did not.
                    # Money he took, or a wage handed over late, is nothing to
                    # pay and does not bring him here.
                    Worker.id.in_(_paid_extra(start_date, end_date)),
                ))
                .all())
    workers = workers + departed
    departed_ids = {w.id for w in departed}

    # The month's attendance and any saved payroll rows, fetched once for the
    # whole roster instead of twice per worker.
    worker_ids = [w.id for w in workers]
    records_by_worker = {w.id: [] for w in workers}
    saved_by_worker = {}
    if worker_ids:
        for record in AttendanceRecord.query.filter(
            AttendanceRecord.worker_id.in_(worker_ids),
            AttendanceRecord.date >= start_date,
            AttendanceRecord.date <= end_date,
        ).order_by(AttendanceRecord.date).all():
            records_by_worker[record.worker_id].append(record)
        saved_by_worker = {
            p.worker_id: p
            for p in PayrollRecord.query.filter(
                PayrollRecord.worker_id.in_(worker_ids),
                PayrollRecord.month == month,
                PayrollRecord.year == year,
            ).all()
        }
        prefetch_period_transactions(worker_ids, start_date, end_date)
        prefetch_leave_ledgers(worker_ids, start_date, end_date)

    rows = []
    total_gross = 0.0
    total_deductions = 0.0
    total_net = 0.0
    total_settled = 0.0
    paid_count = 0
    pending_count = 0
    partial_count = 0

    for worker in workers:
        records = records_by_worker.get(worker.id, [])
        # He had not come yet, and nothing was ever written for him that month.
        if worker.join_date and worker.join_date > end_date and not records and worker.id not in saved_by_worker:
            continue

        att_summary = calculate_attendance_summary(records)
        pay_summary = calculate_pay_summary(worker, records, start_date, end_date)

        gross_pay = round(
            pay_summary['base_pay'] + pay_summary['overtime_pay'] + pay_summary['transaction_earnings'],
            2,
        )
        deductions = round(pay_summary['deductions'] + pay_summary['transaction_deductions'], 2)
        net_pay = pay_summary['estimated_pay']
        # Wages already recorded as handed over for this month. Taken before the
        # freeze below puts the kept breakdown in place of today's.
        wages_on_account = pay_summary['transaction_settlements']

        existing_record = saved_by_worker.get(worker.id)

        if existing_record:
            # Worked out from the money rather than read from the column, so
            # a month that was half settled cannot show a Pending badge over
            # a figure saying ₹10,000 was paid.
            record_status = existing_record.payment_state
            record_id = existing_record.id
            # What only the tick knows of; the account's part joins below.
            record_settled = existing_record.own_settled
        else:
            record_status = 'unsaved'
            record_id = None
            record_settled = 0.0

        # Kept before the freeze below swaps in the stored figures, so a
        # caller can still ask "what would this month be worth today" of a
        # row that is showing what it was worth when it was paid. That
        # difference is what the payroll screen's out-of-date banner counts.
        fresh_net = net_pay

        # A finalised month shows what was actually paid, not what today's
        # rules would produce. Without this, changing a salary policy
        # rewrote the figures on months that had already been settled.
        #
        # For as long as the money is there: a payment inside the mark can be
        # cancelled afterwards, and the month is then open again.
        frozen = (existing_record is not None and record_status == 'paid' and payment_state_for(
            record_settled + wages_on_account, existing_record.net_pay) == 'paid')
        if frozen:
            gross_pay = float(existing_record.gross_pay or 0)
            deductions = float(existing_record.deductions or 0)
            net_pay = float(existing_record.net_pay or 0)
            if existing_record.breakdown_json:
                try:
                    pay_summary = dict(pay_summary)
                    pay_summary['salary_breakdown'] = json.loads(existing_record.breakdown_json)
                except (TypeError, ValueError):
                    pass

        # A wage recorded as handed over on the account counts here too.
        # Without this the screen told an employer a wage was still owed
        # that he had already paid: a ₹23,000 month with a ₹23,000 wage
        # payment against it read "Pending, ₹23,000 still owed", because
        # this row only ever looked at the Paid tick. That is what made the
        # tick get pressed as well, and the account then counted the wage
        # twice.
        #
        # Placed after the freeze above, so net_pay is the figure the badge
        # is judged against — and asked of payment_state_for(), the same
        # single rule PayrollRecord.payment_state uses, because two rules
        # for one badge is the shape of the bug being fixed.
        #
        # Only where a payroll row exists. A month with a payment but no
        # saved row stays 'unsaved', which is the honest word for it: no
        # payroll has been generated, and there is nothing to freeze, badge
        # or toggle.
        #
        # And always against the figure shown. With no payment on the account
        # the badge was left as the saved figure had it, so an advance above
        # the month's earnings read "Pending" beside -₹300 until somebody
        # pressed Generate again, while his payslip said "Already drawn".
        txn_paid = wages_on_account
        if existing_record is not None:
            record_settled = round(record_settled + txn_paid, 2)
            record_status = payment_state_for(record_settled, net_pay)

        total_gross += gross_pay
        total_deductions += deductions
        total_net += net_pay
        total_settled += record_settled
        if record_status == 'paid':
            paid_count += 1
        else:
            pending_count += 1
            if record_status == 'partial':
                partial_count += 1

        # Days nobody marked that are in the pay, of a departed worker too. The
        # count comes out of the salary breakdown (salary.unmarked_in_pay), so
        # nothing is recomputed here.
        #
        # Days only, no rupee figure, and that is deliberate. days x the
        # month's daily rate does NOT reconcile to the salary: the basis is
        # 26 days while October has 31, so a man present 10 days scores
        # ₹8,850 worked plus ₹17,700 unmarked against a salary of ₹23,000 —
        # the parts come to more than the whole. A money figure that cannot
        # be added up is worse than none, and the day count is exact.
        _breakdown = (pay_summary or {}).get('salary_breakdown') or {}
        unmarked_paid_days = salary.unmarked_in_pay(_breakdown) if net_pay > 0.005 else 0
        left_unmarked_days = unmarked_paid_days if worker.id in departed_ids else 0

        # Overtime recorded, overtime switched on, and no rate to price it
        # with. overtime_enabled defaults to True on every new worker and
        # overtime_rate defaults to None, so this is the state a worker
        # starts life in: the gate records his extra hours, the payslip
        # carries the minutes, and the money is zero.
        #
        # Measured on a daily man at ₹600 with two hours extra on each of 26
        # days: 3,120 minutes on the payslip, ₹0 of overtime pay, and not one
        # word in the policy notes. At ₹75 an hour that is ₹3,900 of his
        # month, and the Factories Act puts overtime at twice the ordinary
        # rate, which would make it ₹7,800.
        #
        # A rate is NOT invented here. What it should be is the employer's to
        # say, and guessing it would quietly move real wages. The number is
        # said instead, the way the minimum-wage floor is said.
        #
        # A worker with overtime switched OFF is left alone: the employer has
        # made a decision there, and the minutes are recorded for the record
        # rather than for pay. The whole signal is the difference between
        # "switched on but unpriced" and "switched off".
        _ot_minutes = int((pay_summary or {}).get('overtime_minutes') or 0)
        _held = terms.on(worker, end_date)
        overtime_unpriced = bool(
            getattr(_held, 'overtime_enabled', False)
            and _ot_minutes > 0
            and not _held.overtime_rate)
        overtime_unpriced_hours = (round(_ot_minutes / 60.0, 1)
                                   if overtime_unpriced else 0)

        rows.append({
            'worker': terms.on(worker, end_date),
            'frozen': frozen,
            'att_summary': att_summary,
            'pay_summary': pay_summary,
            'gross_pay': gross_pay,
            'deductions': deductions,
            'net_pay': net_pay,
            'round_off': round(net_pay - gross_pay + deductions, 2) if pay_summary['round_how'] else 0.0,
            # What today's attendance and transactions make the month worth,
            # and what is stored against it. Equal on an ordinary row,
            # because net_pay is the fresh figure; they part company once a
            # month has been paid out and frozen.
            'fresh_net': round(fresh_net, 2),
            'saved_net': float(existing_record.net_pay or 0) if existing_record else None,
            'status': record_status,
            'record_id': record_id,
            'settled': record_settled,
            # What of that settlement came from a wage payment on the
            # account rather than from the Paid tick, so the screen can say
            # where the figure comes from instead of leaving an employer to
            # wonder why a month he never ticked reads Paid.
            'txn_paid': txn_paid,
            # Marked here, whatever part of it the account already held. The
            # screen offers to take the mark off, and only then.
            'marked': bool(existing_record and existing_record.settled_amount > 0),
            'still_owed': round(max(net_pay - record_settled, 0.0), 2),
            # Paid, and worth more since: days worked after it was paid.
            'rest': (round(max(fresh_net - record_settled, 0.0), 2)
                     if record_status == 'paid' and existing_record is not None else 0.0),
            # Nobody marked this man once, all period, and he is still
            # being paid. That follows from the employer's own setting for
            # days nobody marked, and the arithmetic is not touched here —
            # but it must be said, because the figure looks exactly like an
            # ordinary month. In the first month of using this, when nobody
            # is marking attendance yet, every monthly worker draws a full
            # salary in silence.
            #
            # Of the pay for his days, then, not of a bonus: that is not paid
            # for any day, and nobody has forgotten to mark one.
            'never_marked': not records and net_pay > 0.005 and pay_summary['base_pay'] > 0.005,
            # He is off the active roster but this month is his, so
            # the screen says so rather than listing him as though
            # nothing had changed.
            'has_left': worker.id in departed_ids,
            # Days nobody marked, on a man who has left, being paid.
            #
            # For somebody still on the roster that is the employer's own
            # setting working as intended: a monthly salary is paid unless
            # an absence is marked, and absences get marked. For a man who
            # has left, that premise can never come true — nobody is going
            # to mark him absent for the rest of the month, so every
            # remaining day pays automatically and in silence.
            #
            # Measured on a monthly worker on ₹23,000, basis 26 days, rate
            # ₹885: present 10 days, left, and the month still came to
            # ₹23,000 rather than ₹8,850. The figure on the screen looks
            # exactly like a full ordinary month, because it is one.
            #
            # The arithmetic is NOT touched here. Only the employer knows
            # the day he actually stopped, and this app has no field for
            # it — so guessing it from the last marked day could as easily
            # underpay a man as overpay one. What the screen owes him is
            # the number, not a silent correction.
            'left_unmarked_days': left_unmarked_days,
            # The same for everybody. On a man still here it is only said on
            # his row: he can still be marked.
            'unmarked_paid_days': unmarked_paid_days,
            'overtime_unpriced_hours': overtime_unpriced_hours,
        })

    return rows, {
        'total_gross': round(total_gross, 2),
        'total_deductions': round(total_deductions, 2),
        'total_net': round(total_net, 2),
        'total_settled': round(total_settled, 2),
        'total_unpaid': round(max(total_net - total_settled, 0.0), 2),
        'paid_count': paid_count,
        'pending_count': pending_count,
        'partial_count': partial_count,
        'worker_count': len(rows),
        # Counted so it can be said once at the top of the screen, before
        # the employer taps Generate, rather than only on whichever rows he
        # happens to scroll past.
        'never_marked_count': sum(1 for r in rows if r['never_marked']),
        'left_unmarked_count': sum(1 for r in rows if r['left_unmarked_days']),
        'left_unmarked_days': sum(r['left_unmarked_days'] for r in rows),
        'overtime_unpriced_count': sum(
            1 for r in rows if r['overtime_unpriced_hours']),
        'overtime_unpriced_hours': round(
            sum(r['overtime_unpriced_hours'] for r in rows), 1),
    }, start_date


#: Workers shown per page. Large enough that a small employer never sees
#: a pager at all, small enough that a 5,000-worker roster stays usable.
WORKERS_PER_PAGE = 50
#: Payroll pages at the same size; the totals above the list stay
#: whole-roster regardless of which page is open.
PAYROLL_PER_PAGE = 100
TRANSACTIONS_PER_PAGE = 100

#: Attendance rows per page. The counters and bulk actions still cover the
#: whole roster; only the list is paged.
ATTENDANCE_PER_PAGE = 50

MONTH_NAMES = [
    'January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December',
]


@app.route('/payroll')
@admin_required
def payroll():
    today = today_ist()
    try:
        month = max(1, min(12, int(request.args.get('month', today.month))))
        year = max(2020, min(2099, int(request.args.get('year', today.year))))
    except (TypeError, ValueError):
        month, year = today.month, today.year

    # A month that has not begun is shown as the current month instead of
    # as every monthly worker's full salary. The year dropdown offers next
    # year, and after December the next click is January: that screen read
    # ₹1,24,000 of net pay for a month nobody had worked a day of. Clamped
    # the way the attendance screen and the supervisor's team screen clamp,
    # rather than by changing what the dropdowns offer.
    if not month_has_started(month, year):
        month, year = today.month, today.year

    rows, totals, _ = _build_payroll_rows(month, year)

    # Two ways a row can disagree with what is stored against it, counted
    # over the whole roster rather than the page, because "is this month's
    # payroll right" is not a question about page 2.
    #
    #   stale  — the stored row is behind, and a generate will update it.
    #            The screen itself already shows the fresh figure, so this
    #            is about the payslip and the saved record, not the number
    #            being read. Nothing warned about it before.
    #   locked — money has gone out against the month, so the figure is
    #            deliberately held and a generate skips the row. Saying
    #            "press generate" here would be advice that does nothing.
    stale = sum(1 for r in rows
                if r['saved_net'] is not None and r['settled'] <= 0
                and abs(r['fresh_net'] - r['saved_net']) > 0.009)
    locked = sum(1 for r in rows
                 if r['settled'] > 0
                 and abs(r['fresh_net'] - (r['saved_net'] or 0)) > 0.009)

    # The totals stay whole-roster on purpose: "what does this month cost" is
    # the figure an employer needs, and a per-page subtotal would be a
    # different and much less useful number. Computing them is cheap — 341ms
    # for 5,000 workers, measured — so only the list is paged. What was
    # actually slow was the page itself: 5,000 rows came to 11.9MB of HTML,
    # which is minutes on a site phone.
    try:
        page = max(1, int(request.args.get('page', 1)))
    except (TypeError, ValueError):
        page = 1
    # The search box looks through the rows on the screen; past one screenful
    # it asks here, of everybody.
    asked = clean_text(request.args.get('q'), 'full_name')
    if asked:
        rows = [r for r in rows if all(word in ('%s %s' % (r['worker'].full_name, r['worker'].worker_id)).lower()
                                       for word in asked.lower().split())]
    total_rows = len(rows)
    last_page = max(1, (total_rows + PAYROLL_PER_PAGE - 1) // PAYROLL_PER_PAGE)
    page = min(page, last_page)
    start = (page - 1) * PAYROLL_PER_PAGE
    page_rows = rows[start:start + PAYROLL_PER_PAGE]

    years = list(range(2024, today.year + 2))
    # Built in the interface language — i18n already holds the table
    # format_date uses, and an English month in a Hindi dropdown was
    # the last obviously untranslated thing on the payroll screen.
    months = [(i, i18n.month_name(i, _current_lang())) for i in range(1, 13)]

    # Who would be handed paise, until the owner has said what to do with them.
    company = CompanySetting.query.first()
    to_hand_over = [] if company and company.round_last else [r['net_pay'] - max(r['settled'], r['txn_paid']) for r in rows]
    with_paise = sum(1 for left in to_hand_over if left > 0.005 and abs(left - round(left)) > 0.005)

    return render_template(
        'payroll.html', absence_not_asked=absence_not_asked(), with_paise=with_paise,
        rows=page_rows,
        asked=asked,
        totals=totals,
        month=month,
        year=year,
        years=years,
        months=months,
        month_name=MONTH_NAMES[month - 1],
        page=page,
        has_prev=page > 1,
        has_next=start + PAYROLL_PER_PAGE < total_rows,
        shown_from=start + 1 if total_rows else 0,
        shown_to=min(start + PAYROLL_PER_PAGE, total_rows),
        total_rows=total_rows,
        stale_count=stale,
        locked_count=locked,
        twice_count=len(months_counted_twice()),
    )


def rules_to_keep(pay):
    """How the figure was reached, kept with the figure itself: a payslip
    reprinted next year shows the rules in force then, and once the month is
    paid the account goes by them (_rules_when_paid)."""
    # Without a salary there are none, but for how the last sum was made whole rupees.
    kept = {'policy_json': json.dumps(pay['policy'], default=str) if pay['policy'] else None}
    breakdown = pay.get('salary_breakdown')
    return dict(kept, breakdown_json=json.dumps(breakdown, default=str)) if breakdown else kept


def figures_to_keep(att, pay):
    """A month as it is written into payroll_records."""
    return dict(
        total_days=att['total_marked_days'],
        present_days=pay['paid_days'],
        overtime_hours=round(pay['overtime_minutes'] / 60.0, 2),
        gross_pay=round(pay['base_pay'] + pay['overtime_pay'] + pay['transaction_earnings'], 2),
        deductions=round(pay['deductions'] + pay['transaction_deductions'], 2),
        net_pay=pay['estimated_pay'],
        **rules_to_keep(pay))


def bring_up_to_date(record):
    """Write into a saved month what it is worth today.

    The payroll screen always shows today's figure and the saved one stood
    still from the day "Generate" was pressed. "Mark Paid" wrote the saved one:
    ₹10,000 was on the card and was handed over, ₹5,000 was recorded, and the
    account said the other ₹5,000 was still owed."""
    start = date(record.year, record.month, 1)
    end = start.replace(day=_cal.monthrange(start.year, start.month)[1])
    days = AttendanceRecord.query.filter(
        AttendanceRecord.worker_id == record.worker_id,
        AttendanceRecord.date >= start, AttendanceRecord.date <= end).order_by(AttendanceRecord.date).all()
    pay = calculate_pay_summary(record.worker, days, start, end)
    for field, value in figures_to_keep(calculate_attendance_summary(days), pay).items():
        setattr(record, field, value)


def one_at_a_time():
    """Hold the business until this request has saved. Payroll pressed on two
    phones at the same moment wrote every worker's month twice, and the one
    marked paid was not the one the account read."""
    db.session.query(Account.id).filter(Account.id == current_user.account_id).with_for_update().scalar()


@app.route('/payroll/save', methods=['POST'])
@admin_required
def payroll_save():
    today = today_ist()
    try:
        month = max(1, min(12, int(request.form.get('month', today.month))))
        year = max(2020, min(2099, int(request.form.get('year', today.year))))
    except (TypeError, ValueError):
        month, year = today.month, today.year

    # Nothing can be frozen, and nothing paid, for a month that has not
    # begun. The screen clamps to the current month, so this is reached by
    # a stale form or a hand-made post — and it is the half that guards the
    # money, because a saved row can be marked paid.
    if not month_has_started(month, year):
        flash('That month has not started yet. Payroll can only be '
              'generated once a month has begun.', 'error')
        return redirect(url_for('payroll'))

    one_at_a_time()
    rows, _, _ = _build_payroll_rows(month, year)
    saved = 0
    frozen = 0
    kept = {r.worker_id: r for r in PayrollRecord.query.filter_by(month=month, year=year).all()}

    for row in rows:
        worker = row['worker']
        existing = kept.get(worker.id)

        # A month that has been paid is history. It used to be recalculated
        # and overwritten on every save, so editing a salary rule silently
        # restated what someone had already been paid. Leave it alone.
        #
        # Part-paid counts. Once any money has gone out against a month,
        # recalculating it could put the net below what was handed over, and
        # the month would read as overpaid because a rule changed.
        if existing and existing.settled_amount > 0:
            frozen += 1
            continue

        fields = figures_to_keep(row['att_summary'], row['pay_summary'])

        if existing:
            for k, v in fields.items():
                setattr(existing, k, v)
            existing.status = 'pending'
        else:
            record = PayrollRecord(
                worker_id=worker.id,
                month=month,
                year=year,
                status='pending',
                **fields,
            )
            db.session.add(record)

        saved += 1

    db.session.commit()
    message = f'Payroll generated for {saved} worker(s) — {MONTH_NAMES[month - 1]} {year}.'
    if frozen:
        message += f' {frozen} record(s) already had money paid, so nothing was changed there.'
    flash(message, 'success')
    return redirect(url_for('payroll', month=month, year=year))


def wage_paid_by_transactions(worker_id, month, year):
    """Wages already recorded as handed over for that month, in rupees.

    The app has two ways to say a month's wage was paid: a 'wage_payment' on
    the transactions screen, and the Paid tick on the payroll screen. One wage,
    handed over once and recorded both ways, used to count twice: a Rs 23,000
    month came out as Rs 46,000 settled. The tick now asks here how much is
    already on the account and leaves that part out (declare_paid).

    Dated by the transaction's own month, which is how the default
    allocation places it. Under 'oldest_first' a payment can be carried
    back to an older debt, so this is the right figure for the month the
    employer is looking at rather than a claim about the whole account.
    """
    worker = Worker.query.filter_by(id=worker_id).first()
    if not worker:
        return 0.0
    end = date(year, month, _cal.monthrange(year, month)[1])
    return round(sum(float(t.amount or 0) for t in get_period_transactions(worker, end.replace(day=1), end)
                     if t.is_settlement), 2)


def declare_paid(record, amount):
    """Mark `amount` as what the man has received for this month, in all.

    Returns how much of it was on his account already. The whole sum is still
    stored: paid_amount is what freezes the month, and storing the difference
    there let a later correction rewrite a month that had been paid.
    """
    already = min(max(0.0, amount), wage_paid_by_transactions(
        record.worker_id, record.month, record.year))
    record.paid_amount = max(0.0, amount)
    record.paid_on_account = already
    return already


def already_paid_by_tick(worker, on_date, amount, txn_type):
    """Why this wage payment cannot be the first word on this money, or None.

    The other order of the same mistake: the month is marked paid, and then
    the payment is entered. Paying off an older month from here is ordinary
    and passes; more than he is owed altogether can only be the same money
    again, or money ahead of the work, which is an advance.
    """
    if txn_type not in TRANSACTION_SETTLEMENT_TYPES:
        return None
    counts = pay_month(worker, on_date)
    record = PayrollRecord.query.filter_by(
        worker_id=worker.id, month=counts.month, year=counts.year).first()
    if not record or record.payment_state != 'paid' or record.settled_amount <= 0:
        return None
    owed = max(0.0, worker_ledger(worker)['outstanding'])
    if amount <= owed + 0.5:
        return None
    return (f'{MONTH_NAMES[counts.month - 1]} {counts.year} is already marked '
            f'paid for {worker.full_name}, who is owed {money.money(owed)} now. '
            f'If this is that same money, it is already counted. If it is '
            f'extra, record it as an advance.')


def months_counted_twice():
    """Months marked paid before the app asked, beside a wage payment.

    Only where the two together come to more than the month was worth: a part
    marked here and the rest paid there is ordinary. Nothing is changed by
    finding them. Whether it was one payment or two only the owner knows.
    """
    records = [r for r in PayrollRecord.query.filter(
        PayrollRecord.paid_on_account.is_(None)).all() if r.settled_amount > 0]
    if not records:
        return []
    paid = {}
    for t in WorkerTransaction.query.filter(
            WorkerTransaction.worker_id.in_({r.worker_id for r in records}),
            WorkerTransaction.txn_type.in_(TRANSACTION_SETTLEMENT_TYPES),
            WorkerTransaction.status != 'cancelled').all():
        paid.setdefault((t.worker_id, t.date.year, t.date.month), []).append(t)
    found = []
    for r in records:
        worker = r.worker
        entries = _since_account_start(worker, paid.get((r.worker_id, r.year, r.month), []))
        if not worker or not entries:
            continue
        start = worker.pay_start
        if start and (r.year, r.month) < (start.year, start.month):
            continue
        on_account = round(sum(float(t.amount or 0) for t in entries), 2)
        if r.settled_amount + on_account <= float(r.net_pay or 0) + 0.5:
            continue
        found.append({'record': r, 'worker': worker, 'on_account': on_account,
                      'entries': sorted(entries, key=lambda t: t.date),
                      'twice': min(on_account, r.settled_amount)})
    found.sort(key=lambda f: (f['worker'].full_name or '', f['record'].year,
                              f['record'].month))
    return found


@app.route('/payroll/twice')
@admin_required
def payroll_twice():
    """Each such month, with both figures, for the owner to decide."""
    return render_template('payroll_twice.html', found=months_counted_twice(),
                           month_names=MONTH_NAMES, mode_labels=PAYMENT_MODE_LABELS)


@app.route('/payroll/<int:record_id>/twice', methods=['POST'])
@admin_required
def payroll_twice_answer(record_id):
    record = tenant_get_or_404(PayrollRecord, record_id)
    # Read afresh, so that an answer given on yesterday's screen, or pressed
    # twice, cannot be applied to figures it was not about.
    hit = next((f for f in months_counted_twice() if f['record'].id == record.id), None)
    if hit is None:
        flash('That month has already been looked at.', 'info')
        return redirect(url_for('payroll_twice'))
    same = request.form.get('answer') == 'same'
    record.paid_on_account = hit['twice'] if same else 0.0
    db.session.commit()
    owed = worker_ledger(record.worker)['outstanding']
    flash(f'{record.worker.full_name}: {money.money(owed)} owed as of today.', 'success')
    return redirect(url_for('payroll_twice'))


def handed_over(record):
    """All he has had of this month's wage: what was marked here, and what is on
    his account as wages paid."""
    return round(record.own_settled + wage_paid_by_transactions(
        record.worker_id, record.month, record.year), 2)


#: What a month is called on the screens, for payment_state_for's answer.
PAYMENT_STATE_WORDS = {'paid': 'Paid', 'partial': 'Part Paid',
                       'pending': 'Pending', 'drawn': 'Already drawn'}


def wage_received(record, worth, on_account):
    """What he has had of one month's wage, and the word for it: (rupees,
    'paid', 'partial', 'pending' or 'drawn').

    `worth` is the month at today's figures; `on_account` is what the
    Transactions screen holds as wages paid in it. The payroll screen counted
    that money. The payslip, the worker's own screen and his report read the
    Paid mark alone, and told a man with his whole wage in his hand that it was
    pending.

    More on the account than the month is worth is for an older month, and the
    payslip does not say that this month's was overpaid."""
    marked = held = 0.0
    if record is not None:
        # Not a payment inside the mark that was cancelled afterwards.
        held = min(float(record.paid_on_account or 0), on_account)
        marked = record.own_settled + held
    beside = on_account - held
    # Marked paid, a month stays paid at the figure it was paid at.
    state = (payment_state_for(marked + beside, record.net_pay)
             if record is not None and record.payment_state == 'paid' else None)
    if state != 'paid':
        state = payment_state_for(marked + beside, worth)
    return round(marked + min(beside, max(worth - marked, 0.0)), 2), state


def reopen_month(record):
    """Take the mark off. What is on his account stays there."""
    record.paid_amount = 0.0
    record.paid_on_account = 0.0
    record.status = 'pending'
    record.finalized_at = None


def pay_whole_month(record):
    """Mark a month as paid at what it is worth today, which is what the screen
    says. (what was marked now, what of it was on his account already), or None
    if there is nothing to hand over.

    Never less than he has had: a day put right after a part payment can take
    the month below it, and "Mark Paid" is not how money comes back."""
    bring_up_to_date(record)
    due, had = round(float(record.net_pay or 0), 2), handed_over(record)
    # A month whose wage has already been drawn as advances is not a month
    # anybody can hand money over for. Marking it paid used to write the
    # negative net into paid_amount, which the running account reads as
    # money handed over — so the shortfall was added back and the debt the
    # man owed disappeared.
    if due < -0.005 and had <= 0.005:
        record.paid_amount = 0.0
        record.status = record.payment_state
        return None
    already = declare_paid(record, max(due, had))
    record.status = 'paid'
    # Stamp the moment it became history. Re-opening a record clears the stamp
    # so the next save is free to recalculate it.
    record.finalized_at = now_ist()
    return round(max(due, had) - had, 2), already


@app.route('/payroll/<int:record_id>/toggle_paid', methods=['POST'])
@admin_required
def payroll_toggle_paid(record_id):
    """Settle the whole month, or reopen it.

    The one-tap case, kept as it was: most months are paid in full in one
    go. Paying part of a month goes through /payroll/<id>/settle.

    The button says which of the two it is for (`to`). It used to turn the
    month over whatever it was, so "Mark Paid" on a screen the phone had kept,
    or pressed a second time, took back a month that was paid. A screen drawn
    before that says nothing, and is answered as it always was.
    """
    one_at_a_time()
    record = tenant_get_or_404(PayrollRecord, record_id)
    here = redirect(url_for('payroll', month=record.month, year=record.year))
    month = f'{MONTH_NAMES[record.month - 1]} {record.year}'
    name = record.worker.full_name
    paid = record.payment_state == 'paid'
    if request.form.get('to') == 'pending' or (request.form.get('to') != 'paid' and paid):
        reopen_month(record)
        db.session.commit()
        flash(f'{name} marked as Pending — {month}.', 'success')
        return here

    had = handed_over(record)
    done = pay_whole_month(record)
    if done is None:
        db.session.commit()
        flash('%s has already drawn %s for %s, so there is nothing to '
              'hand over. What is left stands against them in their account '
              'and comes off next month.'
              % (name, money.money(abs(record.net_pay)), month), 'warning')
        return here
    added, already = done
    if paid and added <= 0.5:
        db.session.rollback()       # a closed month is not written again
        flash(f'{name} is already marked paid for {month}. Nothing was changed.', 'info')
        return here
    db.session.commit()
    flash(f'{name} marked as Paid — {month}.', 'success')
    # Sentences of their own rather than one with the meaning in a slot:
    # "nothing further" and "this much further" are different facts, and a
    # Hindi pattern copies a slot across untouched.
    if had - already > 0.005:
        flash(f'{money.money(had)} had been given before, so {money.money(added)} was added now.', 'info')
    elif already > 0.005 and added > 0.005:
        flash(f'{money.money(already)} of it was already on their account, so '
              f'only {money.money(added)} was added.', 'info')
    elif already > 0.005:
        flash('It was already on their account, so nothing was added twice.', 'info')
    return here


@app.route('/payroll/<int:record_id>/settle', methods=['POST'])
@admin_required
def payroll_settle(record_id):
    """Record part of a month's wages as handed over.

    status used to hold the whole answer and it has two values, so ₹10,000
    against a ₹23,000 September had nowhere to go — the month was either
    closed or untouched, and an employer paying in instalments, which is the
    normal thing on a crusher, had to lie in one direction or the other.

    The amount is cumulative: it is what has been paid for this month in
    total, not what is being added now, because that is the figure an
    employer can check against the month's net on the same screen.
    """
    one_at_a_time()
    record = tenant_get_or_404(PayrollRecord, record_id)
    target = url_for('payroll', month=record.month, year=record.year)
    # Of what the month is worth today, the figure the box was opened under.
    bring_up_to_date(record)
    due = round(float(record.net_pay or 0), 2)
    amount = round(parse_float(request.form.get('paid_amount'), -1.0), 2)

    if amount < 0:
        db.session.rollback()
        flash('Enter how much has been paid for this month.', 'error')
        return redirect(target)
    if amount > due + 0.005:
        db.session.rollback()
        flash(f'That is more than the month is worth ({money.money(due)}). '
              f'Record the extra as an advance instead.', 'error')
        return redirect(target)

    # The typed figure is the month's total, with what is already on the
    # account inside it; the box is filled in with that total. Less than the
    # account already holds would say that some of those payments did not
    # happen, and that is said on the payment itself. Nought reopens the month.
    already = wage_paid_by_transactions(record.worker_id, record.month,
                                        record.year)
    if 0 < amount < min(already, due) - 0.005:
        db.session.rollback()
        flash(f'{money.money(already)} is already on their account for this '
              f'month. To make it less, cancel that payment.', 'error')
        return redirect(target)
    already = declare_paid(record, amount)
    record.status = record.payment_state
    # Only a month settled in full is history and frozen against
    # recalculation; a part-paid month is still open.
    record.finalized_at = now_ist() if record.status == 'paid' else None
    db.session.commit()

    # Three separate sentences rather than one with a clause plugged into it:
    # translate_flash matches on shape, and a message whose middle can be any
    # of three things has no shape to match.
    who = (f'{record.worker.full_name}, '
           f'{MONTH_NAMES[record.month - 1]} {record.year}')
    if record.status == 'paid':
        flash(f'{who}: settled in full.', 'success')
    elif record.status == 'partial':
        flash(f'{who}: {money.money(amount)} paid, '
              f'{money.money(round(due - amount, 2))} still owed.', 'success')
    else:
        flash(f'{who}: reopened, nothing recorded as paid.', 'success')
    if already > 0.005 and amount - already > 0.005:
        flash(f'{money.money(already)} of it was already on their account, so '
              f'only {money.money(amount - already)} was added.', 'info')
    elif already > 0.005:
        flash('It was already on their account, so nothing was added twice.', 'info')
    return redirect(target)


@app.route('/payroll/slip/<int:worker_id>')
@admin_required
def payroll_slip(worker_id):
    worker = tenant_get_or_404(Worker, worker_id)
    today = today_ist()
    try:
        month = max(1, min(12, int(request.args.get('month', today.month))))
        year = max(2020, min(2099, int(request.args.get('year', today.year))))
    except (TypeError, ValueError):
        month, year = today.month, today.year

    # One context builder for both payslips. This route used to assemble
    # its own copy of the same dictionary, and the two drifted the moment
    # anything was added to one of them — which is exactly how the itemised
    # transaction block reached the worker's payslip and 500'd the
    # administrator's.
    return render_template('payroll_slip.html',
                           **_worker_slip_context(worker, month, year))


# ============================================================
# A worker's own login
# ============================================================

def _worker_slip_context(worker, month, year):
    """Everything payroll_slip.html needs, for one worker and month."""
    _, days_in_month = _cal.monthrange(year, month)
    start_date = date(year, month, 1)
    end_date = date(year, month, days_in_month)
    records = AttendanceRecord.query.filter(
        AttendanceRecord.worker_id == worker.id,
        AttendanceRecord.date >= start_date,
        AttendanceRecord.date <= end_date,
    ).order_by(AttendanceRecord.date).all()
    pay_summary = calculate_pay_summary(worker, records, start_date, end_date)
    # Hoisted out of the dict below so it has a name to be read by.
    payroll = PayrollRecord.query.filter_by(
        worker_id=worker.id, month=month, year=year).first()
    slip_paid, slip_state = wage_received(
        payroll, pay_summary['estimated_pay'], pay_summary['transaction_settlements'])
    return dict(
        worker=terms.on(worker, end_date), month=month, year=year,
        month_name=MONTH_NAMES[month - 1],
        start_date=start_date, end_date=end_date, days_in_month=days_in_month,
        calendar_data={r.date.day: r for r in records},
        att_summary=calculate_attendance_summary(records),
        pay_summary=pay_summary,
        salary_basis_label=salary.LABELS['salary_basis'].get(
            (pay_summary.get('salary_breakdown') or {}).get('salary_basis', 'fixed'),
            'Fixed days'),
        payroll_record=payroll,
        slip_paid=slip_paid, slip_state=slip_state,
        slip_word=PAYMENT_STATE_WORDS[slip_state],
        # The money taken and added during the month, itemised. The slip
        # used to show a single "transaction deductions" figure, which
        # answers how much but never what for — and "what was that ₹20,000"
        # is the question a worker brings to the office.
        txn_labels=TRANSACTION_TYPE_LABELS,
        txn_mode_labels=PAYMENT_MODE_LABELS,
        txn_who=_transaction_recorders(pay_summary.get('transactions') or []),
        # Three totals, not two. "Taken this month" means advances, which a
        # worker owes back out of the month; wages paid are that month's own
        # money arriving and belong on their own line, or the slip tells
        # somebody they drew ₹20,000 in advances they never drew.
        txn_taken=sum(t.amount for t in (pay_summary.get('transactions') or [])
                      if t.is_deduction),
        txn_added=sum(t.amount for t in (pay_summary.get('transactions') or [])
                      if t.is_earning),
        txn_settled=sum(t.amount for t in (pay_summary.get('transactions') or [])
                        if t.is_settlement),
        txn_ack=_ack_describer(),
        timedelta=timedelta, date=ISTDate,
    )


def _transaction_recorders(transactions):
    """Who entered each transaction, by transaction id.

    A payment is a claim about cash changing hands, so the slip says who
    made the claim. Looked up in one query rather than per row: a month of
    daily advances would otherwise be a month of queries.
    """
    ids = {t.created_by for t in transactions if t.created_by}
    if not ids:
        return {}
    names = {u.id: (u.full_name or u.username)
             for u in User.query.filter(User.id.in_(ids)).all()}
    return {t.id: names.get(t.created_by) for t in transactions}


def _requested_month(default_date):
    try:
        month = max(1, min(12, int(request.args.get('month', default_date.month))))
        year = max(2020, min(2099, int(request.args.get('year', default_date.year))))
    except (TypeError, ValueError):
        month, year = default_date.month, default_date.year
    return month, year


@app.route('/worker/<int:worker_id>/login', methods=['POST'])
@admin_required
def worker_create_login(worker_id):
    """Give a worker a login of their own, or reset its password.

    The username is their phone number, because that is the one thing a
    labourer reliably knows and can be told over the phone. The password is
    generated and shown once — there is no email to send it to, and storing
    a readable copy to show again later would be worse than reissuing it.
    """
    worker = tenant_get_or_404(Worker, worker_id)
    if not worker.phone:
        flash('Add a mobile number for this worker before creating a login.', 'error')
        return redirect(url_for('worker_profile', worker_id=worker_id))

    clash = User.query.filter(
        User.username == worker.phone,
        or_(User.worker_id.is_(None), User.worker_id != worker.id),
    ).first()
    if clash:
        flash('That mobile number is already used by another login.', 'error')
        return redirect(url_for('worker_profile', worker_id=worker_id))

    password = '%06d' % (100000 + secrets.randbelow(900000))
    login = User.query.filter_by(worker_id=worker.id, role='worker').first()
    if not login:
        login = User(
            username=worker.phone,
            # users.email is NOT NULL and a labourer has no email address.
            # .invalid is reserved by RFC 2606 for exactly this, so the
            # placeholder can never collide with or be mistaken for a real
            # address, and nothing is ever sent to it.
            email='%s@worker.invalid' % worker.phone,
            full_name=worker.full_name,
            phone=worker.phone,
            role='worker',
            worker_id=worker.id,
            account_id=worker.account_id,
            status='active',
        )
        db.session.add(login)
    else:
        # Keep the login pointed at the worker's current number.
        login.username = worker.phone
        login.email = '%s@worker.invalid' % worker.phone
        login.phone = worker.phone
        login.full_name = worker.full_name
    login.set_password(password)
    db.session.commit()

    # Shown once, and never stored in readable form. It stays until it is
    # closed (base.html, 'keep'): it was gone after five seconds.
    flash(f'Login ready for {worker.full_name}.\nUsername: {worker.phone}\nPassword: {password}\n'
          f'Write it down — it cannot be shown again.', 'keep')
    return redirect(url_for('worker_profile', worker_id=worker_id))


@app.route('/worker/<int:worker_id>/login/revoke', methods=['POST'])
@admin_required
def worker_revoke_login(worker_id):
    """Take a worker's login away."""
    worker = tenant_get_or_404(Worker, worker_id)
    removed = User.query.filter_by(worker_id=worker.id, role='worker').delete()
    db.session.commit()
    flash('Login removed.' if removed else 'This worker had no login.',
          'success' if removed else 'info')
    return redirect(url_for('worker_profile', worker_id=worker_id))


@app.route('/worker/<int:worker_id>/login/powers', methods=['GET', 'POST'])
@admin_required
def worker_login_powers(worker_id):
    """Grant a worker's login the powers of a mukadam, and allot them a roll.

    Both powers are off until an administrator turns them on, so creating a
    login never quietly hands anyone authority over other people's wages.
    """
    worker = tenant_get_or_404(Worker, worker_id)
    login = User.query.filter_by(worker_id=worker.id, role='worker').first()
    if not login:
        flash('Create a login for this worker first.', 'error')
        return redirect(url_for('worker_profile', worker_id=worker_id))

    if request.method == 'POST':
        login.can_mark_attendance = 'can_mark_attendance' in request.form
        login.can_record_transactions = 'can_record_transactions' in request.form
        chosen = {parse_int(v, 0) for v in request.form.getlist('team')}
        # Self-marking is the fraud this design exists to prevent, so the
        # supervisor is dropped here as well as in supervisor_team_ids —
        # the stored list should not even contain them.
        chosen.discard(worker.id)
        valid = {w.id for w in roster_query().all()}
        login.assigned_worker_ids = ','.join(
            str(i) for i in sorted(chosen & valid)) or None
        db.session.commit()
        flash('Powers saved.', 'success')
        return redirect(url_for('worker_profile', worker_id=worker_id))

    team = [w for w in roster_query().all() if w.id != worker.id]
    return render_template('worker_login_powers.html',
                           worker=worker, login=login, team=team,
                           chosen=set(login.worker_id_list))


def supervisor_required(view):
    """A view only a worker who has been made a supervisor may open."""
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not (current_user.is_supervisor and current_user.worker_id):
            g.turned_away = True
            return redirect(url_for('worker_home'))
        return view(*args, **kwargs)
    return wrapped


def _supervisor_team(user):
    """The workers this supervisor may touch, as Worker rows.

    Goes through supervisor_team_ids, which drops the supervisor's own id.
    Every read and every write comes through here, so there is one place
    that decides who is in scope and it already excludes self-marking.
    """
    ids = user.supervisor_team_ids
    if not ids:
        return []
    return (Worker.query.filter(Worker.id.in_(ids), Worker.status == 'active')
            .order_by(Worker.full_name).all())


def _supervisor_may_touch(user, worker_id):
    return worker_id in set(user.supervisor_team_ids)


@app.route('/me/team')
@supervisor_required
def supervisor_team():
    """The roll a mukadam marks."""
    today = today_ist()
    try:
        on_date = parse_date_or(request.args.get('date')) or today
    except (TypeError, ValueError):
        on_date = today
    if on_date > today:
        on_date = today

    team = _supervisor_team(current_user)
    existing = {}
    if team:
        existing = {
            r.worker_id: r
            for r in AttendanceRecord.query.filter(
                AttendanceRecord.worker_id.in_([w.id for w in team]),
                AttendanceRecord.date == on_date).all()
        }
    return render_template(
        'supervisor_team.html',
        team=team, on_date=on_date, today=today, existing=existing,
        day_marks=_day_marks(existing.values(), [w.id for w in team]),
        can_record_transactions=current_user.can_record_transactions,
        txn_types=TRANSACTION_TYPE_LABELS,
        payment_modes=PAYMENT_MODE_LABELS,
        nights={w.id: last_night(w) for w in team if on_date == today and not _at_work(existing.get(w.id))},
    )


@app.route('/me/team/mark', methods=['POST'])
@supervisor_required
def supervisor_mark():
    """Mark one worker present or late.

    Absent and leave are deliberately not here: both cut wages, and that is
    an administrator's decision, not a mukadam's. Nor can an existing
    status be changed — a correction goes to the administrator. "Gone home"
    is not a correction but the other half of the same day's work.
    """
    worker_id = parse_int(request.form.get('worker_id'), 0)
    status = request.form.get('status', '')
    on_date = parse_date_or(request.form.get('date')) or today_ist()
    back = url_for('supervisor_team', date=on_date.isoformat())

    if not _supervisor_may_touch(current_user, worker_id):
        flash('That worker is not on your list.', 'error')
        return redirect(back)
    if status not in ('present', 'late', GONE_HOME):
        flash('Please ask the owner to mark absences or leaves.',
              'restricted')
        return redirect(back)
    if on_date > today_ist():
        flash('That date is in the future — attendance cannot be marked yet.',
              'error')
        return redirect(back)

    worker = tenant_get_or_404(Worker, worker_id)
    closure = next((c for c in ClosureDay.query.filter_by(date=on_date).all()
                    if c.scope in (None, '', 'company') and not c.allow_attendance), None)
    if closure:
        flash(f'Attendance is locked on this closed day ({closure.reason}).', 'error')
        return redirect(back)

    record = AttendanceRecord.query.filter_by(
        worker_id=worker.id, date=on_date).first()
    if status == GONE_HOME:
        if not _shift_is_open(record):
            flash(*_not_going_home(worker, record))
            return redirect(back)
        said = _go_home(worker, record, record.marked_via)
        db.session.commit()
        flash(*said)
        return redirect(back)

    if record:
        if _at_work(record) and status in (record.status, 'present'):
            flash(f'{worker.full_name} is already marked. Nothing was changed.', 'info')
        else:
            flash('Please ask the owner to make changes.', 'restricted')
        return redirect(back)
    assignment = next((a for a in worker.assignments
                       if assignment_active_on(a, on_date)), None)
    came, left, wrote = arrival(worker, on_date, status, 'supervisor')
    record = AttendanceRecord(
        worker_id=worker.id, date=on_date, status=status,
        check_in_time=came, check_out_time=left, marked_by=current_user.id,
        marked_via='supervisor', account_id=worker.account_id,
        site_id=assignment.site_id if assignment else None,
    )
    db.session.add(record)
    db.session.commit()
    flash(_said_of(worker, record) if wrote
          else f'Attendance adjusted for {worker.full_name}.', 'success')
    return redirect(back)


@app.route('/me/team/transaction', methods=['POST'])
@supervisor_required
def supervisor_transaction():
    """Record an advance or a payment for someone on the roll.

    Recording only. Cancelling or editing one is an administrator's job,
    because a transaction a mukadam can both create and erase is a way to
    take wages off someone quietly. The worker sees it on their own screen
    either way, which is the real check.
    """
    if not current_user.can_record_transactions:
        flash('Please ask the owner to make changes.', 'restricted')
        return redirect(url_for('supervisor_team'))

    worker_id = parse_int(request.form.get('worker_id'), 0)
    txn_type = request.form.get('txn_type', '')
    amount = parse_float(request.form.get('amount'), 0.0)
    on_date = parse_date_or(request.form.get('date')) or today_ist()
    back = url_for('supervisor_team', date=on_date.isoformat())

    if not _supervisor_may_touch(current_user, worker_id):
        flash('That worker is not on your list.', 'error')
        return redirect(back)
    if txn_type not in TRANSACTION_TYPE_LABELS:
        flash('Please choose a valid transaction type.', 'error')
        return redirect(back)
    if amount <= 0:
        flash('Transaction amount must be greater than zero.', 'error')
        return redirect(back)
    if amount > MAX_PAY_RATE:
        flash(TOO_MUCH, 'error')
        return redirect(back)
    # Same guard as transactions_save: see the note there for what a future
    # date does to the account. A mukadam picks the date off the team screen,
    # so this is less likely here, but the hole is the same hole.
    if on_date > today_ist():
        flash('That date is in the future. Record the money on the day it '
              'actually changed hands.', 'error')
        return redirect(url_for('supervisor_team'))

    mode, reference, mode_errors = _payment_mode_and_reference(request.form)
    for problem in mode_errors:
        flash(problem, 'error')
        return redirect(back)

    worker = tenant_get_or_404(Worker, worker_id)
    too_early = (before_account_start(worker, on_date)
                 or already_paid_by_tick(worker, on_date, amount, txn_type))
    if too_early:
        flash(too_early, 'error')
        return redirect(back)
    question, written = before_writing(worker, txn_type, amount, on_date)
    if question:
        return question
    label = TRANSACTION_TYPE_LABELS[txn_type]
    txn = WorkerTransaction(
        worker_id=worker.id, txn_type=txn_type, amount=amount, date=on_date,
        description=(request.form.get('description') or '').strip() or label,
        created_by=current_user.id, account_id=worker.account_id,
        payment_mode=mode, reference_no=reference, created_at=_pressed_at(),
    )
    db.session.add(txn)
    written(txn)
    db.session.commit()
    flash(f'{label} of {money.money(amount)} added for {worker.full_name}.', 'success')
    effect = _payroll_effect_note(worker, on_date, txn_type)
    if effect:
        flash(effect, 'warning')
    return redirect(back)


@app.route('/me')
@worker_login_required
def worker_home():
    """A worker's own attendance and pay for a month.

    Reads from current_user.worker_id and never from the URL: a worker has
    one record to look at, so there is nothing for a tampered id to select.
    """
    worker = Worker.query.filter_by(id=current_user.worker_id).first()
    if not worker:
        sign_out()
        flash('This login is not linked to a worker record. '
              'Please ask the owner.', 'error')
        return redirect(url_for('login'))

    today = today_ist()
    month, year = _requested_month(today)
    context = _worker_slip_context(worker, month, year)
    # Built in the interface language — i18n already holds the table
    # format_date uses, and an English month in a Hindi dropdown was
    # the last obviously untranslated thing on the payroll screen.
    months = [(i, i18n.month_name(i, _current_lang())) for i in range(1, 13)]
    return render_template(
        'worker_home.html',
        years=list(range(max(2024, (worker.join_date or today).year), today.year + 1)),
        months=months,
        today=today,
        owed=worker_ledger(worker)['outstanding'],
        **context,
    )


@app.route('/me/payslip')
@worker_login_required
def worker_payslip():
    """The same payslip an administrator sees, for this worker only."""
    worker = Worker.query.filter_by(id=current_user.worker_id).first()
    if not worker:
        return redirect(url_for('worker_home'))
    month, year = _requested_month(today_ist())
    return render_template('payroll_slip.html', **_worker_slip_context(worker, month, year))


@app.route('/payroll/export.csv')
@admin_required
def payroll_export():
    today = today_ist()
    try:
        month = max(1, min(12, int(request.args.get('month', today.month))))
        year = max(2020, min(2099, int(request.args.get('year', today.year))))
    except (TypeError, ValueError):
        month, year = today.month, today.year

    rows, totals, _ = _build_payroll_rows(month, year)
    month_name = MONTH_NAMES[month - 1]
    # Last, and only where the owner has chosen it: whatever reads this file goes on finding its columns.
    round_off = ['Round Off (INR)'] if any(row['pay_summary']['round_how'] for row in rows) else []

    output = io.StringIO()
    writer = csv.writer(output)

    # The salary columns are blank for daily, hourly and project workers:
    # they have no derived daily rate, no basis and no joining-date
    # proration, so a figure there would be meaningless rather than zero.
    writer.writerow([
        'Worker ID', 'Full Name', 'Department', 'Designation',
        'Pay Type', 'Month', 'Year',
        'Total Marked Days', 'Paid Days',
        'Gross Pay (INR)', 'Deductions (INR)', 'Net Payable (INR)',
        'Overtime Minutes', 'Closed Day Bonus (INR)', 'Status',
        'Joining Date', 'Monthly Salary (INR)', 'Salary Basis', 'Basis Days',
        'Daily Salary Exact (INR)', 'Daily Salary Rounded (INR)',
        'Total Calendar Days', 'Eligible Days',
        'Present Days', 'Absent Days',
        'Paid Leave Allowance', 'Paid Leave Used', 'Unpaid Leave',
        'Deduction Days', 'Deduction Rate (INR)', 'Salary Deduction (INR)',
        'Gross Eligible Salary (INR)', 'Net Payable Salary (INR)',
        *round_off,
    ])

    total_closure_bonus = 0.0
    for row in rows:
        w = row['worker']
        pay = row['pay_summary']
        att = row['att_summary']
        closure_bonus = pay.get('closure_extra_pay', 0.0)
        total_closure_bonus += closure_bonus
        writer.writerow([
            excel.words(w.worker_id),
            excel.words(w.full_name),
            excel.words(w.department),
            excel.words(w.position),
            w.pay_type,
            month_name,
            year,
            att['total_marked_days'],
            pay['paid_days'],
            row['gross_pay'],
            row['deductions'],
            row['net_pay'],
            pay['overtime_minutes'],
            f"{closure_bonus:.2f}" if closure_bonus else '',
            row['status'],
            *_salary_csv_columns(w, pay.get('salary_breakdown')),
            *[row['round_off'] for _ in round_off],
        ])

    writer.writerow([])
    writer.writerow([
        '', 'TOTALS', '', '', '', '', '',
        '', '',
        totals['total_gross'],
        totals['total_deductions'],
        totals['total_net'],
        '',
        f"{total_closure_bonus:.2f}" if total_closure_bonus else '',
        f"{totals['paid_count']} paid / {totals['pending_count']} pending",
        *[''] * 18,
        *[round(sum(row['round_off'] for row in rows), 2) for _ in round_off],
    ])

    filename = f"payroll_{month_name.lower()}_{year}.csv"
    # The mark that tells Excel these are Hindi letters. Without it the names
    # opened there as rows of strange signs.
    response = make_response('\ufeff' + output.getvalue())
    response.headers['Content-Type'] = 'text/csv'
    response.headers['Content-Disposition'] = f'attachment; filename={filename}'
    return response


def _company_name():
    row = CompanySetting.query.first()
    return (row.name if row and row.name else 'SmartWorker')


def _xlsx_response(wb, filename):
    response = make_response(excel.to_bytes(wb))
    response.headers['Content-Type'] = (
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response.headers['Content-Disposition'] = (
        f'attachment; filename={filename}')
    return response


# (heading, key, kind, width). Kind drives the number format, so a column
# is described once and every cell in it agrees. Money goes in as a float,
# never as a preformatted string: a column of text that looks like money
# will not sum, will not sort, and is the single thing that makes a
# spreadsheet feel like a printout of a screen.
PAYROLL_COLUMNS = [
    ('Worker ID', 'worker_id', None, 12),
    ('Full Name', 'full_name', None, 26),
    ('Department', 'department', None, 16),
    ('Designation', 'position', None, 18),
    ('Pay Type', 'pay_type', None, 12),
    ('Marked Days', 'marked_days', 'int', 11),
    ('Paid Days', 'paid_days', 'int', 10),
    ('Gross Pay', 'gross_pay', 'money', 14),
    ('Deductions', 'deductions', 'money', 13),
    ('Net Payable', 'net_pay', 'money', 15),
    ('Overtime (min)', 'overtime_minutes', 'int', 13),
    ('Closed Day Bonus', 'closure_bonus', 'money', 16),
    ('Status', 'status', None, 11),
    ('Joining Date', 'join_date', 'date', 13),
    ('Monthly Salary', 'monthly_salary', 'money', 14),
    ('Salary Basis', 'salary_basis', None, 16),
    ('Basis Days', 'basis_days', 'int', 10),
    ('Daily Rate', 'daily_rate', 'money', 12),
    ('Eligible Days', 'eligible_days', 'int', 12),
    ('Present Days', 'present_days', 'int', 12),
    ('Absent Days', 'absent_days', 'int', 11),
    ('Paid Leave Used', 'paid_leave_used', 'int', 14),
    ('Unpaid Leave', 'unpaid_leave', 'int', 12),
    ('Deduction Days', 'deduction_days', 'int', 13),
    ('Salary Deduction', 'salary_deduction', 'money', 15),
]


def _with_round_off(columns, rows, beside):
    """The columns of a sheet, with what was rounded off before the sum it is in.
    Only where something was: a sheet without it is as it always was."""
    if not any(row.get('round_off') for row in rows):
        return columns
    at = [key for _, key, _, _ in columns].index(beside)
    return columns[:at] + [('Round Off', 'round_off', 'money', 11)] + columns[at:]


def _payroll_export_rows(month, year):
    """The same rows the payroll screen shows, shaped for a spreadsheet.

    Nothing is recalculated here. _build_payroll_rows is what the screen
    renders from, so the file and the screen cannot disagree — which is the
    whole reason an export reads from the app's own figures rather than
    going back to the database on its own.
    """
    rows, totals, _ = _build_payroll_rows(month, year)
    out = []
    total_bonus = 0.0
    for row in rows:
        w, pay, att = row['worker'], row['pay_summary'], row['att_summary']
        b = pay.get('salary_breakdown')
        bonus = pay.get('closure_extra_pay', 0.0) or 0.0
        total_bonus += bonus
        out.append({
            'worker_id': w.worker_id,
            'full_name': w.full_name,
            'department': w.department,
            'position': w.position,
            'pay_type': w.pay_type,
            'marked_days': att['total_marked_days'],
            'paid_days': pay['paid_days'],
            'gross_pay': float(row['gross_pay'] or 0),
            'deductions': float(row['deductions'] or 0),
            'net_pay': float(row['net_pay'] or 0),
            'round_off': row['round_off'] if pay['round_how'] else None,
            'overtime_minutes': pay['overtime_minutes'],
            'closure_bonus': bonus or None,
            'status': row['status'],
            # Blank, not zero, for anyone not on a fixed monthly salary:
            # these rules do not apply to a daily or hourly worker, and a
            # zero reads as a real figure.
            'join_date': w.join_date if b else None,
            'monthly_salary': b['monthly_salary'] if b else None,
            'salary_basis': (salary.LABELS['salary_basis'].get(
                b['salary_basis'], b['salary_basis']) if b else None),
            'basis_days': b['basis_days'] if b else None,
            'daily_rate': b['daily_rate'] if b else None,
            'eligible_days': b['eligible_days'] if b else None,
            'present_days': (b['present_days'] + b['late_days']) if b else None,
            'absent_days': b['absent_days'] if b else None,
            'paid_leave_used': b['paid_leave_used'] if b else None,
            'unpaid_leave': b['unpaid_leave_days'] if b else None,
            'deduction_days': b['deduction_days'] if b else None,
            'salary_deduction': b['deduction_amount'] if b else None,
        })
    summary = {
        'full_name': i18n.counted('TOTAL — %d worker(s)' % len(out)),
        'gross_pay': float(totals['total_gross'] or 0),
        'deductions': float(totals['total_deductions'] or 0),
        'net_pay': float(totals['total_net'] or 0),
        'round_off': round(sum(r['round_off'] or 0 for r in out), 2) if any(r['round_off'] is not None for r in out) else None,
        'closure_bonus': total_bonus or None,
        'status': '%d paid / %d pending' % (totals['paid_count'],
                                            totals['pending_count']),
    }
    return out, summary


@app.route('/payroll/export.xlsx')
@admin_required
def payroll_export_xlsx():
    """Payroll for one month, as a workbook somebody can hand to an accountant."""
    today = today_ist()
    try:
        month = max(1, min(12, int(request.args.get('month', today.month))))
        year = max(2020, min(2099, int(request.args.get('year', today.year))))
    except (TypeError, ValueError):
        month, year = today.month, today.year

    rows, totals = _payroll_export_rows(month, year)
    month_name = MONTH_NAMES[month - 1]

    wb = excel.new_workbook()
    ws = wb.create_sheet('Payroll')
    excel.write_sheet(
        ws, _with_round_off(PAYROLL_COLUMNS, rows, 'net_pay'), rows,
        title='Payroll — %s %d' % (month_name, year),
        subtitle=i18n.counted('Generated %s · %d worker(s)'
                              % (now_ist().strftime('%d %b %Y, %I:%M %p'), len(rows))),
        company=_company_name(), totals=totals)
    return _xlsx_response(
        wb, 'payroll_%s_%d.xlsx' % (month_name.lower(), year))


WORKER_COLUMNS = [
    ('Worker ID', 'worker_id', None, 12),
    ('Full Name', 'full_name', None, 26),
    ('Department', 'department', None, 16),
    ('Designation', 'position', None, 18),
    ('Phone', 'phone', None, 14),
    ('Email', 'email', None, 24),
    ('Worker Type', 'employee_type', None, 14),
    ('Join Date', 'join_date', 'date', 13),
    ('Status', 'status', None, 10),
    ('Pay Type', 'pay_type', None, 11),
    ('Daily Rate', 'daily_rate', 'money', 12),
    ('Monthly Salary', 'monthly_salary', 'money', 14),
    ('Hourly Rate', 'hourly_rate', 'money', 12),
    ('Project Rate', 'project_rate', 'money', 12),
    ('Salary Basis', 'salary_basis', None, 16),
    ('Basis Days', 'basis_days', 'int', 10),
    ('Rounding', 'rounding', None, 14),
    ('Mid-Month Joining', 'joining_mode', None, 18),
    ('Paid Leave', 'paid_leave', None, 11),
    ('Leave Allowance', 'leave_allowance', 'int', 14),
    ('Carry Forward', 'carry_forward', None, 13),
    ('Absence Deduction', 'absence_deduction', None, 17),
    ('Deduction Rate', 'deduction_rate', 'money', 14),
    ('Calculation Method', 'calculation_method', None, 20),
    ('Attendance Records', 'record_count', 'int', 17),
]

ATTENDANCE_COLUMNS = [
    ('Date', 'date', 'date', 13),
    ('Worker ID', 'worker_id', None, 12),
    ('Full Name', 'full_name', None, 26),
    ('Department', 'department', None, 16),
    ('Status', 'status', None, 12),
    ('Check In', 'check_in', None, 10),
    ('Check Out', 'check_out', None, 10),
]


@app.route('/export_data.xlsx')
@admin_required
def export_data_xlsx():
    """Everything, as a workbook — one sheet per kind of thing.

    The CSV this replaces joined each worker to each of their attendance
    rows, so a worker's twenty-four pay-policy columns were repeated once
    per day they had been marked (sixty-four times, for the busiest worker
    in the demo data), and a worker with no attendance at all appeared
    nowhere in the file. Separate sheets say each fact once and lose
    nobody.
    """
    workers = Worker.query.order_by(Worker.full_name).all()
    # Only what the sheet shows. Joined to the worker, every day of a year
    # brought his photo along again.
    marked = {}
    for mark in db.session.query(
            AttendanceRecord.worker_id, AttendanceRecord.date, AttendanceRecord.status,
            AttendanceRecord.check_in_time, AttendanceRecord.check_out_time,
    ).filter(AttendanceRecord.account_id == current_user.account_id):
        marked.setdefault(mark.worker_id, []).append(mark)

    worker_rows, attendance_rows = [], []
    for w in workers:
        pol = resolve_salary_policy(w) if w.pay_type == 'monthly' else None
        worker_rows.append({
            'worker_id': w.worker_id, 'full_name': w.full_name,
            'department': w.department, 'position': w.position,
            'phone': w.phone, 'email': w.email or '',
            'employee_type': w.employee_type, 'join_date': w.join_date,
            'status': w.status, 'pay_type': w.pay_type,
            'daily_rate': w.daily_rate or None,
            'monthly_salary': w.monthly_salary or None,
            'hourly_rate': w.hourly_rate or None,
            'project_rate': w.project_rate or None,
            'salary_basis': (salary.LABELS['salary_basis'].get(
                pol['salary_basis'], pol['salary_basis']) if pol else None),
            'basis_days': pol['basis_days'] if pol else None,
            'rounding': (salary.LABELS['rounding'].get(
                pol['rounding'], pol['rounding']) if pol else None),
            'joining_mode': (salary.LABELS['joining_mode'].get(
                pol['joining_mode'], pol['joining_mode']) if pol else None),
            'paid_leave': ('Yes' if pol['paid_leave_enabled'] else 'No') if pol else None,
            'leave_allowance': pol['monthly_leave_allowance'] if pol else None,
            'carry_forward': ('Yes' if pol['leave_carry_forward'] else 'No') if pol else None,
            'absence_deduction': ('Yes' if pol['absence_deduction_enabled'] else 'No') if pol else None,
            'deduction_rate': (pol['deduction_rate'] if pol else None),
            'calculation_method': (salary.LABELS['calculation_method'].get(
                pol['calculation_method'], pol['calculation_method']) if pol else None),
            'record_count': len(marked.get(w.id, ())),
        })
        for a in marked.get(w.id, ()):
            attendance_rows.append({
                'date': a.date, 'worker_id': w.worker_id,
                'full_name': w.full_name, 'department': w.department,
                'status': a.status,
                'check_in': a.check_in_time.strftime('%H:%M') if a.check_in_time else '',
                'check_out': a.check_out_time.strftime('%H:%M') if a.check_out_time else '',
            })
    attendance_rows.sort(key=lambda r: (r['date'], r['full_name']), reverse=True)

    company = _company_name()
    stamp = now_ist().strftime('%d %b %Y, %I:%M %p')
    wb = excel.new_workbook()
    excel.write_sheet(
        wb.create_sheet('Workers'), WORKER_COLUMNS, worker_rows,
        title='Workers and pay rules',
        subtitle=i18n.counted('Generated %s · %d worker(s)' % (stamp, len(worker_rows))),
        company=company)
    excel.write_sheet(
        wb.create_sheet('Attendance'), ATTENDANCE_COLUMNS, attendance_rows,
        title='Attendance records',
        subtitle=i18n.counted('Generated %s · %d record(s), newest first'
                              % (stamp, len(attendance_rows))),
        company=company)
    return _xlsx_response(
        wb, 'smartworker_%s.xlsx' % today_ist().isoformat())


@app.route('/export_data')
@admin_required
def export_data():
    # Create CSV response
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Write header
    writer.writerow([
        'Worker ID', 'Full Name', 'Department', 'Designation', 'Phone', 'Email',
        'Worker Type', 'Join Date', 'Pay Type', 'Daily Rate', 'Monthly Salary',
        'Hourly Rate', 'Project Rate', 'No Work No Pay', 'Half Day Rate', 'Half Day Grace Minutes',
        'Overtime Enabled', 'Overtime Rate', 'Overtime Type',
        'Late Policy Enabled', 'Late Deduction Rate', 'Late Deduction Type',
        'Leave Policy Enabled', 'Allowed Leaves/Month', 'Leave Deduction/Day',
        # The salary policy actually in force for this worker — company
        # default with any per-worker override already applied, so the export
        # says what the worker is paid by rather than what was configured
        # where.
        'Salary Basis', 'Basis Days', 'Daily Rate Rounding', 'Mid-Month Joining',
        'Paid Leave Enabled', 'Leave Allowance/Month', 'Leave Carry Forward',
        'Absence Deduction Enabled', 'Deduction Rate/Day', 'Calculation Method',
        'Status', 'Date', 'Attendance Status', 'Check In', 'Check Out'
    ])
    
    # Write worker and attendance data
    workers = Worker.query.all()
    for worker in workers:
        pol = resolve_salary_policy(worker) if worker.pay_type == 'monthly' else None
        for attendance in worker.attendance_records:
            writer.writerow([
                excel.words(worker.worker_id),
                excel.words(worker.full_name),
                excel.words(worker.department),
                excel.words(worker.position),
                excel.words(worker.phone),
                excel.words(worker.email or ''),
                worker.employee_type,
                worker.join_date.strftime('%Y-%m-%d'),
                worker.pay_type,
                worker.daily_rate or '',
                worker.monthly_salary or '',
                worker.hourly_rate or '',
                worker.project_rate or '',
                worker.no_work_no_pay,
                worker.half_day_rate or '',
                worker.half_day_grace_minutes or '',
                worker.overtime_enabled,
                worker.overtime_rate or '',
                worker.overtime_type or '',
                worker.late_policy_enabled,
                worker.late_deduction_per_day or '',
                worker.late_deduction_type or '',
                worker.leave_policy_enabled,
                worker.allowed_leaves_per_month or '',
                worker.leave_deduction_per_day or '',
                *_salary_policy_csv_columns(pol),
                worker.status,
                attendance.date.strftime('%Y-%m-%d'),
                attendance.status,
                attendance.check_in_time.strftime('%H:%M') if attendance.check_in_time else '',
                attendance.check_out_time.strftime('%H:%M') if attendance.check_out_time else ''
            ])
    
    # Create response
    response = make_response('\ufeff' + output.getvalue())
    response.headers['Content-Type'] = 'text/csv'
    response.headers['Content-Disposition'] = f'attachment; filename=smartworker_data_{today_ist().isoformat()}.csv'
    
    return response


# ============================================================
# Company Settings & Master Data Management (Admin)
# ============================================================

COMPANY_LOGO_UPLOAD_DIR = os.path.join(app.static_folder, 'uploads', 'company')

@app.route('/settings')
@admin_required
def settings():
    company = CompanySetting.query.first()
    sites = Site.query.order_by(Site.status, Site.name).all()
    projects = Project.query.order_by(Project.status, Project.name).all()
    tasks = WorkTask.query.order_by(WorkTask.status, WorkTask.name).all()
    departments = Department.query.order_by(Department.status, Department.name).all()
    attendance_users = User.query.filter_by(role='attendance', account_id=current_user.account_id).order_by(User.full_name).all()

    # Company-wide salary policy, plus the workers who depart from it, so the
    # settings screen can say how many people a change will actually affect.
    policy_row = SalaryPolicy.query.filter_by(worker_id=None).first()
    salary_policy = salary.normalise_policy(policy_row)
    statutory_deductions = (StatutoryDeduction.query
                            .order_by(StatutoryDeduction.id).all())
    # The floor for everybody first, then each named category.
    minimum_wages = sorted(MinimumWage.query.all(),
                           key=lambda r: ((r.category or '').strip().lower()
                                          or ''))
    # Positions he already uses, offered so a floor can be set against one
    # without his having to remember how he spelt it.
    known_positions = sorted({
        (w.position or '').strip() for w in Worker.query.all()
        if (w.position or '').strip()})
    overridden = SalaryPolicy.query.filter(SalaryPolicy.worker_id.isnot(None)).count()
    monthly_worker_count = Worker.query.filter_by(pay_type='monthly', status='active').count()
    policy_audit = (SalaryPolicyAudit.query
                    .order_by(SalaryPolicyAudit.created_at.desc()).limit(12).all())

    # Whether uploaded photos will still exist tomorrow. The app already
    # logs this at startup, but a warning in Render's log is not somewhere
    # an administrator looks, and the symptom — a photo that shows once and
    # is gone after the next restart — looks like a bug in the app rather
    # than a setting nobody was told about.
    photo_storage = {
        'permanent': storage.storage_enabled(),
        'bucket': storage.BUCKET,
        'hosted': bool(os.environ.get('RENDER')),
    }

    return render_template('settings.html',
                           shift=company_shift(),
                           last_backup=last_backup(),
                           database=about_the_database(),
                           photo_storage=photo_storage,
                           company=company,
                           sites=sites,
                           projects=projects,
                           tasks=tasks,
                           departments=departments, **usual_names(departments),
                           attendance_users=attendance_users,
                           salary_policy=salary_policy,
                           salary_policy_saved=policy_row is not None,
                           salary_overrides=overridden,
                           absence_rule=_absence_answer()[0], absence_free=_absence_answer()[2] or 0,
                           round_last=company.round_last if company else None,
                           round_from=company.round_from if company else None,
                           fine_stops=company.fine_stops if company else None,
                           fine_stops_from=company.fine_stops_from if company else None,
                           late_fined=Worker.query.filter(Worker.status == 'active', Worker.late_policy_enabled.is_(True),
                                                          Worker.late_deduction_per_day > 0).first() is not None,
                           monthly_worker_count=monthly_worker_count,
                           salary_labels=salary.LABELS,
                           statutory_deductions=statutory_deductions,
                           minimum_wages=minimum_wages,
                           known_positions=known_positions,
                           default_wage_hours=MinimumWage.DEFAULT_HOURS_PER_DAY,
                           policy_audit=policy_audit,
                           dues_allocation=_dues_allocation(),
                           allocation_labels=ALLOCATION_LABELS,
                           date=ISTDate)


@app.route('/settings/dues_allocation', methods=['POST'])
@admin_required
def settings_dues_allocation():
    """Choose where money handed over lands in a running account.

    Its own form rather than a field on the company details, because it is
    the one setting here that restates figures already on screen: changing
    it moves arrears between months for every worker at once. Nothing is
    rewritten in the database — the statement is built from this on each
    read — so switching back shows exactly what it showed before.
    """
    mode = (request.form.get('dues_allocation') or '').strip()
    if mode not in ledger.ALLOCATION_MODES:
        flash('Choose how payments should be counted.', 'error')
        return redirect(url_for('settings'))

    company = CompanySetting.query.first()
    if not company:
        company = CompanySetting()
        db.session.add(company)
    company.dues_allocation = mode
    db.session.commit()
    name = ALLOCATION_LABELS[mode]['name']
    flash('Payments are now counted %s%s.' % (name[0].lower(), name[1:]),
          'success')
    return redirect(url_for('settings'))

@app.route('/settings/company', methods=['POST'])
@admin_required
def settings_company():
    company = CompanySetting.query.first()
    if not company:
        company = CompanySetting()
        db.session.add(company)
    company.name = request.form.get('name', 'SmartWorker').strip() or 'SmartWorker'
    company.address = request.form.get('address', '').strip() or None
    company.phone = request.form.get('phone', '').strip() or None
    company.email = request.form.get('email', '').strip() or None
    company.website = request.form.get('website', '').strip() or None
    company.gst_number = request.form.get('gst_number', '').strip() or None
    company.registration_number = request.form.get('registration_number', '').strip() or None

    logo = request.files.get('logo')
    if logo and logo.filename:
        filename = secure_filename(logo.filename)
        if not allowed_image_file(filename):
            flash('Please upload a valid logo image (JPG, JPEG, PNG, GIF, or WEBP).', 'error')
            return redirect(url_for('settings'))
        # Logos keep transparency (PNG); compressed to a small square.
        try:
            logo_data, logo_mime, logo_ext = _compress_image(logo, max_px=256, quality=85, preserve_alpha=True)
        except ValueError as exc:
            flash(str(exc), 'error')
            return redirect(url_for('settings'))
        unique_filename = f"logo_{now_ist().strftime('%Y%m%d%H%M%S')}.{logo_ext}"
        try:
            if storage.storage_enabled():
                company.logo = storage.upload_image(f'acc{current_user.account_id}/company/{unique_filename}', logo_data, logo_mime)
            else:
                os.makedirs(COMPANY_LOGO_UPLOAD_DIR, exist_ok=True)
                with open(os.path.join(COMPANY_LOGO_UPLOAD_DIR, unique_filename), 'wb') as fh:
                    fh.write(logo_data)
                company.logo = url_for('static', filename=f'uploads/company/{unique_filename}')
        except Exception as exc:
            app.logger.warning('Logo upload failed: %s', exc)
            flash('Could not upload the logo right now. Other settings were saved.', 'warning')

    db.session.commit()
    flash('Company settings saved. They will appear on all PDFs and reports.', 'success')
    return redirect(url_for('settings'))

def _save_entity(model, entity_label):
    """Shared add/edit handler for sites, projects and tasks."""
    entity_id = parse_int(request.form.get('id'), 0)
    if entity_id:
        entity = tenant_get_or_404(model, entity_id)
    else:
        entity = model()
        db.session.add(entity)

    entity.name = request.form.get('name', '').strip()
    if not entity.name:
        flash(f'{entity_label} name is required.', 'error')
        db.session.rollback()
        return redirect(url_for('settings'))

    if model is Site:
        entity.address = request.form.get('address', '').strip() or None
        entity.contact_person = request.form.get('contact_person', '').strip() or None
        entity.contact_phone = request.form.get('contact_phone', '').strip() or None
    elif model is Project:
        entity.description = request.form.get('description', '').strip() or None
        entity.site_id = one_of_mine(Site, request.form.get('site_id'))
        for field in ('start_date', 'end_date', 'deadline', 'completion_date'):
            raw = request.form.get(field)
            setattr(entity, field, parse_date_or(raw))
        penalty_type = request.form.get('penalty_type', 'none')
        entity.penalty_type = penalty_type if penalty_type in ('none', 'fixed', 'percent') else 'none'
        entity.penalty_value = min(max(parse_float(request.form.get('penalty_value'), 0.0), 0.0),
                                   100.0 if entity.penalty_type == 'percent' else MAX_PAY_RATE)
        # A new one has the limit unless it is taken off, also from a form that does not
        # know of it. On an old one an empty box is no answer: the owner is asked (late_jobs).
        if 'penalty_stops' in request.form or not entity_id and 'penalty_asked' not in request.form:
            entity.penalty_stops = True
        elif 'penalty_asked' in request.form and (entity.penalty_stops or not entity_id):
            entity.penalty_stops = False
        requested_status = request.form.get('status', entity.status or 'active')
        if requested_status in ('active', 'completed', 'archived'):
            entity.status = requested_status
        if entity.completion_date and entity.status == 'active':
            entity.status = 'completed'
        elif cut_to_today(entity):
            flash(CUT_TO_TODAY, 'info')
    elif model is WorkTask:
        entity.project_id = one_of_mine(Project, request.form.get('project_id'))
        entity.category = request.form.get('category', '').strip() or None

    db.session.commit()
    flash(f'{entity_label} saved successfully.', 'success')
    return redirect(url_for('settings'))

CUT_TO_TODAY = 'No day is written for when the work was finished, so the delay is counted up to today. Write the day if it was another one.'


def cut_to_today(project):
    """A late job with a penalty was just called finished or put away, and nobody
    wrote on which day it was."""
    return bool(project.penalty_stops and project.closed_on == today_ist() and not project.completion_date
                and project.deadline and project.deadline < today_ist()
                and project.penalty_value and project.penalty_type in ('fixed', 'percent'))


def _toggle_entity_archive(model, entity_id, entity_label):
    entity = tenant_get_or_404(model, entity_id)
    state = asked_state('archived' if entity.status == 'archived' else 'active', 'active', 'archived')
    if state is None:
        flash(ALREADY_SO, 'info')
        return redirect(url_for('settings'))
    entity.status = state
    if model is Project and cut_to_today(entity):
        flash(CUT_TO_TODAY, 'info')
    db.session.commit()
    state = 'restored' if entity.status == 'active' else 'archived'
    flash(f'{entity_label} {state} successfully.', 'success')
    return redirect(url_for('settings'))

def _logins_kept_to(place_id, places):
    """Munshis who see only this site or project, and would see nobody after."""
    return sum(1 for user in User.query.filter_by(account_id=current_user.account_id, role='attendance')
               if place_id in getattr(user, places))


def _entity_references(model, entity):
    """Count live references to a master-data row so deletion never orphans
    assignments, closures, projects, tasks, or worker records."""
    refs = []
    if model is Site:
        refs = [
            ('assignment', ProjectAssignment.query.filter_by(site_id=entity.id).count()),
            ('project', Project.query.filter_by(site_id=entity.id).count()),
            ('closure', ClosureDay.query.filter_by(site_id=entity.id).count()),
            ('attendance record', AttendanceRecord.query.filter_by(site_id=entity.id).count()),
            ('attendance user', _logins_kept_to(entity.id, 'site_id_list')),
        ]
    elif model is Project:
        refs = [
            ('assignment', ProjectAssignment.query.filter_by(project_id=entity.id).count()),
            ('task', WorkTask.query.filter_by(project_id=entity.id).count()),
            ('closure', ClosureDay.query.filter_by(project_id=entity.id).count()),
            ('attendance user', _logins_kept_to(entity.id, 'project_id_list')),
        ]
    elif model is WorkTask:
        refs = [
            ('assignment', ProjectAssignment.query.filter_by(task_id=entity.id).count()),
        ]
    elif model is Department:
        refs = [
            ('worker', Worker.query.filter_by(department=entity.name).count()),
        ]
    return [(label, count) for label, count in refs if count]

def _delete_entity(model, entity_id, entity_label):
    entity = tenant_get_or_404(model, entity_id)
    used_by = _entity_references(model, entity)
    if used_by:
        name = _ldept(entity.name) if model is Department else entity.name
        flash(f'Not deleted, because it has been used: {name}. '
              f'Archive it: old records keep the name.', 'error')
        return redirect(url_for('settings'))
    db.session.delete(entity)
    db.session.commit()
    flash(f'{entity_label} deleted successfully.', 'success')
    return redirect(url_for('settings'))

@app.route('/settings/site/save', methods=['POST'])
@admin_required
def settings_site_save():
    return _save_entity(Site, 'Site')

@app.route('/settings/site/<int:entity_id>/archive', methods=['POST'])
@admin_required
def settings_site_archive(entity_id):
    return _toggle_entity_archive(Site, entity_id, 'Site')

@app.route('/settings/site/<int:entity_id>/delete', methods=['POST'])
@admin_required
def settings_site_delete(entity_id):
    return _delete_entity(Site, entity_id, 'Site')

@app.route('/settings/project/save', methods=['POST'])
@admin_required
def settings_project_save():
    return _save_entity(Project, 'Project')

@app.route('/settings/project/<int:entity_id>/archive', methods=['POST'])
@admin_required
def settings_project_archive(entity_id):
    return _toggle_entity_archive(Project, entity_id, 'Project')

@app.route('/settings/project/<int:entity_id>/delete', methods=['POST'])
@admin_required
def settings_project_delete(entity_id):
    return _delete_entity(Project, entity_id, 'Project')

@app.route('/settings/task/save', methods=['POST'])
@admin_required
def settings_task_save():
    return _save_entity(WorkTask, 'Task')

@app.route('/settings/task/<int:entity_id>/archive', methods=['POST'])
@admin_required
def settings_task_archive(entity_id):
    return _toggle_entity_archive(WorkTask, entity_id, 'Task')

@app.route('/settings/task/<int:entity_id>/delete', methods=['POST'])
@admin_required
def settings_task_delete(entity_id):
    return _delete_entity(WorkTask, entity_id, 'Task')

@app.route('/settings/department/save', methods=['POST'])
@admin_required
def settings_department_save():
    one_at_a_time()
    name = as_it_is_kept(request.form.get('name'))
    if not name:
        flash('Department name is required.', 'error')
    elif Department.query.filter_by(name=name, status='archived').first():
        flash('%s is already here, but archived. Restore it below.' % _ldept(name), 'info')
    elif add_department(name) == 'there':
        flash('%s is already here.' % _ldept(name), 'info')
    else:
        db.session.commit()
        flash('Department saved successfully.', 'success')
    return redirect(url_for('settings'))


@app.route('/settings/departments', methods=['GET', 'POST'])
@admin_required
def settings_departments():
    """The departments of this business, with how many work in each, and whether the
    six usual names are on the worker form as well. That last one stands in
    Settings too (_usual_names.html), and goes back there."""
    if request.method == 'POST':
        one_at_a_time()
        flash(*change_departments(request.form.get('do'), as_it_is_kept(request.form.get('name'))))
        db.session.commit()
        return redirect(url_for('settings' if request.form.get('back') == 'settings' else 'settings_departments'))
    made = Department.query.order_by(Department.id).all()
    rows = {d.name.casefold(): SimpleNamespace(name=d.name, people=0, away=d.status == 'archived') for d in made}
    for name, status, count in db.session.query(Worker.department, Worker.status, func.count()).group_by(
            Worker.department, Worker.status).order_by(Worker.department):
        if name:
            row = rows.setdefault(name.casefold(), SimpleNamespace(name=name, people=0, away=False))
            row.people += count if status == 'active' else 0
    return render_template('departments.html', mine=[row for row in rows.values() if not row.away],
                           away=[row for row in rows.values() if row.away], **usual_names(made))


def usual_names(made):
    """For _usual_names.html: the six, less those that were taken off, and whether they
    are on the worker form."""
    away = {d.name.casefold() for d in made if d.status == 'archived'}
    return {'usual': usual_shown(made), 'usual_names': [n for n in USUAL_DEPARTMENTS if n.casefold() not in away]}


def change_departments(do, name):
    """One press on the departments screen. What to say about it, and how."""
    made = Department.query.all()
    if do == 'usual':
        to = asked_state('yes' if usual_shown(made) else 'no', 'yes', 'no')
        if to is None:
            return ALREADY_SO, 'info'
        company_row().usual_departments = to == 'yes'
        return ("The app's usual names are on the worker form too now." if to == 'yes'
                else 'Only your own departments are on the worker form now.'), 'success'
    if not name:
        return 'Department name is required.', 'error'
    row = next((d for d in made if d.name == name), None)
    somebody = any((n or '').casefold() == name.casefold() for (n,) in db.session.query(Worker.department).distinct())
    if do != 'remove':
        # With somebody in it, it is on the screen without a row of its own.
        said = 'there' if somebody and row is None else add_department(name)
        return {'added': 'Department %s added.', 'back': '%s is on the worker form again.',
                'there': '%s is already here.'}[said] % _ldept(name), 'info' if said == 'there' else 'success'
    if not somebody and not (name in USUAL_DEPARTMENTS and usual_shown(made)):
        if row is None:
            return ALREADY_SO, 'info'
        db.session.delete(row)
        return 'Department %s removed.' % _ldept(name), 'success'
    # Somebody is in it, or was, and keeps it. One of the usual names is not
    # offered with the others either: with its row gone it would be.
    if row is None:
        row = Department(name=name)
        db.session.add(row)
    row.status = 'archived'
    return ('%s is not on the form of a new worker any more. Whoever is in it stays in it.' if somebody
            else '%s is not on the form of a new worker any more.') % _ldept(name), 'success'


@app.route('/settings/departments/first', methods=['GET', 'POST'])
@admin_required
def first_departments():
    """Once, right after signing up: which departments are there? What is pressed or
    written here is the list, and the six usual names are off it. "Later" leaves
    those as they are."""
    if request.method == 'POST':
        one_at_a_time()
        written = [one for one in request.form.getlist('name') + re.split(r'[,\n]', request.form.get('more') or '') if one.strip()]
        if not written:
            flash('Press at least one, or Later.', 'error')
            return redirect(url_for('first_departments'))
        for one in written[:40]:
            # Each as it is kept by then: "kitchen" is the Kitchen before it.
            add_department(as_it_is_kept(one))
        company_row().usual_departments = False
        db.session.commit()
        flash('Departments saved.', 'success')
        return redirect(home_for(current_user))
    if Department.query.first():
        # Answered already, and come back to with Back.
        return redirect(url_for('settings_departments'))
    return render_template('departments_first.html', names=('Construction', 'Security', 'Maintenance', 'Cleaning',
                                                            'Administration'))


@app.route('/settings/department/<int:entity_id>/archive', methods=['POST'])
@admin_required
def settings_department_archive(entity_id):
    return _toggle_entity_archive(Department, entity_id, 'Department')

@app.route('/settings/department/<int:entity_id>/delete', methods=['POST'])
@admin_required
def settings_department_delete(entity_id):
    return _delete_entity(Department, entity_id, 'Department')

# ============================================================
# Authorized Attendance Users (Admin)
# ============================================================

@app.route('/settings/attendance_user/save', methods=['POST'])
@admin_required
def settings_attendance_user_save():
    user_id = parse_int(request.form.get('id'), 0)
    full_name = request.form.get('full_name', '').strip()
    mobile = normalize_mobile_number(request.form.get('mobile'))
    password = request.form.get('password', '')
    site_ids = ','.join(request.form.getlist('site_ids'))
    project_ids = ','.join(request.form.getlist('project_ids'))

    if not full_name:
        flash('Full name is required for an attendance user.', 'error')
        return redirect(url_for('settings'))
    if not is_valid_mobile_number(mobile):
        flash('Please enter a valid mobile number for the attendance user.', 'error')
        return redirect(url_for('settings'))

    duplicate = User.query.filter(User.phone.in_(authguard.stored_forms(mobile)),
                                  User.id != user_id).first()
    if duplicate:
        flash('This mobile number is already registered to another account.', 'error')
        return redirect(url_for('settings'))

    if user_id:
        user = staff_login_or_404(user_id)
        if user.role != 'attendance':
            flash('Only attendance users can be edited here.', 'error')
            return redirect(url_for('settings'))
    else:
        if not password or len(password) < 6:
            flash('Password must be at least 6 characters long.', 'error')
            return redirect(url_for('settings'))
        user = User()
        user.username = generate_unique_username(full_name, f"{mobile}@attendance.local")
        user.email = f"{mobile}@attendance.local"
        user.role = 'attendance'
        user.created_by = current_user.id
        # Staff belong to the creating admin's workspace and share its data.
        user.account_id = current_user.account_id
        db.session.add(user)

    user.full_name = full_name
    user.phone = mobile
    user.assigned_site_ids = site_ids or None
    user.assigned_project_ids = project_ids or None
    if password:
        if len(password) < 6:
            flash('Password must be at least 6 characters long.', 'error')
            db.session.rollback()
            return redirect(url_for('settings'))
        user.set_password(password)

    db.session.commit()
    flash(f'Attendance user {full_name} saved. They can log in with their mobile number.', 'success')
    return redirect(url_for('settings'))

@app.route('/settings/attendance_user/<int:user_id>/toggle', methods=['POST'])
@admin_required
def settings_attendance_user_toggle(user_id):
    user = staff_login_or_404(user_id)
    if user.role != 'attendance':
        flash('Only attendance users can be managed here.', 'error')
        return redirect(url_for('settings'))
    state = asked_state(user.status or 'active', 'active', 'disabled')
    if state is None:
        flash(ALREADY_SO, 'info')
        return redirect(url_for('settings'))
    user.status = state
    if state == 'disabled':
        user.sign_out_everywhere()      # and signs in anew if he is let in again
    db.session.commit()
    flash(f'{user.full_name} is now {user.status}.', 'success')
    return redirect(url_for('settings'))

@app.route('/settings/attendance_user/<int:user_id>/may_add', methods=['POST'])
@admin_required
def settings_attendance_user_may_add(user_id):
    """May this munshi write down a new worker? Not until the owner says so."""
    user = staff_login_or_404(user_id)
    if user.role != 'attendance':
        flash('Only attendance users can be managed here.', 'error')
        return redirect(url_for('settings'))
    answer = asked_state('yes' if user.can_add_workers else 'no', 'yes', 'no')
    if answer is None:
        flash(ALREADY_SO, 'info')
        return redirect(url_for('settings'))
    user.can_add_workers = answer == 'yes'
    db.session.commit()
    flash(f'{user.full_name} can add new workers now.' if user.can_add_workers
          else f'{user.full_name} can no longer add workers.', 'success')
    return redirect(url_for('settings'))

@app.route('/settings/attendance_user/<int:user_id>/delete', methods=['POST'])
@admin_required
def settings_attendance_user_delete(user_id):
    user = staff_login_or_404(user_id)
    if user.role != 'attendance':
        flash('Only attendance users can be deleted here.', 'error')
        return redirect(url_for('settings'))
    db.session.delete(user)
    db.session.commit()
    flash('Attendance user deleted.', 'success')
    return redirect(url_for('settings'))

# ============================================================
# Transactions Module (Admin)
# ============================================================

TRANSACTION_TYPE_LABELS = {
    'advance': 'Advance Salary',
    'loan': 'Loan',
    'cash_advance': 'Cash Advance',
    'recovery': 'Recovery',
    'deduction': 'Deduction',
    'bonus': 'Bonus',
    'extra_payment': 'Extra Payment',
    'incentive': 'Incentive',
    'refreshment': 'Refreshment Allowance',
    # Wages themselves being paid, which had to be entered as an advance
    # before this existed — correct to the rupee and the wrong word on the
    # payslip a worker is handed.
    'wage_payment': 'Wages Paid',
}

PAYMENT_MODE_LABELS = {
    'cash': 'Cash',
    'upi': 'UPI',
    'bank': 'Bank Transfer',
    'cheque': 'Cheque',
}

#: A UTR is 12 or 16 characters, a cheque number 6, an NEFT reference
#: longer. Nothing is validated beyond length and shape: an employer typing
#: what the bank told them should not be argued with.
REFERENCE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9/\-]{2,59}$')


def _payment_mode_and_reference(form):
    """Read how the money moved, and what it can be matched against.

    Returns (mode, reference, errors). Both are optional: a crusher paying
    cash at the gate has neither to give, and refusing the entry over a
    missing reference would simply stop the payment being recorded at all.
    A mode the form did not offer is dropped rather than stored.
    """
    mode = (form.get('payment_mode') or '').strip().lower() or None
    reference = (form.get('reference_no') or '').strip() or None
    errors = []
    if mode and mode not in PAYMENT_MODES:
        mode = None
    if reference and not REFERENCE_RE.match(reference):
        errors.append('A reference should be 3 to 60 letters, digits, '
                      '- or / — the UTR or cheque number from the bank.')
        reference = None
    return mode, reference, errors


#: The two house rules in words, because "oldest_first" means nothing to
#: somebody choosing between them. `sheet` is the line an exported workbook
#: carries, so a printed statement says which rule produced it.
ALLOCATION_LABELS = {
    'month': {
        'name': 'Against the month it was paid in',
        'help': 'An amount handed over in October counts against October. '
                'Suits a business that settles one month at a time.',
        'sheet': 'Payments counted against the month they were made in',
    },
    'oldest_first': {
        'name': 'Against the oldest unpaid month first',
        'help': 'An amount handed over in October clears August first, then '
                'September. Suits a business that pays off arrears as cash '
                'allows.',
        'sheet': 'Payments counted against the oldest unpaid month first',
    },
}


def _dues_allocation():
    """The company's house rule for where money handed over lands.

    One row per workspace, and a workspace that has never opened the
    settings screen has no row at all — hence the default rather than a
    failure. See ledger.ALLOCATION_MODES.
    """
    setting = CompanySetting.query.first()
    mode = (setting.dues_allocation if setting else None) or 'month'
    return mode if mode in ledger.ALLOCATION_MODES else 'month'

@app.route('/transactions')
@admin_required
def transactions():
    today = today_ist()
    try:
        month = max(1, min(12, int(request.args.get('month', today.month))))
        year = max(2020, min(2099, int(request.args.get('year', today.year))))
    except (TypeError, ValueError):
        month, year = today.month, today.year
    worker_filter = parse_int(request.args.get('worker'), 0)

    _, days_in_month = _cal.monthrange(year, month)
    start_date = date(year, month, 1)
    end_date = date(year, month, days_in_month)

    query = WorkerTransaction.query.filter(
        WorkerTransaction.date >= start_date,
        WorkerTransaction.date <= end_date,
    )
    if worker_filter:
        query = query.filter(WorkerTransaction.worker_id == worker_filter)
    txns = query.order_by(WorkerTransaction.date.desc(), WorkerTransaction.id.desc()).all()

    live = [t for t in txns if t.status == 'active']
    total_earnings = sum(t.amount for t in live if t.is_earning)
    total_deductions = sum(t.amount for t in live if t.is_deduction)
    # Wages settled in the month, kept apart from advances: both are cash
    # leaving the office, and lumping them together hides how much of the
    # month's own wage bill has actually been paid.
    total_settlements = sum(t.amount for t in live if t.is_settlement)

    # And whoever has left, if there is money of his here: his entry could be
    # opened to be put right, and came up with no name in it.
    listed = {t.worker_id for t in txns} | {worker_filter}
    workers = Worker.query.filter(or_(Worker.status == 'active', Worker.id.in_(listed))).order_by(Worker.full_name).all()
    years = list(range(2024, today.year + 2))
    # Built in the interface language — i18n already holds the table
    # format_date uses, and an English month in a Hindi dropdown was
    # the last obviously untranslated thing on the payroll screen.
    months = [(i, i18n.month_name(i, _current_lang())) for i in range(1, 13)]
    # The sums above the list are of the whole month; only the list is paged.
    last_page = max(1, (len(txns) + TRANSACTIONS_PER_PAGE - 1) // TRANSACTIONS_PER_PAGE)
    page = min(max(1, parse_int(request.args.get('page'), 1)), last_page)
    shown_from = (page - 1) * TRANSACTIONS_PER_PAGE

    return render_template('transactions.html',
                           transactions=txns[shown_from:shown_from + TRANSACTIONS_PER_PAGE],
                           page=page, last_page=last_page, shown_from=shown_from + 1, total_rows=len(txns),
                           workers=workers,
                           month=month,
                           year=year,
                           years=years,
                           months=months,
                           month_name=MONTH_NAMES[month - 1],
                           worker_filter=worker_filter,
                           total_earnings=round(total_earnings, 2),
                           total_deductions=round(total_deductions, 2),
                           total_settlements=round(total_settlements, 2),
                           type_labels=TRANSACTION_TYPE_LABELS,
                           earning_types=TRANSACTION_EARNING_TYPES,
                           deduction_types=TRANSACTION_DEDUCTION_TYPES,
                           settlement_types=TRANSACTION_SETTLEMENT_TYPES,
                           payment_modes=PAYMENT_MODE_LABELS,
                           today=today)

@app.route('/transactions/save', methods=['POST'])
@admin_required
def transactions_save():
    txn_id = parse_int(request.form.get('id'), 0)
    worker_id = parse_int(request.form.get('worker_id'), 0)
    txn_type = request.form.get('txn_type', '')
    amount = parse_float(request.form.get('amount'), 0.0)
    txn_date_raw = request.form.get('date')
    description = request.form.get('description', '').strip() or None
    redirect_to = safe_redirect_target(request.form.get('redirect_to'), url_for('transactions'))

    worker = tenant_get_or_404(Worker, worker_id)
    if txn_type not in TRANSACTION_TYPE_LABELS:
        flash('Please choose a valid transaction type.', 'error')
        return redirect(redirect_to)
    if amount <= 0:
        flash('Transaction amount must be greater than zero.', 'error')
        return redirect(redirect_to)
    if amount > MAX_PAY_RATE:
        flash(TOO_MUCH, 'error')
        return redirect(redirect_to)
    txn_date = parse_date_or(txn_date_raw) if txn_date_raw else today_ist()
    if not txn_date:
        flash('Invalid date.', 'error')
        return redirect(redirect_to)
    # A year typed wrong is how money disappears. The ledger's span stops at
    # the end of the current month, so a ₹5,000 advance dated next year is
    # filtered out of the worker's account AND is in no month payroll will
    # deduct it from — while the flash below cheerfully says payroll updates
    # by itself. Attendance has refused a future date for a long time; money
    # had not, and money is the half that is harder to notice.
    if txn_date > today_ist():
        flash('That date is in the future. Record the money on the day it '
              'actually changed hands.', 'error')
        return redirect(redirect_to)

    too_early = (before_account_start(worker, txn_date)
                 # Not on a correction: that money is on the account already.
                 or (None if txn_id else already_paid_by_tick(
                     worker, txn_date, amount, txn_type)))
    if too_early:
        flash(too_early, 'error')
        return redirect(redirect_to)

    mode, reference, mode_errors = _payment_mode_and_reference(request.form)
    for problem in mode_errors:
        flash(problem, 'error')
        return redirect(redirect_to)

    txn = tenant_get_or_404(WorkerTransaction, txn_id) if txn_id else None
    question, written = before_writing(worker, txn_type, amount, txn_date, changing=txn)
    if question:
        return question
    if not txn:
        txn = WorkerTransaction()
        txn.created_by = current_user.id
        txn.created_at = _pressed_at()
        db.session.add(txn)

    txn.worker_id = worker.id
    txn.txn_type = txn_type
    txn.amount = amount
    txn.date = txn_date
    txn.description = description
    txn.payment_mode = mode
    txn.reference_no = reference
    written(txn)
    db.session.commit()

    label = TRANSACTION_TYPE_LABELS[txn_type]
    # "Payroll updates automatically" used to be said unconditionally here,
    # and it is true for every month that has not been paid out — but on a
    # settled month the figure does not move and saying otherwise is how
    # somebody records an advance, looks at payroll, and finds nothing.
    #
    # Two flashes rather than one built with `+`: tests/test_flash_messages
    # reads these calls with ast and only follows literals, so a message
    # assembled around an `or` would quietly stop being checked for a Hindi
    # translation — which is the exact bug that test was written for.
    note = _payroll_effect_note(worker, txn_date, txn_type)
    if note:
        flash(f'{label} of {money.money(amount)} saved for {worker.full_name}.', 'success')
        flash(note, 'warning')
    else:
        flash(f'{label} of {money.money(amount)} saved for {worker.full_name}. '
              f'Payroll updates automatically.', 'success')
    return redirect(redirect_to)

@app.route('/transactions/<int:txn_id>/cancel', methods=['POST'])
@admin_required
def transactions_cancel(txn_id):
    txn = tenant_get_or_404(WorkerTransaction, txn_id)
    asked = asked_state(txn.status or 'active', 'active', 'cancelled')
    if asked is None:
        flash(ALREADY_SO, 'info')
        return redirect(safe_redirect_target(request.form.get('redirect_to'), url_for('transactions')))
    txn.status = asked
    db.session.commit()
    state = 'cancelled' if txn.status == 'cancelled' else 'restored'
    note = _payroll_effect_note(txn.worker, txn.date) if txn.worker else None
    if note:
        flash(f'Transaction {state}.', 'success')
        flash(note, 'warning')
    else:
        flash(f'Transaction {state}. Payroll updates automatically.', 'success')
    return redirect(safe_redirect_target(request.form.get('redirect_to'), url_for('transactions')))

def _ack_describer():
    """A function naming who confirmed a payment, for a batch of rows.

    Two different claims share one column and they are worth very different
    amounts. A worker confirming on their own login is the worker's word. An
    administrator ticking "handed over in person" is the employer's word
    twice, which is still worth recording — most labourers on a crusher have
    no login — but must never be shown as though the worker had agreed.
    One query for the batch rather than one per row.
    """
    def describe(txn):
        if not txn.acknowledged_at:
            return None
        user = User.query.get(txn.acknowledged_by) if txn.acknowledged_by else None
        if user and user.worker_id == txn.worker_id:
            return {'by_worker': True, 'name': user.full_name or user.username}
        return {'by_worker': False,
                'name': (user.full_name or user.username) if user else None}
    return describe


def may_acknowledge(user, txn):
    """Who may confirm that this money was received.

    The worker themselves, which is the whole point of the column, or
    somebody who could have recorded the payment in the first place — they
    are standing at the gate with the worker in front of them, and the
    statement they are making is marked as theirs, not the worker's.
    """
    if not txn:
        return False
    if user.is_worker and user.worker_id and user.worker_id == txn.worker_id:
        return True
    return may_record_transaction_for(user, txn.worker)


@app.route('/transactions/<int:txn_id>/acknowledge', methods=['POST'])
@login_required
def transactions_acknowledge(txn_id):
    """Record that the money reached the worker.

    Only forward: an acknowledgement that can be withdrawn by whoever wrote
    the row is not an acknowledgement. A payment entered in error is
    cancelled, which is administrative and leaves the row visible.
    """
    txn = tenant_get_or_404(WorkerTransaction, txn_id)
    if not may_acknowledge(current_user, txn):
        flash('Please ask the owner to make changes.', 'restricted')
        return redirect(safe_redirect_target(
            request.form.get('redirect_to'), url_for('dashboard')))

    target = safe_redirect_target(
        request.form.get('redirect_to'),
        url_for('worker_account', worker_id=txn.worker_id))

    if txn.status == 'cancelled':
        flash('That entry was cancelled, so there is nothing to confirm.',
              'error')
        return redirect(target)
    if txn.acknowledged_at:
        flash('That payment was already confirmed.', 'info')
        return redirect(target)

    txn.acknowledged_at = now_ist()
    txn.acknowledged_by = current_user.id
    db.session.commit()

    own = current_user.worker_id == txn.worker_id
    flash('Receipt confirmed.' if own
          else f'Marked as handed over to {txn.worker.full_name} in person.',
          'success')
    return redirect(target)


@app.route('/transactions/<int:txn_id>/delete', methods=['POST'])
@admin_required
def transactions_delete(txn_id):
    txn = tenant_get_or_404(WorkerTransaction, txn_id)
    db.session.delete(txn)
    db.session.commit()
    flash('Transaction deleted permanently.', 'success')
    return redirect(safe_redirect_target(request.form.get('redirect_to'), url_for('transactions')))

# ============================================================
# Worker Modification, Promotion & Leave Adjustment (Admin)
# ============================================================

@app.route('/payroll/old-rates')
@admin_required
def old_rates():
    """Rates that were changed before the days were kept apart: what each
    account says now, and what it says with the old rate on the old days."""
    rows = []
    for worker, kept, shown in rates_changed_before():
        now = worker_ledger(worker)['outstanding']
        terms.suppose(worker, kept)      # ahead of what is kept already
        rows.append({'worker': worker, 'shown': shown, 'now': now,
                     'then': worker_ledger(worker)['outstanding']})
        terms.forget()
    return render_template('old_rates.html', rows=rows)


def _rate_checked(worker, said):
    """The owner has answered: he is not asked about these again."""
    db.session.add(WorkerModification(
        worker_id=worker.id, mod_type='other', field_name=RATE_SEEN, description=said,
        effective_date=today_ist(), created_by=current_user.id))


@app.route('/worker/<int:worker_id>/old-rate', methods=['POST'])
@admin_required
def old_rate_answer(worker_id):
    worker = tenant_get_or_404(Worker, worker_id)
    found = next((x for x in rates_changed_before() if x[0].id == worker.id), None)
    if not found:
        flash('This has been answered already.', 'info')
    elif request.form.get('answer') == 'old':
        terms.keep(worker, found[1], by=current_user.id)
        _rate_checked(worker, 'The old days are paid at the old rate')
        db.session.commit()
        flash(f'{worker.full_name}: the old rate is on the old days again. Still owed: '
              f'{money.money(worker_ledger(worker)["outstanding"])}.', 'success')
    else:
        _rate_checked(worker, 'The rate now is right for the days before it too')
        db.session.commit()
        flash(f'{worker.full_name}: nothing was changed.', 'success')
    return redirect(url_for('old_rates') if rates_changed_before() else url_for('notifications'))


#: Each costs the whole account of a worker, twice over. The rest come up as
#: these are answered.
HALF_DAYS_SHOWN = 20


@app.route('/payroll/half-days')
@admin_required
def half_days():
    """Half a day that stayed at half of an old rate: what is owed now, and what
    is owed with it put right."""
    left, rows = half_days_left(), []
    for worker, older in left[:HALF_DAYS_SHOWN]:
        plan = half_day_plan(worker, older)
        now = worker_ledger(worker)['outstanding']
        terms.suppose(worker, [(until or date.max, held) for _, until, held, _ in plan.spells], instead=True)
        rows.append({'worker': worker, 'plan': plan, 'now': now, 'then': worker_ledger(worker)['outstanding']})
        terms.forget()
    return render_template('half_days.html', rows=rows, more=len(left) - len(rows))


@app.route('/worker/<int:worker_id>/half-day-rate', methods=['POST'])
@admin_required
def half_day_answer(worker_id):
    worker = tenant_get_or_404(Worker, worker_id)
    one_at_a_time()
    db.session.refresh(worker)
    older = next((rates for w, rates in half_days_left() if w.id == worker.id), None)
    plan = older and half_day_plan(worker, older)
    answer = request.form.get('answer')
    if not plan:
        flash('This has been answered already.', 'info')
    elif request.form.get('shown') != plan.mark or answer not in ('half', 'keep'):
        flash('The rate was changed meanwhile. Look again.', 'warning')
    elif answer == 'half':
        terms.mend(worker, plan.spells, by=current_user.id)
        for day, half in plan.halves:
            _half_day_written(worker, plan.half, half, day)
        worker.updated_at = now_ist()
        db.session.commit()
        flash(f'{worker.full_name}: half a day is half of the rate from {plan.begins.strftime("%d %b %Y")}: {plan.right}. '
              f'Still owed: {money.money(worker_ledger(worker)["outstanding"])}.', 'success')
    else:
        db.session.add(WorkerModification(
            worker_id=worker.id, mod_type='other', field_name=HALF_SEEN, new_value=str(plan.half),
            description=f'Half a day stays {money.money(plan.half)}', effective_date=today_ist(), created_by=current_user.id))
        db.session.commit()
        flash(f'{worker.full_name}: half a day stays {money.money(plan.half)}.', 'success')
    return redirect(url_for('half_days') if half_days_left() else url_for('notifications'))


@app.route('/payroll/late-jobs')
@admin_required
def late_jobs_page():
    """Jobs whose delay penalty has no limit: what is owed now, and what is owed with one."""
    return render_template('late_jobs.html', mark=_mark_of, price_of=terms.latest_contract,
                           rows=[(job, _if_it_stops(job, people)) for job, people in late_jobs()])


def _if_it_stops(job, people):
    return _owed_under({job.id: True}, _penalty_answer, people)


def _mark_of(changes):
    """What was on the screen when it was answered."""
    return '|'.join('%d:%.2f:%.2f' % (worker.id, now, then) for worker, now, then in changes)


@app.route('/settings/project/<int:project_id>/penalty', methods=['POST'])
@admin_required
def late_job_answer(project_id):
    job = tenant_get_or_404(Project, project_id)
    changes = next((_if_it_stops(job, people) for late, people in late_jobs() if late.id == job.id), None)
    stops = {'stop': True, 'keep': False}.get(request.form.get('answer'))
    if changes is None:
        flash('This has been answered already.', 'info')
    elif request.form.get('shown') != _mark_of(changes) or stops is None:
        flash('The sums have changed meanwhile. Look again.', 'warning')
    else:
        job.penalty_stops = stops
        if stops and job.status != 'active':
            job.closed_on = job.closed_on or today_ist()
        for worker, _now, _then in changes:
            db.session.add(WorkerModification(
                worker_id=worker.id, mod_type='other', field_name=PENALTY_SAID, new_value=job.name,
                description=PENALTY_STOPS if stops else PENALTY_STAYS, effective_date=today_ist(), created_by=current_user.id))
        db.session.commit()
        flash(f'{job.name}: The penalty is for the days it is late, up to the price of the job.' if stops
              else f'{job.name}: The penalty stays as it was.', 'success')
    return redirect(url_for('late_jobs_page') if late_jobs() else url_for('notifications'))


#: How the answer is written on the record of each worker it is about.
PENALTY_SAID = 'Project Delay Penalty'
PENALTY_STOPS = 'The penalty is for the days it is late, up to the price of the job.'
PENALTY_STAYS = 'The penalty stays as it was.'


@app.route('/worker/<int:worker_id>/modify', methods=['POST'])
@admin_required
def worker_modify(worker_id):
    worker = tenant_get_or_404(Worker, worker_id)
    mod_type = request.form.get('mod_type', 'other')
    description = request.form.get('description', '').strip() or None
    effective_raw = request.form.get('effective_date')
    effective_date = parse_date_or(effective_raw) if effective_raw else today_ist()
    if not effective_date:
        flash('Invalid date.', 'error')
        return redirect(url_for('worker_profile', worker_id=worker.id))

    # One effective-date box serves this whole form, with no max on it, and
    # the dropdown beside it offers Salary change next to Bonus. A date
    # ahead is fine for a designation, a leave credit or a rate.
    #
    # Money (bonus, incentive, refreshment, extra payment) is written as a
    # transaction dated then, and a statement runs only to the end of the
    # current month. Measured, a Rs 5,000 bonus dated 15 February from a
    # 7 December screen: saved, and then invisible -- account earned
    # unchanged at Rs 46,000, this month's payroll unchanged at Rs 23,000.
    # The same bonus dated today moves both (Rs 51,000 and Rs 28,000), so
    # the date is what breaks it, not the bonus. Third route family with
    # this hole; the sentence is the one the other three already use, so
    # the Hindi already written covers it.
    #
    # A rate change begins on the day written here (terms.py). Until December
    # 2026 the day went into the log and was ignored, and the new rate was paid
    # for every open month.
    _money_mods = ('bonus', 'incentive', 'refreshment', 'extra_payment')
    _changes_rate = (mod_type == 'salary_change'
                     or (mod_type == 'promotion'
                         and parse_float(request.form.get('new_salary'), 0.0) > 0))
    if effective_date > today_ist():
        if mod_type in _money_mods:
            flash('That date is in the future. Record the money on the day '
                  'it actually changed hands.', 'error')
            return redirect(url_for('worker_profile', worker_id=worker.id))

    paid_by = terms.of(worker)
    if _changes_rate:
        # No day written: from today, and a first rate from the first day.
        effective_date, wrong = terms_begin(
            worker, 'date' if effective_raw or not terms.never_priced(worker) else 'start', effective_date)
        if wrong:
            flash(wrong, 'error')
            return redirect(url_for('worker_profile', worker_id=worker.id))

    if mod_type == 'promotion':
        new_position = clean_text(request.form.get('new_position'), 'position')
        new_salary, problem = clean_rate(request.form.get('new_salary'))
        if problem:
            flash(problem, 'error')
            return redirect(url_for('worker_profile', worker_id=worker.id))
        old_position = worker.position
        changes = []
        if new_position and new_position != worker.position:
            worker.position = new_position
            changes.append(f'Designation: {old_position} → {new_position}')
            db.session.add(WorkerModification(
                worker_id=worker.id, mod_type='promotion', field_name='Designation',
                old_value=old_position, new_value=new_position,
                description=description or 'Promotion',
                effective_date=effective_date, created_by=current_user.id,
            ))
        if new_salary > 0:
            field_map = {
                'daily': 'daily_rate', 'monthly': 'monthly_salary',
                'hourly': 'hourly_rate', 'project': 'project_rate',
            }
            field = field_map.get(worker.pay_type, 'monthly_salary')
            old_salary = getattr(worker, field)
            setattr(worker, field, new_salary)
            keep_half_day_in_step(worker, old_salary)
            change_terms(worker, paid_by, effective_date)
            changes.append(f'Salary: {money.money(old_salary)} → {money.money(new_salary)}')
            db.session.add(WorkerModification(
                worker_id=worker.id, mod_type='salary_change', field_name=field.replace('_', ' ').title(),
                old_value=str(old_salary) if old_salary is not None else None,
                new_value=str(new_salary),
                description=description or 'Salary revision with promotion',
                effective_date=effective_date, created_by=current_user.id,
            ))
        if not changes:
            flash('Nothing to update — enter a new designation and/or salary.', 'warning')
            return redirect(url_for('worker_profile', worker_id=worker.id))
        worker.updated_at = now_ist()
        db.session.commit()
        flash(f'Promotion recorded for {worker.full_name}: ' + '; '.join(changes), 'success')

    elif mod_type == 'salary_change':
        new_salary, problem = clean_rate(request.form.get('new_salary'))
        if problem:
            flash(problem, 'error')
            return redirect(url_for('worker_profile', worker_id=worker.id))
        if new_salary <= 0:
            flash('Please enter the new salary amount.', 'error')
            return redirect(url_for('worker_profile', worker_id=worker.id))
        field_map = {
            'daily': 'daily_rate', 'monthly': 'monthly_salary',
            'hourly': 'hourly_rate', 'project': 'project_rate',
        }
        field = field_map.get(worker.pay_type, 'monthly_salary')
        old_salary = getattr(worker, field)
        setattr(worker, field, new_salary)
        keep_half_day_in_step(worker, old_salary)
        change_terms(worker, paid_by, effective_date)
        worker.updated_at = now_ist()
        db.session.add(WorkerModification(
            worker_id=worker.id, mod_type='salary_change', field_name=field.replace('_', ' ').title(),
            old_value=str(old_salary) if old_salary is not None else None,
            new_value=str(new_salary),
            description=description or 'Salary increment',
            effective_date=effective_date, created_by=current_user.id,
        ))
        db.session.commit()
        flash(f'Salary updated for {worker.full_name}. Payroll recalculates automatically.', 'success')
        if effective_date > (worker.pay_start or effective_date):
            flash(f'The new rate or shift counts from {effective_date.strftime("%d %b %Y")}. '
                  f'The days before it stay as they were.', 'info')

    elif mod_type in ('bonus', 'incentive', 'refreshment', 'extra_payment'):
        amount = parse_float(request.form.get('amount'), 0.0)
        if amount <= 0:
            flash('Please enter the payment amount.', 'error')
            return redirect(url_for('worker_profile', worker_id=worker.id))
        if amount > MAX_PAY_RATE:
            flash(TOO_MUCH, 'error')
            return redirect(url_for('worker_profile', worker_id=worker.id))
        too_early = before_account_start(worker, effective_date)
        if too_early:
            flash(too_early, 'error')
            return redirect(url_for('worker_profile', worker_id=worker.id))
        question, written = before_writing(worker, mod_type, amount, effective_date)
        if question:
            return question
        txn = WorkerTransaction(
            worker_id=worker.id, txn_type=mod_type, amount=amount,
            date=effective_date, description=description,
            created_by=current_user.id,
        )
        db.session.add(txn)
        written(txn)
        db.session.add(WorkerModification(
            worker_id=worker.id, mod_type=mod_type, field_name='Payment',
            new_value=f'₹{amount:,.2f}',
            description=description or TRANSACTION_TYPE_LABELS.get(mod_type, mod_type).title(),
            effective_date=effective_date, created_by=current_user.id,
        ))
        db.session.commit()
        flash(f'{TRANSACTION_TYPE_LABELS.get(mod_type, mod_type).title()} of {money.money(amount)} added for {worker.full_name}.', 'success')

    elif mod_type == 'leave_grant':
        days = min(max(parse_float(request.form.get('days'), 0.0), -366.0), 366.0)
        if days == 0:
            flash('Please enter the number of leave days to credit or debit.', 'error')
            return redirect(url_for('worker_profile', worker_id=worker.id))
        db.session.add(LeaveAdjustment(
            worker_id=worker.id, days=days,
            reason=description or 'Manual leave adjustment',
            effective_date=effective_date,
            created_by=current_user.id,
        ))
        db.session.add(WorkerModification(
            worker_id=worker.id, mod_type='leave_grant', field_name='Leave Balance',
            new_value=f'{days:+g} day(s)',
            description=description or 'Manual leave balance adjustment',
            effective_date=effective_date, created_by=current_user.id,
        ))
        db.session.commit()
        flash(f'Leave balance adjusted by {days:+g} day(s) for {worker.full_name}.', 'success')

    else:
        db.session.add(WorkerModification(
            worker_id=worker.id, mod_type='other', field_name=None,
            description=description or 'Record note',
            effective_date=effective_date, created_by=current_user.id,
        ))
        db.session.commit()
        flash('Modification note recorded.', 'success')

    return redirect(url_for('worker_profile', worker_id=worker.id))

# ============================================================
# Project / Site Assignment (Admin)
# ============================================================

@app.route('/worker/<int:worker_id>/assign', methods=['POST'])
@admin_required
def worker_assign(worker_id):
    worker = tenant_get_or_404(Worker, worker_id)
    project_id = one_of_mine(Project, request.form.get('project_id'))
    site_id = one_of_mine(Site, request.form.get('site_id'))
    task_id = one_of_mine(WorkTask, request.form.get('task_id'))
    notes = request.form.get('notes', '').strip() or None
    start_raw = request.form.get('start_date')
    start_date = parse_date_or(start_raw) if start_raw else today_ist()
    if not start_date:
        flash('Invalid date.', 'error')
        return redirect(safe_redirect_target(request.form.get('redirect_to'),
                                             url_for('worker_profile', worker_id=worker.id)))

    if not project_id and not site_id:
        flash('Choose a project and/or a site for the assignment.', 'error')
        return redirect(safe_redirect_target(request.form.get('redirect_to'),
                                             url_for('worker_profile', worker_id=worker.id)))

    # Close the previous active assignment as a transfer. Assignment ranges are
    # inclusive, so the old assignment ends the day before the new one starts —
    # otherwise both count as active on the transfer day in closures/payroll.
    previous = worker.current_assignment
    if previous:
        previous.status = 'transferred'
        if not previous.end_date:
            handover = start_date - timedelta(days=1)
            previous.end_date = max(handover, previous.start_date)

    assignment = ProjectAssignment(
        worker_id=worker.id,
        project_id=project_id,
        site_id=site_id,
        task_id=task_id,
        start_date=start_date,
        notes=notes,
        created_by=current_user.id,
    )
    db.session.add(assignment)

    target = []
    if project_id:
        project = tenant_get(Project, project_id)
        if project:
            target.append(f'project {project.name}')
    if site_id:
        site = tenant_get(Site, site_id)
        if site:
            target.append(f'site {site.name}')
    db.session.add(WorkerModification(
        worker_id=worker.id, mod_type='assignment', field_name='Assignment',
        old_value=None, new_value=' / '.join(target) or None,
        description=notes or ('Assigned to ' + ' and '.join(target) if target else 'Assignment'),
        effective_date=start_date, created_by=current_user.id,
    ))
    db.session.commit()
    flash(f'{worker.full_name} assigned to ' + ' and '.join(target) + '.', 'success')
    return redirect(safe_redirect_target(request.form.get('redirect_to'),
                                         url_for('worker_profile', worker_id=worker.id)))

@app.route('/assignments')
@admin_required
def assignments():
    """Dedicated screen to assign, transfer and manage workers across
    sites/projects/tasks without opening each profile individually."""
    site_filter = parse_int(request.args.get('site'), 0)
    project_filter = parse_int(request.args.get('project'), 0)
    search = (request.args.get('search') or '').strip().lower()
    show = request.args.get('show', 'all')  # all | assigned | unassigned

    workers = roster_query().all()
    rows = []
    # Counted over everything the site, project and search filters allow, and
    # before the assigned/unassigned filter — these numbers sit on the chips
    # that apply that filter, so counting after it made each chip report the
    # answer you would get by pressing the other one. Filtering to Assigned
    # showed "Unassigned 0".
    counts = {'all': 0, 'assigned': 0, 'unassigned': 0}
    for worker in workers:
        assignment = worker.current_assignment
        if site_filter and (not assignment or assignment.site_id != site_filter):
            continue
        if project_filter and (not assignment or assignment.project_id != project_filter):
            continue
        if search and search not in worker.full_name.lower() and search not in worker.worker_id.lower():
            continue
        counts['all'] += 1
        counts['assigned' if assignment else 'unassigned'] += 1
        if show == 'assigned' and not assignment:
            continue
        if show == 'unassigned' and assignment:
            continue
        rows.append({'worker': worker, 'assignment': assignment})

    sites = Site.query.order_by(Site.name).all()
    projects = Project.query.order_by(Project.name).all()
    tasks = WorkTask.query.order_by(WorkTask.name).all()
    return render_template('assignments.html', rows=rows, sites=sites,
                           projects=projects, tasks=tasks,
                           site_filter=site_filter, project_filter=project_filter,
                           search=request.args.get('search', ''), show=show,
                           counts=counts, today=today_ist())

@app.route('/worker/<int:worker_id>/assignment/<int:assignment_id>/end', methods=['POST'])
@admin_required
def worker_assignment_end(worker_id, assignment_id):
    assignment = tenant_get_or_404(ProjectAssignment, assignment_id)
    if assignment.worker_id != worker_id:
        flash('Assignment does not belong to this worker.', 'error')
        return redirect(url_for('worker_profile', worker_id=worker_id))
    assignment.status = 'completed'
    assignment.end_date = today_ist()
    db.session.commit()
    flash('Assignment marked as completed.', 'success')
    return redirect(safe_redirect_target(request.form.get('redirect_to'),
                                         url_for('worker_profile', worker_id=worker_id)))

# ============================================================
# Attendance time adjustment (Admin only)
# ============================================================

@app.route('/attendance/<int:record_id>/adjust', methods=['POST'])
@admin_required
def attendance_adjust(record_id):
    record = tenant_get_or_404(AttendanceRecord, record_id)
    worker = tenant_get_or_404(Worker, record.worker_id)
    was_half = record.is_half_day and (record.check_in_time, record.check_out_time)
    if was_half:
        record.leave_type = None

    status = request.form.get('status', record.status)
    if status in ('present', 'absent', 'late', 'leave'):
        record.status = status

    def _parse_time_field(name):
        raw = (request.form.get(name) or '').strip()
        if not raw:
            return None
        try:
            parsed = datetime.strptime(raw, '%H:%M').time()
        except ValueError:
            return None
        return datetime.combine(record.date, parsed)

    if record.status in ('present', 'late'):
        check_in = _parse_time_field('check_in_time')
        check_out = _parse_time_field('check_out_time')
        record.check_in_time = check_in
        record.check_out_time = check_out
        if check_in and check_out and check_out <= check_in:
            # Overnight shift — checkout lands on the next day
            record.check_out_time = check_out + timedelta(days=1)
        problem = too_long(record.check_in_time, record.check_out_time)
        if problem:
            db.session.rollback()
            flash(problem, 'error')
            return redirect(safe_redirect_target(request.form.get('redirect_to'), url_for('attendance', date=record.date.isoformat())))
        # Saved with the same hours, say to add a note, it is still half a
        # day. With other hours, the hours speak.
        if was_half and [t and t.strftime('%H:%M') for t in was_half] == [
                t and t.strftime('%H:%M') for t in (record.check_in_time, record.check_out_time)]:
            record.leave_type = AttendanceRecord.HALF
        if record.status == 'present' and check_in and is_late_check_in(worker, record.date, check_in):
            record.status = 'late'
        record.late_minutes = calculate_late_minutes_for_record(worker, record)
        record.overtime_minutes = (
            calculate_overtime_minutes_for_record(worker, record)
            if record.check_out_time else 0
        )
    else:
        record.check_in_time = None
        record.check_out_time = None
        record.overtime_minutes = 0
        record.late_minutes = 0
        record.leave_type = leave_kind(request.form.get('leave_type')) or record.leave_type

    record.notes = request.form.get('notes', '').strip() or record.notes
    record.marked_by = current_user.id
    db.session.commit()
    flash(f'Attendance adjusted for {worker.full_name}.', 'success')
    return redirect(safe_redirect_target(request.form.get('redirect_to'), url_for('attendance', date=record.date.isoformat())))

# ============================================================
# Service worker (served from root so its scope covers the whole app)
# ============================================================

#: More workers than this are not all put on a phone ahead of time.
PHONE_WORKERS = 400


@app.route('/api/phone/pages')
@login_required
def phone_pages():
    """The screens the owner's phone keeps, each with a stamp of what is in it
    (static/js/wholeapp.js). A stamp that is the same is a screen that need not
    be fetched. A change it cannot see, to a day long ago, comes when the
    screen is opened, as it always has."""
    if not current_user.is_admin:
        return '', 204
    today = today_ist()

    def stamp(*parts):
        return hashlib.md5(repr(parts).encode(), usedforsecurity=False).hexdigest()[:12]

    def rows(model, *more):
        return [tuple(row) for row in db.session.execute(
            db.select(*[c for c in model.__table__.columns if c.name not in ('logo', 'qr_code', 'shift_applied')])
            .where(model.__table__.c.account_id == current_user.account_id, *more).order_by(model.__table__.c.id)).all()]

    # What every worker's figures hang on.
    shared = stamp(GIT_COMMIT, _current_lang(), today.replace(day=1), current_user.full_name,
                   *[rows(t) for t in (CompanySetting, ClosureDay, SalaryPolicy, StatutoryDeduction, MinimumWage,
                                       Department, Site, Project, WorkTask)])
    his = {}
    for model in (WorkerTransaction, PayrollRecord, WorkerTerms, WorkerModification, LeaveAdjustment, ProjectAssignment):
        at = [c.name for c in model.__table__.columns if c.name not in ('logo', 'qr_code', 'shift_applied')].index('worker_id')
        for row in rows(model):
            his.setdefault(row[at], []).append(row)
    # Every day of the last three months, and the rest by its sums.
    since, day = today - timedelta(days=92), AttendanceRecord.__table__.c
    at = [c.name for c in AttendanceRecord.__table__.columns].index('worker_id')
    for row in rows(AttendanceRecord, day.date >= since):
        his.setdefault(row[at], []).append(row)
    for row in db.session.execute(
            db.select(day.worker_id, day.status, func.count(), func.max(day.id), func.sum(day.overtime_minutes))
            .where(day.account_id == current_user.account_id, day.date < since)
            .group_by(day.worker_id, day.status).order_by(day.worker_id, day.status)).all():
        his.setdefault(row[0], []).append(tuple(row))

    workers = Worker.query.order_by(Worker.status, Worker.full_name).all()
    # A job that is late costs more with every day.
    own = {w.id: stamp(shared, [getattr(w, c.name) for c in Worker.__table__.columns if c.name != 'qr_code'],
                       w.pay_type == 'project' and today, his.get(w.id)) for w in workers}
    whole = stamp(shared, today, sorted(own.items()),
                  db.session.query(func.count(Notification.id), func.max(Notification.id)).one()[:],
                  Notification.query.filter_by(is_read=False).count())
    if request.args.get('have') == whole:
        return '', 204

    here = [w for w in workers if w.status == 'active']
    main = [url_for(name) for name in (
        'dashboard', 'attendance', 'workers', 'scan', 'payroll', 'dues', 'transactions', 'assignments', 'settings',
        'notifications', 'closures', 'profile', 'settings_shift', 'settings_absence', 'settings_round',
        'settings_late_fine', 'settings_departments', 'reminders_page', 'add_worker')]
    main += [url_for('attendance', start=n) for n in range(ATTENDANCE_PER_PAGE, len(here), ATTENDANCE_PER_PAGE)]
    main += [url_for('payroll', page=n, month=today.month, year=today.year)
             for n in range(2, (len(here) - 1) // PAYROLL_PER_PAGE + 2)]
    main += [url_for('workers', page=n, search='', department='') for n in range(2, (len(here) - 1) // WORKERS_PER_PAGE + 2)]
    money_rows = WorkerTransaction.query.filter(
        WorkerTransaction.date >= today.replace(day=1), WorkerTransaction.date <= today.replace(
            day=_cal.monthrange(today.year, today.month)[1])).count()
    main += [url_for('transactions', page=n, month=today.month, year=today.year)
             for n in range(2, (money_rows - 1) // TRANSACTIONS_PER_PAGE + 2)]
    pages = [(address, whole) for address in main]
    for worker in workers[:PHONE_WORKERS]:
        pages += [(address, own[worker.id]) for address in (
            url_for('worker_profile', worker_id=worker.id), url_for('worker_account', worker_id=worker.id),
            url_for('worker_attendance', worker_id=worker.id),
            url_for('payroll_slip', worker_id=worker.id, month=today.month, year=today.year))]
    return jsonify({'stamp': whole, 'pages': pages,
                    'photos': [w.profile_image for w in workers if (w.profile_image or '').startswith(('http', '/'))]})


@app.route('/sw.js')
def service_worker():
    """Serve the service worker from the site root.

    A service worker can only control pages at or below the path it is served
    from. When it was served from /static/sw.js its scope was /static/, so it
    never intercepted navigations to /dashboard, /workers, etc. — the page
    cache did nothing and every screen hit the network. Serving it here with
    Service-Worker-Allowed: / lets it control the entire origin, so cached
    pages open instantly and offline works for real screens."""
    response = make_response(app.send_static_file('sw.js'))
    response.headers['Content-Type'] = 'application/javascript'
    response.headers['Service-Worker-Allowed'] = '/'
    # The worker fetches the photos of the workers, and is held to the policy
    # this file came with. The one of the screens allows it nothing but this
    # app, so every photo in the bucket was refused and showed as a blank. The
    # one bucket, and here only: no page may send anything there.
    bucket = urlparse(storage.SUPABASE_URL or '')
    photos = ' %s://%s' % (bucket.scheme, bucket.netloc) if bucket.netloc else ''
    response.headers['Content-Security-Policy'] = "default-src 'self'; connect-src 'self'" + photos
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    return response

# ============================================================
# QR Scanner & Manual Worker ID attendance
# ============================================================

def _fmt_clock(value):
    """12-hour display time without a leading zero (e.g. 8:58 AM)."""
    return value.strftime('%I:%M %p').lstrip('0') if value else None


def _attendance_state(record):
    """Today's attendance for one worker, as the scanner UI consumes it."""
    return {
        'status': record.status if record else None,
        'check_in': _fmt_clock(record.check_in_time) if record else None,
        'check_out': _fmt_clock(record.check_out_time) if record else None,
        'overtime_minutes': (record.overtime_minutes or 0) if record else 0,
        'late_minutes': (record.late_minutes or 0) if record else 0,
        'can_check_in': not record or not record.check_in_time,
        'can_check_out': bool(record and record.check_in_time and not record.check_out_time
                              and record.status in ('present', 'late')),
        'shift_open': bool(record and record.check_in_time and not record.check_out_time),
    }


def attendance_row_meta(worker, record):
    """The single muted line under a worker's name on the entry panel.

    Examples:
        CO001 · 8:58 AM · shift open
        CO002 · 9:04 AM → 6:12 PM · +52m
        CO005 · not marked
    """
    # Built here rather than in the template, so each word has to be
    # translated on the way out: this line sits under every worker's name
    # on the screen a mukadam uses most, and "not marked" in the middle of
    # Hindi is the first thing he sees when he opens the app.
    lang = _current_lang()

    def word(text):
        return i18n.translate(text, lang)

    parts = [worker.worker_id]
    if not record:
        parts.append(word('not marked'))
        return ' · '.join(parts)

    if record.check_in_time:
        clock = _fmt_clock(record.check_in_time)
        if record.check_out_time:
            clock += ' → ' + _fmt_clock(record.check_out_time)
        parts.append(clock)
        if record.is_half_day:
            parts.append(word('Half Day'))
        if record.late_minutes and record.late_minutes > 0:
            parts.append(word('%(count)sm late')
                         % {'count': record.late_minutes})
        if record.check_out_time:
            if record.overtime_minutes and record.overtime_minutes > 0:
                parts.append(f'+{record.overtime_minutes}m')
        else:
            parts.append(word('shift open'))
    else:
        # absent / leave carry no clock times
        parts.append(word(record.status))
    return ' · '.join(parts)


def _day_marks(records, worker_ids):
    """{worker: 'present+'} for the phone: his status, and + while his shift
    is open. '' for somebody nobody has marked. See waiting.js."""
    marks = dict.fromkeys(worker_ids, '')
    for record in records:
        if record.worker_id in marks:
            marks[record.worker_id] = record.status + ('+' if _shift_is_open(record) else '')
    return marks


def _scan_stats(on_date, marks=None):
    """Live counters for the scanner header, over the workers this user may see.

    'open' is the count of shifts checked in but not yet checked out. Workers
    nobody has marked are 'unmarked', as on Home. They were added to the
    absent: fourteen absent here, before anybody was marked, and none there.
    """
    # Same worker set as the day panel and bulk actions, so site/project
    # scoping and the join-date rule apply to the counters as well.
    workers = _visible_active_workers(on_date)
    worker_ids = [w.id for w in workers]

    records = []
    if worker_ids:
        records = AttendanceRecord.query.filter(
            AttendanceRecord.date == on_date,
            AttendanceRecord.worker_id.in_(worker_ids),
        ).all()

    if marks is not None:
        marks.update(_day_marks(records, worker_ids))
    counts = {}
    open_shifts = 0
    for record in records:
        counts[record.status] = counts.get(record.status, 0) + 1
        if record.check_in_time and not record.check_out_time:
            open_shifts += 1

    return {
        'present': counts.get('present', 0),
        'late': counts.get('late', 0),
        'absent': counts.get('absent', 0),
        'leave': counts.get('leave', 0),
        'unmarked': _waiting_for_a_mark(workers, {r.worker_id for r in records}, on_date),
        'open': open_shifts,
    }


@app.route('/scan')
@login_required
def scan():
    today = today_ist()
    marks = {}
    # The payment picker's options. Grouped the way the transactions screen
    # groups them, because "Advance" taking money off a wage and "Bonus"
    # adding to it are opposite acts that read alike in a flat list.
    return render_template(
        'scan.html', today=today, stats=_scan_stats(today, marks), day_marks=marks,
        deduction_types=TRANSACTION_DEDUCTION_TYPES,
        earning_types=TRANSACTION_EARNING_TYPES,
        settlement_types=TRANSACTION_SETTLEMENT_TYPES,
        payment_modes=PAYMENT_MODE_LABELS,
        type_labels=TRANSACTION_TYPE_LABELS)

@app.route('/api/worker_lookup')
@login_required
def api_worker_lookup():
    """Resolve a QR payload or manually typed worker ID to a worker."""
    code = (request.args.get('code') or '').strip()
    if code.upper().startswith('SMARTWORKER:'):
        code = code.split(':', 1)[1].strip()
    if not code:
        return jsonify({'success': False, 'message': 'Enter or scan a worker ID.'}), 400

    worker = Worker.query.filter(func.upper(Worker.worker_id) == code.upper()).first()
    # The day he is being marked for: the list can be open on another one.
    today = min(parse_date_or(request.args.get('date')) or today_ist(), today_ist())

    # Scoped attendance users get one generic failure for missing, inactive and
    # out-of-scope workers so the endpoint doesn't confirm which IDs exist.
    if not current_user.is_admin:
        if (not worker or worker.status != 'active'
                or not worker_visible_to_user(worker, current_user, on_date=today)):
            return jsonify({
                'success': False,
                'message': 'No matching worker on your site. Check the ID or ask the owner.',
            }), 404
    else:
        if not worker:
            return jsonify({'success': False, 'message': f'No worker found for ID {code}.'}), 404
        if worker.status != 'active':
            return jsonify({'success': False, 'message': f'{worker.full_name} is inactive.'}), 403
    record = AttendanceRecord.query.filter_by(worker_id=worker.id, date=today).first()
    night = last_night(worker) if today == today_ist() and not _at_work(record) else None
    assignment = worker.current_assignment
    closure = closure_for_worker_on_date(worker, today)

    return jsonify({
        'success': True,
        'worker': {
            'id': worker.id,
            'worker_id': worker.worker_id,
            'name': worker.full_name,
            'position': worker.position,
            'department': _ldept(worker.department),
            'photo': worker.profile_image,
            'profile_url': url_for('worker_profile', worker_id=worker.id),
            'site': assignment.site.name if assignment and assignment.site else None,
            'project': assignment.project.name if assignment and assignment.project else None,
            # Whether to offer the payment section at all. Checked per worker,
            # not per user: a mukadam may book money for their own list and
            # nobody else's, so the answer can differ between two scans.
            'can_pay': may_record_transaction_for(current_user, worker),
            'ask_above': (ask_above(worker) if may_record_transaction_for(current_user, worker) else None),
            'sees_pay': may_see_pay(worker),
            # The day his next mark belongs to: yesterday, for a man leaving
            # the shift he came for last evening.
            'date': (night.date if night else today).isoformat(),
        },
        'attendance': dict(_attendance_state(night or record), last_night=bool(night)),
        'closure': {
            'reason': closure.reason,
            'locked': not closure.allow_attendance,
        } if closure else None,
    })


def _visible_active_workers(on_date):
    """Workers this user may act on for this date.

    Single enforcement point for two rules, so every caller (day payload,
    bulk actions, counters) inherits them:
      * attendance-role users only see their assigned sites/projects
      * a worker hired after the date was not employed then, so they are
        excluded entirely rather than counted as absent
    """
    workers = roster_query().all()
    return [
        w for w in workers
        if worker_visible_to_user(w, current_user, on_date=on_date)
        and employed_on(w, on_date)
    ]


def _attendance_rows(on_date):
    """Roster state for in-place updates after a bulk action."""
    workers = _visible_active_workers(on_date)
    records = {}
    if workers:
        records = {
            r.worker_id: r
            for r in AttendanceRecord.query.filter(
                AttendanceRecord.date == on_date,
                AttendanceRecord.worker_id.in_([w.id for w in workers]),
            ).all()
        }
    closures = ClosureDay.query.filter_by(date=on_date).all()

    rows = []
    for worker in workers:
        record = records.get(worker.id)
        closure = closure_for_worker_on_date(worker, on_date, closures)
        rows.append({
            'id': worker.id,
            'status': record.status if record else None,
            'half': bool(record and record.is_half_day),
            'open': _shift_is_open(record),
            'meta': attendance_row_meta(worker, record),
            'locked': bool(closure and not closure.allow_attendance),
        })
    return rows


def parse_iso_date(value):
    """Server-side date parsing. The client never decides what today is."""
    return parse_date_or(value)


def _date_editability(on_date):
    """Whether attendance may be written for this date, and why not.

    Returns (editable, reason, message). 'reason' is machine-readable so the
    panel can style itself; 'message' is what the user reads.
    """
    if on_date > today_ist():
        return False, 'future', 'This date is in the future — attendance cannot be marked yet.'
    company_lock = ClosureDay.query.filter_by(date=on_date).filter(
        ClosureDay.scope.in_(('company', '', None))
    ).filter(ClosureDay.allow_attendance.is_(False)).first()
    if company_lock:
        return False, 'closure_locked', f'Attendance is locked on this closed day ({company_lock.reason}).'
    return True, 'ok', ''


def _month_is_settled(record):
    """Has any money gone out against this saved payroll month?

    The one question that decides whether a later change reaches the pay.
    payroll_save skips a record whose settled_amount is above zero — once
    money has been handed over, recalculating could put the net below what
    was paid and the month would read as overpaid because a rule changed —
    and _build_payroll_rows shows the saved figures rather than today's for
    the same reason. Below that line everything recomputes on sight.
    """
    return bool(record) and (record.settled_amount or 0) > 0


def _payroll_effect_note(worker, on_date, txn_type=None):
    """What recording money or attendance on this date does to the pay.

    None when the month's figure follows the change by itself, which is
    the ordinary case: the payroll screen recomputes every unsettled row
    on every visit, so an advance taken on the 15th is on the screen
    before the page finishes loading. Measured: a pending October row went
    from ₹1,600 to ₹900 the moment a ₹2,500 advance was saved, with no
    generate in between.

    A sentence when it does not. That happens only once money has gone out
    against the month — and then the honest thing to say is not "press
    generate again", because generate deliberately skips exactly those
    rows. The amount is not lost: the ledger allocates every advance and
    every payment against the months they belong to regardless, which is
    what the worker's account screen shows.

    This replaced a note that fired on *any* saved payroll row and told
    people to re-generate. For a pending month that was advice to fix
    something that was not broken, and for a settled one it was advice
    that does nothing.
    """
    counts = pay_month(worker, on_date)
    record = PayrollRecord.query.filter_by(
        worker_id=worker.id, month=counts.month, year=counts.year).first()
    month = f'{MONTH_NAMES[counts.month - 1]} {counts.year}'
    if not _month_is_settled(record):
        if txn_type and counts > on_date:
            return (f'{worker.full_name} joined on {worker.join_date.strftime("%d %B %Y")}, '
                    f'so this is counted in {month}.')
        return None
    # Fully paid and part paid are both held against a generate — payroll_save
    # tests settled_amount, not the status — but they do not look the same on
    # the screen, and this app part-settles months on purpose.
    #
    #   paid     the row is frozen, so the figure does not move at all
    #   partial  the row still recomputes, so the figure does move; what
    #            cannot be refreshed is the stored record behind it
    #
    # One sentence for both would have to be wrong about one of them.
    if record.payment_state == 'paid':
        # A WAGE PAYMENT against a month already ticked paid is the one case
        # where the sentence below is worse than nothing. It says "the
        # amount is recorded in their account", which is true and
        # reassuring — and the account then counts the month's wage twice,
        # once from the tick and once from this payment. Measured: a
        # ₹23,000 month ticked Paid, then a ₹23,000 wage payment recorded,
        # came out as ₹46,000 settled and the man ₹23,000 in credit.
        #
        # An advance against a paid month is not this: that is money taken,
        # not the same wage recorded twice, and the sentence below is right
        # for it.
        if txn_type in TRANSACTION_SETTLEMENT_TYPES:
            return (f'{month} is already recorded as paid in full for '
                    f'{worker.full_name}. Recording this payment as well '
                    f'counts the same wage twice in their account. If this '
                    f'is the payment that month was ticked for, untick the '
                    f'month instead.')
        return (f'{month} has already been paid in full for {worker.full_name}, '
                f'so that month\'s payroll figure stays as it is. '
                f'The amount is recorded in their account.')
    return (f'{month} already has money paid against it for {worker.full_name}, '
            f'so generating payroll leaves that month\'s saved record alone. '
            f'The amount is recorded in their account.')


def _payroll_lock_note(on_date):
    """The same warning for a screen that is showing a whole roster.

    The day view covers every worker on a date, so it cannot name one.
    Fires only when somebody on the roster has been paid for that month,
    for the reason written up in _payroll_effect_note.
    """
    # Counted in Python, not in the WHERE clause: settled_amount is a
    # property, not a column — it falls back to net_pay for a legacy row
    # that carries the answer only in its status. A month holds at most one
    # row per worker, so this is one query either way.
    settled = sum(1 for record in PayrollRecord.query.filter_by(
        month=on_date.month, year=on_date.year).all()
        if _month_is_settled(record))
    if not settled:
        return None
    return (f'{settled} worker(s) already have money paid against '
            f'{MONTH_NAMES[on_date.month - 1]} {on_date.year}. Their payroll '
            f'figures stay as they are; everyone else recalculates on sight.')


def _log_attendance_edit(worker, on_date, field, old_value, new_value):
    """Audit trail for edits to a past date.

    WorkerModification already carries old/new value, effective date and author,
    so attendance edits live there rather than in a second log table.
    """
    if on_date >= today_ist():
        return
    db.session.add(WorkerModification(
        worker_id=worker.id,
        mod_type='attendance_edit',
        field_name=field,
        old_value=str(old_value) if old_value is not None else None,
        new_value=str(new_value) if new_value is not None else None,
        description=f'Attendance {field} edited for {on_date.isoformat()}',
        effective_date=on_date,
        created_by=current_user.id,
    ))


def _day_payload(on_date):
    """Everything the day panel renders, for one date.

    Every write endpoint returns this so the panel refreshes from a single
    response instead of re-fetching.
    """
    editable, reason, message = _date_editability(on_date)
    closures = ClosureDay.query.filter_by(date=on_date).all()
    workers = _visible_active_workers(on_date)
    worker_ids = [w.id for w in workers]

    records = {}
    if worker_ids:
        records = {
            r.worker_id: r for r in AttendanceRecord.query.filter(
                AttendanceRecord.date == on_date,
                AttendanceRecord.worker_id.in_(worker_ids),
            ).all()
        }

    # 'closed' is not a status anybody can be marked with — it is where the
    # unmarked go on a day the company was shut. Without it a maintenance
    # shutdown reported "11 unmarked", which is the same number and the same
    # red as eleven people nobody got round to marking, on a day when there
    # was by definition nothing to mark. The panel reads one of the two
    # counts, never both: locked day, or ordinary day.
    counts = {'present': 0, 'late': 0, 'absent': 0, 'leave': 0,
              'not_marked': 0, 'closed': 0}
    rows = []
    for worker in workers:
        record = records.get(worker.id)
        worker_closure = closure_for_worker_on_date(worker, on_date, closures)
        assignment = next(
            (a for a in worker.assignments if assignment_active_on(a, on_date)), None)

        locked = bool(worker_closure and not worker_closure.allow_attendance)
        if record and record.status in counts:
            counts[record.status] += 1
        elif not record:
            counts['closed' if locked else 'not_marked'] += 1

        where = None
        if assignment:
            parts = [p for p in (
                assignment.site.name if assignment.site else None,
                assignment.project.name if assignment.project else None,
            ) if p]
            where = ' · '.join(parts) or None

        rows.append({
            'id': worker.id,
            'name': worker.full_name,
            'worker_id': worker.worker_id,
            'department': _ldept(worker.department),
            'status': record.status if record else None,
            'half': bool(record and record.is_half_day),
            'check_in': _fmt_clock(record.check_in_time) if record else None,
            'check_out': _fmt_clock(record.check_out_time) if record else None,
            # 24h values for the time inputs, which need HH:MM
            'check_in_value': record.check_in_time.strftime('%H:%M') if record and record.check_in_time else '',
            'check_out_value': record.check_out_time.strftime('%H:%M') if record and record.check_out_time else '',
            'shift_open': bool(record and record.check_in_time and not record.check_out_time),
            'worked_minutes': record.worked_minutes if record else 0,
            'overtime_minutes': (record.overtime_minutes or 0) if record else 0,
            'late_minutes': (record.late_minutes or 0) if record else 0,
            'where': where,
            'locked': locked,
            'ask_above': ask_above(worker) if current_user.is_admin else None,
            'meta': attendance_row_meta(worker, record),
        })

    # None, and not an empty list, for whoever may not see money: the panel
    # then says nothing of it, instead of "nothing that day".
    transactions = [] if current_user.is_admin else None
    if worker_ids and current_user.is_admin:
        for txn in WorkerTransaction.query.filter(
            WorkerTransaction.date == on_date,
            WorkerTransaction.worker_id.in_(worker_ids),
        ).order_by(WorkerTransaction.id).all():
            transactions.append({
                'id': txn.id,
                'worker': txn.worker.full_name if txn.worker else '',
                # Built into markup by the day view's own JS, so it has to
                # arrive in the interface language.
                'type': i18n.translate(
                    TRANSACTION_TYPE_LABELS.get(
                        txn.txn_type, txn.txn_type.replace('_', ' ').title()),
                    _current_lang()),
                'amount': round(txn.amount, 2),
                'is_earning': txn.is_earning,
                'status': txn.status,
                'description': txn.description or '',
            })

    return {
        'date': on_date.isoformat(),
        # The day view builds its own markup in JS, so these two land on the
        # screen verbatim — they have to come back in the interface language.
        'date_label': _ldate(on_date, '%d %B %Y'),
        'weekday': _ldate(on_date, '%A'),
        'is_today': on_date == today_ist(),
        'editable': editable,
        'reason': reason,
        'message': message,
        'payroll_note': _payroll_lock_note(on_date),
        'closures': [{
            'id': c.id,
            'reason': c.reason,
            'type': i18n.translate((c.type or 'holiday').capitalize(), _current_lang()),
            # Whose day it is, when it is not everybody's.
            'where': (c.site.name if c.scope == 'site' and c.site else
                      c.project.name if c.scope == 'project' and c.project else ''),
            'allow_attendance': bool(c.allow_attendance),
            'half_day': bool(c.half_day),
        } for c in closures],
        'counts': counts,
        'rows': rows,
        'transactions': transactions,
    }


@app.route('/api/attendance/day/<day>')
@login_required
def api_attendance_day(day):
    """Everything the day panel shows for one date."""
    on_date = parse_iso_date(day)
    if not on_date:
        return jsonify({'success': False, 'message': 'Invalid date.'}), 400
    # stats/rows travel with the day so selecting a date can re-point the whole
    # screen — including the entry panel — at it in one request. Without this
    # the entry panel keeps writing to the date the page was rendered with.
    return jsonify({
        'success': True,
        'day': _day_payload(on_date),
        'stats': _scan_stats(on_date),
        'rows': _attendance_rows(on_date),
    })


@app.route('/api/attendance/times', methods=['POST'])
@login_required
def api_attendance_times():
    """Edit check-in / check-out for one worker on one date.

    Worked, overtime and late minutes are recomputed from the saved times by
    the same helpers the normal marking path uses.
    """
    on_date = parse_iso_date(request.form.get('date'))
    if not on_date:
        return jsonify({'success': False, 'message': 'Invalid date.'}), 400

    editable, _reason, message = _date_editability(on_date)
    if not editable:
        return jsonify({'success': False, 'messages': [{'category': 'error', 'text': message}],
                        'day': _day_payload(on_date)}), 200

    worker = tenant_get_or_404(Worker, parse_int(request.form.get('worker_id')))
    if not worker_visible_to_user(worker, current_user, on_date=on_date):
        return jsonify({'success': False,
                        'messages': [{'category': 'restricted',
                                      'text': 'Please ask the owner to make changes.'}],
                        'day': _day_payload(on_date)}), 200
    if worker.join_date and worker.join_date > on_date:
        return jsonify({'success': False,
                        'messages': [{'category': 'error',
                                      'text': f'{worker.full_name} had not joined on this date.'}],
                        'day': _day_payload(on_date)}), 200

    worker_closure = closure_for_worker_on_date(worker, on_date)
    if worker_closure and not worker_closure.allow_attendance:
        return jsonify({'success': False,
                        'messages': [{'category': 'error',
                                      'text': f'Attendance is locked for {worker.full_name} on this closed day.'}],
                        'day': _day_payload(on_date)}), 200

    def _combine(raw):
        raw = (raw or '').strip()
        if not raw:
            return None
        try:
            return datetime.combine(on_date, datetime.strptime(raw, '%H:%M').time())
        except ValueError:
            return None

    check_in = _combine(request.form.get('check_in'))
    check_out = _combine(request.form.get('check_out'))
    if check_out and not check_in:
        return jsonify({'success': False,
                        'messages': [{'category': 'error',
                                      'text': 'A check-out needs a check-in time as well.'}],
                        'day': _day_payload(on_date)}), 200
    if check_in and check_out and check_out <= check_in:
        # Past midnight, as in the other box for it. Refused here, a man on
        # nights could not be put right on this screen at all.
        check_out += timedelta(days=1)
    problem = too_long(check_in, check_out)
    if problem:
        return jsonify({'success': False, 'messages': [{'category': 'error', 'text': problem}],
                        'day': _day_payload(on_date)}), 200

    # Upsert: one record per worker per date (models.py uq_attendance_worker_date)
    record = AttendanceRecord.query.filter_by(worker_id=worker.id, date=on_date).first()
    if not record:
        assignment = next(
            (a for a in worker.assignments if assignment_active_on(a, on_date)), None)
        record = AttendanceRecord(
            worker_id=worker.id, date=on_date,
            status='present' if check_in else 'absent',
            marked_by=current_user.id, marked_via='manual',
            site_id=assignment.site_id if assignment else None,
        )
        db.session.add(record)

    _log_attendance_edit(worker, on_date, 'check_in',
                         _fmt_clock(record.check_in_time), _fmt_clock(check_in))
    _log_attendance_edit(worker, on_date, 'check_out',
                         _fmt_clock(record.check_out_time), _fmt_clock(check_out))

    if record.is_half_day:
        record.leave_type = None      # the hours speak now
    record.check_in_time = check_in
    record.check_out_time = check_out
    record.marked_by = current_user.id
    if check_in and record.status not in ('present', 'late'):
        record.status = 'present'
    record.late_minutes = calculate_late_minutes_for_record(worker, record) if check_in else 0
    record.overtime_minutes = (
        calculate_overtime_minutes_for_record(worker, record) if check_in and check_out else 0)
    db.session.commit()

    messages = [{'category': 'success', 'text': f'Times updated for {worker.full_name}.'}]
    # This edit is about one worker, so the note can name them rather than
    # reporting on the whole roster the way the day panel's banner does.
    note = _payroll_effect_note(worker, on_date)
    if note:
        messages.append({'category': 'warning', 'text': note})
    return jsonify({'success': True, 'messages': messages, 'day': _day_payload(on_date)})


@app.route('/api/attendance/transaction', methods=['POST'])
@admin_required
def api_attendance_transaction():
    """Add a transaction dated to the selected day, from the day panel."""
    on_date = parse_iso_date(request.form.get('date'))
    if not on_date:
        return jsonify({'success': False, 'message': 'Invalid date.'}), 400

    worker = tenant_get_or_404(Worker, parse_int(request.form.get('worker_id')))
    txn_type = request.form.get('txn_type', '')
    amount = parse_float(request.form.get('amount'), 0.0)

    if txn_type not in TRANSACTION_TYPE_LABELS:
        return jsonify({'success': False,
                        'messages': [{'category': 'error', 'text': 'Choose a valid transaction type.'}],
                        'day': _day_payload(on_date)}), 200
    if amount <= 0:
        return jsonify({'success': False,
                        'messages': [{'category': 'error', 'text': 'Amount must be greater than zero.'}],
                        'day': _day_payload(on_date)}), 200
    if amount > MAX_PAY_RATE:
        return jsonify({'success': False, 'messages': [{'category': 'error', 'text': TOO_MUCH}],
                        'day': _day_payload(on_date)}), 200

    # The same rule the two browser money routes enforce, in the same
    # words, so the one Hindi sentence already written covers all three.
    #
    # It was missing here and the day panel is reachable on a future day:
    # the date picker on /attendance is capped at today, the "next day"
    # arrow beside it is not, and the route did not clamp either. Measured
    # on the same ₹5,000 advance dated 10 February from a 7 December
    # screen: /transactions/save refused it, this endpoint saved it and
    # answered "Advance Salary of ₹5,000.00 added". A statement runs to the
    # end of the current month, so that ₹5,000 was in no month payroll
    # could deduct it from and no month the account could show it in —
    # money handed over, recorded, and reckoned nowhere.
    if on_date > today_ist():
        return jsonify({'success': False,
                        'messages': [{'category': 'error',
                                      'text': 'That date is in the future. '
                                              'Record the money on the day '
                                              'it actually changed hands.'}],
                        'day': _day_payload(on_date)}), 200

    too_early = (before_account_start(worker, on_date)
                 or already_paid_by_tick(worker, on_date, amount, txn_type))
    if too_early:
        return jsonify({'success': False,
                        'messages': [{'category': 'error', 'text': too_early}],
                        'day': _day_payload(on_date)}), 200

    question, written = before_writing(worker, txn_type, amount, on_date)
    if question:
        return question
    txn = WorkerTransaction(
        worker_id=worker.id, txn_type=txn_type, amount=amount, date=on_date,
        description=request.form.get('description', '').strip() or None,
        created_by=current_user.id, created_at=_pressed_at(),
    )
    db.session.add(txn)
    written(txn)
    db.session.commit()

    messages = [{'category': 'success',
                 'text': f'{TRANSACTION_TYPE_LABELS[txn_type]} of {money.money(amount)} added for {worker.full_name}.'}]
    note = _payroll_effect_note(worker, on_date, txn_type)
    if note:
        messages.append({'category': 'warning', 'text': note})
    return jsonify({'success': True, 'messages': messages, 'day': _day_payload(on_date)})


@app.route('/api/attendance/closure', methods=['POST'])
@admin_required
def api_attendance_closure():
    """Add or remove a company-scope closure on the selected day."""
    on_date = parse_iso_date(request.form.get('date'))
    if not on_date:
        return jsonify({'success': False, 'message': 'Invalid date.'}), 400

    action = request.form.get('action', 'add')
    if action == 'allow':
        # "The plant was shut, but Ramesh came in anyway."
        #
        # Until now the only way out of a locked closure was to delete it,
        # which throws away the fact that the company was closed at all —
        # and that fact is what pay for the day is worked out from. This
        # keeps the closure and lifts the lock, which is the thing that
        # was actually meant.
        closure = tenant_get(ClosureDay, parse_int(request.form.get('closure_id')))
        if not closure or closure.date != on_date:
            return jsonify({'success': False,
                            'messages': [{'category': 'error', 'text': 'No closed day was found for this date.'}],
                            'day': _day_payload(on_date)}), 200
        closure.allow_attendance = True
        db.session.commit()
        return jsonify({'success': True,
                        'messages': [{'category': 'success',
                                      'text': 'Attendance unlocked for this closed day.'}],
                        'day': _day_payload(on_date)})
    if action == 'remove':
        closure = tenant_get(ClosureDay, parse_int(request.form.get('closure_id')))
        if not closure or closure.date != on_date:
            return jsonify({'success': False,
                            'messages': [{'category': 'error', 'text': 'No closed day was found for this date.'}],
                            'day': _day_payload(on_date)}), 200
        db.session.delete(closure)
        db.session.commit()
        return jsonify({'success': True,
                        'messages': [{'category': 'success', 'text': 'Closed day removed.'}],
                        'day': _day_payload(on_date)})

    reason = request.form.get('reason', '').strip()
    if not reason:
        return jsonify({'success': False,
                        'messages': [{'category': 'error', 'text': 'A closed day needs a reason.'}],
                        'day': _day_payload(on_date)}), 200
    closure_type = request.form.get('type', 'holiday').strip().lower()
    if closure_type not in CLOSURE_TYPES:
        closure_type = 'holiday'

    half_day = request.form.get('half_day') == 'true'
    # One company closure a day, as on the Closures screen: a second one says
    # something new about the same day.
    closure = ClosureDay.query.filter_by(date=on_date, scope='company', site_id=None, project_id=None).first()
    if not closure:
        closure = ClosureDay(date=on_date, scope='company')
        db.session.add(closure)
    closure.reason, closure.type, closure.half_day = reason, closure_type, half_day
    closure.allow_attendance = half_day or request.form.get('allow_attendance') == 'true'
    db.session.commit()
    return jsonify({'success': True,
                    'messages': [{'category': 'success', 'text': f'Closed day added for {on_date.strftime("%d %b %Y")}.'}],
                    'day': _day_payload(on_date)})


@app.route('/api/attendance/bulk', methods=['POST'])
@login_required
def api_attendance_bulk():
    """Bulk actions for the entry panel: mark everyone present/absent, or close
    every open shift at once.

    'close' is the action that had no equivalent anywhere in the app: shifts
    must be checked out for overtime to be banked, and until now that meant
    tapping every worker individually. It mirrors the check-out branch of
    mark_attendance - same timestamp helper, same overtime calculation - and
    is available to attendance users too, since closing a shift is a check-out
    rather than an administrative reclassification.
    """
    on_date = parse_iso_date(request.form.get('date'))
    if not on_date:
        return jsonify({'success': False, 'message': 'Invalid date.'}), 400
    action = request.form.get('action')

    # 'present'/'absent' inherit mark_attendance's guards; 'close' writes
    # directly, so it needs the same future/closure check applied here.
    editable, _reason, block_message = _date_editability(on_date)
    if not editable:
        return jsonify({'success': False,
                        'messages': [{'category': 'error', 'text': block_message}],
                        'stats': _scan_stats(on_date),
                        'rows': _attendance_rows(on_date),
                        'day': _day_payload(on_date)}), 200

    if action in ('present', 'absent'):
        # Reuse mark_attendance's bulk branch verbatim (it reads request.form,
        # which already carries bulk_action + status from the client).
        mark_attendance()
        messages = _said_now()
    elif action == 'close':
        closures_today = ClosureDay.query.filter_by(date=on_date).all()
        closed = overtime_total = ends = unknown = 0
        open_now = {r.worker_id: r for r in AttendanceRecord.query.filter_by(date=on_date) if _shift_is_open(r)}
        for worker in _visible_active_workers(on_date):
            record = open_now.get(worker.id)
            if not record:
                continue
            worker_closure = closure_for_worker_on_date(worker, on_date, closures_today)
            if worker_closure and not worker_closure.allow_attendance:
                continue
            wrote = close_shift(worker, record, 'bulk')
            unknown += wrote is None
            if not wrote:
                continue
            ends += wrote == 'end'
            overtime_total += record.overtime_minutes or 0
            closed += 1
        db.session.commit()
        messages = []
        if closed:
            text_msg = f'Closed {closed} shift{"s" if closed != 1 else ""}.'
            if overtime_total:
                text_msg += f' Overtime banked: {overtime_total} minute(s).'
            messages.append({'category': 'success', 'text': text_msg})
        messages += shifts_closed_later(ends, unknown)
        if not messages:
            messages = [{'category': 'info', 'text': 'No open shifts to close.'}]
    else:
        return jsonify({'success': False,
                        'messages': [{'category': 'error', 'text': 'Unknown action.'}]}), 400

    succeeded = not any(m['category'] in ('error', 'restricted') for m in messages)
    return jsonify({
        'success': succeeded,
        'messages': messages,
        'stats': _scan_stats(on_date),
        'rows': _attendance_rows(on_date),
        # Full day state so the day panel refreshes from this one response.
        'day': _day_payload(on_date),
    })


#: Above this a mukadam is asked whether the sum is right. Not the worker's own
#: month, as for the owner: that would tell him what the man earns.
ASK_ABOVE = 10_000

TOO_MUCH = 'That sum is too large. Check it and type it again.'


def ask_above(worker):
    """A sum above this is probably a nought too many, so the screen asks.

    A month of his pay. Asked on the phone before it is sent, and not refused
    here: with no internet nobody would be there to answer."""
    return may_see_pay(worker) and month_of_pay(worker) or ASK_ABOVE


def month_of_pay(worker, day=None):
    """What a month is worth to them at the rate of that day. 0 without a rate."""
    worker = terms.on(worker, day or today_ist())
    month = {'monthly': worker.monthly_salary, 'daily': (worker.daily_rate or 0) * 30,
             'hourly': (worker.hourly_rate or 0) * 30 * float(worker.standard_working_hours or 8),
             'project': worker.project_rate}.get(worker.pay_type)
    return int(round(month or 0))


#: The first part of a note's category, before the number of the entry nobody
#: could be asked about. It is a card behind the bell and no line in the list.
TWICE = 'twice:'

#: `entries`, the same money each; which of them is to go if it was given once;
#: and since when the owner has been told.
Twice = namedtuple('Twice', 'entries spare since')

#: The question, on the phone too, where it is asked with no signal and so with
#: nothing in {by} (templates/base.html, offline-sync.js).
SAME_TODAY = '{who}: {sum}, {what}. The same is already written for today{by}. Write it again?'
SAME_DAY = '{who}: {sum}, {what}. The same is already written for {day}{by}. Write it again?'

#: Money put into a hand before it is earned. offline-sync.js has the same three.
IN_ADVANCE = ('advance', 'cash_advance', 'loan')

#: The category of a note, as TWICE: with this entry the advances of a month came
#: to more than the month is worth, and no owner has said yes to it.
OVER = 'over:'

#: `entries`, those no owner was asked about; what the month's advances come to
#: now, and what the month is worth (0 without a rate).
Over = namedtuple('Over', 'entries worker day total pay since')

#: The question about it, on the phone too. The second is for a worker without a
#: rate. The third is for a mukadam, and about what they wrote themselves: the
#: others would tell them what the worker earns, or is given by the owner.
MONTH_OVER = '{who}: with this, the advances of {month} come to {sum}. That is more than one month of pay ({pay}). Write it?'
MONTH_SUM = '{who}: with this, the advances of {month} come to {sum}. Is that right?'
MONTH_YOURS = '{who}: with this, the advances you wrote for {month} come to {sum}. Is that right?'


def same_money(worker_id, txn_type, amount, on_date):
    """Every entry that says the very same, oldest first: the worker, the day,
    the kind and the sum. One that was cancelled does not count."""
    return WorkerTransaction.query.filter(
        WorkerTransaction.worker_id == worker_id, WorkerTransaction.date == on_date,
        WorkerTransaction.txn_type == txn_type, WorkerTransaction.status == 'active',
        func.abs(WorkerTransaction.amount - amount) < 0.005).order_by(WorkerTransaction.id).all()


def before_writing(worker, txn_type, amount, on_date, changing=None):
    """(the answer that asks, what is to be done with the entry once it is there).

    Whoever writes money is asked when the same is written already, and when the
    month's advances come to more than the month is worth. Both in one question,
    and a yes is to both. `changing` is an entry being put right."""
    if changing and changing.status != 'active':
        return None, lambda txn: None   # it counts for nothing
    # One at a time for one worker. Two phones that find the signal together
    # would each look before the other had written.
    db.session.query(Worker.id).filter_by(id=worker.id).with_for_update(key_share=True).first()
    same, twin = already_written(worker, txn_type, amount, on_date, changing)
    month, unasked = above_the_month(worker, txn_type, amount, on_date, changing)
    asked = [one for one in (same, month) if one]
    if asked:
        words = '\n\n'.join(one.pop('ask') for one in asked)
        return (jsonify({'success': False, 'ask': words, **(same or {}), **(month or {})}), 409), None

    def written(txn):
        if twin:
            tell_twice(txn)
        if unasked:
            tell_over(txn)
    return None, written


def already_written(worker, txn_type, amount, on_date, changing=None):
    """(the question, the entry that is there already).

    A mukadam gives a worker 700 and writes it, the owner hears of it and writes
    it too, and 1,400 is cut from the wages. So whoever writes it second is
    asked, once. A yes comes back with the same entry, and how many they were
    told of ('again'): one more since then is another question. Where nobody can
    be asked the money was handed over all the same: it is written, and the owner
    is told (tell_twice)."""
    if changing and ((changing.worker_id, changing.txn_type, changing.date) == (worker.id, txn_type, on_date)
                     and abs(changing.amount - amount) < 0.005):
        return None, None               # it stays the same money
    same = same_money(worker.id, txn_type, amount, on_date)
    if len(same) <= parse_int(request.form.get('again'), 0):
        return None, None
    if CAN_ASK_HEADER not in request.headers:
        return None, same[-1]
    lang, by = _current_lang(), written_by(same[-1])
    words = i18n.translate(SAME_TODAY if on_date == today_ist() else SAME_DAY, lang).format(
        who=worker.full_name, sum=money.money(amount), what=i18n.translate(TRANSACTION_TYPE_LABELS[txn_type], lang),
        day=i18n.format_date(on_date, '%d %B', lang).lstrip('0'), by=by and ' (%s)' % by)
    return {'ask': words, 'same': len(same)}, None


def advances_of(worker_id, day, by=None):
    """What the advances of that day's month come to: the sum that Transactions
    and the box on the worker's card have under that word. `by`: of one login."""
    first, txn = day.replace(day=1), WorkerTransaction
    found = db.session.query(func.sum(txn.amount)).filter(
        txn.worker_id == worker_id, txn.txn_type.in_(TRANSACTION_DEDUCTION_TYPES), txn.status == 'active',
        txn.date >= first, txn.date < (first + timedelta(days=32)).replace(day=1))
    return round(float((found.filter(txn.created_by == by) if by else found).scalar() or 0), 2)


def goes_past(before, now, month):
    """Whether a month's advances go past what the month is worth, or past ten
    days' pay more than that, or twenty, and so on. offline-sync.js counts alike.

    Asked at every one of them, whoever has a loan of more than a month would
    have a question at each two hundred rupees, and a question that is always
    there is pressed away unread."""
    def past(total):
        return -(-3 * (round(total * 100) - month * 100) // (month * 100))
    return now > month and (before <= month or past(now) > past(before))


def above_the_month(worker, txn_type, amount, on_date, changing=None):
    """(the question, whether the owner is to be told).

    One sum above a month's pay is asked about on the phone (ask_above). Two
    thousand here and three there were not, and nobody saw that together they
    were more than the worker will earn. So the advance that takes the month past
    its pay is asked about, and then each that takes it ten days' pay further. A
    yes comes back with the sum it was said to ('so_much'): more than that by
    then is another question.

    The owner is told where no owner said yes: it waited on a phone, or a mukadam
    wrote it. The mukadam is asked by a round sum and is not told that the owner
    is: from that they would know what the worker earns."""
    if txn_type not in IN_ADVANCE:
        return None, False
    sees, yes = may_see_pay(worker), parse_float(request.form.get('so_much'), 0.0) + 0.005

    def with_this(by=None):
        """What the month comes to with this entry, and what it came to until now."""
        there = advances_of(worker.id, on_date, by)
        was = (changing.amount if changing and changing.is_deduction and changing.worker_id == worker.id
               and changing.date.replace(day=1) == on_date.replace(day=1)
               and by in (None, changing.created_by) else 0)
        return round(there - was + amount, 2), there

    asks, before = with_this()
    pay = month_of_pay(worker, on_date)
    over = above = goes_past(before, asks, pay or ASK_ABOVE)
    if not sees:
        asks, before = with_this(current_user.id)
        above = goes_past(before, asks, ASK_ABOVE)
    # Above it all by itself: that has been asked, where it was typed.
    said = asks <= yes or amount > ask_above(worker)
    if above and not said and 'month' in request.headers.get(CAN_ASK_HEADER, ''):
        lang = _current_lang()
        words = i18n.translate((MONTH_OVER if pay else MONTH_SUM) if sees else MONTH_YOURS, lang).format(
            who=worker.full_name, sum=money.money(asks), pay=money.money(pay),
            month=i18n.format_date(on_date, '%B' if on_date.year == today_ist().year else '%B %Y', lang))
        return {'ask': words, 'so_much': asks}, False
    return None, over and not (current_user.is_admin and said)


def writer_of(txn):
    """'by Vikram', 'by you', or nothing where that is not known any more."""
    lang, who = _current_lang(), db.session.get(User, txn.created_by) if txn.created_by else None
    name = who and who.account_id == txn.account_id and (who.full_name or who.username)
    return name and (i18n.translate('by you', lang) if who.id == current_user.id
                     else i18n.translate('by %(name)s', lang) % {'name': name}) or ''


def written_by(txn):
    """'by Vikram, 10:05 AM', and the day too when it is not the entry's own."""
    lang, at = _current_lang(), txn.created_at
    return ', '.join(piece for piece in (
        writer_of(txn),
        at and at.date() != txn.date and i18n.format_date(at, '%d %b', lang).lstrip('0'),
        _fmt_clock(at)) if piece)


def tell_twice(txn, answered=False):
    """Nobody could be asked: it waited on a phone, or came from a screen as
    old as the app was. The owner is, behind the bell and on their phone.
    `answered`: the owner has said already that it is right."""
    db.session.flush()              # it has no number until then
    db.session.add(Notification(title='The same money written twice', body=' · '.join((
        txn.worker.full_name, money.money(txn.amount), TRANSACTION_TYPE_LABELS[txn.txn_type],
        txn.date.strftime('%d %b %Y'))), category=TWICE + str(txn.id), is_read=answered))


def written_twice():
    """Money that is there more than once and that nobody was asked about, until
    all but one are cancelled or the owner says that they are right."""
    if not current_user.is_admin:
        return []
    found = {}
    for note in Notification.query.filter(Notification.category.startswith(TWICE),
                                          Notification.is_read.is_(False)).order_by(Notification.id):
        txn = tenant_get(WorkerTransaction, parse_int(note.category[len(TWICE):], 0))
        same = same_money(txn.worker_id, txn.txn_type, txn.amount, txn.date) if txn and txn.status == 'active' else []
        if len(same) > 1:
            found[same[0].id] = Twice(same, spare_of(same), note.created_at)
    return list(found.values())


def tell_over(txn):
    """No owner was asked about the month: they are told behind the bell, and on
    their phone."""
    db.session.flush()              # it has no number until then
    db.session.add(Notification(title='Advances above a month of pay', body=' · '.join((
        txn.worker.full_name, money.money(txn.amount), TRANSACTION_TYPE_LABELS[txn.txn_type],
        txn.date.strftime('%d %b %Y'))), category=OVER + str(txn.id)))


def over_the_month():
    """Whose advances of a month came to more than the month is worth, by an entry
    no owner was asked about. Until the owner says it is right, or it is so no
    more: an entry was cancelled, or the rate went up."""
    if not current_user.is_admin:
        return []
    told = {parse_int(note.category[len(OVER):], 0): note.created_at for note in Notification.query.filter(
        Notification.category.startswith(OVER), Notification.is_read.is_(False))}
    found = {}
    for txn in WorkerTransaction.query.filter(
            WorkerTransaction.id.in_(told), WorkerTransaction.status == 'active', WorkerTransaction.txn_type.in_(IN_ADVANCE)
            ).options(joinedload(WorkerTransaction.worker)).order_by(WorkerTransaction.id) if told else ():
        found.setdefault((txn.worker_id, txn.date.replace(day=1)), []).append(txn)
    rows = [Over(entries, entries[0].worker, first, advances_of(worker_id, first),
                 month_of_pay(entries[0].worker, max(txn.date for txn in entries)), max(told[txn.id] for txn in entries))
            for (worker_id, first), entries in found.items()]
    return [row for row in rows if row.total > (row.pay or ASK_ABOVE)]


def spare_of(same):
    """Which of them goes, if it was one payment. Not the one the worker says they
    received, nor one that can be found at the bank, while there is another.
    Then the later one."""
    return min(same, key=lambda t: (t.is_acknowledged, bool(t.reference_no), -t.id))


#: Whoever writes the same money again is asked since the night before this day.
#: Money that was there twice by then is looked for, and shown (written_before).
ASKS_SINCE = datetime(2026, 12, 30, 3)


def written_before():
    """Money that was there more than once before the app asked, and of which the
    owner has not said yet what is right. The newest day first.

    Two people wrote it, or one did twice, or it was the app itself: until 23
    December 2026 a payment whose answer was lost on the way was sent again, and
    written again. Which of them it was only the owner can know."""
    if not current_user.is_authenticated or not current_user.is_admin:
        return []
    t = WorkerTransaction
    what = (t.worker_id, t.date, t.txn_type, t.amount)
    twice = {tuple(row) for row in db.session.query(*what).filter(
        t.status == 'active', or_(t.created_at.is_(None), t.created_at < ASKS_SINCE)).group_by(*what).having(func.count(t.id) > 1)}
    if not twice:
        return []
    found = {key: [] for key in twice}
    for txn in t.query.filter(t.status == 'active', t.worker_id.in_({key[0] for key in twice}),
                              t.date.in_({key[1] for key in twice})).options(joinedload(t.worker)).order_by(t.id):
        found.get((txn.worker_id, txn.date, txn.txn_type, txn.amount), []).append(txn)
    told = {category for (category,) in db.session.query(Notification.category).filter(
        Notification.category.startswith(TWICE))}
    rows = [Twice(same, spare_of(same), None) for same in found.values()
            if not told & {TWICE + str(txn.id) for txn in same} and not _plainly_apart(same)]
    return sorted(rows, key=lambda row: (-row.spare.date.toordinal(), row.spare.worker.full_name, row.spare.id))


def _plainly_apart(same):
    """Nothing to ask: the worker says each of them was received, or each has a
    number of its own at the bank. Or they are from before the account begins,
    and count for nothing."""
    begins, numbers = same[0].worker.account_from, {txn.reference_no for txn in same}
    return (all(txn.is_acknowledged for txn in same)
            or len(numbers) == len(same) and all(numbers)
            or bool(begins and same[0].date < begins))


#: So many on one screen: what is owed is worked out for each of them.
TWICE_SHOWN = 20


@app.route('/transactions/twice')
@admin_required
def money_twice():
    """Each of them with what is owed now, and with one of them cancelled."""
    twice, today = written_before(), today_ist()
    shown = twice[:TWICE_SHOWN]
    workers = list({one.spare.worker_id: one.spare.worker for one in shown}.values())
    _prefetch_dues_months(workers, today)
    rule, given = _dues_allocation(), ledger.money_of(workers, today)
    owed = {w.id: worker_ledger(w, allocation=rule, money=given[w.id])['outstanding'] for w in workers}
    rows = [{'twice': one, 'worker': one.spare.worker, 'now': owed[one.spare.worker_id],
             # Money given takes down what is owed, and a bonus puts it up.
             'then': owed[one.spare.worker_id] + one.spare.amount * (-1 if one.spare.is_earning else 1)}
            for one in shown]
    return render_template('money_twice.html', rows=rows, count=len(twice), payment_modes=PAYMENT_MODE_LABELS)


@app.route('/transactions/twice', methods=['POST'])
@admin_required
def all_are_right():
    """Where the same is given several times a day, and rightly: all of them."""
    one_at_a_time()
    twice = written_before()
    if request.form.get('shown') != str(len(twice)):
        flash('It was changed meanwhile. Look again.', 'warning')
        return redirect(url_for('money_twice'))
    for one in twice:
        _is_right(one.entries)
    db.session.commit()
    flash('It stays as it is. You will not be asked about it again.', 'success')
    return redirect(url_for('notifications'))


def _is_right(same):
    """They were given each for itself: the owner has said so, of each of them."""
    told = {note.category: note for note in Notification.query.filter(
        Notification.category.in_([TWICE + str(txn.id) for txn in same]))}
    for txn in same:
        if TWICE + str(txn.id) in told:
            told[TWICE + str(txn.id)].is_read = True
        else:
            tell_twice(txn, answered=True)


@app.route('/notifications/twice/<int:txn_id>', methods=['POST'])
@admin_required
def twice_answer(txn_id):
    """One of them goes, or all of them are right. Read afresh: an answer given on
    yesterday's screen, or sent twice, may not take away the only one that is
    left."""
    one_at_a_time()
    txn = tenant_get_or_404(WorkerTransaction, txn_id)
    same = same_money(txn.worker_id, txn.txn_type, txn.amount, txn.date) if txn.status == 'active' else []
    if len(same) < 2:
        flash('This has been answered already.', 'info')
    elif request.form.get('shown', marks_of(same)) != marks_of(same):
        flash('It was changed meanwhile. Look again.', 'warning')
    elif request.form.get('answer') == 'one':
        spare, worker = spare_of(same), txn.worker
        spare.status = 'cancelled'
        db.session.commit()
        owed = worker_ledger(worker)['outstanding']
        if owed < 0:
            flash(f'{worker.full_name}: one entry of {money.money(spare.amount)} is cancelled. '
                  f'Took {money.money(-owed)} more than they earned.', 'success')
        else:
            flash(f'{worker.full_name}: one entry of {money.money(spare.amount)} is cancelled. '
                  f'Still owed: {money.money(owed)}.', 'success')
        note = _payroll_effect_note(worker, spare.date)
        if note:
            flash(note, 'warning')
    else:
        _is_right(same)
        db.session.commit()
        flash('It stays as it is. You will not be asked about it again.', 'success')
    return redirect(url_for('money_twice') if request.form.get('from') == 'list' and written_before() else url_for('notifications'))


@app.route('/notifications/over/<int:txn_id>', methods=['POST'])
@admin_required
def over_answer(txn_id):
    """The owner has looked at what a month's advances come to: it is right. Said
    of the sum that was shown. Whatever is given after it is told of again."""
    one_at_a_time()
    txn = tenant_get_or_404(WorkerTransaction, txn_id)
    card = next((one for one in over_the_month() if txn in one.entries), None)
    if not card:
        flash('This has been answered already.', 'info')
    elif request.form.get('shown') != '%.2f' % card.total:
        flash('It was changed meanwhile. Look again.', 'warning')
    else:
        for note in Notification.query.filter(Notification.category.in_([OVER + str(one.id) for one in card.entries])):
            note.is_read = True
        db.session.commit()
        flash('Noted. If more is given in that month, you will be told again.', 'success')
    return redirect(url_for('notifications'))


def marks_of(same):
    """Which entries an answer is about."""
    return '-'.join(str(t.id) for t in same)


def listed_notes():
    """The notes that are lines in the list. The rest are cards over it, or say
    that a card was marked as read."""
    kind = func.coalesce(Notification.category, '')
    return Notification.query.filter(*(db.not_(kind.startswith(card)) for card in (TWICE, OVER, SEEN)))


def money_lately():
    """[[worker, kind, sum, day]] of the last three days, for a phone that has
    to ask with no signal whether the same is written already. To a mukadam only
    what they wrote themselves: the rest is the owner's to show."""
    rows = db.session.query(WorkerTransaction.worker_id, WorkerTransaction.txn_type,
                            WorkerTransaction.amount, WorkerTransaction.date).filter(
        WorkerTransaction.date >= today_ist() - timedelta(days=2), WorkerTransaction.status == 'active')
    if not current_user.is_admin:
        rows = rows.filter(WorkerTransaction.created_by == current_user.id)
    return [[worker_id, kind, amount, day.isoformat()] for worker_id, kind, amount, day in rows]


def money_this_month():
    """Which month it is, and {worker: [what their advances of it come to, what is
    asked above, which words]}, for a phone with no signal, as above_the_month has
    it: words 0 with the pay, 1 where no rate is written, 2 for a mukadam, of what
    they wrote themselves."""
    today, admin = today_ist(), current_user.is_admin
    said = {'month': today.strftime('%Y-%m'), 'of': {}}
    if not (admin or current_user.is_worker and current_user.can_record_transactions):
        return said
    people = Worker.query.filter_by(status='active').all() if admin else _supervisor_team(current_user)
    txn = WorkerTransaction
    had = db.session.query(txn.worker_id, func.sum(txn.amount)).filter(
        txn.txn_type.in_(TRANSACTION_DEDUCTION_TYPES), txn.status == 'active',
        txn.date >= today.replace(day=1), txn.date <= today).group_by(txn.worker_id)
    had = dict(tuple(row) for row in (had if admin else had.filter(txn.created_by == current_user.id)))
    for worker in people:
        pay = admin and month_of_pay(worker)
        said['of'][worker.id] = [round(float(had.get(worker.id, 0)), 2), pay or ASK_ABOVE, 0 if pay else 1 if admin else 2]
    return said


def may_record_transaction_for(user, worker):
    """Who may book money against this worker, and on what terms.

    One place for a rule that already existed in two: an administrator may
    record for anyone, and a mukadam only for the people on their own list,
    and only if that power was granted to their login. Recording only —
    editing or cancelling stays administrative, because a transaction
    somebody can both create and erase is a way to take wages off a worker
    quietly.

    In practice the scanner is administrators only today, because
    `_confine_worker_logins` holds a worker login to WORKER_ENDPOINTS and
    SUPERVISOR_ENDPOINTS and `scan` is in neither; a mukadam books money on
    their team screen instead. The mukadam branch stays here so that opening
    the scanner to them later is one line in that set and not a new rule.
    """
    if not worker:
        return False
    if user.is_admin:
        return True
    if (user.is_worker and user.can_record_transactions
            and _supervisor_may_touch(user, worker.id)):
        return True
    return False


@app.route('/api/worker_transaction', methods=['POST'])
@login_required
def api_worker_transaction():
    """Record an advance or a payment from the scanner, without navigating.

    The scanner's whole design is that marking a worker never tears down the
    camera — a page load costs about a second of black preview, and there is
    a queue at the gate. Money has to work the same way, so this answers in
    JSON like /api/mark_attendance does, and the existing form posts at
    /transactions/save and /supervisor/transaction are left exactly as they
    are for the screens that can afford to redirect.
    """
    worker = tenant_get(Worker, parse_int(request.form.get('worker_id'), 0))
    messages = []

    if not may_record_transaction_for(current_user, worker):
        # The same wording a site user gets anywhere else they are stopped,
        # and deliberately no hint about whether the worker exists.
        return jsonify({'success': False, 'messages': [
            {'category': 'restricted',
             'text': 'Please ask the owner to make changes.'}]}), 403

    txn_type = request.form.get('txn_type', '')
    if txn_type not in TRANSACTION_TYPE_LABELS:
        messages.append({'category': 'error',
                         'text': 'Choose a valid transaction type.'})

    amount = parse_float(request.form.get('amount'), 0.0)
    if amount <= 0:
        messages.append({'category': 'error',
                         'text': 'Amount must be greater than zero.'})
    elif amount > MAX_PAY_RATE:
        messages.append({'category': 'error', 'text': TOO_MUCH})

    on_date = parse_date_or(request.form.get('date')) or today_ist()
    if on_date > today_ist():
        messages.append({'category': 'error', 'text': 'That date is in the future.'})
    too_early = (before_account_start(worker, on_date)
                 or already_paid_by_tick(worker, on_date, amount, txn_type))
    if too_early:
        messages.append({'category': 'error', 'text': too_early})

    mode, reference, mode_errors = _payment_mode_and_reference(request.form)
    messages.extend({'category': 'error', 'text': p} for p in mode_errors)

    if messages:
        return jsonify({'success': False, 'messages': messages}), 400
    question, written = before_writing(worker, txn_type, amount, on_date)
    if question:
        return question

    label = TRANSACTION_TYPE_LABELS[txn_type]
    note = (request.form.get('description') or '').strip() or label
    txn = WorkerTransaction(
        worker_id=worker.id, txn_type=txn_type, amount=amount, date=on_date,
        description=note, created_by=current_user.id,
        account_id=worker.account_id,
        payment_mode=mode, reference_no=reference, created_at=_pressed_at(),
    )
    db.session.add(txn)
    written(txn)

    # Money booked by somebody who is not an administrator should be visible
    # to one without their having to go looking, the same way attendance
    # marked at a site is.
    if not current_user.is_admin:
        notify_admin(
            f'{worker.full_name} ({worker.worker_id}){NOTE_DASH}{label}',
            f'{current_user.full_name} · {money.money(amount)} · scanner',
            category='transaction',
        )

    db.session.commit()
    booked = [{'category': 'success',
               'text': f'{label} {money.money(amount)} recorded for '
                       f'{worker.full_name}.'}]
    # At the gate as much as anywhere: if that month has been paid out, the
    # payroll figure will not move and the person holding the phone should
    # hear it now rather than wonder later.
    effect = _payroll_effect_note(worker, on_date, txn_type)
    if effect:
        booked.append({'category': 'warning', 'text': effect})
    return jsonify({
        'success': True,
        'messages': booked,
        'transaction': {
            'id': txn.id,
            'type': txn_type,
            'label': label,
            'amount': amount,
            'amount_text': money.money(amount),
            'date': on_date.isoformat(),
            'payment_mode': mode,
            'mode_label': PAYMENT_MODE_LABELS.get(mode or '', ''),
            'reference_no': reference,
            # The scanner offers the worker standing in front of it the
            # chance to confirm on the spot, which is the only moment both
            # people are present.
            'needs_ack': txn_type in TRANSACTION_SETTLEMENT_TYPES
            or txn_type in TRANSACTION_DEDUCTION_TYPES,
        },
    })


@app.route('/api/transaction_ack/<int:txn_id>', methods=['POST'])
@login_required
def api_transaction_ack(txn_id):
    """Confirm a payment from the scanner, without navigating.

    Same reason the rest of the scanner answers in JSON: a page load costs
    about a second of black preview and there is a queue at the gate. The
    moment to take a confirmation is while both people are still standing
    there, so it has to cost nothing.
    """
    txn = tenant_get(WorkerTransaction, txn_id)
    if not txn or not may_acknowledge(current_user, txn):
        return jsonify({'success': False,
                        'message': 'Please ask the owner to '
                                   'make changes.'}), 403
    if txn.status == 'cancelled':
        return jsonify({'success': False,
                        'message': 'That entry was cancelled.'}), 400
    if not txn.acknowledged_at:
        txn.acknowledged_at = now_ist()
        txn.acknowledged_by = current_user.id
        db.session.commit()
    return jsonify({'success': True, 'id': txn.id})


@app.route('/api/mark_attendance', methods=['POST'])
@login_required
def api_mark_attendance():
    """JSON wrapper around mark_attendance for the scanner screen.

    Posting the normal form would navigate, and a screen swap tears down the
    camera stream (roughly a second of black preview per worker). This reuses
    the exact same validation/persistence path — it just reports the outcome as
    JSON, along with refreshed header counts and the worker's new state, so the
    scanner can update in place and stay live.
    """
    mark_attendance()  # validates, persists and flashes; its redirect is unused
    messages = _said_now()
    succeeded = not any(m['category'] in ('error', 'restricted') for m in messages)

    # Mirror the date the mark was actually applied to, so backdated marking
    # from the roster refreshes the row the user is looking at.
    try:
        on_date = datetime.strptime(request.form['date'], '%Y-%m-%d').date()
    except (KeyError, ValueError):
        on_date = today_ist()

    worker_id = parse_int(request.form.get('worker_id'))
    record = None
    worker = None
    if worker_id:
        record = AttendanceRecord.query.filter_by(worker_id=worker_id, date=on_date).first()
        worker = tenant_get(Worker, worker_id)

    return jsonify({
        'success': succeeded,
        'messages': messages,
        'stats': _scan_stats(on_date),
        'attendance': _attendance_state(record),
        'row': {
            'id': worker_id,
            'status': record.status if record else None,
            'half': bool(record and record.is_half_day),
            'open': _shift_is_open(record),
            'meta': attendance_row_meta(worker, record) if worker else None,
        },
        # Full day state so the day panel refreshes from this one response.
        'day': _day_payload(on_date),
    })

# ============================================================
# Notifications (Admin)
# ============================================================

# The dash that separates the subject of a notification from its outcome —
# "Ravi Kumar (W-014) — present". Folding a run depends on being able to tell
# the two apart, so the writer and the reader share one constant.
NOTE_DASH = ' — '

# Stored outcomes are the raw attendance statuses. These are the display keys
# that the Hindi table knows; anything not listed is shown as stored.
NOTE_OUTCOMES = {
    'present': 'Present',
    'absent': 'Absent',
    'late': 'Late',
    'leave': 'Leave',
    'on leave': 'Leave',
    'half_day': 'Half Day',
    'half day': 'Half Day',
    'checked out': 'Checked Out',
    'new worker': 'New worker',
    'came back': 'Came back',
}

# How many names a folded line spells out before it starts counting.
NOTE_NAMES_SHOWN = 4

# bulk.py writes one notification for a whole bulk action, so its subject is
# already a count rather than a name: "6 workers — present". Recognising that
# lets the reader rebuild the sentence in the interface language instead of
# printing the stored English noun — the count is the same shape as a folded
# run, so it takes the same branch.
NOTE_COUNT_SUBJECT = re.compile(r'^(\d+)\s+workers?$', re.I)


def notification_day_label(day, today):
    """"Today", "Yesterday", or the date itself."""
    delta = (today - day).days
    if delta == 0:
        return 'Today'
    if delta == 1:
        return 'Yesterday'
    return None          # the template formats the date through ldate


def group_notifications(items, today):
    """Group the feed by day and fold a run from one action into one line.

    Rows arrive newest first. A site user marking six workers one after
    another writes six rows that differ only in the name, and reading them
    meant reading the same sentence six times. A folded line is still every
    one of those rows: it carries all their ids, so selecting it selects the
    whole run, and it names the workers underneath rather than hiding them.

    Only an unbroken run of rows sharing the same category, the same body and
    the same outcome folds. Anything the writer did not shape that way — an
    older row, a row from somewhere else in the app — has no outcome to match
    on and stays a line of its own.
    """
    groups = []
    for item in items:
        day = item.created_at.date()
        if not groups or groups[-1]['date'] != day:
            groups.append({
                'date': day,
                'label': notification_day_label(day, today),
                'rows': [],
            })
        rows = groups[-1]['rows']

        title = (item.title or '').strip()
        # Rows written before notifications were reworked carry an
        # "Attendance: " prefix that the writer no longer adds. Left on,
        # it rides into the subject and shows up as the one piece of
        # English on an otherwise Hindi screen, in front of a man's name.
        for stale_prefix in ('Attendance: ', 'Transaction: '):
            if title.startswith(stale_prefix):
                title = title[len(stale_prefix):]
                break
        subject, dash, outcome = title.partition(NOTE_DASH)
        outcome = outcome.strip()
        key = (item.category, item.body or '', outcome) if dash and outcome else None

        previous = rows[-1] if rows else None
        if key and previous and previous['key'] == key:
            previous['ids'].append(item.id)
            previous['names'].append(subject.strip())
            previous['unread'] = previous['unread'] or not item.is_read
            continue


        subject = subject.strip()
        already_counted = NOTE_COUNT_SUBJECT.match(subject) if key else None
        rows.append({
            'key': None if already_counted else key,   # never fold a count
            'ids': [item.id],
            'names': [] if (already_counted or not key) else [subject],
            'stated': int(already_counted.group(1)) if already_counted else 0,
            'title': item.title,
            'outcome': NOTE_OUTCOMES.get(outcome.lower(), outcome),
            'body': item.body or '',
            'category': item.category,
            'created_at': item.created_at,
            'unread': not item.is_read,
        })

    for group in groups:
        for row in group['rows']:
            # What the line stands for: the records folded into it, or the
            # number a bulk notification already states.
            row['count'] = row['stated'] or len(row['ids'])
            # The names line says who is behind a folded line. An unfolded
            # row already has its name in the title, so listing it underneath
            # would print the same name twice. Forty names is the wall the
            # folding was meant to remove, so name enough to recognise the
            # run and count the rest.
            names = row['names'] if len(row['ids']) > 1 else []
            row['shown'] = names[:NOTE_NAMES_SHOWN]
            row['more'] = max(0, len(names) - NOTE_NAMES_SHOWN)
    return groups


@app.route('/notifications')
@admin_required
def notifications():
    items = listed_notes().order_by(Notification.created_at.desc()).limit(100).all()
    cards = bell_notices()
    return render_template('notifications.html', payment_modes=PAYMENT_MODE_LABELS,
                           notifications=items, **cards, nothing_waits=not any(cards.values()),
                           groups=group_notifications(items, today_ist()))

@app.route('/notifications/mark_read', methods=['POST'])
@admin_required
def notifications_mark_read():
    # One by one: an update for them all is not kept to one business, as a
    # question is (tenancy.py). It marked those of every other owner as read.
    for note in listed_notes().filter_by(is_read=False):
        note.is_read = True
    # The cards stay, but the number on the bell goes. A new note each time: by
    # that a phone knows that the Home it keeps is an old one (phone_pages).
    for card, much in cards_to_read().items():
        for note in Notification.query.filter_by(category=SEEN + card):
            db.session.delete(note)
        db.session.add(Notification(title='Marked as read', body=str(much), category=SEEN + card, is_read=True))
    db.session.commit()
    flash('Marked as read.', 'success')
    return redirect(url_for('notifications'))

# ============================================================
# Professional Worker PDF Report
# ============================================================

@app.route('/worker/<int:worker_id>/report')
@admin_required
def worker_report(worker_id):
    worker = tenant_get_or_404(Worker, worker_id)
    today = today_ist()

    # Attendance summary for the last 6 months
    monthly_history = []
    for offset in range(5, -1, -1):
        anchor_month = (today.month - offset - 1) % 12 + 1
        anchor_year = today.year + ((today.month - offset - 1) // 12)
        m_start = date(anchor_year, anchor_month, 1)
        _, m_days = _cal.monthrange(anchor_year, anchor_month)
        m_end = date(anchor_year, anchor_month, m_days)
        if m_end < worker.pay_start:
            continue
        records = AttendanceRecord.query.filter(
            AttendanceRecord.worker_id == worker.id,
            AttendanceRecord.date >= m_start,
            AttendanceRecord.date <= m_end,
        ).all()
        att = calculate_attendance_summary(records)
        pay = calculate_pay_summary(worker, records, m_start, m_end)
        monthly_history.append({
            'label': f'{MONTH_NAMES[anchor_month - 1]} {anchor_year}',
            'att': att,
            'pay': pay,
        })

    _, month_days = _cal.monthrange(today.year, today.month)
    leave_balance = None
    if worker.pay_type == 'monthly' and worker.leave_policy_enabled:
        leave_balance = calculate_leave_balance(
            worker, today.replace(day=1), today.replace(day=month_days)
        )

    all_transactions = WorkerTransaction.query.filter_by(
        worker_id=worker.id
    ).order_by(WorkerTransaction.date.desc()).all()

    # Each saved month and the word for it. The wages given on his account are
    # in the list above already, so the twelve months ask for nothing more.
    on_account = {}
    for t in _since_account_start(worker, all_transactions):
        if t.is_settlement and t.status == 'active':
            counts = pay_month(worker, t.date)
            on_account[counts] = on_account.get(counts, 0.0) + float(t.amount or 0)
    payroll_history = [
        (p, PAYMENT_STATE_WORDS[wage_received(
            p, float(p.net_pay or 0), on_account.get(date(p.year, p.month, 1), 0.0))[1]])
        for p in PayrollRecord.query.filter_by(worker_id=worker.id).order_by(
            PayrollRecord.year.desc(), PayrollRecord.month.desc()).limit(12)]

    # Salary policy and this month's derived figures. Only meaningful for a
    # fixed monthly salary — a daily or hourly worker has no derived daily
    # rate, no basis and no joining-date proration to report.
    salary_breakdown = None
    salary_policy_rows = None
    if worker.pay_type == 'monthly':
        _ps = today.replace(day=1)
        _pe = today.replace(day=month_days)
        _recs = AttendanceRecord.query.filter(
            AttendanceRecord.worker_id == worker.id,
            AttendanceRecord.date >= _ps, AttendanceRecord.date <= _pe).all()
        salary_breakdown = _salary_of_month(worker, _recs, _ps, _pe)
        salary_policy_rows = salary.describe(dict(salary_breakdown['policy'], round_last=_round_answer()[0]))

    return render_template('worker_report.html',
                           worker=terms.on(worker, today),
                           monthly_history=monthly_history,
                           salary_breakdown=salary_breakdown,
                           salary_policy_rows=salary_policy_rows,
                           salary_basis_label=salary.LABELS['salary_basis'].get(
                               (salary_breakdown or {}).get('salary_basis', 'fixed'), 'Fixed days'),
                           leave_balance=leave_balance,
                           all_transactions=all_transactions,
                           payroll_history=payroll_history,
                           type_labels=TRANSACTION_TYPE_LABELS,
                           month_names=MONTH_NAMES,
                           today=today,
                           date=ISTDate)


# ============================================================
# Salary calculation policy
# ============================================================

def _salary_policy_from_form(form, prefix=''):
    """Read a policy out of posted form fields.

    Returns a plain dict; validation and clamping happen once in
    salary.normalise_policy rather than being repeated here.
    """
    def field(name, default=None):
        return form.get(prefix + name, default)

    raw = {
        'salary_basis': field('salary_basis'),
        'basis_days': field('basis_days'),
        'rounding': field('rounding'),
        'rounding_stage': field('rounding_stage'),
        'joining_mode': field('joining_mode'),
        'paid_leave_enabled': field('paid_leave_enabled') == 'on',
        'monthly_leave_allowance': field('monthly_leave_allowance'),
        'leave_carry_forward': field('leave_carry_forward') == 'on',
        'absence_deduction_enabled': field('absence_deduction_enabled') == 'on',
        'calculation_method': field('calculation_method'),
        'unmarked_days': field('unmarked_days'),
    }
    rate = (field('deduction_rate') or '').strip()
    # Blank means "derive it from the salary"; the engine reads None that way.
    raw['deduction_rate'] = rate if rate else None
    return salary.normalise_policy(raw)


def _save_salary_policy(worker_id, new_policy, actor_id):
    """Write a policy row and record what changed.

    worker_id None is the company-wide default. The audit rows are what make
    a later question like "who turned absence deduction on in March"
    answerable.
    """
    row = SalaryPolicy.query.filter_by(worker_id=worker_id).first()
    before = salary.normalise_policy(row) if row else salary.normalise_policy(None)

    if not row:
        row = SalaryPolicy(worker_id=worker_id)
        db.session.add(row)

    for field_name in salary.POLICY_FIELDS:
        setattr(row, field_name, new_policy[field_name])
    row.updated_by = actor_id

    for field_name, old, new in salary.policy_differences(before, new_policy):
        db.session.add(SalaryPolicyAudit(
            worker_id=worker_id, field=field_name,
            old_value=str(old)[:60], new_value=str(new)[:60],
            changed_by=actor_id,
        ))
    return row


@app.route('/settings/salary-policy', methods=['POST'])
@admin_required
def settings_salary_policy():
    """Company-wide salary calculation policy."""
    policy = _salary_policy_from_form(request.form)
    _save_salary_policy(None, policy, current_user.id)
    db.session.commit()
    flash('Salary calculation policy saved. Payroll already marked paid is not affected.',
          'success')
    return redirect(url_for('settings') + '#section-salary')


def _absence_effect(answer):
    """[(worker, owed now, owed under this answer)] for whoever it changes."""
    today = today_ist()
    people = (Worker.query.filter(db.or_(Worker.pay_type == 'monthly',
                                         Worker.id.in_(db.session.query(WorkerTerms.worker_id))),
                                  Worker.status.in_(('active', 'inactive')))
              .order_by(Worker.full_name, Worker.id).limit(DUES_WORKER_CAP).all())
    _prefetch_dues_months(people, today)
    now = [worker_ledger(w)['outstanding'] for w in people]
    saved, g._absence_answer = _absence_answer(), answer
    then = [worker_ledger(w)['outstanding'] for w in people]
    g._absence_answer = saved
    return [row for row in zip(people, now, then) if abs(row[1] - row[2]) > 0.005]


def _owed_under(answer, asked, people):
    """[(worker, owed now, owed under this answer)] for whoever it changes. `asked`:
    the function that says what the answer is now (_round_answer), whose word is
    changed for the length of this."""
    today, allocation = today_ist(), _dues_allocation()
    _prefetch_dues_months(people, today)
    given = ledger.money_of(people, today)

    def owed():
        return [worker_ledger(w, allocation=allocation, money=given[w.id])['outstanding'] for w in people]
    now, saved = owed(), asked()
    setattr(g, asked.__name__, answer)
    then = owed()
    setattr(g, asked.__name__, saved)
    return sorted((row for row in zip(people, now, then) if abs(row[1] - row[2]) > 0.005),
                  key=lambda row: (row[0].full_name, row[0].id))


def _round_effect(answer):
    return _owed_under(answer, _round_answer, workers_with_accounts()[0])


def _fine_effect(answer):
    """Only whoever has such a day, since the first month either answer is for."""
    first = [day for how, day in (_fine_answer(), answer) if how == 'day']
    return _owed_under(answer, _fine_answer, [worker for worker, _ in fines_above_pay(min(first))]) if first else []


def _write_rules(new):
    """The owner's answers, {field: value}, on the row of the business, with a line in
    the list of changes for each that is another than it was."""
    row = CompanySetting.query.first()
    if not row:
        row = CompanySetting()
        db.session.add(row)
    for field, value in new.items():
        old = getattr(row, field)
        if old != value:
            db.session.add(SalaryPolicyAudit(
                field=field, old_value='' if old is None else str(old),
                new_value='' if value is None else str(value), changed_by=current_user.id))
            setattr(row, field, value)
    db.session.commit()


@app.route('/settings/round', methods=['GET', 'POST'])
@admin_required
def settings_round():
    """What to do with paise in the sum that is handed over: up, down, to the
    nearest rupee, or leave them. The setting there was before works on the day's
    rate and line by line, and does not reach this sum.

    Shows whose balance would change, from what to what, before it is saved."""
    today = today_ist()
    this_month = today.replace(day=1)
    months = {'last': (this_month - timedelta(days=1)).replace(day=1), 'this': this_month,
              'next': (this_month + timedelta(days=32)).replace(day=1)}
    row = CompanySetting.query.first()
    how, first = (row.round_last, row.round_from) if row else (None, None)
    changes = None
    if request.method == 'POST':
        how = request.form.get('how')
        if how not in salary.LABELS['round_last']:
            flash('Choose one of the four.', 'error')
            return redirect(url_for('settings_round'))
        start = request.form.get('start')
        first = None if how == 'keep' else first if start == 'kept' and first else months.get(start, this_month)
        changes = _round_effect((how, first) if first else (None, None))
        if request.form.get('sure') == '1' or not changes:
            _write_rules({'round_last': how, 'round_from': first})
            flash({'up': 'Saved: what is handed over is rounded up to whole rupees.',
                   'down': 'Saved: what is handed over is rounded down to whole rupees.',
                   'nearest': 'Saved: what is handed over is rounded to the nearest rupee.',
                   'keep': 'Saved: sums stay as they come, paise and all.'}[how], 'success')
            return redirect(url_for('payroll'))
    else:
        # Wages of the month before are often handed over in the first days of this one.
        start = (next((name for name, day in months.items() if day == first), 'kept') if first
                 else 'last' if today.day <= 15 else 'this')
    return render_template('round_off.html', how=how, first=first, start=start, months=months, changes=changes,
                           whole_already=any(abs(was - round(was)) < 0.005 for _worker, was, _will in changes or ()),
                           labels=salary.LABELS['round_last'])


@app.route('/settings/late-fine', methods=['GET', 'POST'])
@admin_required
def settings_late_fine():
    """How much of a day the fine for coming late may take: not more than the day was
    worth, or all of it. The rule a new worker gets has the limit in it; for whoever
    was here before, only the owner can say.

    Shows the days it is about, and whose balance would change, before it is saved."""
    this_month = today_ist().replace(day=1)
    months = {'last': (this_month - timedelta(days=1)).replace(day=1), 'this': this_month}
    row = CompanySetting.query.first()
    how, first = (row.fine_stops, row.fine_stops_from) if row else (None, None)
    above, changes = fines_above_pay(months['last']), None
    if request.method == 'POST':
        how = request.form.get('how')
        if how not in salary.LABELS['fine_stops']:
            flash('Choose one of the two.', 'error')
            return redirect(url_for('settings_late_fine'))
        start = request.form.get('start')
        first = None if how == 'keep' else first if start == 'kept' and first else months.get(start, this_month)
        changes = _fine_effect((how, first))
        if request.form.get('sure') == '1' or not changes:
            _write_rules({'fine_stops': how, 'fine_stops_from': first})
            flash({'day': 'Saved: the fine of a day is not more than that day\'s pay.',
                   'keep': 'Saved: the whole fine is cut, even above that day\'s pay.'}[how], 'success')
            return redirect(url_for('payroll'))
    elif first:
        start = next((name for name, day in months.items() if day == first), 'kept')
    else:
        # So that every day on the list is in it.
        start = 'last' if any(day < this_month for _, days in above for day, _, _ in days) else 'this'
    return render_template('late_fine.html', how=how, first=first, start=start, months=months, above=above, changes=changes,
                           labels=salary.LABELS['fine_stops'],
                           newer=Worker.query.filter(Worker.status == 'active', Worker.late_policy_enabled.is_(True),
                                                     Worker.late_free_minutes.isnot(None)).first() is not None)


@app.route('/settings/shift', methods=['GET', 'POST'])
@admin_required
def settings_shift():
    """The hours of the place and what lateness costs. For new workers: those
    who are here already are changed on the next screen, if the owner wants."""
    if request.method == 'POST':
        start, end = parse_time_or(request.form.get('start')), parse_time_or(request.form.get('end'))
        kind = request.form.get('fine_type')
        kind = kind if kind in LATE_KINDS else None
        fine, wrong = clean_rate(request.form.get('fine') if kind else None)
        method = request.form.get('holiday_method')
        method = method if method in HOLIDAY_METHODS else None
        percent = min(max(parse_float(request.form.get('holiday_percent'), 0.0) or 0.0, 0.0), 500.0) if method else None
        if method and not percent and not wrong:
            wrong = 'Write how much the extra is, or choose nothing extra.'
        if not start or not end or start == end:
            wrong = 'Write when work starts and when it ends.'
        elif kind and not wrong and not fine:
            wrong = 'Write how much the fine is, or choose no fine.'
        if wrong:
            flash(wrong, 'error')
            return redirect(url_for('settings_shift'))
        _write_rules({'shift_start': start, 'shift_end': end, 'late_fine_type': kind, 'late_fine': fine if kind else None,
                      'late_free_minutes': min(max(parse_int(request.form.get('free'), 0), 0), 120),
                      'overtime_after_minutes': min(max(parse_int(request.form.get('over'), 15), 0), 120),
                      'holiday_method': method, 'holiday_percent': percent})
        flash('Saved. A new worker gets these hours by themselves.', 'success')
        return redirect(url_for('settings_shift'))
    shift = company_shift()
    people = Worker.query.filter(Worker.pay_type.in_(('daily', 'monthly')), Worker.status == 'active').count()
    return render_template('shift.html', shift=shift, people=people, applied=_shift_applied(shift.row),
                           date=date)


def _shift_applied(row):
    """What was last put on the workers who were here, or None."""
    try:
        return json.loads(row.shift_applied) if row and row.shift_applied else None
    except ValueError:
        return None


#: What can be put on the workers who are here, and the fields that carry it.
SHIFT_PARTS = {
    'hours': ('start_time', 'end_time'),
    'free': ('late_free_minutes',),
    'fine': ('late_policy_enabled', 'late_deduction_type', 'late_deduction_per_day'),
    'over': ('overtime_after_minutes',),
    'holiday': ('closure_extra_pay_enabled', 'closure_calculation_method', 'closure_extra_percentage', 'closure_by_shift'),
}


def _company_terms(parts):
    """{field: value} of the chosen parts, as they go on a worker's row."""
    shift = company_shift()
    row = shift.row
    kind = row.late_fine_type
    values = {'start_time': row.shift_start, 'end_time': row.shift_end,
              'late_free_minutes': row.late_free_minutes or 0, 'overtime_after_minutes': shift.over,
              'late_policy_enabled': bool(kind), 'late_deduction_type': kind or 'day',
              'late_deduction_per_day': row.late_fine if kind else None,
              'closure_by_shift': True, **vars(shift.holiday)}
    return {field: values[field] for part in SHIFT_PARTS if part in parts for field in SHIFT_PARTS[part]}


def _put_on(worker, values, day):
    """Give a worker these from a day on, and write it in his list of changes.
    (the first day, what he had), or None when he had them already.

    Not from inside a month that is paid: from the day after it."""
    paid = last_paid_day(worker)
    begins = max(day, worker.pay_start or day, min(paid + timedelta(days=1), today_ist()) if paid else day)
    before = terms.of(worker)
    logged = {field: getattr(worker, field) for field, _ in WORKER_TRACKED_FIELDS}
    had = {field: before[field] for field in values if getattr(worker, field) != values[field]}
    for field, value in values.items():
        setattr(worker, field, value)
    if not change_terms(worker, before, begins):
        return None
    worker.updated_at = now_ist()
    log_worker_changes(worker, logged, begins)
    return begins, had


def _shift_effect(people, values, day):
    """[(worker, hours before, first day, owed now, owed then)]: worked out by
    really doing it, and then taking it back."""
    ids = [w.id for w in people]
    now = {w.id: worker_ledger(w)['outstanding'] for w in people}
    was = {w.id: (w.start_time, w.end_time, w.late_free_minutes) for w in people}
    found = {}
    for worker in people:
        put = _put_on(worker, values, day)
        if put:
            found[worker.id] = (put[0], worker_ledger(worker)['outstanding'])
    db.session.rollback()
    terms.forget()
    people = {w.id: w for w in Worker.query.filter(Worker.id.in_(ids))}
    return [(people[i], was[i], found[i][0], now[i], found[i][1]) for i in ids if i in found]


@app.route('/settings/shift/workers', methods=['GET', 'POST'])
@admin_required
def settings_shift_workers():
    """Put the hours of the place on workers who are here already: which of
    them, from which day, and what it does to what each is owed, before a
    thing is saved."""
    shift = company_shift()
    if not shift.kept:
        flash('Write the hours of the place first.', 'error')
        return redirect(url_for('settings_shift'))
    today = today_ist()
    people = (Worker.query.filter(Worker.pay_type.in_(('daily', 'monthly')), Worker.status == 'active')
              .order_by(Worker.full_name, Worker.id).all())
    # Taking away a fine or an extra somebody has by himself is not suggested.
    parts = [p for p in SHIFT_PARTS if (p != 'fine' or shift.fined.late_policy_enabled)
             and (p != 'holiday' or shift.holiday.closure_extra_pay_enabled)]
    chosen, day, effect = set(), today, None
    if request.method == 'POST':
        chosen = {parse_int(i, 0) for i in request.form.getlist('ids')}
        parts = [p for p in SHIFT_PARTS if p in request.form.getlist('parts')]
        day = {'month': today.replace(day=1), 'date': parse_date_or(request.form.get('day'))}.get(
            request.form.get('from'), today)
        some = [w for w in people if w.id in chosen]
        wrong = ('Choose at least one worker.' if not some else 'Choose what to put on them.' if not parts
                 else 'Choose the day the change begins.' if not day
                 else 'That day is too far ahead.' if day > today + timedelta(days=366) else None)
        if wrong:
            flash(wrong, 'error')
        elif request.form.get('sure') == '1':
            done, values = {}, _company_terms(parts)
            for worker in some:
                put = _put_on(worker, values, day)
                if put:
                    done[worker.worker_id] = {'from': put[0].isoformat(), 'had': put[1]}
            if done:
                shift.row.shift_applied = json.dumps({'on': today.isoformat(), 'day': day.isoformat(),
                                                      'put': _as_kept(values), 'workers': done})
            db.session.commit()
            flash(f'Put on {len(done)} worker(s).', 'success')
            return redirect(url_for('settings_shift'))
        else:
            effect = _shift_effect(some, _company_terms(parts), day)
            if not effect:
                flash('They have these already. Nothing to change.', 'info')
    return render_template('shift_workers.html', shift=shift, people=people, chosen=chosen, parts=parts, day=day,
                           today=today, effect=effect)


def _as_kept(values):
    return {field: value.strftime('%H:%M') if hasattr(value, 'strftime') else value for field, value in values.items()}


@app.route('/settings/shift/undo', methods=['POST'])
@admin_required
def settings_shift_undo():
    """Back to what each had, from the day it was changed. What the owner has
    changed by hand since stays as he left it."""
    row = CompanySetting.query.first()
    applied = _shift_applied(row)
    if not applied:
        flash('This has been answered already.', 'info')
        return redirect(url_for('settings_shift'))
    count = 0
    for worker in Worker.query.filter(Worker.worker_id.in_(list(applied['workers']) or [''])):
        mine, held = applied['workers'][worker.worker_id], terms.of(worker)
        back = {field: value for field, value in mine['had'].items() if held[field] == applied['put'].get(field)}
        for field in terms.TIMES:
            if back.get(field):
                back[field] = parse_time_or(back[field])
        count += bool(back and _put_on(worker, back, parse_date_or(mine['from'], today_ist())))
    row.shift_applied = None
    db.session.commit()
    flash(f'Put back on {count} worker(s).', 'success')
    return redirect(url_for('settings_shift'))


@app.route('/settings/absence', methods=['GET', 'POST'])
@admin_required
def settings_absence():
    """Does a day away cost a monthly worker anything? Only the owner knows.

    Shows whose balance would change, from what to what, before it is saved.
    """
    this_month = today_ist().replace(day=1)
    next_month = (this_month + timedelta(days=32)).replace(day=1)
    rule, first, free = _absence_answer()
    changes = None
    if request.method == 'POST':
        rule = request.form.get('rule')
        if rule not in ('cut', 'full'):
            flash('Choose one: cut the day, or pay the full salary.', 'error')
            return redirect(url_for('settings_absence'))
        free = max(0, min(15, parse_int(request.form.get('free_days'), 0))) if rule == 'cut' else None
        start = request.form.get('start')
        first = {'next': next_month, 'all': None, 'kept': first}.get(start, this_month)
        changes = _absence_effect((rule, first, free))
        if request.form.get('sure') == '1' or not changes:
            _write_rules({'absence_rule': rule, 'absence_from': first, 'absence_free_days': free})
            flash('Saved: a day absent is cut from the monthly salary.' if rule == 'cut'
                  else 'Saved: monthly workers get the full salary even when absent.', 'success')
            return redirect(url_for('payroll'))
    else:
        start = 'this' if not rule or first == this_month else 'next' if first == next_month else 'all' if not first else 'kept'
    if free is None:
        # What most of them already have on their own record.
        quotas = [w.allowed_leaves_per_month or 0 for w in Worker.query.filter_by(pay_type='monthly', status='active')]
        free = max(set(quotas), key=quotas.count) if quotas else 0
    policy = salary.normalise_policy(SalaryPolicy.query.filter_by(worker_id=None).first())
    return render_template('absence.html', rule=rule,
                           basis=policy['basis_days'] if policy['salary_basis'] == 'fixed' else None, first=first, start=start, free=free, changes=changes,
                           this_month=this_month, next_month=next_month,
                           own_rule=SalaryPolicy.query.filter(SalaryPolicy.worker_id.isnot(None)).count())


@app.route('/worker/<int:worker_id>/salary-policy', methods=['POST'])
@admin_required
def worker_salary_policy(worker_id):
    """Per-worker override, or clearing it to fall back to the company rule."""
    worker = tenant_get_or_404(Worker, worker_id)

    if request.form.get('clear_override') == '1':
        row = SalaryPolicy.query.filter_by(worker_id=worker.id).first()
        if row:
            db.session.add(SalaryPolicyAudit(
                worker_id=worker.id, field='override',
                old_value='set', new_value='cleared', changed_by=current_user.id))
            db.session.delete(row)
            db.session.commit()
        flash(f'{worker.full_name} now follows the company salary policy.', 'success')
        return redirect(url_for('worker_profile', worker_id=worker.id))

    policy = _salary_policy_from_form(request.form)
    _save_salary_policy(worker.id, policy, current_user.id)
    db.session.commit()
    flash(f'Salary policy saved for {worker.full_name}.', 'success')
    return redirect(url_for('worker_profile', worker_id=worker.id))


@app.route('/api/salary-preview/<int:worker_id>')
@admin_required
def api_salary_preview(worker_id):
    """What this worker would be paid under a policy, before anything is saved.

    Takes the policy from the query string so the settings screen can show the
    effect of a change the employer has not committed yet.
    """
    worker = tenant_get_or_404(Worker, worker_id)
    today = today_ist()
    try:
        month = max(1, min(12, int(request.args.get('month', today.month))))
        year = max(2020, min(2099, int(request.args.get('year', today.year))))
    except (TypeError, ValueError):
        month, year = today.month, today.year

    start = date(year, month, 1)
    end = date(year, month, _cal.monthrange(year, month)[1])

    if request.args.get('salary_basis'):
        policy = _salary_policy_from_form(request.args)
    else:
        policy = resolve_salary_policy(worker, start)

    records = AttendanceRecord.query.filter(
        AttendanceRecord.worker_id == worker.id,
        AttendanceRecord.date >= start,
        AttendanceRecord.date <= end,
    ).all()
    balance = calculate_leave_balance(worker, start, end)
    breakdown = salary.compute(worker, policy, records, start, end,
                               carried_leave_balance=balance['balance_before'])

    breakdown['worker_name'] = worker.full_name
    breakdown['worker_code'] = worker.worker_id
    breakdown['join_date'] = worker.join_date.isoformat() if worker.join_date else None
    breakdown['period'] = f'{MONTH_NAMES[month - 1]} {year}'
    return jsonify(breakdown)


@app.route('/payroll/preview')
@admin_required
def payroll_preview():
    """What generating payroll would produce, before it is generated.

    Payroll could previously only be inspected by running it. This computes
    the same rows and sets each against whatever is already saved, so an
    employer can see what a policy change does to every worker — and which
    rows a generate would leave alone because they are already paid — before
    committing to it.
    """
    today = today_ist()
    try:
        month = max(1, min(12, int(request.args.get('month', today.month))))
        year = max(2020, min(2099, int(request.args.get('year', today.year))))
    except (TypeError, ValueError):
        month, year = today.month, today.year

    rows, totals, _ = _build_payroll_rows(month, year)
    saved = {
        p.worker_id: p
        for p in PayrollRecord.query.filter_by(month=month, year=year).all()
    }

    preview = []
    changed = 0
    frozen = 0
    for row in rows:
        worker = row['worker']
        record = saved.get(worker.id)

        if record and record.status == 'paid':
            # Already settled: a generate skips it, so there is nothing to
            # compare — show it as locked.
            state, delta = 'frozen', 0.0
            frozen += 1
        elif record:
            delta = round(row['net_pay'] - float(record.net_pay or 0), 2)
            state = 'changed' if abs(delta) > 0.009 else 'same'
            if state == 'changed':
                changed += 1
        else:
            state, delta = 'new', row['net_pay']

        preview.append({
            'worker': worker,
            'state': state,
            'delta': delta,
            'saved_net': float(record.net_pay) if record else None,
            'net_pay': row['net_pay'],
            'gross_pay': row['gross_pay'],
            'deductions': row['deductions'],
            'breakdown': row['pay_summary'].get('salary_breakdown'),
            'policy_rows': (salary.describe(row['pay_summary']['salary_breakdown']['policy'])
                            if row['pay_summary'].get('salary_breakdown') else None),
        })

    return render_template(
        'payroll_preview.html',
        preview=preview,
        totals=totals,
        month=month,
        year=year,
        month_name=MONTH_NAMES[month - 1],
        changed_count=changed,
        frozen_count=frozen,
        new_count=sum(1 for p in preview if p['state'] == 'new'),
    )


def _salary_csv_columns(worker, breakdown):
    """The salary-calculation columns for one CSV row.

    Returns blanks rather than zeros when the worker is not on a fixed
    monthly salary: a zero daily rate reads as a real figure, a blank cell
    reads as "does not apply".
    """
    if not breakdown:
        return [''] * 18
    b = breakdown
    return [
        worker.join_date.isoformat() if worker.join_date else '',
        f"{b['monthly_salary']:.2f}",
        salary.LABELS['salary_basis'].get(b['salary_basis'], b['salary_basis']),
        b['basis_days'],
        f"{b['daily_rate_exact']:.4f}",
        f"{b['daily_rate']:.2f}",
        b['total_calendar_days'],
        b['eligible_days'],
        b['present_days'] + b['late_days'],
        b['absent_days'],
        f"{b['leave_allowance']:g}",
        f"{b['paid_leave_used']:g}",
        f"{b['unpaid_leave_days']:g}",
        f"{b['deduction_days']:g}",
        f"{b['deduction_rate']:.2f}",
        f"{b['deduction_amount']:.2f}",
        f"{b['gross_eligible_salary']:.2f}",
        f"{b['net_payable']:.2f}",
    ]


def _salary_policy_csv_columns(policy):
    """The salary-policy columns for one export row.

    Blank for anyone not on a fixed monthly salary — the rules below simply
    do not apply to a daily or hourly worker.
    """
    if not policy:
        return [''] * 10
    return [
        salary.LABELS['salary_basis'].get(policy['salary_basis'], policy['salary_basis']),
        policy['basis_days'],
        salary.LABELS['rounding'].get(policy['rounding'], policy['rounding']),
        salary.LABELS['joining_mode'].get(policy['joining_mode'], policy['joining_mode']),
        'Yes' if policy['paid_leave_enabled'] else 'No',
        f"{policy['monthly_leave_allowance']:g}",
        'Yes' if policy['leave_carry_forward'] else 'No',
        'Yes' if policy['absence_deduction_enabled'] else 'No',
        ('' if policy['deduction_rate'] is None
         else f"{policy['deduction_rate']:.2f}"),
        salary.LABELS['calculation_method'].get(policy['calculation_method'],
                                                policy['calculation_method']),
    ]


class CalendarDay:
    """A day's dominant attendance status, for the month grid.

    The calendar partial reads only `.status`, so this stands in for a full
    AttendanceRecord and lets the month colours be derived from a grouped
    query rather than from every record in the month.
    """
    __slots__ = ('status',)

    def __init__(self, status):
        self.status = status

    @property
    def day_name(self):
        return (self.status or '').capitalize()


# ============================================================
# Interface language
# ============================================================

#: The session ends after thirty days and the login after a year. For somebody
#: who had not opened the app for a month it was English again, and so were the
#: reminders on the phone. So the language is kept as long as the login.
LANGUAGE_COOKIE = 'sw_lang'


def _current_lang():
    """The chosen language of this browser or phone, or English."""
    for lang in (session.get('lang'), request.cookies.get(LANGUAGE_COOKIE)):
        if lang in i18n.LANGUAGES:
            return lang
    return i18n.DEFAULT_LANGUAGE


@app.after_request
def _keep_language(response):
    lang = session.get('lang')
    if lang in i18n.LANGUAGES and request.cookies.get(LANGUAGE_COOKIE) != lang:
        response.set_cookie(LANGUAGE_COOKIE, lang, max_age=365 * 86400, secure=request.is_secure,
                            httponly=True, samesite='Lax')
    return response


@app.context_processor
def _inject_language():
    """Make _() and the language list available to every template.

    Beware: `{% set _ = list.append(x) %}` in a template shadows _() with
    None for the rest of that block. tests/test_i18n.py fails if any template
    does it — use a differently named throwaway.
    """
    lang = _current_lang()
    return {
        '_': lambda text: i18n.translate(text, lang),
        'noun': lambda word: i18n.bulk_noun(word, lang),
        'current_lang': lang,
        # When this copy was drawn. The phone keeps it and shows it later.
        'drawn_ms': int(time.time() * 1000),
        # What each kind of payment does, and its name, for one the server has
        # not seen yet (waiting.js).
        'money_kinds': {
            t: ('earning' if t in TRANSACTION_EARNING_TYPES
                else 'settlement' if t in TRANSACTION_SETTLEMENT_TYPES else 'deduction',
                i18n.translate(label, lang))
            for t, label in TRANSACTION_TYPE_LABELS.items()
        } if current_user.is_authenticated else {},
        'languages': i18n.LANGUAGES,
        'weekdays_short': i18n.weekday_names(lang, short=True),
        'otp_signin': sms_enabled(),
        # Shown on the sign-in screens only when set: a help number nobody
        # answers is worse than none.
        'support_whatsapp': ''.join(ch for ch in os.environ.get('SUPPORT_WHATSAPP', '') if ch.isdigit()),
    }


@app.template_filter('ldate')
def _ldate(value, fmt='%d %b %Y'):
    """strftime with the day and month names in the interface language."""
    return i18n.format_date(value, fmt, _current_lang())


@app.template_filter('dayline')
def _dayline(value):
    """A date as headers show it: "Tue, 10 Nov 2026" / "मंगल, 10 नवंबर 2026".

    Day first, the Indian order. It used to read "Tuesday, November 10,
    2026", the American one. Hindi keeps the whole month name: the short
    Hindi forms ("नव") are not how anyone writes a date.
    """
    lang = _current_lang()
    fmt = '%a, %d %b %Y' if lang == i18n.DEFAULT_LANGUAGE else '%a, %d %B %Y'
    return i18n.format_date(value, fmt, lang).replace(' 0', ' ', 1)


@app.template_filter('plain')
def _plain(value):
    """A number as a person writes it: 500 and 12.5, never 500.0 or 2.0.

    Nothing is rounded, so a box that is saved again without being touched
    sends back the very figure it was given.
    """
    if value is None or isinstance(value, bool) or value == '':
        return '' if value is None else value
    try:
        amount = Decimal(str(value))
    except (ArithmeticError, ValueError):
        return value
    if not amount.is_finite():
        return value
    return format(amount.normalize(), 'f') if amount else '0'


# One way to write a rupee, everywhere. See money.py for why there were four.
app.add_template_filter(money.money, 'money')
app.add_template_filter(money.money0, 'money0')
app.add_template_filter(money.money2, 'money2')


@app.template_filter('lnote')
def _lnote(value):
    """One salary note, translated on its way to the screen.

    The English prose stays in the payroll snapshot as the audit record; only
    the displayed copy is translated, so a payslip saved months ago reads in
    whichever language the person viewing it chose.
    """
    return i18n.translate_note(value, _current_lang())


@app.template_filter('lnotes')
def _lnotes(value):
    """A run of salary notes joined into one paragraph, translated."""
    return i18n.translate_notes(value, _current_lang())


@app.template_filter('lfield')
def _lfield(field):
    """A policy field's name, in the interface language."""
    return i18n.translate(salary.field_label(field), _current_lang())


@app.template_filter('lvalue')
def _lvalue(value, field=''):
    """A stored audit value, in words and in the interface language."""
    if re.fullmatch(r'\d{4}-\d\d-\d\d', value or ''):
        return _ldate(date.fromisoformat(value))
    return i18n.translate(salary.value_label(field, value), _current_lang())


@app.template_filter('lparts')
def _lparts(value):
    """A dot-joined line whose pieces are translated one at a time.

    A notification's second line is assembled from whatever applied —
    "Dwarka Expressway Package 3 · qr scan". The site's name is the
    employer's own and must not be touched; "qr scan" and "bulk" are
    interface words and were reaching a Hindi screen in English. Each
    piece is looked up on its own and anything unknown passes through,
    which is what keeps the site name intact.
    """
    text = (value or '').strip()
    if not text:
        return text
    lang = _current_lang()

    def piece(part):
        part = part.strip()
        # An exact word first; failing that, a whole stored sentence, which
        # is how a notification written before the rework reads.
        said = i18n.translate(part, lang)
        if said == part and re.match(r'\d\d [A-Z][a-z]{2}, \d', part):
            return i18n.say_months(part, lang)       # when somebody signed in
        return said if said != part else i18n.translate_note(part, lang)

    return ' · '.join(piece(part) for part in text.split('·'))


@app.template_filter('lntitle')
def _lntitle(value):
    """A notification's first line, in the reader's language.

    The body has been translated piece by piece for a while — "bulk"
    becomes "एक साथ कई", "scanner" becomes "स्कैनर". The title never was:
    it is printed raw, and `lparts` would not help it because it splits on
    the dot and a title is joined by an em dash. So the line an owner
    actually reads on the notifications screen stayed in English:

        3 workers — present
        Ramesh Thapa (USC010) — half day

    The part after the dash is the whole point of the line, and the part
    before it is either somebody's name, which must not be touched, or a
    count and its noun.

    Stored titles are canonical English — see bulk._plural_en for why that
    matters — so this is a display-time lookup and nothing in the database
    changes.
    """
    text = (value or '').strip()
    lang = _current_lang()
    if not text or NOTE_DASH not in text:
        return i18n.translate(text, lang)
    head, _, tail = text.partition(NOTE_DASH)

    # The status or label: 'present', 'on leave', 'checked out', or a
    # transaction's proper name. Anything unknown passes through.
    said = i18n.translate(tail.strip(), lang)

    # '3 workers' -> '3 मज़दूर'. A name is left exactly as it was written.
    count = re.match(r'^(\d+)\s+(\S+)$', head.strip())
    if count:
        head = '%s %s' % (count.group(1),
                          i18n.bulk_noun(count.group(2), lang))
    return '%s%s%s' % (head, NOTE_DASH, said)


@app.template_filter('ltxn')
def _ltxn(value):
    """A transaction type as its proper label, in the reader's language.

    The profile screen title-cased the stored keyword instead of looking
    it up, so a wage payment read "Wage Payment" where every other screen
    says "Wages Paid" — the raw column with its underscore removed, which
    no dictionary can translate and which is not even the right words.
    """
    key = (value or '').strip()
    label = TRANSACTION_TYPE_LABELS.get(key)
    if not label:
        return i18n.translate(key.replace('_', ' ').lower(), _current_lang())
    return i18n.translate(label, _current_lang())


@app.template_filter('lsaid')
def _lsaid(txn):
    """What was written beside a payment. Nothing where the app wrote it by
    itself: the kind once more, in English, or which screen it came from."""
    said = (txn.description or '').strip()
    label = TRANSACTION_TYPE_LABELS.get(txn.txn_type, '')
    ours = (label, label.title(), txn.txn_type.replace('_', ' '), 'Added from the day view')
    return '' if said.lower() in [text.lower() for text in ours] else said


@app.template_filter('lterm')
def _lterm(value):
    """One stored keyword — permanent, active, daily — in the reader's words.

    These are columns the application itself wrote: a pay type, a status,
    an employee category. They were being printed raw, so a man reading
    the Hindi interface saw "permanent" and "daily" in the middle of his
    own language on the screens he looks at most.

    Lower-cased before the lookup because the same keyword has been
    entered with and without a capital over the years, and an unknown one
    falls through unchanged rather than disappearing. It stands by itself on
    the screen, so in English it begins with a capital: "Full time". In the
    middle of a sentence, |lower after this.
    """
    text = (value or '').strip()
    if not text:
        return text
    said = i18n.translate(text.replace('_', ' ').lower(), _current_lang())
    return said[0].upper() + said[1:]


@app.template_filter('lmod')
def _lmod(change):
    """One line of the list of changes: what kind, which field, from, to, note.

    Everything the application wrote is said in the reader's language; what the
    owner typed, a designation or a reason, is as it was typed."""
    lang = _current_lang()
    field = change.field_name or ''

    def said(value):
        if value is None or value == '' or field == HALF_SEEN:       # the note says it
            return None
        if field in LOGGED and LOGGED[field] in terms.TIMES:
            return value[:5]
        if re.fullmatch(r'-?\d+(\.\d+)?', value) and (field in RUPEE_FIELDS):
            return money.money(float(value))
        if field == 'Department':
            return _ldept(value)
        if field in ('Pay Type', 'Worker Category'):
            return _lterm(value)
        if field == 'Account Starts':       # kept as 2026-11-19; the last day, as 19 Nov 2026
            day = parse_iso_date(value)
            value = day.strftime('%d %b %Y') if day else value
        return i18n.say_months(i18n.translate_note(value, lang), lang)

    note = change.description or ''
    if note.endswith((' changed', ' marked')) or note.startswith('Attendance '):
        note = ''                                  # the line above says the same
    new = said(change.new_value)
    if change.mod_type == 'assignment':
        # Both are written by worker_assign, unless a note was typed there.
        if note == 'Assigned to ' + (change.new_value or '').replace(' / site ', ' and site '):
            note = i18n.say_place(note, lang)
        new = i18n.say_place(change.new_value, lang)
    elif change.mod_type == WRITTEN_DOWN or field in (HALF_SEEN, PENALTY_SAID):
        note = i18n.translate_note(note, lang)
    # What a field is called on the screens, where it was written down otherwise.
    named = {'Worker Category': 'Worker Type'}.get(field, field)
    return {'kind': i18n.translate(MOD_KINDS.get(change.mod_type, change.mod_type.replace('_', ' ').capitalize()), lang),
            'field': i18n.translate(named, lang), 'old': said(change.old_value), 'new': new,
            'note': i18n.translate(note, lang)}


#: The kinds of change, in the words the form offers them in.
MOD_KINDS = {
    'promotion': 'Promotion', 'salary_change': 'New rate', 'category_change': 'Pay type changed',
    'profile_edit': 'Details changed', 'attendance_edit': 'Attendance corrected',
    'leave_grant': 'Leave corrected', 'assignment': 'Assignment', 'bonus': 'Bonus',
    'incentive': 'Incentive', 'refreshment': 'Refreshment Allowance', 'extra_payment': 'Extra Payment',
    'other': 'Other Note', WRITTEN_DOWN: 'New worker',
}
RUPEE_FIELDS = ('Daily Rate', 'Monthly Salary', 'Hourly Rate', 'Project Rate', 'Overtime Rate',
                'Late Fine Rate', 'Old Balance', HALF_PAY)


@app.template_filter('ldept')
def _ldept(name):
    """A department on the screen. The six usual names are the application's
    and have a Hindi word; one that the owner made is as he wrote it."""
    return i18n.translate(name, _current_lang()) if name in USUAL_DEPARTMENTS else name


@app.template_filter('lpolicy')
def _lpolicy(value):
    """One value out of salary.describe(), translated for display."""
    return i18n.translate_policy(value, _current_lang())


@app.after_request
def _translate_json_messages(response):
    """Translate the notices a screen paints from JSON. English too: "1 worker".

    The attendance day view and the scanner build their own markup in
    JavaScript, so a message in a JSON body lands on the screen verbatim and
    never passes through a template filter. Doing it here rather than at each
    jsonify() site keeps the English in routes.py as the one canonical
    wording, and covers any message added later.

    Messages a screen raises *itself*, without asking the server — 'No
    connection — attendance was not saved.' — cannot come through here;
    the template hands those to the script already translated. See
    docs/language.md.
    """
    if not response.is_json or response.direct_passthrough:
        return response
    try:
        payload = response.get_json(silent=True)
    except Exception:
        return response
    if not isinstance(payload, dict):
        return response

    changed = False
    for item in payload.get('messages') or []:
        if isinstance(item, dict) and item.get('text'):
            translated = _lflash(item['text'])
            if translated != item['text']:
                item['text'] = translated
                changed = True
    # The worker lookup answers with one message rather than a list, and the
    # scanner prints it as the status line under the camera.
    if isinstance(payload.get('message'), str) and payload['message']:
        translated = _lflash(payload['message'])
        if translated != payload['message']:
            payload['message'] = translated
            changed = True
    day = payload.get('day')
    for said in ('message', 'payroll_note'):
        if isinstance(day, dict) and day.get(said):
            translated = _lflash(day[said])
            if translated != day[said]:
                day[said] = translated
                changed = True
    if changed:
        response.set_data(json.dumps(payload))
    return response


@app.route('/api/session')
def session_state():
    """Who is signed in on this phone, and a form token that works now.

    offline-sync.js asks before it sends what it has kept. The screen it runs
    on may be a day old: its token belongs to a session that is gone, or
    somebody else has signed in since. Sending on the strength of that screen
    got every entry turned away, for good, with nothing said.
    """
    user = str(current_user.id) if current_user.is_authenticated else ''
    return jsonify({'success': True, 'user': user, 'csrf_token': generate_csrf()})


@app.after_request
def _tell_the_phone(response):
    """A plain yes or no for an entry sent later from the phone.

    A form answers with a redirect whether it saved or refused; which it was
    is in the message waiting on the next screen. offline-sync.js has no next
    screen. It took the redirect for a yes, said "synced", and deleted entries
    the server had turned down. X-Waited is on those requests and no others.

    Registered below _translate_json_messages so as to run before it.
    """
    kept_later = 'X-Waited' in request.headers
    if request.method != 'POST' or not (kept_later or CAN_WAIT_HEADER in request.headers):
        return response
    if response.is_json or response.status_code >= 400:
        return response
    # Said to a first attempt too, so that it goes on the phone and is not lost.
    if not current_user.is_authenticated:
        answer = jsonify({'success': False, 'signed_out': True,
                          'message': 'Please log in to access this page.'})
        answer.status_code = 401
        return answer
    if not kept_later:
        return response
    messages = _said_now()
    refused = [m for m in messages if m['category'] in ('error', 'restricted')]
    if g.get('turned_away') and not refused:
        refused = [{'category': 'restricted',
                    'text': 'Please ask the owner to make changes.'}]
        messages += refused
    # A new worker is in even if his IFSC was not: that is said, and he is not
    # sent again.
    made = g.get('new_man')
    if made:
        return jsonify({'success': True, 'messages': messages, 'worker': _new_man(made)})
    return jsonify({'success': not refused, 'messages': messages})


@app.template_filter('lflash')
def _lflash(value):
    """One flash message, translated where it is shown.

    Translating at the point of display rather than the point of flash()
    means none of the 105 call sites in this file had to change, and a
    message already sitting in the session still arrives in the reader's
    language.
    """
    return i18n.translate_flash(value, _current_lang())


@app.template_filter('lmonth')
def _lmonth(value):
    """'October 2026' -> the month name in the interface language.

    The six-month history labels are composed server-side from MONTH_NAMES,
    so they arrive here already joined to the year.
    """
    if not value:
        return value
    parts = str(value).split(' ', 1)
    return ' '.join([i18n.translate(parts[0], _current_lang())] + parts[1:])


@app.route('/language/<lang>', methods=['POST'])
def set_language(lang):
    """Switch the interface language and come back where we were.

    Stored in the session rather than on the user, so a shared site phone
    can be set to Hindi without changing it for the office. Deliberately not
    login-required: someone who only reads Hindi has to be able to switch
    before they can read the login screen. It writes one whitelisted value
    into the session and reads nothing, so there is nothing here to protect.
    """
    if lang in i18n.LANGUAGES:
        session['lang'] = lang
        session.permanent = True
    return redirect(safe_redirect_target(request.form.get('redirect_to'),
                                         url_for('profile')))


# ============================================================
# One-time setup from a phone
# ============================================================

#: The whole route is invisible unless this is set in the environment, and
#: it has to be long enough that guessing it is not a strategy. Setting it
#: is a deliberate act by whoever owns the deployment; unsetting it again
#: afterwards takes the route away.
SETUP_TOKEN_MIN = 16

#: Typed by hand before anything is deleted. A button alone is one mis-tap
#: away from wiping a live company.
SETUP_CONFIRM = 'WIPE AND SETUP'


def _setup_token():
    token = (os.environ.get('SETUP_TOKEN') or '').strip()
    return token if len(token) >= SETUP_TOKEN_MIN else None


def _setup_guard(token):
    """404 unless SETUP_TOKEN is set and this is it.

    404 and not 403 for a wrong token as well as a missing one: a route that
    answers differently to a wrong guess tells an attacker it exists and is
    worth guessing at. hmac.compare_digest because a plain == leaks the
    length of the matching prefix through timing.
    """
    import hmac
    expected = _setup_token()
    if not expected or not hmac.compare_digest(str(token), expected):
        return False
    return True


def _setup_counts():
    return {
        'accounts': Account.query.count(),
        'users': User.query.count(),
        'workers': Worker.query.count(),
        'attendance': AttendanceRecord.query.count(),
        'transactions': WorkerTransaction.query.count(),
    }


@app.route('/__setup/<token>', methods=['GET', 'POST'])
def one_time_setup(token):
    """Build Uttaranchal Stone Crusher on this database, once, from a phone.

    The seeding script needs a shell and a connection string, and the whole
    point of a hosted app is that its owner has neither. So the same code
    is reachable over HTTP, behind a token that only exists while somebody
    has deliberately put it in the environment.

    It DELETES every account, user, worker and record first. That is what it
    is for — the company has to come out clean — and it is why there are
    four separate things standing in front of it: the environment variable,
    the token, a typed confirmation, and a POST.

    Not login-required, because it exists precisely when there is no account
    to log into yet. The token is the credential.
    """
    if not _setup_guard(token):
        abort(404)

    # Imported here and nowhere else: a function that can empty the database
    # should not be sitting in the process on the chance it is wanted.
    import importlib
    seeder = importlib.import_module('tools.seed_uttaranchal')

    before = _setup_counts()
    if request.method == 'GET':
        return render_template('one_time_setup.html', counts=before,
                               company=seeder.COMPANY,
                               admin_user=seeder.ADMIN_USER,
                               crew=len(seeder.CREW) + 1,
                               confirm_phrase=SETUP_CONFIRM, done=None)

    if (request.form.get('confirm') or '').strip() != SETUP_CONFIRM:
        return render_template(
            'one_time_setup.html', counts=before, company=seeder.COMPANY,
            admin_user=seeder.ADMIN_USER, crew=len(seeder.CREW) + 1,
            confirm_phrase=SETUP_CONFIRM, done=None,
            error='Type %s exactly to confirm. Nothing has been deleted.'
                  % SETUP_CONFIRM), 400

    app.logger.warning('One-time setup running: wiping %s account(s), '
                       '%s worker(s), %s attendance row(s)',
                       before['accounts'], before['workers'],
                       before['attendance'])
    seeder.wipe()
    seeder.build()
    db.session.commit()
    app.logger.warning('One-time setup complete. Remove SETUP_TOKEN now.')

    # Any browser session from before belongs to a user who no longer
    # exists, and leaving it would show a logged-in shell over an empty
    # database.
    logout_user()
    session.clear()

    return render_template('one_time_setup.html', counts=_setup_counts(),
                           company=seeder.COMPANY,
                           admin_user=seeder.ADMIN_USER,
                           crew=len(seeder.CREW) + 1,
                           confirm_phrase=SETUP_CONFIRM, done=True)


# ---------------------------------------------------------------------------
# When something goes wrong, say so in the app rather than in Flask's voice
#
# There were no error handlers at all. A phone that had been sitting in a
# pocket came back to Flask's own page —
#
#     400 Bad Request
#     The CSRF token is missing.
#
# white, in English, with no bottom bar and no way back to anything. The
# same for a mistyped URL and for a crash. For a labourer's mukadam
# holding the phone at a gate, that is the application being broken,
# whatever it says.
#
# Each of these answers in the shape the caller asked in: JSON to a fetch,
# because the screens paint their own notices from it, and a redirect with
# a flash to anything else.
# ---------------------------------------------------------------------------

def _wants_json():
    """True when the caller is a script rather than a browser address bar."""
    if request.path.startswith('/api/'):
        return True
    if request.is_json:
        return True
    accept = request.headers.get('Accept', '')
    return 'application/json' in accept and 'text/html' not in accept


@app.errorhandler(CSRFError)
def _csrf_expired(error):
    """The session went while the app was closed.

    Not an attack, in practice: it is an Android WebView that was killed
    for memory with a page still loaded, and the token in that page signed
    against a session cookie that no longer exists. The login itself
    usually survives — Flask-Login's remember cookie is separate — so the
    honest answer is "try that again", not "you are not allowed".
    """
    app.logger.info('CSRF rejected on %s: %s', request.path, error.description)
    if _wants_json() or CAN_WAIT_HEADER in request.headers:
        return jsonify({
            'success': False,
            'expired': True,
            'message': 'The app was asleep too long. Please try that once '
                       'more.',
        }), 400
    flash('The app was asleep too long and that did not save. '
          'Please try it once more.', 'warning')
    return redirect(request.referrer or url_for('dashboard'))


# A small page, built here rather than from a template: an error handler
# that renders base.html can fail for the same reason the request did, and
# then there is nothing at all. Inline and dependency-free, and carrying
# one control on purpose — this is a dead end, and the only thing on it
# should be the way out.
_PLAIN_PAGE = """<!doctype html>
<html lang="%(lang)s"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s</title>
<style>
 body{margin:0;min-height:100vh;display:flex;align-items:center;
      justify-content:center;background:#f8fafc;
      font-family:system-ui,-apple-system,'Noto Sans Devanagari',sans-serif;
      color:#0f172a}
 .card{max-width:22rem;margin:1rem;padding:2rem 1.5rem;text-align:center;
       background:#fff;border-radius:1.25rem;
       box-shadow:0 10px 30px rgba(15,23,42,.08)}
 h1{font-size:1.125rem;margin:0 0 .5rem}
 p{margin:0 0 1.5rem;color:#475569;font-size:.9375rem;line-height:1.5}
 a{display:block;padding:.875rem 1rem;border-radius:.875rem;
   background:#1d4ed8;color:#fff;text-decoration:none;font-weight:600}
</style></head><body><div class="card">
<h1>%(title)s</h1><p>%(message)s</p><a href="%(href)s">%(action)s</a>
</div></body></html>"""


def _plain_page(title, message, status):
    """An apology with a door in it."""
    lang = _current_lang()
    home = (url_for('dashboard') if current_user.is_authenticated
            else url_for('login'))
    body = _PLAIN_PAGE % {
        'lang': lang,
        'title': i18n.translate(title, lang),
        'message': i18n.translate(message, lang),
        'href': home,
        'action': i18n.translate('Back to the app', lang),
    }
    return body, status, {'Content-Type': 'text/html; charset=utf-8'}


@app.errorhandler(404)
def _not_found(error):
    """Still a 404, and that matters.

    The first version redirected, which broke two things at once.
    /__setup/<token> answers 404 on purpose, so a wrong guess cannot tell
    a stranger that the route exists — tests/test_one_time_setup.py caught
    that immediately. And a redirect whose destination depends on whether
    you are signed in tells any passer-by whether somebody is signed in.
    The status stays; only the page changes.
    """
    if _wants_json():
        return jsonify({'success': False,
                        'message': 'That is not something this app has.'}), 404
    return _plain_page('That screen does not exist.',
                       'The address may be mistyped, or what it pointed at '
                       'has been removed.', 404)


@app.errorhandler(413)
def _too_large(error):
    """An upload over the limit. Says which upload, because a photo off a
    modern phone is the only thing here big enough to hit it."""
    if _wants_json():
        return jsonify({'success': False,
                        'message': 'That file is too big to upload.'}), 413
    return _plain_page('That photo is too big to upload.',
                       'Take it again at a lower size, or choose a smaller '
                       'file.', 413)


def _not_written(message, status, category='error'):
    """Nothing was saved, and why. Back on the screen it was sent from."""
    db.session.rollback()
    if _wants_json() or CAN_WAIT_HEADER in request.headers or 'X-Waited' in request.headers:
        return jsonify({'success': False, 'message': message,
                        'messages': [{'category': category, 'text': message}]}), status
    session.pop('_flashes', None)       # "added successfully", said just before it was not
    flash(message, category)
    back = urlparse(request.referrer or '')
    return redirect(safe_redirect_target(back.path + ('?' + back.query if back.query else ''),
                                         home_for(current_user) if current_user.is_authenticated else url_for('login')),
                    code=303)


@app.errorhandler(TooLong)
def _too_long_to_keep(error):
    """Three telephone numbers in the box for one. The database that is live
    refuses what is longer than its column, and the screen said that
    something had gone wrong at our end."""
    return _not_written(f'Not saved: one of the boxes is too long. At most {error.limit} letters fit in it.', 400)


@app.errorhandler(IntegrityError)
@app.errorhandler(DataError)
def _refused_by_the_database(error):
    app.logger.warning('The database refused %s: %s', request.path, str(error.orig)[:300])
    if 'unique' in str(error.orig).lower():
        # The same day, month or number written from two phones at one moment.
        # The other one is in; sent again, this one finds it.
        return _not_written('Not saved: the same thing was being saved from another phone just now. '
                            'Look, and press again if it is still needed.', 503, 'warning')
    return _not_written('Not saved: something it is about is no longer there. Open the screen again.', 400)


@app.errorhandler(500)
def _crashed(error):
    """Nothing is explained to the user here on purpose — an exception's
    text is for the log, not for a stranger's screen — but they are told
    that it was us and not them, and given somewhere to go."""
    app.logger.exception('Unhandled error on %s', request.path)
    if _wants_json():
        return jsonify({'success': False,
                        'message': 'Something went wrong at our end. '
                                   'Please try again.'}), 500
    # A redirect was wrong here too: a 500 carrying a Location header is
    # not followed by a browser, so it showed nothing at all — an error
    # handler producing the blank page it exists to prevent.
    return _plain_page('Something went wrong at our end.',
                       'Nothing was saved. Please try again in a moment.',
                       500)


@app.route('/settings/statutory/save', methods=['POST'])
@admin_required
def settings_statutory_save():
    """Add, change or remove one statutory deduction.

    Deliberately plain: a name, two percentages and a figure whose meaning
    is chosen from a list, because the rates and the ceilings change by
    notification and nothing in this application should pretend to know
    what they are this year.
    """
    row_id = parse_int(request.form.get('id'), 0)
    row = None
    if row_id:
        row = StatutoryDeduction.query.filter_by(id=row_id).first()
        if row is None:
            flash('That deduction no longer exists.', 'error')
            return redirect(url_for('settings') + '#section-salary')

    if request.form.get('delete') == '1' and row is not None:
        name = row.name
        db.session.delete(row)
        db.session.commit()
        flash('%s will no longer be deducted.' % name, 'success')
        return redirect(url_for('settings') + '#section-salary')

    name = clean_text(request.form.get('name'), 'full_name')[:40].strip()
    if not name:
        flash('Give the deduction a name, as it should read on the payslip.',
              'error')
        return redirect(url_for('settings') + '#section-salary')

    percent = max(0.0, min(100.0, parse_float(request.form.get('percent'), 0)))
    employer = max(0.0, min(100.0,
                            parse_float(request.form.get('employer_percent'), 0)))
    ceiling_raw = (request.form.get('ceiling') or '').strip()
    ceiling = max(0.0, parse_float(ceiling_raw, 0)) if ceiling_raw else None
    mode = request.form.get('ceiling_mode') or 'none'
    if mode not in StatutoryDeduction.CEILING_MODES:
        mode = 'none'
    # A ceiling with no meaning, or a meaning with no ceiling, is a rule
    # that will surprise somebody at the end of a month.
    if mode != 'none' and not ceiling:
        mode = 'none'

    if row is None:
        row = StatutoryDeduction(account_id=current_user.account_id)
        db.session.add(row)
    row.name = name
    row.percent = percent
    row.employer_percent = employer
    row.ceiling = ceiling
    row.ceiling_mode = mode
    row.enabled = 'enabled' in request.form
    db.session.commit()

    if row.enabled:
        flash('%s saved. It will be deducted from the next payroll run.'
              % name, 'success')
    else:
        flash('%s saved, switched off. Nothing is being deducted for it.'
              % name, 'success')
    return redirect(url_for('settings') + '#section-salary')


#: What a backup holds: the file inside the zip, and the table it is.
BACKUP_TABLES = [
    ('workers', Worker),
    ('attendance', AttendanceRecord),
    ('transactions', WorkerTransaction),
    ('payroll', PayrollRecord),
    ('leave_adjustments', LeaveAdjustment),
    ('closure_days', ClosureDay),
    ('worker_changes', WorkerModification),
    ('worker_terms', WorkerTerms),
    ('sites', Site),
    ('projects', Project),
    ('project_assignments', ProjectAssignment),
    ('work_tasks', WorkTask),
    ('departments', Department),
    ('salary_policies', SalaryPolicy),
    ('salary_policy_changes', SalaryPolicyAudit),
    ('statutory_deductions', StatutoryDeduction),
    ('minimum_wages', MinimumWage),
    ('company_settings', CompanySetting),
    ('notifications', Notification),
    ('logins', User),
    ('workspace', Account),
]


@app.route('/settings/backup')
@admin_required
def settings_backup():
    """Hand the owner a zip of his own data, on the spot.

    The free Postgres this runs on is deleted thirty days after it is
    created, with no backup of any kind. He should not have to ask anyone
    — including whoever wrote this — to get his wage record out.

    Every query here is scoped by hand rather than left to the tenant
    filter. Most of it would be filtered anyway, but ``users`` and
    ``accounts`` are deliberately NOT auto-filtered (the login layer
    scopes them itself), and a backup is exactly the place where that
    exception would quietly become one employer downloading another
    employer's workers.
    """
    account = current_user.account_id
    # Fetched by the phone for itself, once a day (static/js/backupcopy.js).
    if request.args.get('copy') and (request.args.get('still') or not Worker.query.first()):
        return '', 204

    def scoped(model):
        mine = Account.id if model is Account else model.account_id
        return model.query.filter(mine == account).all()

    tables = [(name, model, scoped(model)) for name, model in BACKUP_TABLES]

    company = CompanySetting.query.first()
    taken = now_ist()
    data, counts = backup.build(tables, company.name if company else None,
                               taken)

    filename = 'smartworker-backup-%s.zip' % taken.strftime('%Y-%m-%d')
    response = make_response(data)
    response.headers['Content-Type'] = 'application/zip'
    response.headers['Content-Disposition'] = (
        'attachment; filename="%s"' % filename)
    # So that the phone can tell a whole file from one the signal cut short.
    response.headers['X-File-Size'] = str(len(data))
    response.headers['X-Taken'] = taken.strftime('%Y-%m-%dT%H:%M:%S')
    response.headers['Cache-Control'] = 'no-store'
    logging.info('Backup taken for account %s: %d workers, %d attendance '
                 'rows, %d bytes', account, counts.get('workers', 0),
                 counts.get('attendance', 0), len(data))
    return response


@app.route('/settings/backup/saved', methods=['POST'])
@admin_required
def settings_backup_saved():
    """The phone says the file is saved. Only now is there a backup.

    Not written when the zip is sent: the signal can go half way, and an old
    app cannot save a file at all. The date would then promise the owner
    something he does not have.
    """
    account = db.session.get(Account, current_user.account_id or 0)
    if account is None:
        return jsonify({'success': False}), 404
    # A copy from the phone is of the day it was made, not of today.
    now, taken = now_ist(), None
    try:
        taken = datetime.fromisoformat(request.form.get('taken') or '')
    except ValueError:
        pass
    taken = min(taken, now) if taken and not taken.tzinfo else now
    account.last_backup_at = max(taken, account.last_backup_at or taken)
    db.session.commit()
    return jsonify({'success': True, 'when': _ldate(account.last_backup_at, '%d %b %Y')})


#: A backup waits here between "is this the right one?" and "yes". It holds
#: bank details, so it goes as soon as it is used, and within the hour if not.
RESTORE_DIR = os.path.join(tempfile.gettempdir(), 'smartworker-restore')


def _restore_file(name):
    return os.path.join(RESTORE_DIR, name + '.zip')


def _drop_restore_file():
    name = session.pop('restore_file', None)
    if name:
        try:
            os.remove(_restore_file(name))
        except OSError:
            pass


def _keep_restore_file(data):
    _drop_restore_file()
    os.makedirs(RESTORE_DIR, mode=0o700, exist_ok=True)
    for old in os.listdir(RESTORE_DIR):
        path = os.path.join(RESTORE_DIR, old)
        try:
            if time.time() - os.path.getmtime(path) > 3600:
                os.remove(path)
        except OSError:
            pass
    name = secrets.token_hex(16)
    with open(_restore_file(name), 'wb') as fh:
        fh.write(data)
    session['restore_file'] = name


@app.route('/settings/restore', methods=['GET', 'POST'])
@admin_required
def settings_restore():
    """Load a backup zip into a workspace that has no workers yet.

    Two steps: the file is read and what is in it is shown, then he says yes.
    Loading cannot be undone from the app, and last year's zip looks exactly
    like yesterday's until somebody says which day it was taken.
    """
    here = Worker.query.count()
    if request.method == 'GET' or here:
        if here:
            _drop_restore_file()
            if request.method == 'POST':
                flash('This business already has workers, so nothing was loaded.', 'error')
                return redirect(url_for('settings_restore'))
        return render_template('restore.html', here=here, found=None)

    action = request.form.get('action')
    if action == 'cancel':
        _drop_restore_file()
        return redirect(url_for('settings_restore'))

    if action == 'load':
        try:
            with open(_restore_file(session.get('restore_file') or 'none'), 'rb') as fh:
                data = fh.read()
        except OSError:
            session.pop('restore_file', None)
            flash('That took too long. Choose the backup file again.', 'error')
            return redirect(url_for('settings_restore'))
    else:
        sent = request.files.get('backup')
        data = sent.read() if sent else b''
        if not data:
            flash('Choose the backup file first.', 'error')
            return redirect(url_for('settings_restore'))

    try:
        found = restore.read(data, BACKUP_TABLES)
    except restore.BadBackup as exc:
        app.logger.warning('Backup not loaded for account %s: %s',
                           current_user.account_id, exc.reason or exc)
        _drop_restore_file()
        flash(str(exc), 'error')
        return redirect(url_for('settings_restore'))

    if action != 'load':
        _keep_restore_file(data)
        rows = found['rows']
        company = (rows.get('company_settings') or [{}])[0].get('name')
        return render_template(
            'restore.html', here=0, found=found, company=company,
            workers=len(rows['workers']), attendance=len(rows['attendance']),
            payments=len(rows['transactions']), months=len(rows['payroll']),
            last_day=max((r['date'] for r in rows['attendance']), default=None))

    _drop_restore_file()
    return _load_backup(found)


def _load_backup(found):
    me = current_user._get_current_object()

    def phones(row):
        return authguard.stored_forms(normalize_mobile_number(row.get('phone') or ''))

    def same_person(row):
        return (row['username'] == me.username or row['email'].lower() == me.email.lower()
                or bool(set(phones(row)) & set(phones({'phone': me.phone}))))

    def taken_login(row):
        return User.query.filter(db.or_(
            User.username == row['username'], User.email == row['email'],
            User.phone.in_(phones(row)))).first() is not None

    try:
        done = restore.load(db.session, BACKUP_TABLES, found,
                            db.session.get(Account, me.account_id), me,
                            same_person, taken_login)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        # The class only: the message carries the row, and the row is wages.
        app.logger.error('Backup not loaded: %s', type(exc).__name__)
        flash(restore.DAMAGED, 'error')
        return redirect(url_for('settings_restore'))

    loaded = done['loaded']
    app.logger.info('Backup loaded into account %s: %s, %d rows left out',
                    me.account_id, loaded, done['left'])
    flash('Backup loaded: %d worker(s), %d attendance entry(s), %d payment(s).'
          % (loaded.get('workers', 0), loaded.get('attendance', 0),
             loaded.get('transactions', 0)), 'success')
    if done['logins']:
        flash('These logins have no password now. Set a new one for each: %s.'
              % ', '.join(done['logins']), 'info')
    if done['not_made']:
        flash('These logins were not made, because the number or name is already in use: %s.'
              % ', '.join(done['not_made']), 'info')
    if done['left']:
        flash('%d entry(s) were left out, because their worker is not in the backup.'
              % done['left'], 'info')
    return redirect(url_for('dashboard'))


@app.route('/settings/minimum_wage', methods=['POST'])
@admin_required
def settings_minimum_wage_save():
    """Set, change or remove the floor for one category.

    Keyed on the category and not on a row id, because a second floor for
    the same category is not a second floor — it is the same one being
    corrected, which is what happens when a new notification comes out.
    """
    category = clean_text(request.form.get('category'), 'position')[:60]
    category = ' '.join((category or '').split())
    wanted = MinimumWage.normalize_category(category)
    existing = None
    for rule in MinimumWage.query.all():
        if MinimumWage.normalize_category(rule.category) == wanted:
            existing = rule
            break

    label = _wage_category_label(category)
    if request.form.get('delete') == '1':
        if existing is not None:
            db.session.delete(existing)
            db.session.commit()
        flash('The minimum wage for %s is no longer set.' % label, 'success')
        return redirect(url_for('settings') + '#section-salary')

    daily_raw = (request.form.get('daily_amount') or '').strip()
    monthly_raw = (request.form.get('monthly_amount') or '').strip()
    hours_raw = (request.form.get('hours_per_day') or '').strip()
    daily = max(0.0, parse_float(daily_raw, 0)) if daily_raw else None
    monthly = max(0.0, parse_float(monthly_raw, 0)) if monthly_raw else None
    hours = max(0.0, min(24.0, parse_float(hours_raw, 0))) if hours_raw else None

    # A floor of zero is no floor. Storing it would warn about every wage
    # or none, depending on which way the comparison fell.
    if not daily and not monthly:
        if existing is not None:
            db.session.delete(existing)
            db.session.commit()
        flash('Enter a daily or a monthly figure, or the floor for %s is '
              'not set at all.' % label, 'error')
        return redirect(url_for('settings') + '#section-salary')

    if existing is None:
        existing = MinimumWage(account_id=current_user.account_id)
        db.session.add(existing)
    existing.category = category
    existing.daily_amount = daily
    existing.monthly_amount = monthly
    existing.hours_per_day = hours or None
    db.session.commit()

    flash('Minimum wage saved for %s. A wage below it is flagged when you '
          'save a worker, never refused.' % label, 'success')
    return redirect(url_for('settings') + '#section-salary')


# Last, because it is built on everything above.
import reminders  # noqa: E402,F401
