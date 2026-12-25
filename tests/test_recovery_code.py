"""An owner who has forgotten the password gets back in, and nobody else does.

Most owners here signed up with a mobile number and no email. "Forgot
password" asked for an email, said a link had been sent, and sent nothing: a
forgotten password was the end of the business in this app.

There is now a code the owner writes on paper. What it opens is everything, so
most of this file is about who it must not let in.

Runs on a database of its own, made here and thrown away.
"""
import os
import re
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tmp, 't.db')
os.environ.setdefault('SESSION_SECRET', 'test')
os.environ['ADMIN_DEFAULT_PASSWORD'] = 'seed-pass-123'
os.environ.pop('SMS_PROVIDER', None)

import main  # noqa: F401
import bulk  # noqa: F401
import models as m
import routes as R
from app import app, db

import io
import zipfile

import authguard
import supabase_auth

app.config['WTF_CSRF_ENABLED'] = False
fails = []


def check(label, got, want):
    if got == want:
        print('  PASS %-60s %s' % (label, repr(got)[:28]))
    else:
        fails.append(label)
        print('  FAIL %-60s got=%r want=%r' % (label, got, want))


OWNER, OTHER, MUNSHI = '9811100101', '9811100102', '9811100103'
with app.app_context():
    a = R.create_owner('Zz Malik', OWNER, 'Zz', None, 'purana12345')
    R.create_owner('Zz Doosra', OTHER, 'Zz2', None, 'doosra12345')
    staff = m.User(username='zzmunshi', email='zz@x.test', phone=MUNSHI, full_name='Zz Munshi',
                   role='attendance', account_id=a.account_id)
    staff.set_password('munshi12345')
    db.session.add(staff)
    db.session.commit()
    ACCOUNT = a.account_id


def text(r):
    return r.get_data(as_text=True)


def signed_in(who, password):
    c = app.test_client()
    c.post('/login', data={'username': who, 'password': password})
    return c if c.get('/profile').status_code == 200 else None


def make_code(c, password):
    page = text(c.post('/profile', data={'action': 'make_recovery_code',
                                         'current_password': password},
                       follow_redirects=True))
    hit = re.search(r'([A-Z2-9]{4}-[A-Z2-9]{4})<br>([A-Z2-9]{4}-[A-Z2-9]{4})', page)
    return '-'.join(hit.groups()) if hit else None


def recover(who, code, new='naya123456', again=None, c=None):
    r = (c or app.test_client()).post('/forgot-password', data={
        'username': who, 'code': code, 'new_password': new,
        'confirm_password': new if again is None else again}, follow_redirects=True)
    return r.status_code, text(r)


print('== making the code ==')
c = signed_in(OWNER, 'purana12345')
check('the bell says there is no way back yet', 'lets you back in' in text(c.get('/notifications')),
      True)
check('a wrong password makes no code', make_code(c, 'galat'), None)
code = make_code(c, 'purana12345')
check('the right one does', bool(code), True)
check('nothing in it that reads as something else', set(code) & set('01OIL'), set())
check('it is not shown again', code[:9] in text(c.get('/profile')), False)
with app.app_context():
    row = m.User.query.filter_by(phone=OWNER).first()
    check('nor kept readable', code.replace('-', '') in (row.recovery_hash or '')
          or code in (row.recovery_hash or ''), False)
with c.session_transaction() as kept:
    check('nor in the cookie', code in str(dict(kept)), False)
z = zipfile.ZipFile(io.BytesIO(c.get('/settings/backup').data))
check('nor in a backup', any(b'recovery_hash' in z.read(n) for n in z.namelist()), False)
check('and is quiet after', 'lets you back in' in text(c.get('/notifications')), False)

print('\n== getting back in ==')
check('two different new passwords are refused',
      'do not match' in recover(OWNER, code, again='kuchaur123')[1], True)
check('a short one too', 'at least 8' in recover(OWNER, code, new='chhota')[1], True)
status, page = recover(' ' + OWNER, code.lower().replace('-', ' '))
check('neither used the code up, and it may be typed carelessly',
      'Password changed. Sign in' in page, True)
check('the new password works', bool(signed_in(OWNER, 'naya123456')), True)
check('the old one does not', signed_in(OWNER, 'purana12345'), None)
check('the code works once', 'do not match' in recover(OWNER, code, new='teesra1234')[1], True)
check('and changed nothing', bool(signed_in(OWNER, 'naya123456')), True)
check('the owner is told it was used', 'Password changed with the recovery code' in
      text(signed_in(OWNER, 'naya123456').get('/notifications')), True)

print('\n== who it does not let in ==')
authguard.reset_for_tests()
c = signed_in(OWNER, 'naya123456')
first = make_code(c, 'naya123456')
code = make_code(c, 'naya123456')
check('a newer code replaces the older', 'do not match' in recover(OWNER, first)[1], True)
said = [recover(who, code)[1].count('That number and recovery code do not match.')
        for who in (OTHER, MUNSHI, '9811199999', '', "' or 1=1 --")]
check('with another business, staff, nobody, blank: the same answer', said, [1] * 5)
check('an empty code is nobody\'s', 'do not match' in recover(OTHER, '')[1], True)
s = signed_in(MUNSHI, 'munshi12345')
check('staff are not offered one', 'make_recovery_code' in text(s.get('/profile')), False)
check('nor given one', make_code(s, 'munshi12345'), None)
with app.app_context():
    m.User.query.filter_by(phone=OWNER).first().status = 'disabled'
    db.session.commit()
authguard.reset_for_tests()
check('a login that was shut stays shut', 'do not match' in recover(OWNER, code)[1], True)
with app.app_context():
    m.User.query.filter_by(phone=OWNER).first().status = 'active'
    db.session.commit()

print('\n== guessing ==')
authguard.reset_for_tests()
tries = [recover(OWNER, 'AAAA-AAAA-AAAA-AAA%d' % n)[0] for n in range(2, 8)]
check('five tries, then a wait', tries, [200] * 5 + [429])
check('the right code waits as well', recover(OWNER, code)[0], 429)
authguard.reset_for_tests()

print('\n== what the screen says ==')
page = text(app.test_client().get('/forgot-password'))
check('no email is asked for where none is sent', 'name="email"' in page, False)
r = app.test_client().post('/forgot-password', data={'email': 'x@y.test'},
                           follow_redirects=True)
check('and no link is claimed', ('has been sent' in text(r), 'not switched on' in text(r)),
      (False, True))
h = app.test_client()
h.post('/language/hi')
check('in Hindi', 'यह नंबर और रिकवरी कोड' in recover(OWNER, 'galat', c=h)[1], True)

print('\n== where Supabase keeps the passwords ==')
authguard.reset_for_tests()
asked = []
with app.app_context():
    m.User.query.filter_by(phone=OWNER).first().supabase_uid = 'uid-1'
    db.session.commit()
supabase_auth.enabled = lambda: True
supabase_auth.can_set_password = lambda: True
supabase_auth.admin_set_password = lambda uid, pw: asked.append((uid, pw)) or {
    'ok': len(asked) > 1, 'error': 'down'}
check('if it cannot be reached, nothing is spent',
      'Could not change password' in recover(OWNER, code)[1], True)
check('and the code still works', 'Password changed. Sign in' in recover(OWNER, code)[1], True)
check('it was asked for the right person', asked[-1], ('uid-1', 'naya123456'))
check('a link by email is offered there', 'name="email"' in
      text(app.test_client().get('/forgot-password')), True)

print()
if fails:
    print('FAILED: %d -> %s' % (len(fails), fails))
    sys.exit(1)
print('the owner gets back in, and only the owner')
