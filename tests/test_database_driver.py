"""Whatever Postgres URL the host is configured with has to have a driver.

This is the test that was missing. Production died on a redeploy with

    File ".../sqlalchemy/dialects/postgresql/psycopg.py", in import_dbapi
        import psycopg
    ModuleNotFoundError: No module named 'psycopg'

and no commit of ours was near it. requirements.txt pinned sqlalchemy only
as >=2.0.41, a fresh install on the host resolved 2.1, and 2.1 changed what
a plain postgresql:// URL means: under 2.0 it loaded psycopg2, under 2.1 it
loads psycopg (v3). The app never said which it wanted, so the answer came
from whichever version pip happened to resolve that day.

Nothing local could catch it. Development is SQLite and loads no Postgres
driver at all, so every suite stayed green while the one configuration that
matters could not import its own database.

So the check here is deliberately not "is psycopg2 installed". It is: for
every URL shape this app can be handed, resolve the driver the way
SQLAlchemy will at runtime, and import it. That question survives the
library changing its mind again.

The other half came later: the same thing could happen with any library, as
long as a deploy takes whatever is newest that day. So requirements.txt has
one exact number for each, and this holds it to that: nothing without a
number, nothing that comes in from the side, nothing that one of the Pythons
the host may use refuses to install, and the tests run with the same numbers
as the live app.
"""
import ast
import glob
import importlib
import importlib.metadata as installed
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from sqlalchemy.engine.url import make_url  # noqa: E402
import sqlalchemy  # noqa: E402

try:
    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.specifiers import SpecifierSet
    from packaging.utils import canonicalize_name
except ImportError:  # pip always carries a copy of its own
    from pip._vendor.packaging.requirements import (InvalidRequirement,
                                                    Requirement)
    from pip._vendor.packaging.specifiers import SpecifierSet
    from pip._vendor.packaging.utils import canonicalize_name

import app as A  # noqa: E402

failures = []


def check(label, got, want):
    if got == want:
        print('  PASS %-54s %s' % (label, repr(got)[:24]))
    else:
        failures.append(label)
        print('  FAIL %-54s got=%r want=%r' % (label, got, want))


print('running against SQLAlchemy %s' % sqlalchemy.__version__)

# Every form the host might be configured with. The first is the one that
# broke: it names no driver, so it takes the library default.
URLS = [
    'postgresql://user:pw@host:5432/db',
    'postgresql+psycopg://user:pw@host:5432/db',
    'postgresql+psycopg2://user:pw@host:5432/db',
    # What app.py rewrites a Heroku/Supabase-style URL into.
    'postgresql://user:pw@db.abcdefgh.supabase.co:5432/postgres?sslmode=require',
]

print('\n--- the driver each URL resolves to is installed ---')
for url in URLS:
    dialect = make_url(url).get_dialect()
    driver = dialect.driver
    try:
        importlib.import_module(driver)
        ok = True
    except ImportError:
        ok = False
    check('%-38s -> %s' % (url.split('@')[0][:38], driver), ok, True)

print('\n--- requirements.txt has one exact number for every library ---')
# Listing them is what makes the above true on a host, where this test does
# not run. Reading the file is the only way to assert it from here.
wanted, wrong = {}, []
for line in open(os.path.join(ROOT, 'requirements.txt'), encoding='utf-8'):
    line = line.split('#')[0].strip()
    if not line:
        continue
    try:
        one = Requirement(line)
    except InvalidRequirement:  # another file, an address, a slip of the hand
        wrong.append(line)
        continue
    numbers = list(one.specifier)
    if (len(numbers) != 1 or numbers[0].operator != '=='
            or '*' in numbers[0].version or canonicalize_name(one.name) in wanted):
        wrong.append(line)
    wanted[canonicalize_name(one.name)] = one


def number(name):
    return ' '.join(s.version for s in wanted[name].specifier)


def installed_here(name):
    try:
        return installed.version(name)
    except installed.PackageNotFoundError:
        return 'nothing'


check('one library on a line, with == and a whole number', wrong, [])
check('both Postgres drivers are in it',
      sorted(n for n in wanted if n.startswith('psycopg')),
      ['psycopg', 'psycopg-binary', 'psycopg2-binary'])
render = open(os.path.join(ROOT, 'render.yaml'), encoding='utf-8').read()
check('this is the file the host installs',
      re.findall(r'buildCommand: (.*)', render),
      ['pip install -r requirements.txt'])
