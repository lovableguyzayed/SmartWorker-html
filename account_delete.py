"""Deleting a business and everything in it, for good.

Google Play asks that whoever can make an account in an app can also delete it
there. The owner asks for it on /account/delete, with the password; this does it.

Everything is found by the account number each row carries rather than from a
list of tables kept here, so a table added next year is not forgotten.
"""
import logging
import os

from sqlalchemy import select

import storage
import supabase_auth


class CouldNotDelete(Exception):
    """Something outside the database did not answer. Nothing is deleted."""


def tables_of(db):
    """Every table with rows belonging to a business, in an order the
    database allows: what points at a row goes before the row."""
    return [t for t in reversed(db.metadata.sorted_tables) if 'account_id' in t.columns]


def _pictures(db, account_id):
    t = db.metadata.tables
    found = []
    for table, column in (('workers', 'profile_image'), ('users', 'profile_image'),
                          ('company_settings', 'logo')):
        c = t[table].c
        found += db.session.execute(
            select(c[column]).where(c.account_id == account_id, c[column].isnot(None))).scalars()
    return found


def delete(db, account_id, me_id, static_folder):
    """Delete the business. Commits; on CouldNotDelete nothing has gone from
    the database.

    The pictures and the sign-in service are asked before the commit: once the
    rows are gone nobody would know which picture or login was whose.
    """
    accounts, users = db.metadata.tables['accounts'], db.metadata.tables['users']
    pictures = _pictures(db, account_id)
    logins = db.session.execute(
        select(users.c.id, users.c.supabase_uid).where(users.c.account_id == account_id)).all()
    try:
        for table in tables_of(db):
            db.session.execute(table.delete().where(table.c.account_id == account_id))
        db.session.execute(accounts.delete().where(accounts.c.id == account_id))

        if storage.storage_enabled():
            try:
                storage.delete_account_pictures(account_id, pictures)
            except Exception as exc:
                raise CouldNotDelete('pictures: %s' % type(exc).__name__)
        # The person asking goes last: if the service stops answering half way
        # they can still sign in and press again.
        for user_id, uid in sorted(logins, key=lambda row: row[0] == me_id):
            if uid and not supabase_auth.admin_delete_user(uid)['ok']:
                raise CouldNotDelete('sign-in service')
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    marker = '/static/uploads/'
    for path in pictures:
        if path.startswith(marker) and '..' not in path:
            try:
                os.remove(os.path.join(static_folder, 'uploads', *path[len(marker):].split('/')))
            except OSError:
                pass
    logging.info('Account %s deleted by its owner', account_id)
