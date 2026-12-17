"""Passive check of one selected, paused pilot. Read original job and item IDs on stdin."""
import argparse
from contextlib import closing
import fcntl
import json
from pathlib import Path
import sqlite3
import sys

from groups_cdp import Stop, quiet_hours, unique
from groups_read import inspect_members
from meeple_receiver import GROUP, JOB, RECORD, plain_address, validate


def selected(data, config, job, item):
    if not JOB.fullmatch(job) or not RECORD.fullmatch(item):
        raise Stop('selection')
    try:
        settings = json.loads(config.read_text(), object_pairs_hook=unique)
        if settings.get('enrollment', 'off') != 'off':
            raise Stop('require_off')
        owners, manager = settings['owners'], settings['manager']
        if (not isinstance(owners, list) or len(owners) != 1
                or not plain_address(owners[0]) or not plain_address(manager)):
            raise Stop('pins')
    except (OSError, KeyError, ValueError, AttributeError, TypeError):
        raise Stop('pins') from None

    # Store() can create files, chmod and migrate. Never construct it here.
    uri = (data / 'intake.sqlite3').resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
        db.execute('PRAGMA query_only=ON')
        rows = db.execute('''
            SELECT j.body, r.body, e.target
            FROM control c JOIN enrollment e ON e.owner=c.owner AND e.target=c.active
            JOIN jobs j ON j.id=e.job AND j.owner=e.owner
            JOIN items i ON i.job=j.id AND i.record=e.record
            JOIN records r ON r.owner=e.owner AND r.id=e.record AND r.target=e.target
            JOIN outcomes o ON o.owner=e.owner AND o.target=e.target
            WHERE c.id=1 AND c.owner=? AND c.manager=? AND c.normal=0
              AND c.pilot_job=? AND c.pilot_record=? AND c.pause='loading'
              AND e.job=c.pilot_job AND e.record=c.pilot_record
              AND e.phase='paused' AND e.status='paused' AND e.reason='browser'
              AND e.attempt IS NULL AND e.signal IS NULL AND e.rechecks=0
              AND o.verified_at IS NULL AND o.added_at IS NULL
              AND NOT EXISTS (SELECT 1 FROM audit a WHERE a.owner=e.owner
                              AND a.target=e.target AND a.attempt IS NOT NULL)
        ''', (owners[0], manager, job, item)).fetchall()
    if len(rows) != 1:
        raise Stop('selection')
    body, record, target = rows[0]
    envelope = validate(json.loads(body, object_pairs_hook=unique))
    signup = json.loads(record, object_pairs_hook=unique)
    if (envelope['version'] != 2 or signup not in envelope['records'] or signup['id'] != item
            or target != f'signup:{GROUP}:' + signup['email'].lower()):
        raise Stop('selection')
    return manager, signup['email']


def inspect(data, config, job, item):
    # Selection already created the lock. Keep it for the whole observation.
    with (data / 'processor.lock').open('rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pins = selected(data, config, job, item)
        if quiet_hours():
            raise Stop('quiet_hours')
        result = inspect_members(*pins)
        if selected(data, config, job, item) != pins:
            raise Stop('pins')
        return result


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, 'Inspection stopped: arguments\n')


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args()
    try:
        ids = sys.stdin.read(99).splitlines()
        if len(ids) != 2:
            raise Stop('selection')
        result = inspect(args.data, args.config, *ids)
    except Stop as error:
        raise SystemExit(f'Inspection stopped: {error}') from None
    except BlockingIOError:
        raise SystemExit('Inspection stopped: busy') from None
    except Exception:
        raise SystemExit('Inspection stopped: unavailable') from None
    # Exit success means the context was verified, never authorization or
    # proof of target coverage. Incomplete evidence has no address verdict.
    print('account=verified group=verified view=verified')
    if result in ('match', 'absent'):
        print(f'coverage=complete members={result}')
    else:
        print(f'coverage=incomplete members=unknown reason={result.removeprefix("incomplete_")}')


if __name__ == '__main__':
    main()
