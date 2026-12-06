"""Two things about the line an owner reads on the notifications screen.

A notification has a title and a body. The body has been translated piece
by piece for a while -- "bulk" becomes "एक साथ कई", "scanner" becomes
"स्कैनर", and a site's own name is left alone. The title never was. It is
printed raw, and the `lparts` filter would not help it anyway because
lparts splits on the dot and a title is joined by an em dash.

So the line that says what actually happened stayed in English on a Hindi
screen, every time:

    3 workers — present
    Ramesh Thapa (USC010) — half day

The part after the dash is the whole point of the line. Now translated at
display, with the part before it left exactly as written when it is
somebody's name.

The second thing is a regression I caused and then found here.

When bulk messages were given Hindi, _plural() started returning the
translated noun, which is right for a message on its way to a screen --
a flash pattern copies whatever sits in a slot across untouched, so the
noun has to be Hindi before it goes in. But one caller of _plural() does
not build a message. It builds a notification TITLE, which is written to
the database and read later, possibly by somebody reading in the other
language. Measured, the title a bulk attendance mark stored:

    an admin working in English   '3 workers — present'
    an admin working in Hindi     '3 मज़दूर — present'

Half translated, permanently, and then unreachable by the display-time
translator, which matches against the canonical English. This app keeps
stored prose in English and translates it when it is read -- that is what
i18n.translate_note and the note patterns are for -- and I had quietly
broken that rule for one row type.

bulk._plural_en() now serves the stored title and _plural() serves the
messages, so both halves are right for their own job.

Run from the project root:  python3 tests/test_notification_title.py
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)

from flask import session

from app import app
import bulk
import i18n
import routes

fails = []


def check(label, got, want):
    ok = got == want
    if not ok:
        fails.append((label, got, want))
    print('  %-5s %-52s %r' % ('OK' if ok else 'FAIL', label, got))


D = routes.NOTE_DASH


def shown(title, lang):
    with app.test_request_context():
        session['lang'] = lang
        return app.jinja_env.filters['lntitle'](title)


def stored(n, lang):
    """The title a bulk attendance mark writes, as bulk.py builds it."""
    with app.test_request_context():
        session['lang'] = lang
        return '%d %s%s%s' % (n, bulk._plural_en(n, 'worker'), D, 'present')


print('--- what gets written to the database ---')
check('English admin stores canonical English',
      stored(3, 'en'), '3 workers' + D + 'present')
check('and so does a Hindi admin, which is the point',
      stored(3, 'hi'), '3 workers' + D + 'present')
check('one worker is singular', stored(1, 'en'), '1 worker' + D + 'present')
# The regression this test exists for: if the stored title is translated,
# it comes out half Hindi and the display translator can never match it.
check('no Devanagari reaches the database',
      any('ऀ' <= c <= 'ॿ' for c in stored(3, 'hi')), False)

print('\n--- and the display message still translates, as it must ---')
with app.test_request_context():
    session['lang'] = 'hi'
    check('a counted noun in a MESSAGE is Hindi',
          bulk._plural(3, 'worker'), 'मज़दूर')
    session['lang'] = 'en'
    check('and English when the app is English',
          bulk._plural(3, 'worker'), 'workers')

print('\n--- the title on a Hindi screen ---')
check('a bulk mark', shown('3 workers' + D + 'present', 'hi'),
      '3 मज़दूर' + D + 'हाज़िर')
check('one worker', shown('1 worker' + D + 'absent', 'hi'),
      '1 मज़दूर' + D + 'ग़ैरहाज़िर')
check('a check-out', shown('5 workers' + D + 'checked out', 'hi'),
      '5 मज़दूर' + D + 'छुट्टी हो गई')
check('leave', shown('2 workers' + D + 'on leave', 'hi'),
      '2 मज़दूर' + D + 'छुट्टी पर')
check('a single mark keeps the name',
      shown('Ramesh Thapa (USC010)' + D + 'half day', 'hi'),
      'Ramesh Thapa (USC010)' + D + 'आधा दिन')
check('money booked at the scanner',
      shown('Ramesh Thapa (USC010)' + D + 'Advance Salary', 'hi'),
      'Ramesh Thapa (USC010)' + D + 'पेशगी तनख़्वाह')

print('\n--- and English is left exactly alone ---')
for title in ('3 workers' + D + 'present',
              'Ramesh Thapa (USC010)' + D + 'half day',
              '5 workers' + D + 'checked out'):
    check('unchanged: %s' % title[:30], shown(title, 'en'), title)

print('\n--- the awkward inputs ---')
check('a title with no dash passes through',
      shown('Something nobody has a pattern for', 'hi'),
      'Something nobody has a pattern for')
check('empty is safe', shown('', 'hi'), '')
check('None is safe', shown(None, 'hi'), '')
check('a status nobody translated passes through',
      shown('4 workers' + D + 'teleported', 'hi'),
      '4 मज़दूर' + D + 'teleported')
# A name that looks like a count must not be mangled into a noun lookup.
check('a one-word name is not read as a count',
      shown('Javed' + D + 'present', 'hi'), 'Javed' + D + 'हाज़िर')

print('\n--- the words themselves ---')
for word, hindi in (('present', 'हाज़िर'), ('absent', 'ग़ैरहाज़िर'),
                    ('late', 'देर से'), ('half day', 'आधा दिन'),
                    ('on leave', 'छुट्टी पर'),
                    ('checked out', 'छुट्टी हो गई'),
                    ('worker', 'मज़दूर'), ('workers', 'मज़दूर')):
    got = (i18n.bulk_noun(word, 'hi') if word in ('worker', 'workers')
           else i18n.translate(word, 'hi'))
    check('%s' % word, got, hindi)

print()
if fails:
    print('FAILED %d of the checks above:' % len(fails))
    for label, got, want in fails:
        print('   %s: got %r, want %r' % (label, got, want))
    sys.exit(1)
print('The notifications screen reads in Hindi, and the database does not.')
