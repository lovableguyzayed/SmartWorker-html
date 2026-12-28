"""Which company keeps the database, and until when.

Render shuts a free database thirty days after it was made, and a fortnight
later erases it with everything in it (https://render.com/docs/free). The owner
was asked three times to look that day up on Render's own screens, and nobody
knew it still. The app is nearer to it than he is. The address it connects to
says whose computer the database is on, and on Render the name says when it was
made: the twenty letters after "dpg-" are a number that begins with the time.

What cannot be seen from here is whether it has been paid for. It has, if it
answers after its day has gone by. Until then the owner says so.

Only the name of a company and days leave this file: the address has the
password in it.
"""
import re
from collections import namedtuple
from datetime import datetime, timedelta, timezone

from sqlalchemy.engine import make_url

from timeutil import IST, now_ist

#: Open for so long, then shut but kept, and then erased.
FREE_DAYS, KEPT_DAYS = 30, 14

#: Render does not shut it on the stroke. It is called paid for only after this.
LATE_DAYS = 3

Home = namedtuple('Home', 'company made')
Closing = namedtuple('Closing', 'shut erased')

_LETTERS = '0123456789abcdefghijklmnopqrstuv'


def home(url):
    """Home('Render', when), Home('Supabase', None), Home('neon.tech', None).

    'file' for a file on the server itself, and '' for an address that says
    nothing."""
    address = make_url(url)
    if address.get_backend_name() == 'sqlite':
        return Home('file', None)
    host = (address.host or '').lower()
    name = re.match('dpg-([%s]{20})(?![a-z0-9])' % _LETTERS, host)
    if name or host.endswith('.render.com'):
        return Home('Render', name and _made(name[1]))
    if host.endswith(('.supabase.co', '.supabase.com')):
        return Home('Supabase', None)
    company = re.search(r'[a-z0-9-]+\.[a-z]{2,}$', host)
    return Home(company[0] if company else '', None)


def _made(letters):
    """The first 32 bits are the second it was made. None if that is no day a
    database can have been made on: then it is some other kind of name."""
    bits = ''.join(format(_LETTERS.index(c), '05b') for c in letters)
    moment = datetime.fromtimestamp(int(bits[:32], 2), timezone.utc).astimezone(IST).replace(tzinfo=None)
    return moment if datetime(2019, 1, 1) < moment <= now_ist() + timedelta(days=1) else None


def closing(made, today):
    """The days a free one on Render, made then, is shut and erased; None if it
    has outlived them, as only one that is paid for does."""
    shut = (made + timedelta(days=FREE_DAYS)).date()
    if today > shut + timedelta(days=LATE_DAYS):
        return None
    return Closing(shut, shut + timedelta(days=KEPT_DAYS))
