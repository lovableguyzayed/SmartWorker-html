"""The privacy policy Google Play requires, and a guard against it going stale.

Google will not publish an app without a privacy policy at a URL that opens
for anybody, so the policy is served from the app at /privacy. That part is
easy to test: it renders, without a login, in both languages.

The part worth having is the cross-check. A privacy policy is a claim about
what the code stores, and code grows. So every column on Worker and User is
required to be either

    DECLARED      -- personal data, and the phrase that describes it must
                     appear in BOTH language versions of the page, or
    NOT_PERSONAL  -- a rate, a flag, a time, an id, a timestamp.

A column in neither fails this test by name, with the instruction to put it
in one list or the other. That is what keeps the page honest: the moment
somebody adds a field for a worker's PAN, or a driving licence, or a
next-of-kin's phone number, the suite says the policy no longer describes
the app.

It earned itself immediately. Enumerating the columns to write these lists
turned up `pan_number` -- a fully working field, validated against a PAN
pattern, stored IN FULL and displayed in full on the worker's profile,
which the first draft of the policy did not mention at all. Aadhaar is
truncated to four digits; PAN is not. Both facts are now on the page.

The unfilled [COMPANY NAME] / [CONTACT EMAIL] / [ADDRESS] placeholders are
reported loudly but do NOT fail the suite: filling them is the owner's
action, not a defect in the code, and holding the gate hostage to it would
block every unrelated change.

Run from the project root:  python3 tests/test_privacy_policy.py
"""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)

from app import app
import models as m
import routes  # noqa: F401
import bulk    # noqa: F401

fails = []


def check(label, got, want):
    ok = got == want
    if not ok:
        fails.append((label, got, want))
    print('  %-5s %-58s %r' % ('OK' if ok else 'FAIL', label, got))


app.config['TESTING'] = True
app.config['WTF_CSRF_ENABLED'] = False

PLACEHOLDERS = ('[COMPANY NAME]', '[CONTACT EMAIL]', '[ADDRESS]')

#: Personal data -> (phrase that must appear in English, phrase in Hindi).
DECLARED = {
    'full_name':           ('name', 'नाम'),
    'phone':               ('mobile number', 'मोबाइल नंबर'),
    'email':               ('email', 'ईमेल'),
    'address':             ('address', 'पता'),
    'worker_id':           ('worker ID', 'मज़दूर संख्या'),
    'position':            ('designation', 'पद'),
    'department':          ('department', 'विभाग'),
    'join_date':           ('joining date', 'जुड़ने की तारीख़'),
    'left_on':             ('last day at work', 'काम का आख़िरी दिन'),
    'opening_balance':     ('old balance', 'पुराना बाक़ी'),
    'profile_image':       ('photograph', 'तस्वीर'),
    'qr_code':             ('QR code', 'QR कोड'),
    'bank_account_name':   ('account holder name', 'खाताधारक का नाम'),
    'bank_account_number': ('bank account number', 'बैंक खाता संख्या'),
    'bank_ifsc':           ('IFSC', 'IFSC'),
    'upi_id':              ('UPI', 'UPI'),
    'aadhaar_number':      ('Aadhaar', 'आधार'),
    'pan_number':          ('PAN', 'PAN'),
    'username':            ('name', 'नाम'),
    'password_hash':       ('password', 'पासवर्ड'),
    'recovery_hash':       ('password', 'पासवर्ड'),
    'role':                ('staff', 'स्टाफ़'),
}

#: Not personal data: pay rules, flags, times, ids, bookkeeping.
NOT_PERSONAL = {
    'id', 'account_id', 'created_at', 'updated_at', 'status', 'created_by',
    'employee_type', 'pay_type', 'daily_rate', 'monthly_salary',
    'account_from',
    'recovery_made_at',
    'session_key', 'ended_logins',              # numbers of the app's own, say nothing of anybody
    'hourly_rate', 'project_rate', 'start_time', 'end_time',
    'break_duration', 'overtime_enabled', 'overtime_rate', 'overtime_type',
    'late_policy_enabled', 'late_deduction_per_day', 'late_deduction_type',
    'late_grace_minutes', 'late_free_minutes', 'overtime_after_minutes', 'closure_by_shift', 'no_work_no_pay', 'half_day_rate',
    'half_day_grace_minutes', 'monthly_working_days',
    'standard_working_hours', 'closure_extra_pay_enabled',
    'closure_calculation_method', 'closure_extra_percentage',
    'allowed_leaves_per_month', 'leave_deduction_per_day',
    'leave_policy_enabled', 'supabase_uid', 'assigned_site_ids',
    'assigned_project_ids', 'worker_id_fk', 'assigned_worker_ids',
    'can_mark_attendance', 'can_record_transactions', 'can_add_workers',
}

