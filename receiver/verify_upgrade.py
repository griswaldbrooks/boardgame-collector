"""Offline upgrade from the five-table receiver. Never print row contents."""
import argparse
from contextlib import closing
from itertools import zip_longest
import os
from pathlib import Path
import sqlite3

from meeple_receiver import Store

BASE = {'jobs', 'records', 'items', 'outcomes', 'audit'}
NEW = {'enrollment', 'control'}


def compare(backup, live):
    if backup.samefile(live) or backup.stat().st_mode & 0o077:
        raise ValueError('A distinct private backup is required')
    with closing(sqlite3.connect(backup.resolve().as_uri() + '?mode=ro', uri=True)) as old, \
            closing(sqlite3.connect(live.resolve().as_uri() + '?mode=ro', uri=True)) as current:
        for db in (old, current):
            if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise ValueError('Integrity check failed')
        def tables(db):
            return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables(old) != BASE or tables(current) not in (BASE, BASE | NEW):
            raise ValueError('Expected the legacy five-table intake store')
        for table in tables(current) - BASE:
            if current.execute(f'SELECT 1 FROM {table} LIMIT 1').fetchone():
                raise ValueError('New work already present. Stop and reconcile')
        for table in BASE:
            columns = [row[1] for row in old.execute(f'PRAGMA table_info({table})')]
            names = ','.join('"' + c.replace('"', '""') + '"' for c in columns)
            sql = f'SELECT rowid,{names} FROM {table} ORDER BY rowid'
            if any(a != b for a, b in zip_longest(old.execute(sql), current.execute(sql))):
                raise ValueError(f'Backup differs in {table}. Stop and reconcile')


def verify(data, backup, migrate):
    live = data / 'intake.sqlite3'
    compare(backup, live)
    if migrate:
        Store(data)
        compare(backup, live)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--backup', type=Path, required=True)
    parser.add_argument('--migrate', action='store_true')
    args = parser.parse_args()
    verify(args.data, args.backup, args.migrate)
    print('SQLite integrity and legacy rows verified. No work or activation found.')
