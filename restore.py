"""Loading the owner's backup zip back into the app.

backup.py writes the file; this reads it. Until this existed the zip was a
copy he could look at and nothing more: with the database gone, a year of
attendance and payments would have had to be typed in again by hand.

What keeps it safe:

  * It only ever goes into an empty workspace. Nothing that exists is
    overwritten or doubled, because there is nothing there. The caller checks.
  * All of it or none of it. The file is read and understood in full before
    the first row is written, and one commit at the end writes everything.
  * Every row is given to the workspace that asked. The account number in the
    file is never used, and no row keeps its old number: rows from another
    business may already have it in the database.
"""
import csv
import datetime
import io
import math
import re
import zipfile
import zlib

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, Time, insert

#: What the files inside may add up to, unpacked. Four hundred workers for
#: three years is about 60 MB.
MAX_UNPACKED = 200 * 1024 * 1024

#: Without these four it is some other zip.
NEEDED = ('workers', 'attendance', 'transactions', 'payroll')

#: Columns that name a row in another table. The database only knows some of
#: these as foreign keys, so all of them are written here.
_PEOPLE = {'created_by': 'users', 'updated_by': 'users', 'changed_by': 'users',
           'marked_by': 'users', 'acknowledged_by': 'users'}
_PLACES = {'worker_id': 'workers', 'site_id': 'sites', 'project_id': 'projects',
           'task_id': 'work_tasks'}
#: The same, as "3,7,12" in one column.
LISTS = {'assigned_site_ids': 'sites', 'assigned_project_ids': 'projects',
         'assigned_worker_ids': 'workers'}
#: And in the rules a month was paid by, the projects whose penalty stopped.
STOPPED = re.compile(r'(?<="penalty_stops": \[)[\d, ]+(?=\])')

#: Rows a new workspace may already have, and what makes one the same one.
#: These are settings: the backup's figure replaces what is there.
SAME_ROW = {'company_settings': (), 'departments': ('name',),
            'salary_policies': ('worker_id',), 'statutory_deductions': ('name',),
            'minimum_wages': ('category',)}

#: Rows handed over at a time. The server has 512 MB for everything.
SLICE = 2000

ROLES = ('admin', 'manager', 'attendance', 'worker')


class BadBackup(ValueError):
    """The file cannot be loaded. ``reason`` is for the log, never the screen:
    it says where the trouble is, not what was written there."""

    def __init__(self, message, reason=''):
        super().__init__(message)
        self.reason = reason


NOT_OURS = 'This is not a SmartWorker backup. Choose the zip file just as the app gave it.'
DAMAGED = ('This backup is damaged, or was changed after it was taken. '
           'Nothing was loaded. Choose another one.')


def refers_to(table, column):
    """The table a column's number points into, or None."""
    if table == 'workers' and column == 'worker_id':
        return None     # his employee code, "CI001"
    return _PEOPLE.get(column) or _PLACES.get(column)


def _value(column, text):
    if text == '':
        if column.nullable:
            return None
        if isinstance(column.type, (Boolean, Integer, Float, Date, DateTime, Time)):
            raise ValueError('empty')
        return ''
    kind = column.type
    if isinstance(kind, Boolean):
        return {'True': True, 'False': False}[text]
    if isinstance(kind, Integer):
        return int(text)
    if isinstance(kind, Float):
        number = float(text)
        if not math.isfinite(number):
            raise ValueError('not a number')
        return number
    if isinstance(kind, DateTime):
        return datetime.datetime.fromisoformat(text)
    if isinstance(kind, Date):
        return datetime.date.fromisoformat(text)
    if isinstance(kind, Time):
        return datetime.time.fromisoformat(text)
    return text


def _table(name, model, text):
    # A company logo is kept inside its cell and is longer than csv allows.
    csv.field_size_limit(MAX_UNPACKED)
    lines = csv.reader(io.StringIO(text, newline=''))
    header = next(lines, None) or []
    known = {c.name: c for c in model.__table__.columns}
    # A column this version does not have is left; one the file does not
    # have takes its usual starting value.
    use = [(i, known[h]) for i, h in enumerate(header) if h in known]
    if 'id' not in header:
        raise BadBackup(DAMAGED, '%s: no id column' % name)
    rows = []
    for line in lines:
        if not line:
            continue
        if len(line) != len(header):
            raise BadBackup(DAMAGED, '%s line %d: %d cells, not %d'
                            % (name, lines.line_num, len(line), len(header)))
        row = {}
        for i, column in use:
            try:
                row[column.name] = _value(column, line[i])
            except (ValueError, KeyError):
                raise BadBackup(DAMAGED, '%s line %d: %s'
                                % (name, lines.line_num, column.name))
        rows.append(row)
    return rows


