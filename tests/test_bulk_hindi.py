"""Bulk actions answered in English on a Hindi screen.

Every list in the app has a tick-the-boxes toolbar — select workers, mark
a month paid, delete transactions — and each of those actions answers with
a one-line toast. Those toasts were in English whatever language the app
was set to, all of them, for every list.

They were missed because of how they travel. A flash is translated at the
point of display, by a template filter over get_flashed_messages, which is
why none of routes.py's hundred-odd flash() calls had to be touched to get
Hindi. A bulk action has no display to hook: the endpoint answers in JSON
and multiselect.js toasts m.text straight onto the screen. And the Hindi
sweep in tools/ux could not see them either, because it reads rendered
HTML and these are never in any — which is why the sweep could report zero
gaps while 32 messages sat in English.

One of them even had a Hindi shape already written for it, the sentence
about workers who had drawn more than the month was worth. It had never
once fired. That is what gave this away.

bulk._msg() is the single funnel for all of them and now translates there.
The counted noun has to be Hindi before it is interpolated, because a shape
copies whatever sits in a slot across untouched — otherwise the sentence
comes out as "3 workers मिटा दिए गए।"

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
        for table in ('payroll_records', 'worker_transactions',
                      'attendance_records'):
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