check('what the host starts is in it',
      [c for c in re.findall(r'startCommand: (\S+)', render)
       if c not in wanted], [])

print('\n--- the app imports nothing that is not in it ---')
# It would work here, where the library happens to be, and nowhere else.
ours = {os.path.basename(f)[:-3] for f in glob.glob(os.path.join(ROOT, '*.py'))}
comes_from = installed.packages_distributions()
missing = []
for path in sorted(glob.glob(os.path.join(ROOT, '*.py'))):
    for node in ast.walk(ast.parse(open(path, encoding='utf-8').read())):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names = [node.module]
        else:
            continue
        for name in {n.split('.')[0] for n in names}:
            if name in ours or name in sys.stdlib_module_names:
                continue
            if not wanted.keys() & {canonicalize_name(d)
                                    for d in comes_from.get(name, [])}:
                missing.append('%s in %s' % (name, os.path.basename(path)))
check('every import of the app comes from the list', missing, [])

print('\n--- nothing comes in from the side, whichever Python the host has ---')
# render.yaml asks for 3.11, but a service that was not made from that file
# has the Python of the day it was made, up to 3.14. One library of the list
# does not exist for 3.14: with a bare number there, the install would stop
# and nothing could go live any more.
HOST = {'sys_platform': 'linux', 'platform_system': 'Linux', 'os_name': 'posix',
        'implementation_name': 'cpython',
        'platform_python_implementation': 'CPython'}
for python in ('3.11', '3.12', '3.13', '3.14'):
    there = dict(HOST, python_version=python, python_full_version=python + '.0')
    listed = {n for n in wanted
              if not wanted[n].marker or wanted[n].marker.evaluate(there)}
    refused, loose = [], []
    for name in sorted(listed):
        if installed_here(name) != number(name):
            continue  # its papers are of another version: said below
        allowed = installed.metadata(name)['Requires-Python'] or ''
        if not SpecifierSet(allowed).contains(python + '.0'):
            refused.append('%s wants Python %s' % (name, allowed))
        for line in installed.requires(name) or []:
            asked = Requirement(line)
            if asked.marker and not any(
                    asked.marker.evaluate(dict(there, extra=extra))
                    for extra in {''} | set(wanted[name].extras)):
                continue
            other = canonicalize_name(asked.name)
            if other not in listed or not asked.specifier.contains(
                    number(other), prereleases=True):
                loose.append('%s asks for %s' % (name, line))
    check('Python %s: every one can be installed' % python, refused, [])
    check('Python %s: what they ask for is in the list too' % python, loose, [])

print('\n--- the tests run with the same numbers as the live app ---')
# Otherwise every other test says something about libraries nobody is using.
differ = []
for name in sorted(wanted):
    if wanted[name].marker and not wanted[name].marker.evaluate():
        continue
    if installed_here(name) != number(name):
        differ.append('%s: %s here, %s live'
                      % (name, installed_here(name), number(name)))
check('the numbers here are those of the list', differ, [])
if differ:
    print('       to put that right: '
          'python3 -m pip install -r requirements.txt')

print('\n--- a missing driver is named, not just traced ---')
# The guard logs one sentence saying which module to install. It must never
# raise on the way past: it runs at import, before anything is serving.
for url in URLS + ['sqlite:///x.db', 'not a url at all', '']:
    try:
        A._check_database_driver(url)
        ok = True
    except Exception as exc:
        ok = 'raised %s' % type(exc).__name__
    check('survives %r' % url[:34], ok, True)

print('\n--- and it does not cry wolf ---')
# The first version of this guard did __import__(dialect.driver). SQLite's
# driver is named "pysqlite" and the module is the standard library's
# sqlite3, so it logged a missing driver on every development run — a false
# alarm in the logs is worse than the silence it replaced, because the next
# real one is read as noise.
import logging  # noqa: E402


class Catcher(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record)


catcher = Catcher()
logging.getLogger().addHandler(catcher)
try:
    for url in ['sqlite:///smartworker.db', 'sqlite://'] + URLS:
        A._check_database_driver(url)
finally:
    logging.getLogger().removeHandler(catcher)
check('nothing is logged when every driver is present',
      [r.getMessage()[:60] for r in catcher.records
       if r.levelno >= logging.ERROR], [])

print()
if failures:
    print('FAILED %d of the checks above:' % len(failures))
    for label in failures:
        print('  %s' % label)
    sys.exit(1)
print('Every URL this app can be given has a driver behind it.')
