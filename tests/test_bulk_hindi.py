"""Bulk actions answered in English on a Hindi screen.

Every list in the app has a tick-the-boxes toolbar — select workers, mark
a month paid, delete transactions — and each of those actions answers with
a one-line toast. Those toasts were in English whatever language the app
was set to, all of them, for every list.

The plumbing was never the problem, and it is worth being exact about
that. routes.py has an after_request hook, _translate_json_messages, that
walks every JSON response on this app and translates messages[].text.
bulk.py registers its routes on the same app, so its replies always went
through that hook.

What was missing was the translation table. There was no entry and no
shape for any of these 32 sentences, so the hook looked each one up, found
nothing, and passed the English straight through — exactly as it is
supposed to, because a message with no translation should still reach the
screen rather than vanish.

The reason nobody noticed is the Hindi sweep in tools/ux: it reads
rendered HTML, and these messages are never in any, so it could report
zero gaps while all 32 sat in English.

One of them even had a shape written for it already — the sentence about
workers who had drawn more than the month was worth. It had never once
fired, because the shape was written for "worker(s)" and bulk.py says
"workers". That dead pattern is what gave the whole thing away.

So the fix is in i18n.py, not in bulk.py. The single thing bulk.py has to
do is translate the counted NOUN before it is interpolated, because a
shape copies whatever sits in a slot across untouched — otherwise the
sentence comes out as "3 workers मिटा दिए गए।"

tests/test_flash_messages.py guards the table: every message bulk.py can
raise has a translation or that test fails. This one checks the other half
— that the endpoint really does put Hindi on the wire.

Run from the project root:  python3 tests/test_bulk_hindi.py
"""
import datetime
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)

from sqlalchemy import text

from app import app, db
import models as m
import routes  # noqa: F401
import bulk    # noqa: F401

fails = []
DEVANAGARI = re.compile(r'[ऀ-ॿ]')


def check(label, got, want):
    ok = got == want
    if not ok:
        fails.append((label, got, want))
    print('  %-5s %-58s %r' % ('OK' if ok else 'FAIL', label, got))


app.config['TESTING'] = True
app.config['WTF_CSRF_ENABLED'] = False

MARK = 'ZZBulkHindi'
TODAY = routes.today_ist()
made = []

with app.app_context():
    m.Worker.query.filter(m.Worker.full_name.like(MARK + '%')).delete(
        synchronize_session=False)
    db.session.commit()
    admin = m.User.query.filter_by(role='admin').first()
    ACCOUNT = admin.account_id
    for i in range(3):
        w = m.Worker(account_id=ACCOUNT, worker_id='ZZBH%d' % i,
                     full_name='%s %d' % (MARK, i), phone='90000009%02d' % i,
                     position='Helper', department='Civil',
                     employee_type='permanent',
                     join_date=TODAY.replace(day=1),
                     pay_type='daily', daily_rate=600, status='active')
        db.session.add(w)
        db.session.commit()
        made.append(w.id)


def say(client, scope, action, ids=None, **extra):
    data = {'action': action}
    if ids is not None:
        data['ids'] = [str(i) for i in ids]
    data.update(extra)
    reply = client.post('/api/bulk/%s' % scope, data=data)
    body = reply.get_json() or {}
    return ' '.join(msg['text'] for msg in body.get('messages', []))


try:
    print('--- in English, as before ---')
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        said = say(client, 'workers', 'deactivate', made)
        check('the toast reports what happened',
              'Deactivated 3 workers.' in said, True)
        empty = say(client, 'workers', 'delete', [])
        check('and so does an empty selection',
              'No workers selected.' in empty, True)

    print('\n--- and now in Hindi ---')
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        client.post('/language/hi')
        said = say(client, 'workers', 'activate', made)
        check('a counted message comes back in Hindi',
              bool(DEVANAGARI.search(said)), True)
        check('with no English verb left in it',
              'Activated' in said, False)
        check('and the count still in it', '3' in said, True)
        check('and the noun translated, not copied',
              'workers' in said, False)
        print('      %s' % said)

        empty = say(client, 'workers', 'delete', [])
        check('a plain message too', bool(DEVANAGARI.search(empty)), True)
        check('with no English left', 'No workers selected' in empty, False)
        print('      %s' % empty)

        unknown = say(client, 'workers', 'fly-to-the-moon', made)
        check('even the ones nobody should ever see',
              bool(DEVANAGARI.search(unknown)), True)
        print('      %s' % unknown)

    print('\n--- and switching back does not leave Hindi behind ---')
    with app.test_client() as client:
        client.post('/login', data={'username': 'demo@acme.test',
                                    'password': 'demo12345'})
        client.post('/language/hi')
        client.post('/language/en')
        said = say(client, 'workers', 'deactivate', made)
        check('English again', 'Deactivated 3 workers.' in said, True)
        check('and no Devanagari in it',
              bool(DEVANAGARI.search(said)), False)
finally:
    with app.app_context():
        # The last day written for them is a row of its own; left here, it failed
        # whichever test counted such rows next.
        for table in ('payroll_records', 'worker_transactions',
                      'attendance_records', 'worker_modifications'):
            for wid in made:
                db.session.execute(
                    text('delete from %s where worker_id = :i' % table),
                    {'i': wid})
        if made:
            m.Worker.query.filter(m.Worker.id.in_(made)).delete(
                synchronize_session=False)
        db.session.commit()
        print('\n--- and this test leaves nothing behind ---')
        check('its workers are gone', db.session.execute(text(
            "select count(*) from workers where full_name like 'ZZBulkHindi%'"
        )).scalar(), 0)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('Every bulk action now answers in the language the app is set to.')
