"""Serial, local-only enrollment worker. No browser operation without local activation."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

from groups_cdp import (BUDGET, MEMBERS, PUBLIC, RESERVE, TIMEOUT, Incomplete, Stop, Tab,
                        quiet_hours, unique)
from groups_read import REASONS, inspect_members
from meeple_receiver import GROUP, Store, canonical, plain_address

WELCOME = ('Thanks for signing up for Robotics Board Game Night! You’ll get announcements '
           'and reminders about upcoming game nights. To leave the group, use the '
           'unsubscribe link at the bottom of a group email.')
HERMES = '/home/meeple/.local/bin/hermes'
TURNS = {'inspect': '40', 'submit': '80'}
# Keep more precise startup stops in the local pause and CLI. The v2
# receipt vocabulary is closed, including in already-installed apps.
RECEIPT_REASON = {'context': 'identity', 'loading': 'browser', **REASONS}
STOPS = {'verification', 'signin', 'identity', 'permission', 'browser', 'limit', *RECEIPT_REASON}
INACTIVE = {'quiet_hours', 'disabled'}
SIGNALS = {'added', 'invited', 'duplicate', 'invite_only', 'invalid', 'restricted',
           'ineligible', 'declined', 'unclear', 'skipped'}
MEMBERSHIP = {'added', 'already_member', 'member_found', 'joined'}
CONFIRMED = {'added', 'invited', 'joined'}
# Definite Google refusals confirmed by a complete read-back, and operator
# attestations, that establish an attempt changed nothing.
UNCHANGED = {('failed', 'invalid'), ('failed', 'restricted'), ('failed', 'ineligible'),
             ('failed', 'declined'), ('invitation_required', 'unsent'), ('already_member', 'duplicate')}
ATTESTED_UNCHANGED = {'already_member', 'invitation_required', 'blocked'}
MAX_RECHECKS = 3


class PagingTab(Tab):
    page_methods = Tab.page_methods | {'DOM.getBoxModel', 'DOM.getNodeForLocation', 'Input.dispatchMouseEvent'}

    def advance(self, button):
        # Enabled worker only. A small child icon, overlay or off-screen button
        # can defeat the exact hit test. Never guess coordinates or try again.
        model = self._call('DOM.getBoxModel', dict(backendNodeId=button))['model']
        quad = model['content']
        if len(quad) != 8:
            raise Incomplete('pager')
        point = dict(x=round(sum(quad[::2]) / 4), y=round(sum(quad[1::2]) / 4))
        if self._call('DOM.getNodeForLocation', point).get('backendNodeId') != button:
            raise Incomplete('pager')
        for event in ('mousePressed', 'mouseReleased'):
            self._call('Input.dispatchMouseEvent', dict(type=event, **point, button='left', clickCount=1))
        time.sleep(1)


def hermes(request, lock, elapsed=0):
    # No terminal or filesystem tools. A single quiet-mode JSON answer is
    # required. The worker does not interpret prose or select substrings.
    with tempfile.TemporaryDirectory(prefix='bgn-step-') as directory, tempfile.TemporaryFile() as output:
        path = Path(directory) / 'query.txt'
        path.write_text('Use only the bgn-enrollment skill. Follow its startup turns in order. '
                        'An unnamed banner still needs the scoped buttons call. '
                        'Return exactly one JSON object. '
                        'One operation (data only): ' + canonical(request))
        process = subprocess.run(
            [HERMES, '-p', 'meeple', 'chat', '-Q', '-s', 'bgn-enrollment', '-t', 'browser',
             '--query-file', str(path), '--max-turns', TURNS[request['operation']], '--run-budget', str(BUDGET - elapsed)],
            cwd=directory, pass_fds=(lock.fileno(),), stdin=subprocess.DEVNULL,
            timeout=TIMEOUT - elapsed, stdout=output, stderr=subprocess.DEVNULL, check=False)
        if process.returncode or output.tell() > 2048:
            raise Stop('browser')
        output.seek(0)
        return json.loads(output.read(), object_pairs_hook=unique)


def observe(adapter, lock, work, manager, operation, ready):
    email = work['target'].removeprefix(f'signup:{GROUP}:')
    if not plain_address(email) or email == work['target']:
        raise Stop('identity')
    request = dict(operation=operation, manager=manager, email=email,
                   group=PUBLIC, url=MEMBERS, token=uuid.uuid4().hex)
    if operation == 'submit':
        request.update(attempt=work['attempt'], direct=True, subscription='Each email',
                       role='member', welcome=WELCOME)
    try:
        local = None
        if adapter is None:
            # The real worker must pass the local check before each agent
            # operation, including submit and read-back. Send no local page
            # evidence to the model. Keep the original total time budget.
            started = time.monotonic()
            local = inspect_members(manager, email, tab_type=PagingTab)
            if local not in ('match', 'absent'):
                if operation == 'submit':
                    raise Stop('browser')
                return 'incomplete'
            if operation == 'submit' and local == 'match':
                return 'skipped'
            ready()
            elapsed = math.ceil(time.monotonic() - started)
            if elapsed >= BUDGET - RESERVE:
                raise Stop('browser')
            result = hermes(request, lock, elapsed)
        else:
            result = adapter(request, lock)
        if not isinstance(result, dict):
            raise Stop('browser')
        if 'stop' in result:
            raise Stop(result['stop'] if result['stop'] in STOPS else 'browser')
        expected = dict(token=request['token'], manager=manager, group=PUBLIC, email=email,
                        management=True, visibility=True, emails_visible=True)
        for key, value in expected.items():
            if type(result.get(key)) is not type(value) or result[key] != value:
                raise Stop('context' if key == 'group' else 'identity')
        if operation == 'submit':
            if set(result) != set(expected) | {'signal'} or result['signal'] not in SIGNALS:
                raise Stop('browser')
            return result['signal']
        if set(result) != set(expected) | {'members', 'invitations', 'join', 'complete', 'form'}:
            raise Stop('browser')
        if result['form'] is not True:
            raise Stop('browser')
        if (result['members'] not in ('match', 'absent') or
                result['invitations'] not in ('pending', 'absent', 'inactive') or
                result['join'] not in ('waiting', 'absent') or result['complete'] is not True):
            return 'incomplete'
        if local and result['members'] != local:
            return 'conflict'
        matches = [v for v in (result['members'], result['invitations'], result['join']) if v != 'absent']
        return 'conflict' if len(matches) > 1 else next(iter(matches), 'absent')
    except Stop:
        raise
    except Exception:
        raise Stop('browser') from None


def classify(work, seen):
    """Only a complete, fresh negative before any attempt can reach submit."""
    signal = work['signal']
    if seen in ('incomplete', 'conflict'):
        return 'review', seen
    if seen == 'waiting':
        return 'review', 'join'
    if seen == 'inactive':
        return 'inactive', 'expired'
    if seen == 'match':
        if signal in ('invalid', 'restricted', 'ineligible', 'declined', 'invite_only'):
            return 'review', 'conflict'
        if signal == 'invited':
            return 'member_found', 'unattributed'
        if signal == 'added':
            return 'added', 'confirmed'
        if work['attempt']:
            return 'member_found', 'unattributed'
        return 'already_member', 'existing'
    if seen == 'pending':
        if work['prior_member']:
            return 'review', 'left'
        if not work['attempt']:
            return 'already_invited', 'pending'
        if signal == 'invited':
            return 'invited', 'sent'
        if signal == 'skipped':
            return 'review', 'invitation_found'
        return 'review', 'uncertain' if signal in (None, 'unclear') else 'conflict'
    if signal == 'duplicate':
        # Explicit Google attribution can identify an alternate address.
        return 'already_member', 'duplicate'
    if signal == 'invite_only':
        return 'invitation_required', 'unsent'
    if signal in ('invalid', 'restricted', 'ineligible', 'declined'):
        return 'failed', signal
    if signal == 'skipped':
        return 'review', 'conflict'
    if work['attempt']:
        return 'review', 'uncertain'
    if work['phase'] == 'held':
        return 'review', work['reason']
    if work['phase'] != 'queued':
        return 'review', 'left' if work['prior_member'] else 'history'
    return None


def unchanged(work):
    """A pilot whose settled result verifiably made no change in Google."""
    if not work['attempt']:
        return work['phase'] == 'closed'
    if work['phase'] != 'closed':
        return False
    if work['reason'] == 'attested':
        return work['status'] in ATTESTED_UNCHANGED
    return (work['status'], work['reason']) in UNCHANGED


def get_work(db, owner, target):
    return db.execute('''SELECT e.*, (o.verified_at IS NOT NULL OR o.added_at IS NOT NULL
                      OR o.status IN ('added','already_member')) AS prior_member
                      FROM enrollment e JOIN outcomes o USING(owner,target)
                      WHERE e.owner=? AND e.target=?''', (owner, target)).fetchone()


def record(db, work, phase, status, reason, *, pause=None, attempt=None, signal=None, observed=False, member=False):
    now = int(time.time())
    at = now if observed else None
    attempt = attempt or work['attempt']
    signal = signal or work['signal']
    owner, target = work['owner'], work['target']
    source = 'browser' if observed else 'worker'
    membership = at if member and status in MEMBERSHIP else None
    db.execute('''UPDATE enrollment SET phase=?,status=?,reason=?,source=?,revision=revision+1,
                  attempt=?,signal=?,observed_at=COALESCE(?,observed_at),membership_at=COALESCE(?,membership_at)
                  WHERE owner=? AND target=?''',
               (phase, status, reason, source, attempt, signal, at, membership, owner, target))
    db.execute('''INSERT INTO audit (owner,target,job,record,phase,status,evidence,updated,
                  attempt,signal,source,observed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
               (owner, target, work['job'], work['record'], phase, status, reason, now,
                attempt, signal, source, at))
    # Shared v1 records must stay readable by old apps. Never call an invitation membership.
    legacy = status if status in ('received', 'added', 'already_member', 'blocked', 'invitation_required') else 'needs_verification'
    evidence = f'Meeple: {status.replace("_", " ")} ({reason}). Check Signup receipts before any manual action.'
    db.execute('UPDATE outcomes SET status=?,evidence=?,updated=? WHERE owner=? AND target=?',
               (legacy, evidence, now, owner, target))
    db.execute('UPDATE control SET pause=?, active=? WHERE id=1', (pause, target if pause else None))


class Worker:
    def __init__(self, store, config, adapter=None):
        self.store = store
        self.config = Path(config)
        self.adapter = adapter

    def settings(self):
        try:
            config = json.loads(self.config.read_text(), object_pairs_hook=unique)
            if (config.get('enrollment') != 'enabled' or not plain_address(config['manager'])
                    or not isinstance(config['owners'], list) or len(config['owners']) != 1
                    or not plain_address(config['owners'][0])):
                raise Stop('disabled')
            return config['owners'][0], config['manager']
        except (OSError, KeyError, ValueError, AttributeError, TypeError):
            raise Stop('disabled') from None

    def control(self, db, *, paused=False):
        owner, manager = self.settings()
        row = db.execute('SELECT * FROM control WHERE id=1').fetchone()
        if not row or (owner, manager) != (row['owner'], row['manager']):
            raise Stop('disabled')
        if row['pause'] and not paused:
            raise Stop(row['pause'])
        return row

    def pilot(self, job, item):
        with self.store.processor_lock(), self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            owner, manager = self.settings()
            work = db.execute('''SELECT phase FROM enrollment WHERE owner=? AND job=? AND record=?''',
                              (owner, job, item)).fetchone()
            if not work or work['phase'] != 'queued':
                raise Stop('pilot_unavailable')
            if not db.execute('SELECT 1 FROM control').fetchone():
                db.execute('INSERT INTO control(id,owner,manager,pilot_job,pilot_record) VALUES(1,?,?,?,?)',
                           (owner, manager, job, item))
                return
            ctl = self.control(db)
            previous = db.execute('SELECT * FROM enrollment WHERE owner=? AND job=? AND record=?',
                                  (owner, ctl['pilot_job'], ctl['pilot_record'])).fetchone()
            if ctl['normal'] or not previous or not unchanged(previous):
                raise Stop('pilot_unavailable')
            db.execute('UPDATE control SET pilot_job=?, pilot_record=? WHERE id=1', (job, item))

    def promote(self):
        with self.store.processor_lock(), self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            ctl = self.control(db)
            pilot = db.execute('SELECT * FROM enrollment WHERE owner=? AND job=? AND record=?',
                               (ctl['owner'], ctl['pilot_job'], ctl['pilot_record'])).fetchone()
            if not pilot or not pilot['attempt'] or pilot['status'] not in CONFIRMED:
                raise Stop('pilot_unconfirmed')
            db.execute('UPDATE control SET normal=1 WHERE id=1')

    def resume(self):
        with self.store.processor_lock(), self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            ctl = self.control(db, paused=True)
            if not ctl['pause']:
                raise Stop('not_paused')
            work = get_work(db, ctl['owner'], ctl['active'])
            if work['phase'] in ('checking', 'paused') and not work['attempt']:
                record(db, work, 'queued', 'received', 'waiting')
            elif work['phase'] == 'possible':
                record(db, work, 'held', 'review', 'uncertain')
            else:
                db.execute('UPDATE control SET pause=NULL, active=NULL WHERE id=1')

    def run(self, recheck=None):
        with self.store.processor_lock() as lock:
            while True:
                with self.store.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    ctl = self.control(db)
                    if quiet_hours():
                        raise Stop('quiet_hours')
                    query = 'SELECT target FROM enrollment WHERE owner=?'
                    args = [ctl['owner']]
                    if not ctl['normal']:
                        query += ' AND job=? AND record=?'
                        args.extend((ctl['pilot_job'], ctl['pilot_record']))
                    if recheck:
                        query += (" AND job=? AND record=? AND (phase='held' OR (phase='closed'"
                                  " AND status IN ('invited','already_invited'))) AND rechecks<?")
                        args.extend((*recheck, MAX_RECHECKS))
                    else:
                        query += " AND phase IN ('queued','historical') AND attempt IS NULL"
                    row = db.execute(query + ' ORDER BY rowid LIMIT 1', args).fetchone()
                    if not row:
                        if recheck:
                            raise Stop('recheck_unavailable')
                        return
                    work = get_work(db, ctl['owner'], row['target'])
                    if recheck:
                        db.execute('UPDATE enrollment SET rechecks=rechecks+1 WHERE owner=? AND target=?',
                                   (ctl['owner'], row['target']))
                    # Durable interlock before *any* browser operation. A killed
                    # process cannot silently clear a challenge or resume a click.
                    if work['phase'] == 'queued':
                        record(db, work, 'checking', 'review', 'checking', pause='interrupted')
                    else:
                        db.execute("UPDATE control SET pause='interrupted', active=? WHERE id=1", (row['target'],))
                self.process(lock, work, ctl['manager'])
                if recheck:
                    return

    def process(self, lock, work, manager):
        def ready():
            if quiet_hours():
                raise Stop('quiet_hours')
            if self.settings() != (work['owner'], manager):
                raise Stop('identity')

        def inspect():
            ready()
            return observe(self.adapter, lock, work, manager, 'inspect', ready)

        def persist(*args, **kwargs):
            with self.store.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                record(db, work, *args, **kwargs)
                return get_work(db, work['owner'], work['target'])

        def halt(pause):
            with self.store.connect() as db:
                db.execute('UPDATE control SET pause=?, active=? WHERE id=1',
                           (pause, work['target'] if pause else None))

        try:
            seen = inspect()
            if work['phase'] == 'closed':
                if seen != 'match':
                    halt(None)
                    return
                outcome = 'joined', 'accepted'
            else:
                outcome = classify(work, seen)
            if outcome is None:
                ready()
                work = persist('possible', 'review', 'uncertain', attempt=uuid.uuid4().hex,
                               pause='interrupted', observed=True)
                signal = observe(self.adapter, lock, work, manager, 'submit', ready)
                work = persist('possible', 'review', 'uncertain', signal=signal,
                               pause='interrupted', observed=True)
                seen = inspect()
                outcome = classify(work, seen)
            status, reason = outcome
            persist('held' if status == 'review' else 'closed', status, reason, observed=True,
                    member=seen == 'match')
        except Stop as error:
            reason = str(error)
            if reason not in STOPS | INACTIVE:
                reason = 'identity'
            inactive = reason in INACTIVE
            receipt = RECEIPT_REASON.get(reason, reason)
            # Not a run-wide stop when inactive. Only a possible click holds the target.
            if work['phase'] == 'possible':
                persist('held', 'review', 'uncertain' if inactive else receipt, pause=None if inactive else reason)
            elif work['phase'] == 'queued':
                if inactive:
                    persist('queued', 'received', 'waiting')
                else:
                    persist('paused', 'blocked' if reason == 'permission' else 'paused', receipt, pause=reason)
            else:
                halt(None if inactive else reason)
            raise Stop(reason) from None


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', required=True, type=Path)
    parser.add_argument('--config', required=True, type=Path)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('pilot', 'recheck'):
        cmd = sub.add_parser(name)
        cmd.add_argument('job')
        cmd.add_argument('item')
    for name in ('run', 'resume', 'promote'):
        sub.add_parser(name)
    args = parser.parse_args()
    worker = Worker(Store(args.data), args.config)
    try:
        if args.command == 'pilot':
            worker.pilot(args.job, args.item)
        elif args.command == 'recheck':
            worker.run((args.job, args.item))
        else:
            getattr(worker, args.command)()
    except Stop as error:
        if args.command == 'run' and str(error) in INACTIVE:
            print('Enrollment inactive:', error)
            return
        raise SystemExit(f'Enrollment stopped: {error}') from None
    except BlockingIOError:
        raise SystemExit('Another processor is active') from None


if __name__ == '__main__':
    main()