# Wage and rate figures ARE described on the page, as a group ("rate or
# salary", "attendance", "advances and payments"), rather than column by
# column -- a policy that listed forty-eight column names would be unread.
GROUP_CLAIMS = [
    ('rate or salary', 'दर या तनख़्वाह'),
    ('attendance', 'हाज़िरी'),
    ('advances and payments', 'पेशगी और भुगतान'),
    ('three years', 'तीन साल'),
    ('No location', 'जगह (GPS) नहीं'),
    ('No microphone', 'माइक्रोफ़ोन नहीं'),
    ('No analytics or tracking', 'कोई analytics या tracking नहीं'),
    ('never sold', 'बेचा नहीं जाता'),
    ('Supabase', 'Supabase'),
    ('camera', 'कैमरा'),
    # Claim-level, not topic-level. Proving the teeth of this test showed
    # why: deleting the whole Aadhaar sentence from the Hindi page did not
    # fail anything, because the DECLARED probe for aadhaar_number was the
    # single word "आधार" and that word still stood in the PAN paragraph
    # beside it. A policy check has to assert the claim, not the subject.
    ('only the last four digits', 'सिर्फ़ आख़िरी चार अंक'),
    ('never saved', 'कभी सहेजा नहीं जाता'),
    ('PAN number is stored in full', 'PAN नंबर पूरा रखा जाता है'),
    ('bank account number', 'बैंक खाता संख्या'),
    ('password (always stored encrypted', 'पासवर्ड (हमेशा एन्क्रिप्टेड'),
]

try:
    with app.test_client() as c:
        print('--- the page opens, with no login ---')
        en = c.get('/privacy')
        check('GET /privacy', en.status_code, 200)
        # Collapse whitespace: the template wraps lines, so a phrase like
        # "employee number" is split across a newline and an indent in the
        # served HTML. The first run of this test failed on exactly that --
        # the phrase was on the page, the matcher was naive.
        def flat(text):
            # Tags out first, then whitespace: the policy marks key words
            # with <strong>, so "PAN number is stored in full" is broken by
            # a tag in the middle of it. Matching the VISIBLE text is also
            # what these checks actually mean to assert.
            return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', text))

        en_body = flat(en.get_data(as_text=True))
        hi_body = flat(c.get('/privacy?lang=hi').get_data(as_text=True))
        check('?lang=hi answers too',
              c.get('/privacy?lang=hi').status_code, 200)
        check('the default is English, which is the link Google is given',
              'Privacy Policy' in en_body and 'What is stored' in en_body,
              True)
        check('and the Hindi version is really Hindi',
              'गोपनीयता नीति' in hi_body and 'कौन-सा डेटा रखा जाता है'
              in hi_body, True)
        check('neither version leaks the other',
              'What is stored' in hi_body, False)

        print('\n--- every column is accounted for ---')
        columns = set()
        for model in (m.Worker, m.User):
            for col in model.__table__.columns:
                columns.add(col.name)
        # User.worker_id is a foreign key to a worker, not the employee
        # number that Worker.worker_id is; it carries no personal data.
        known = set(DECLARED) | NOT_PERSONAL | {'worker_id'}
        unaccounted = sorted(columns - known)
        check('no column is undeclared (add it to DECLARED or NOT_PERSONAL)',
              unaccounted, [])

        print('\n--- each declared field is described in BOTH languages ---')
        missing_en, missing_hi = [], []
        for col, (phrase_en, phrase_hi) in sorted(DECLARED.items()):
            if phrase_en.lower() not in en_body.lower():
                missing_en.append('%s -> %r' % (col, phrase_en))
            if phrase_hi not in hi_body:
                missing_hi.append('%s -> %r' % (col, phrase_hi))
        check('English page describes every declared field', missing_en, [])
        check('Hindi page describes every declared field', missing_hi, [])

        print('\n--- the claims the Data Safety form repeats ---')
        bad_en = [a for a, _b in GROUP_CLAIMS if a.lower() not in
                  en_body.lower()]
        bad_hi = [b for _a, b in GROUP_CLAIMS if b not in hi_body]
        check('English page carries every claim', bad_en, [])
        check('Hindi page carries every claim', bad_hi, [])

        print('\n--- the claims must match the code, not just each other ---')
        # The page says there is no location and no microphone. app.py sets
        # a Permissions-Policy header; if somebody ever switches these on,
        # the page becomes a false statement to Google.
        header = open(os.path.join(ROOT, 'app.py')).read()
        check('geolocation really is disabled in the app',
              'geolocation=()' in header, True)
        check('microphone really is disabled in the app',
              'microphone=()' in header, True)
        # Aadhaar: the page says only the last four digits are kept.
        src = open(os.path.join(ROOT, 'routes.py')).read()
        check('Aadhaar really is truncated to four digits',
              'raw[-4:]' in src, True)

        print('\n--- the owner still has to fill these in ---')
        left = [p for p in PLACEHOLDERS if p in en_body]
        if left:
            print('  NOTICE  not ready to publish: %d placeholder(s) still '
                  'in the page' % len(left))
            for p in left:
                print('          %s' % p)
            print('  (reported, not failed: filling these is the owner\'s '
                  'action, not a code defect)')
        else:
            print('  all placeholders filled')
        check('placeholders are consistent across both languages',
              [p for p in PLACEHOLDERS if p in hi_body], left)
finally:
    pass

print('\n%d check(s) failed' % len(fails))
for f in fails:
    print('  %s: got %r want %r' % f)
sys.exit(1 if fails else 0)