def read(data, tables):
    """The whole zip, understood. ``tables`` is [(filename, model), ...].

    Returns {'taken': the date as the README prints it, 'rows': {filename:
    [row, ...]}}. Raises BadBackup, having written nothing.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        names = set(archive.namelist())
        if not all('%s.csv' % n in names for n in NEEDED):
            raise BadBackup(NOT_OURS, 'files missing')
        if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED:
            raise BadBackup(NOT_OURS, 'too large unpacked')
        rows = {}
        for name, model in tables:
            if '%s.csv' % name in names:
                rows[name] = _table(name, model,
                                    archive.read('%s.csv' % name).decode('utf-8-sig'))
        readme = (archive.read('README.txt').decode('utf-8', 'replace')
                  if 'README.txt' in names else '')
    except BadBackup:
        raise
    except zipfile.BadZipFile as exc:
        raise BadBackup(NOT_OURS, str(exc))
    except (ValueError, csv.Error, RuntimeError, NotImplementedError, OSError, EOFError,
            zlib.error) as exc:
        raise BadBackup(DAMAGED, type(exc).__name__)
    if not rows['workers']:
        raise BadBackup('There are no workers in this backup, so there is nothing to load.')
    taken = re.search(r'^Taken: (.+?) \(IST\)', readme, re.M)
    return {'taken': taken.group(1) if taken else '', 'rows': rows}


def _once(rows, *key):
    """One row for each worker's day or month. A file from before that was a
    rule can hold a month twice; the one with money in it is the month."""
    def money(row):
        paid = row.get('paid_amount')
        return paid if paid is not None else row.get('net_pay') or 0 if row.get('status') == 'paid' else 0
    kept = {tuple(row.get(k) for k in key): row for row in sorted(rows, key=lambda r: (money(r) > 0, r['id']))}
    return [row for row in rows if kept[tuple(row.get(k) for k in key)] is row]


def load(session, tables, backup, account, me, same_person, taken_login):
    """Write the backup into ``account``. The caller commits.

    ``me`` is the login doing this. ``same_person(row)`` says whether a login
    in the file is that person's; ``taken_login(row)`` whether somebody
    already signs in with its name, number or email.

    Returns {'loaded': {filename: rows}, 'left': rows that belonged to nobody,
    'logins': names now without a password, 'not_made': names not made}.
    """
    models = dict(tables)
    models_by = {m.__table__.name: m for m in models.values()}
    ids = {m.__table__.name: {} for m in models.values()}
    out = {'loaded': {}, 'left': 0, 'logins': [], 'not_made': []}

    rows_of = dict(backup['rows'])
    rows_of['payroll'] = _once(rows_of.get('payroll', ()), 'worker_id', 'year', 'month')
    rows_of['attendance'] = _once(rows_of.get('attendance', ()), 'worker_id', 'date')

    def moved(table, row):
        """The row with the numbers this database gave, or None if it is
        about a worker who is not in the file."""
        new = {}
        for column, value in row.items():
            if column == 'id':
                continue
            if column == 'account_id':
                value = account.id
            elif column in LISTS:
                there = ids[LISTS[column]]
                value = ','.join(str(there[int(n)]) for n in (value or '').split(',')
                                 if n.strip().isdigit() and int(n) in there) or None
            elif column == 'policy_json' and value:
                value = STOPPED.sub(lambda found: ', '.join(
                    str(ids['projects'][int(n)]) for n in found.group().split(',') if int(n) in ids['projects']), value)
            else:
                target = refers_to(table, column)
                if target and value is not None:
                    value = ids[target].get(value)
                    if value is None and (column == 'worker_id'
                                          or not models_by[table].__table__.c[column].nullable):
                        return None
            new[column] = value
        new['account_id'] = account.id
        return new

    def write(table, numbered):
        # Not through the models: they turn an empty figure into its starting
        # value, and a break of "nothing" would come back as sixty minutes.
        # Asking for the new numbers back also sends the rows many at a time.
        # A year of attendance one by one is tens of thousands of trips.
        if numbered:
            made = session.execute(
                insert(table).returning(table.c.id, sort_by_parameter_order=True),
                [new for _, new in numbered]).scalars().all()
            ids[table.name].update((old, fresh) for (old, _), fresh in zip(numbered, made))

    def add(name):
        model, table = models[name], models[name].__table__.name
        numbered = []
        for row in rows_of.get(name, ()):
            new = moved(table, row)
            if new is None:
                out['left'] += 1
                continue
            same = None
            if table in SAME_ROW:
                same = (session.query(model).filter(model.account_id == account.id)
                        .filter_by(**{k: new.get(k) for k in SAME_ROW[table]}).first())
            if same is not None:
                for column, value in new.items():
                    setattr(same, column, value)
            else:
                numbered.append((row['id'], new))
            out['loaded'][name] = out['loaded'].get(name, 0) + 1
            if len(numbered) == SLICE:
                write(model.__table__, numbered)
                numbered = []
        write(model.__table__, numbered)

    workspace = rows_of.get('workspace') or []
    if workspace and workspace[0].get('name'):
        account.name = workspace[0]['name']

    for name in ('sites', 'departments', 'projects', 'work_tasks', 'workers'):
        add(name)

    # Logins after workers, whom some of them belong to. The person doing this
    # keeps the login they are using; the others come back with no password,
    # because passwords are never in the file.
    logins = rows_of.get('logins', ())
    mine = [r for r in logins if same_person(r)]
    mine.sort(key=lambda r: r.get('role') not in ('admin', 'manager'))
    others = []
    for row in logins:
        if mine and row is mine[0]:
            ids['users'][row['id']] = me.id
        elif taken_login(row):
            out['not_made'].append(row['full_name'])
        else:
            new = moved('users', dict(row, created_by=None))
            if new is None:
                out['left'] += 1
                continue
            if new.get('role') not in ROLES:
                new['role'] = 'attendance'
            others.append((row['id'], new))
            out['logins'].append(row['full_name'])
    users = models['logins'].__table__
    write(users, others)
    for row in logins:
        maker = ids['users'].get(row.get('created_by'))
        if maker and any(old == row['id'] for old, _ in others):
            session.execute(users.update().where(users.c.id == ids['users'][row['id']])
                            .values(created_by=maker))

    for name in models:
        if name not in ('sites', 'departments', 'projects', 'work_tasks', 'workers',
                        'logins', 'workspace'):
            add(name)
    session.flush()
    return out
