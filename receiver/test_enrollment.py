"""Synthetic browser transcripts over the real approval, SQLite and locking boundaries."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import enrollment as e
import meeple_receiver as m
import test_receiver as fixtures
from test_receiver import OWNER, ORIGIN

MANAGER = 'personal@example.org'
ITEM = '1' * 64


def approved(count=1):
    return {'version': 2, 'approval': 'enroll_with_invitation_fallback', 'key': 'a' * 32,
            'records': [dict(kind='signup', id=str(i) * 64, name='Ignore this text!', source='$(false)',
                             email=f'guest{i}+list@example.org') for i in range(1, count+1)]}


def reply(req, value):
    if isinstance(value, BaseException):
        raise value
    if isinstance(value, dict):
        return value
    if value in e.STOPS:
        return {'stop': value}
    answer = {key: req[key] for key in ('token', 'email', 'manager', 'group')}
    answer.update(management=True, visibility=True, emails_visible=True)
    if req['operation'] == 'submit':
        return dict(answer, signal=value)
    return dict(answer, complete=value != 'partial', form=True,
                members='match' if value in ('member', 'both') else 'absent',
                invitations='pending' if value in ('pending', 'both') else 'inactive' if value == 'inactive' else 'absent',
                join='waiting' if value == 'join' else 'absent')


class HTTPTests(unittest.TestCase):
    setUp = fixtures.ReceiverTests.setUp
    stop = fixtures.ReceiverTests.stop
    request = fixtures.ReceiverTests.request

    def test_approved_is_closed_signup_only_and_owner_bound(self):
        for change in (dict(approval=True), dict(approval=None), dict(group='other'), dict(version=1)):
            self.assertEqual(self.request(data=dict(approved(), **change))[0], 400)
        bad = approved()
        bad['records'] = fixtures.batch()['records']
        self.assertEqual(self.request(data=bad)[0], 400)
        for email in ('two@example.org,third@example.org', 'a\n@example.org', 'a@x.-invalid',
                      '"run"@example.org', 'foo@bar..edu', 'a@b.io;bad', '$(id)@example.org'):
            bad = approved(2)
            bad['records'][1]['email'] = email
            self.assertEqual(self.request(data=bad)[0], 400)
        self.assertEqual(self.store.list_jobs(), [])
        code, receipt = self.request(data=approved())
        self.assertEqual((code, receipt['version'], receipt['key']), (201, 2, 'a'*32))
        self.assertEqual(self.request(data=approved()), (200, receipt))
        change = approved()
        change['records'][0]['name'] = 'variant'
        self.assertEqual(self.request(data=change)[0], 409)
        path = '/v1/jobs/' + receipt['job']
        _, view = self.request('GET', path)
        self.assertEqual((view['version'], view['items'][0]['phase']), (2, 'queued'))
        self.config.write_text(json.dumps({'owners': ['other@example.org'], 'port': 0, 'origin': ORIGIN}))
        self.assertEqual(self.request('GET', path, headers={'Tailscale-User-Login': 'other@example.org'})[0], 404)
        self.assertEqual(self.request('GET', path)[0], 403)


class WorkerTests(unittest.TestCase):
    def setUp(self):
        clock = patch.object(e, 'quiet_hours', return_value=False)
        self.hours = clock.start()
        self.addCleanup(clock.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = m.Store(self.root)
        self.config = self.root / 'private.json'
        self.settings = dict(owners=[OWNER], manager=MANAGER, enrollment='enabled')
        self.config.write_text(json.dumps(self.settings))
        self.calls = []
        self.script = []
        self.worker = e.Worker(self.store, self.config, self.browser)
        # Mock the separate loopback check even in tests of the real Hermes
        # launcher. No Chrome endpoint is ever needed by this suite.
        local = patch.object(e, 'inspect_members', return_value='absent')
        self.local = local.start()
        self.addCleanup(local.stop)

    def browser(self, req, lock):
        self.calls.append(req['operation'])
        self.assertEqual(req['manager'], MANAGER)
        self.assertEqual(req['group'], 'boardgamenightwg')
        self.assertEqual(req['url'], 'https://groups.google.com/g/boardgamenightwg/members')
        self.assertNotIn('Ignore', str(req))
        self.assertNotIn('false', str(req))
        self.assertGreater(os.fstat(lock.fileno()).st_ino, 0)
        with self.assertRaises(BlockingIOError):
            self.worker.run()
        if req['operation'] == 'submit':
            item, = [i for i in self.store.read(self.job, OWNER)['items'] if i['record']['email'] == req['email']]
            self.assertEqual((item['phase'], item['attempt']), ('possible', req['attempt']))
            self.assertEqual((req['direct'], req['subscription'], req['role']), (True, 'Each email', 'member'))
            self.assertIn('unsubscribe', req['welcome'])
        value = self.script.pop(0)
        return reply(req, value() if callable(value) else value)

    def read(self, index=0):
        return self.store.read(self.job, OWNER)['items'][index]

    def start(self, count=1):
        self.job = self.store.intake(OWNER, approved(count))[0]
        self.worker.pilot(self.job, ITEM)

    def run_steps(self, *script, check=False):
        self.script.extend(script)
        self.worker.run((self.job, ITEM) if check else None)
        self.assertEqual(self.script, [])

    def test_disabled_identity_pin_and_single_pilot_gate(self):
        self.job = self.store.intake(OWNER, approved(2))[0]
        for settings in ({}, self.settings, dict(self.settings, enrollment='off')):
            self.config.write_text(json.dumps(settings))
            with self.assertRaises(e.Stop):
                self.worker.run()
        self.config.write_text(json.dumps(self.settings))
        with self.assertRaises(e.Stop):
            self.worker.pilot(self.job, '9'*64)
        self.worker.pilot(self.job, ITEM)
        with self.assertRaises(e.Stop):
            self.worker.pilot(self.job, '2'*64)
        with self.assertRaises(e.Stop):
            self.worker.promote()
        self.config.write_text(json.dumps(dict(self.settings, manager='different@example.org')))
        with self.assertRaises(e.Stop):
            self.worker.run()
        self.assertEqual(self.calls, [])
        self.config.write_text(json.dumps(self.settings))
        self.run_steps('absent', 'added', 'member')
        self.worker.run()
        self.assertEqual(self.calls, ['inspect', 'submit', 'inspect'])
        self.assertEqual(self.read()['status'], 'added')
        self.assertEqual(self.read(1)['phase'], 'queued')
        self.assertIsNone(self.read()['added_at'])
        self.assertIsNone(self.read()['verified_at'])
        self.assertIsInstance(self.read()['membership_at'], int)
        self.worker.promote()
        self.run_steps('pending')
        self.assertEqual(self.read(1)['status'], 'already_invited')

    def test_invitation_duplicate_legacy_read_and_human_attestation(self):
        legacy = dict(approved(), version=1, key='c'*32)
        del legacy['approval']
        old = self.store.intake(OWNER, legacy)[0]
        with self.assertRaises(e.Stop):
            self.worker.pilot(old, ITEM)
        self.start()
        with self.assertRaises(ValueError):
            self.store.set_outcome(old, ITEM, 'added', 'unrelated')
        with self.assertRaises(ValueError):
            m.run_job(self.store, self.job)
        self.run_steps('absent', 'invited', 'pending')
        self.assertEqual(self.read()['status'], 'invited')
        self.assertEqual(self.store.read(old)['items'][0]['status'], 'needs_verification')
        variant = dict(approved(), key='d'*32)
        variant['records'][0].update(id='3'*64, email='GUEST1+list@example.org', name='Variant')
        job = self.store.intake(OWNER, variant)[0]
        self.assertEqual(self.store.read(job)['items'][0]['original_job'], self.job)
        self.worker.promote()
        self.worker.run()
        self.run_steps('member', check=True)
        self.assertEqual(self.read()['status'], 'joined')
        with self.assertRaisesRegex(e.Stop, 'recheck_unavailable'):
            self.worker.run((self.job, ITEM))
        self.assertEqual(self.read()['status'], 'joined')
        self.store.set_outcome(self.job, ITEM, 'already_member', 'Synthetic observation', reconcile=True)
        self.assertEqual(self.read()['source'], 'operator')
        self.assertIsInstance(self.read()['verified_at'], int)
        self.assertEqual(self.calls.count('submit'), 1)
        self.store.export(self.root / 'private-export')
        audit = json.loads((self.root / 'private-export').read_text())['memberships'][0]['audit']
        self.assertEqual(audit[1]['phase'], 'possible')
        self.assertEqual(audit[1]['job'], self.job)
        self.assertEqual(audit[1]['attempt'], self.read()['attempt'])

    def test_crash_before_result_reopen_recheck_never_reclick(self):
        self.start()
        with self.assertRaises(KeyboardInterrupt):
            self.run_steps('absent', KeyboardInterrupt())
        self.worker = e.Worker(m.Store(self.root), self.config, self.browser)
        with self.assertRaisesRegex(e.Stop, 'interrupted'):
            self.worker.run()
        self.assertEqual(self.read()['status'], 'review')
        self.worker.resume()
        self.worker.run()
        self.run_steps('absent', check=True)
        self.run_steps('member', check=True)
        self.assertEqual(self.read()['status'], 'member_found')
        with self.assertRaisesRegex(e.Stop, 'recheck_unavailable'):
            self.worker.run((self.job, ITEM))
        self.assertEqual(self.calls.count('submit'), 1)

    def test_challenge_stops_queue_even_after_worker_restart(self):
        self.start(2)
        self.hours.return_value = True
        with self.assertRaisesRegex(e.Stop, 'quiet_hours'):
            self.worker.run()
        self.assertEqual(self.calls, [])
        self.hours.return_value = False
        with self.assertRaisesRegex(e.Stop, 'verification'):
            self.run_steps('absent', 'added', 'verification')
        self.worker = e.Worker(m.Store(self.root), self.config, self.browser)
        with self.assertRaisesRegex(e.Stop, 'verification'):
            self.worker.run()
        self.assertEqual((self.read()['status'], self.read()['reason']), ('review', 'verification'))
        self.assertEqual(self.read(1)['phase'], 'queued')
        self.worker.resume()
        self.worker.run()
        self.run_steps('member', check=True)
        self.assertEqual(self.read()['status'], 'added')
        self.assertEqual(self.calls.count('submit'), 1)

    def control(self):
        with self.store.connect() as db:
            return dict(db.execute('SELECT pause, active FROM control').fetchone())

    def test_window_or_disable_before_click_records_no_attempt_or_stop(self):
        self.start()
        self.hours.side_effect = [False, False, True]
        with self.assertRaisesRegex(e.Stop, 'quiet_hours'):
            self.run_steps('absent')
        self.hours.side_effect = None
        off = json.dumps(dict(self.settings, enrollment='off'))
        with self.assertRaisesRegex(e.Stop, 'disabled'):
            self.run_steps(lambda: (self.config.write_text(off), 'absent')[1])
        item = self.read()
        self.assertEqual((item['phase'], item['status'], item['attempt']), ('queued', 'received', None))
        self.assertEqual(self.control(), {'pause': None, 'active': None})
        self.config.write_text(json.dumps(self.settings))
        self.run_steps('absent', 'added', 'member')
        self.assertEqual(self.read()['status'], 'added')
        self.assertEqual(self.calls, ['inspect', 'inspect', 'inspect', 'submit', 'inspect'])

    def test_window_after_click_holds_only_that_target(self):
        self.start()
        self.hours.side_effect = [False, False, False, True]
        with self.assertRaisesRegex(e.Stop, 'quiet_hours'):
            self.run_steps('absent', 'added')
        self.hours.side_effect = None
        self.assertEqual((self.read()['phase'], self.read()['reason']), ('held', 'uncertain'))
        self.assertEqual(self.control(), {'pause': None, 'active': None})
        self.worker.run()
        self.run_steps('member', check=True)
        self.assertEqual(self.read()['status'], 'added')
        self.assertEqual(self.calls.count('submit'), 1)

    def test_only_a_no_change_pilot_can_be_replaced_by_explicit_selection(self):
        self.start(3)
        self.run_steps('partial')
        with self.assertRaisesRegex(e.Stop, 'pilot_unavailable'):
            self.worker.pilot(self.job, '2'*64)
        self.run_steps('member', check=True)
        self.assertEqual((self.read()['status'], self.read()['attempt']), ('already_member', None))
        with self.assertRaisesRegex(e.Stop, 'pilot_unconfirmed'):
            self.worker.promote()
        self.worker.pilot(self.job, '2'*64)
        self.run_steps('absent', 'invited', 'pending')
        self.assertEqual(self.read(1)['status'], 'invited')
        self.assertEqual(self.read(2)['phase'], 'queued')
        with self.assertRaisesRegex(e.Stop, 'pilot_unavailable'):
            self.worker.pilot(self.job, '3'*64)
        self.worker.promote()
        with self.assertRaisesRegex(e.Stop, 'pilot_unavailable'):
            self.worker.pilot(self.job, '3'*64)
        self.run_steps('member')
        self.assertEqual([self.read(i)['status'] for i in range(3)],
                         ['already_member', 'invited', 'already_member'])

    def test_pilot_replaced_only_after_verified_no_change_never_resubmitted(self):
        self.start(5)
        with self.assertRaisesRegex(e.Stop, 'verification'):
            self.run_steps('verification')
        with self.assertRaisesRegex(e.Stop, 'verification'):
            self.worker.pilot(self.job, '2'*64)
        self.worker.resume()
        with self.assertRaisesRegex(e.Stop, 'pilot_unavailable'):
            self.worker.pilot(self.job, '2'*64)
        self.run_steps('member')
        self.worker.pilot(self.job, '2'*64)
        self.run_steps('absent', 'invalid', 'absent')
        self.assertEqual((self.read(1)['status'], self.read(1)['reason']), ('failed', 'invalid'))
        with self.assertRaisesRegex(e.Stop, 'pilot_unconfirmed'):
            self.worker.promote()
        self.worker.pilot(self.job, '3'*64)
        self.run_steps('absent', 'skipped', 'member')
        self.assertEqual((self.read(2)['status'], self.read(2)['reason']), ('member_found', 'unattributed'))
        with self.assertRaisesRegex(e.Stop, 'pilot_unavailable'):
            self.worker.pilot(self.job, '4'*64)
        self.store.set_outcome(self.job, '3'*64, 'already_member', 'Synthetic prior member', reconcile=True)
        self.worker.pilot(self.job, '4'*64)
        self.run_steps('absent', 'skipped', 'pending')
        self.assertEqual((self.read(3)['status'], self.read(3)['reason']), ('review', 'invitation_found'))
        self.assertIsNotNone(self.read(3)['attempt'])
        with self.assertRaisesRegex(e.Stop, 'pilot_unavailable'):
            self.worker.pilot(self.job, '5'*64)
        with self.assertRaisesRegex(e.Stop, 'pilot_unconfirmed'):
            self.worker.promote()
        self.worker.run()
        self.assertEqual(self.calls.count('submit'), 3)
        self.assertEqual((self.read()['status'], self.read()['attempt']), ('already_member', None))
        self.assertEqual(self.read(4)['phase'], 'queued')

    def test_per_address_results_do_not_stop_other_signups(self):
        self.start(4)
        self.run_steps('absent', 'added', 'member')
        self.worker.promote()
        self.run_steps('absent', 'invalid', 'absent', 'absent', 'unclear', 'partial', 'member')
        self.assertEqual([(self.read(i)['status'], self.read(i)['reason']) for i in range(1, 4)],
                         [('failed', 'invalid'), ('review', 'incomplete'), ('already_member', 'existing')])
        self.assertEqual(self.control(), {'pause': None, 'active': None})
        self.worker.run()
        self.assertEqual(self.calls.count('submit'), 3)

    def test_recheck_never_changes_a_settled_add_or_invitation(self):
        self.start(2)
        self.run_steps('absent', 'added', 'member')
        settled = self.read()
        with self.assertRaisesRegex(e.Stop, 'recheck_unavailable'):
            self.worker.run((self.job, ITEM))
        self.worker.promote()
        self.run_steps('absent', 'invited', 'pending')
        invited = self.read(1)
        for step in ('absent', 'inactive'):
            self.script.append(step)
            self.worker.run((self.job, '2'*64))
            self.assertEqual(self.read(1), invited)
        self.script.append('signin')
        with self.assertRaisesRegex(e.Stop, 'signin'):
            self.worker.run((self.job, '2'*64))
        self.assertEqual(self.read(1), invited)
        with self.assertRaisesRegex(e.Stop, 'signin'):
            self.worker.run()
        self.worker.resume()
        self.assertEqual(self.read(), settled)
        self.assertEqual(self.calls.count('submit'), 2)

    def test_recheck_of_invitation_records_join_and_keeps_invitation(self):
        self.start()
        self.run_steps('absent', 'invited', 'pending')
        attempt = self.read()['attempt']
        self.run_steps('member', check=True)
        item = self.read()
        self.assertEqual((item['status'], item['attempt']), ('joined', attempt))
        self.assertIsInstance(item['membership_at'], int)
        self.store.export(self.root / 'private-export')
        audit = json.loads((self.root / 'private-export').read_text())['memberships'][0]['audit']
        self.assertIn('invited', [row['status'] for row in audit])

    def test_duplicate_alias_records_no_membership_observation(self):
        self.start()
        self.run_steps('absent', 'duplicate', 'absent')
        item = self.read()
        self.assertEqual((item['status'], item['reason']), ('already_member', 'duplicate'))
        self.assertIsNone(item['membership_at'])

    def test_presubmit_hold_keeps_no_submission_reason_and_stop_keeps_receipt(self):
        self.start()
        self.run_steps('partial')
        self.run_steps('absent', check=True)
        item = self.read()
        self.assertEqual((item['phase'], item['reason'], item['attempt']), ('held', 'incomplete', None))
        self.script.append('signin')
        with self.assertRaisesRegex(e.Stop, 'signin'):
            self.worker.run((self.job, ITEM))
        self.assertEqual(self.read()['reason'], 'incomplete')
        self.worker.resume()
        self.worker.run()
        self.assertNotIn('submit', self.calls)

    def test_proven_absence_required_and_failures_distinct(self):
        cases = [
            (['member'], 'already_member'), (['pending'], 'already_invited'),
            (['join'], 'review'), (['partial'], 'review'), (['both'], 'review'),
            (['inactive'], 'inactive'), (['absent', 'duplicate', 'absent'], 'already_member'),
            (['absent', 'invalid', 'absent'], 'failed'),
            (['absent', 'ineligible', 'absent'], 'failed'),
            (['absent', 'invite_only', 'absent'], 'invitation_required'),
            (['absent', 'added', 'absent'], 'review'),
            (['absent', 'unclear', 'member'], 'member_found'),
            (['absent', 'skipped', 'absent'], 'review'),
            (['absent', 'added', 'pending'], 'review'),
        ]
        for n, (steps, expected) in enumerate(cases):
            with self.subTest(steps=steps):
                self.store = m.Store(self.root / str(n))
                self.worker = e.Worker(self.store, self.config, self.browser)
                self.calls.clear()
                self.start()
                self.run_steps(*steps)
                self.worker.run()
                self.assertEqual(self.read()['status'], expected)
                self.assertEqual(len(self.calls), len(steps))

    def test_duplicate_label_with_member_match_is_unattributed_and_locked(self):
        self.start(2)
        self.run_steps('absent', 'duplicate', 'member')
        self.assertEqual((self.read()['status'], self.read()['reason']), ('member_found', 'unattributed'))
        with self.assertRaisesRegex(e.Stop, 'pilot_unavailable'):
            self.worker.pilot(self.job, '2'*64)
        with self.assertRaisesRegex(e.Stop, 'pilot_unconfirmed'):
            self.worker.promote()
        self.assertEqual(self.calls.count('submit'), 1)

    def test_global_stops_cannot_be_auto_resumed(self):
        self.start()
        for value in ['signin', 'limit', 'permission', 'identity', 'verification',
                      {'untrusted': 'private page'}, TimeoutError()]:
            with self.assertRaises(e.Stop):
                self.run_steps(value)
            with self.assertRaises(e.Stop):
                self.worker.run()
            self.worker.resume()
        self.assertNotIn('submit', self.calls)
        self.assertNotIn('private page', str(self.read()))

    def test_identity_stop_before_attempt_resumes_same_pilot_and_holds_join(self):
        self.start(2)
        with self.assertRaisesRegex(e.Stop, 'identity'):
            self.run_steps('identity')
        item = self.read()
        self.assertEqual((item['phase'], item['reason'], item['attempt']), ('paused', 'identity', None))
        self.worker = e.Worker(m.Store(self.root), self.config, self.browser)
        with self.assertRaisesRegex(e.Stop, 'identity'):
            self.worker.run()
        self.worker.resume()
        self.assertEqual(self.read()['phase'], 'queued')
        self.run_steps('join')
        self.worker.run()
        item = self.read()
        self.assertEqual((item['phase'], item['reason'], item['attempt']), ('held', 'join', None))
        self.assertEqual(self.read(1)['phase'], 'queued')
        self.assertEqual(self.calls, ['inspect', 'inspect'])

    def test_startup_stops_preserve_private_diagnosis_and_existing_receipt_codes(self):
        self.start(2)
        for stop, reason in [('loading', 'browser'), ('context', 'identity'), ('identity', 'identity')]:
            with self.subTest(stop=stop):
                with self.assertRaisesRegex(e.Stop, f'^{stop}$'):
                    self.run_steps({'stop': stop})
                self.assertEqual(self.control()['pause'], stop)
                item = self.read()
                self.assertEqual((item['phase'], item['reason'], item['attempt']), ('paused', reason, None))
                with self.assertRaisesRegex(e.Stop, f'^{stop}$'):
                    e.Worker(m.Store(self.root), self.config, self.browser).run()
                self.worker.resume()
        self.assertEqual(self.calls, ['inspect'] * 3)

    def test_wrong_observed_group_blocks_even_an_otherwise_complete_inspection(self):
        self.start()

        def wrong_group(request, lock):
            return dict(reply(request, 'absent'), group='other-club')

        with self.assertRaisesRegex(e.Stop, '^context$'):
            e.Worker(self.store, self.config, wrong_group).run()
        self.assertEqual(self.control()['pause'], 'context')
        self.assertIsNone(self.read()['attempt'])

    def test_loading_stop_after_dispatch_does_not_release_the_attempt(self):
        self.start(2)
        # An attempt already committed before dispatch must stay held, even
        # if the skill reports an early stop during the submit operation.
        with self.assertRaisesRegex(e.Stop, '^loading$'):
            self.run_steps('absent', {'stop': 'loading'})
        item = self.read()
        self.assertEqual((item['phase'], item['reason']), ('held', 'browser'))
        self.assertIsNotNone(item['attempt'])
        self.worker.resume()
        self.worker.run()
        self.assertEqual(self.calls.count('submit'), 1)
        self.assertEqual(self.read(1)['phase'], 'queued')

    def test_tool_approval_stop_pauses_without_blaming_google_permission(self):
        self.start(2)
        with self.assertRaisesRegex(e.Stop, 'browser'):
            self.run_steps('browser')
        item = self.read()
        self.assertEqual((item['phase'], item['status'], item['reason'], item['attempt']),
                         ('paused', 'paused', 'browser', None))
        self.assertEqual(self.control()['pause'], 'browser')
        with self.assertRaisesRegex(e.Stop, 'browser'):
            self.worker.run()
        self.worker.resume()
        with self.assertRaisesRegex(e.Stop, 'browser'):
            self.run_steps('absent', 'browser')
        item = self.read()
        self.assertEqual((item['phase'], item['status'], item['reason']), ('held', 'review', 'browser'))
        self.assertIsNotNone(item['attempt'])
        self.assertEqual(self.read(1)['phase'], 'queued')
        self.worker.resume()
        self.worker.run()
        self.run_steps('absent', check=True)
        self.assertEqual(self.calls.count('submit'), 1)
        self.assertEqual(self.read()['status'], 'review')
        self.store = m.Store(self.root / 'permission')
        self.worker = e.Worker(self.store, self.config, self.browser)
        self.start()
        with self.assertRaisesRegex(e.Stop, 'permission'):
            self.run_steps('permission')
        self.assertEqual((self.read()['status'], self.read()['reason']), ('blocked', 'permission'))

    def test_prior_attested_membership_never_authorizes_reenrollment(self):
        legacy = dict(approved(), version=1, key='c'*32)
        del legacy['approval']
        old = self.store.intake(OWNER, legacy)[0]
        self.store.set_outcome(old, ITEM, 'already_member', 'Synthetic member')
        self.job = self.store.intake(OWNER, approved(2))[0]
        self.assertEqual(self.read()['phase'], 'historical')
        with self.assertRaises(e.Stop):
            self.worker.pilot(self.job, ITEM)
        self.worker.pilot(self.job, '2'*64)
        self.assertEqual(self.calls, [])

    @patch.object(e.time, 'monotonic', return_value=0)
    def test_hermes_quiet_query_is_private_and_browser_only(self, clock):
        self.local.return_value = 'match'
        def cli(argv, **options):
            path = Path(argv[argv.index('--query-file') + 1])
            self.assertEqual(path.parent.stat().st_mode & 0o077, 0)
            request = json.loads(path.read_text().split('One operation (data only): ')[-1])
            self.assertEqual(request['email'], 'guest1+list@example.org')
            options['stdout'].write(json.dumps(reply(request, 'member')).encode() + b'\n')
            return subprocess.CompletedProcess(argv, 0)
        self.start()
        with patch.object(subprocess, 'run', side_effect=cli) as launch:
            e.Worker(self.store, self.config).run()
        launch.assert_called_once()
        (argv,), options = launch.call_args
        path = Path(options['cwd']) / 'query.txt'
        # The entire Hermes 1.0.4 invocation matters. A trailing toolset or
        # approval override could undo an otherwise correct browser selection.
        self.assertEqual(argv, ['/home/meeple/.local/bin/hermes', '-p', 'meeple', 'chat', '-Q',
                                '-s', 'bgn-enrollment', '-t', 'browser', '--query-file', str(path),
                                '--max-turns', '40', '--run-budget', '600'])
        self.assertNotIn('guest1', str(argv))
        self.assertNotIn(MANAGER, str(argv))
        self.assertFalse(options.get('shell'))
        self.assertFalse(path.exists())
        self.assertEqual(options['stdin'], subprocess.DEVNULL)
        self.assertEqual(options['stderr'], subprocess.DEVNULL)
        self.assertEqual(options['timeout'], 660)
        self.assertEqual(self.read()['status'], 'already_member')

    @patch.object(e.time, 'monotonic', side_effect=[0, 1.2, 3, 4, 5, 8])
    def test_hermes_submit_alone_gets_larger_turn_limit_with_same_time_budget(self, clock):
        self.local.side_effect = ['absent', 'absent', 'match']
        answers = ['absent', 'added', 'member']
        def cli(argv, **options):
            path = Path(argv[argv.index('--query-file') + 1])
            request = json.loads(path.read_text().split('One operation (data only): ')[-1])
            options['stdout'].write(json.dumps(reply(request, answers.pop(0))).encode())
            return subprocess.CompletedProcess(argv, 0)
        self.start()
        with patch.object(subprocess, 'run', side_effect=cli) as launch:
            e.Worker(self.store, self.config).run()
        self.assertEqual(answers, [])
        limits = [(argv[argv.index('--max-turns') + 1:], options['timeout'])
                  for (argv,), options in launch.call_args_list]
        self.assertEqual(limits, [(['40', '--run-budget', '598'], 658), (['80', '--run-budget', '599'], 659),
                                  (['40', '--run-budget', '597'], 657)])
        self.assertEqual(self.read()['status'], 'added')

    def test_hermes_refusal_or_contaminated_stdout_stops_before_submission(self):
        self.start(2)
        worker = e.Worker(self.store, self.config)
        for code, extra in [(1, b''), (0, b'\nsession_id: synthetic'), (0, b' ' * 2049)]:
            with self.subTest(code=code, extra_bytes=len(extra)):
                def cli(argv, **options):
                    path = Path(argv[argv.index('--query-file') + 1])
                    request = json.loads(path.read_text().split('One operation (data only): ')[-1])
                    options['stdout'].write(json.dumps(reply(request, 'absent')).encode() + extra)
                    return subprocess.CompletedProcess(argv, code)

                with patch.object(subprocess, 'run', side_effect=cli) as launch:
                    with self.assertRaisesRegex(e.Stop, 'browser'):
                        worker.run()
                    with self.assertRaisesRegex(e.Stop, 'browser'):
                        worker.run()
                launch.assert_called_once()
                item = self.read()
                self.assertEqual((item['phase'], item['reason'], item['attempt']), ('paused', 'browser', None))
                self.assertEqual(self.read(1)['phase'], 'queued')
                worker.resume()
