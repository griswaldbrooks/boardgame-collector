"""Synthetic CDP wire replies. No Chrome, model, user profile or network."""
from contextlib import nullcontext, redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import enrollment
import groups_cdp as cdp
import groups_read as groups
import inspect_pilot as pilot
from meeple_receiver import Store
from test_enrollment import approved, ITEM, MANAGER, OWNER, reply


TARGET = 'guest1+list@example.org'
REGION = 'Robotics Game Night - Working Group navigation links'
BUTTON = f'Google Account: Synthetic (Club)  \n({MANAGER})'
URL = 'https://groups.google.com/g/boardgamenightwg/members'


def node(role, ident, name='', **properties):
    return dict(ignored=False, role={'value': role}, name={'value': name},
                backendDOMNodeId=ident,
                properties=[dict(name=k, value={'value': v}) for k, v in properties.items()])


class Socket:
    """Independent fabricated English page with an unnamed banner and a neutral heading."""
    def __init__(self):
        self.calls = []
        self.url = URL
        self.root = 1
        self.ax = {
            (1, 'banner'): [node('banner', 2)],
            (2, 'button'): [node('button', 3, BUTTON), node('button', 4, 'Help')],
            (1, 'navigation'): [node('navigation', 5, REGION), node('navigation', 6, 'Menu')],
            (1, 'main'): [node('main', 7)],
            (7, 'heading'): [node('heading', 8, 'Robotics Game Night - Working Group')],
            (7, 'grid'): [node('grid', 9, 'Group Members')],
            (7, 'navigation'): [node('navigation', 10, 'Pagination')],
            (10, 'status'): [node('status', 11)],
            (9, 'columnheader'): [node('columnheader', 14, 'Member'), node('columnheader', 15, 'Role')],
        }
        self.populate(1, 2, [['guest…@example.org', ' GUEST1+list@example.org '],
                             ['alt…', 'alt@example.invalid']])
        self.change = lambda *_: None
        self.close_ok = True

    def populate(self, start, total, rows):
        last = start + len(rows) - 1
        self.ax[11, 'StaticText'] = [node('StaticText', 12, f'{start}–{last} of {total}')]
        self.ax[10, 'button'] = [node('button', 13, 'Next page', disabled=last == total)]
        self.ax[9, 'row'] = [node('row', 16)]
        self.ax[16, 'columnheader'] = self.ax[9, 'columnheader']
        for i, parts in enumerate(rows):
            ident = 20 + 10 * i
            self.ax[9, 'row'].append(node('row', ident, 'misleading ' + TARGET))
            self.ax[ident, 'gridcell'] = [node('gridcell', ident+1, TARGET), node('gridcell', ident+2, 'Other')]
            self.ax[ident+1, 'StaticText'] = [node('StaticText', ident+3+j, v) for j, v in enumerate(parts)]

    def send(self, raw):
        self.calls.append(json.loads(raw))

    def recv(self):
        req = self.calls[-1]
        method, params = req['method'], req['params']
        out = {'id': req['id']}
        if method == 'Target.createTarget':
            result = {'targetId': 'fresh'}
        elif method == 'Target.attachToTarget':
            result = {'sessionId': 'bound'}
        elif method == 'Target.closeTarget':
            result = {'success': self.close_ok}
        else:
            out['sessionId'] = 'bound'
            self.change(method, params)
            if method == 'DOM.getDocument':
                result = {'root': dict(backendNodeId=self.root, documentURL=self.url)}
            elif method == 'Accessibility.queryAXTree':
                key = (params['backendNodeId'], params['role'])
                result = {'nodes': self.ax.get(key, [])}
            else:
                raise AssertionError(method)
        return json.dumps(dict(out, result=result))

    def probes(self):
        return [(r['params']['backendNodeId'], r['params']['role']) for r in self.calls
                if r['method'] == 'Accessibility.queryAXTree']


class Transport(unittest.TestCase):
    def test_only_fixed_loopback_no_redirects_or_page_sockets(self):
        websocket = Mock()
        websocket.WebSocket.return_value.status = 101
        with patch.dict(sys.modules, websocket=websocket), patch.object(cdp, 'HTTPConnection') as http, \
                patch.object(cdp.socket, 'create_connection') as connect:
            response = http.return_value.getresponse.return_value
            local = 'ws://127.0.0.1:9222/devtools/browser/synthetic'
            for status, url in ((302, local), (200, local.replace('9222', '9223')),
                                (200, local.replace('/browser/', '/page/')),
                                (200, local.replace('127.0.0.1', 'example.invalid'))):
                response.status = status
                response.read.return_value = json.dumps({'webSocketDebuggerUrl': url})
                with self.assertRaisesRegex(cdp.Stop, '^browser$'), cdp.connection():
                    self.fail('untrusted debugger endpoint')
            connect.assert_not_called()
            response.read.return_value = json.dumps({'webSocketDebuggerUrl': local})
            with cdp.connection():
                http.assert_called_with('127.0.0.1', 9222, timeout=5)
                http.return_value.request.assert_called_with('GET', '/json/version')
                connect.assert_called_once_with(('127.0.0.1', 9222), timeout=5)
                websocket.WebSocket.return_value.connect.assert_called_once_with(
                    local, socket=connect.return_value.__enter__.return_value,
                    suppress_origin=True, redirect_limit=0, timeout=5)


class Offline(unittest.TestCase):
    def setUp(self):
        self.socket = Socket()
        self.connect = self.start_patch(cdp, 'connection', side_effect=lambda: nullcontext(self.socket))
        self.sleep = self.start_patch(groups.time, 'sleep')
        self.agent = self.start_patch(enrollment.subprocess, 'run', side_effect=AssertionError('agent'))
        self.start_patch(enrollment, 'quiet_hours', return_value=False)
        self.start_patch(pilot, 'quiet_hours', return_value=False)

    def start_patch(self, obj, key, **kwargs):
        mock = patch.object(obj, key, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def inspect(self):
        return groups.inspect_members(MANAGER, TARGET)

    def passive(self):
        calls = self.socket.calls
        self.assertEqual([c['method'] for c in calls[:2]], ['Target.createTarget', 'Target.attachToTarget'])
        self.assertEqual(calls[0]['params'], {'url': URL})
        self.assertEqual(calls[1]['params'], {'targetId': 'fresh', 'flatten': True})
        for call in calls[2:-1]:
            self.assertEqual(call['sessionId'], 'bound')
            if call['method'] == 'DOM.getDocument':
                self.assertEqual(call['params'], {'depth': 0})
            else:
                self.assertEqual(call['method'], 'Accessibility.queryAXTree')
                self.assertEqual(set(call['params']), {'backendNodeId', 'role'})
        self.assertEqual(calls[-1]['method'], 'Target.closeTarget')
        self.assertEqual(calls[-1]['params'], {'targetId': 'fresh'})
        self.assertNotIn('@', str(calls))
        self.agent.assert_not_called()


class Reader(Offline):
    def test_exact_grid_and_order_scoped_to_one_owned_target(self):
        self.assertEqual(self.inspect(), 'match')
        keys = self.socket.probes()
        expected = [(1, 'banner'), (2, 'button'), (1, 'navigation'), (1, 'main'),
                    (7, 'heading'), (7, 'grid'), (9, 'row'), (20, 'gridcell'), (21, 'StaticText')]
        self.assertEqual([k for k in keys if k in expected][:len(expected)], expected)
        self.sleep.assert_not_called()
        self.passive()

    def test_wrong_ambiguous_or_unrecognized_manager_never_uses_roster(self):
        for buttons in ([BUTTON.upper()], [BUTTON, BUTTON], [BUTTON, TARGET],
                        [BUTTON+' extra'], [BUTTON.replace('personal', 'other')],
                        [f'Compte: ({MANAGER})'], [BUTTON.replace('personal', 'personal+tag')]):
            with self.subTest(buttons=buttons):
                self.socket = Socket()
                self.socket.ax[2, 'button'] = [node('button', i+50, b) for i, b in enumerate(buttons)]
                with self.assertRaisesRegex(cdp.Stop, '^account_conflict$'):
                    self.inspect()
                self.assertNotIn((9, 'row'), self.socket.probes())
                self.passive()
        self.sleep.assert_not_called()

    def test_conflicts_stop_without_retry_and_ignore_menu_links(self):
        for key, labels, reason in (
                ((1, 'navigation'), [REGION, REGION], 'group_conflict'),
                ((1, 'navigation'), ['Menu', REGION, 'Other Club navigation links', REGION], 'group_conflict'),
                ((7, 'heading'), ['Pending members (3)'], 'view_conflict'),
                ((7, 'heading'), ['Join requests'], 'view_conflict'),
                ((7, 'grid'), ['Group members'], 'view_conflict'),
                ((7, 'grid'), ['Group Members 2'], 'view_conflict'),
                ((7, 'grid'), ['Group Members', 'Pending invitations'], 'view_conflict'),
                ((7, 'grid'), ['Group Members', 'Group Members'], 'view_conflict')):
            with self.subTest(key=key, labels=labels):
                self.socket = Socket()
                self.socket.ax[5, 'link'] = [node('link', 49, 'Members')]
                self.socket.ax[key] = [node(key[1], n+50, label) for n, label in enumerate(labels)]
                with self.assertRaisesRegex(cdp.Stop, '^'+reason+'$'):
                    self.inspect()
                self.passive()
        self.sleep.assert_not_called()

    def test_unrelated_navigation_landmarks_coexist_with_the_one_exact_group_landmark(self):
        unrelated = ['Main menu', 'Other Club navigation links', 'Wrong navigation links',
                     REGION.lower(), REGION + ' extra', ' ' + REGION, 'boardgamenightwg navigation links']
        self.socket.ax[1, 'navigation'] = [node('navigation', 50 + i, label)
                                           for i, label in enumerate(unrelated + [REGION])]
        self.assertEqual(self.inspect(), 'match')
        self.sleep.assert_not_called()
        self.passive()
        self.socket = Socket()
        self.socket.ax[1, 'navigation'] = [node('navigation', 50 + i, label) for i, label in enumerate(unrelated)]
        self.socket.ax[5, 'link'] = [node('link', 61, REGION)]
        with self.assertRaisesRegex(cdp.Stop, '^group_missing$'):
            self.inspect()
        self.sleep.assert_called_once_with(1)
        self.assertNotIn((9, 'row'), self.socket.probes())
        self.passive()

    def test_loss_of_the_verified_group_or_account_after_startup_conflicts(self):
        for key, reason in (((1, 'navigation'), 'group_conflict'), ((2, 'button'), 'account_conflict')):
            with self.subTest(key=key):
                self.socket = Socket()
                def change(method, params, key=key):
                    if params.get('role') == 'row':
                        self.socket.ax[key] = [node(key[1], 70, 'Other Club navigation links')]
                self.socket.change = change
                with self.assertRaisesRegex(cdp.Stop, '^' + reason + '$'):
                    self.inspect()
                self.passive()
        self.sleep.assert_not_called()

    def test_absence_gets_one_short_wait_but_no_evidence_from_another_scope(self):
        for key, reason in (((1, 'banner'), 'account_missing'), ((2, 'button'), 'account_missing'),
                            ((1, 'navigation'), 'group_missing'), ((1, 'main'), 'view_missing'),
                            ((7, 'grid'), 'view_missing')):
            with self.subTest(key=key):
                self.socket = Socket()
                self.sleep.reset_mock()
                del self.socket.ax[key]
                self.socket.ax[7, 'button'] = [node('button', 60, BUTTON)]
                self.socket.ax[5, 'link'] = [node('link', 61, 'Members')]
                with self.assertRaisesRegex(cdp.Stop, '^'+reason+'$'):
                    self.inspect()
                self.sleep.assert_called_once_with(1)
                self.assertNotIn((9, 'row'), self.socket.probes())
                self.passive()

    def test_delayed_button_restarts_from_document_and_reacquires_banner(self):
        del self.socket.ax[2, 'button']
        self.socket.url = 'about:blank'
        def loaded(_):
            if self.socket.url == 'about:blank':
                self.socket.url = URL
            else:
                self.socket.ax[1, 'banner'] = [node('banner', 55)]
                self.socket.ax[55, 'button'] = [node('button', 56, BUTTON)]
        self.sleep.side_effect = loaded
        self.assertEqual(self.inspect(), 'match')
        self.assertEqual(self.sleep.call_count, 2)
        self.assertIn((55, 'button'), self.socket.probes())
        self.passive()

    def test_chrome_initial_empty_document_and_dom_notifications(self):
        # Wire shape observed from headless Chrome 158 on a new target: the
        # first getDocument reports documentURL '' (baseURL about:blank), and
        # the next one is preceded by DOM notification events on the session.
        self.socket.url = ''
        events = [{'method': 'DOM.scrollableFlagUpdated', 'sessionId': 'bound',
                   'params': {'nodeId': 1, 'isScrollable': False}},
                  {'method': 'DOM.documentUpdated', 'sessionId': 'bound', 'params': {}}]
        recv, pending = self.socket.recv, []
        def loaded(_):
            self.socket.url = URL
            pending.extend(events)
        def deliver():
            return json.dumps(pending.pop(0)) if pending else recv()
        self.sleep.side_effect = loaded
        self.socket.recv = deliver
        self.assertEqual(self.inspect(), 'match')
        self.sleep.assert_called_once_with(1)
        self.passive()
        # Still empty after the one wait is loading, never a wrong URL.
        self.socket = Socket()
        self.socket.url = ''
        self.sleep.reset_mock(side_effect=True)
        with self.assertRaisesRegex(cdp.Stop, '^document_loading$'):
            self.inspect()
        self.passive()
        # Events for another session or domain still stop the reader.
        for event in ({'method': 'DOM.documentUpdated', 'sessionId': 'other', 'params': {}},
                      {'method': 'Page.frameNavigated', 'sessionId': 'bound', 'params': {}}):
            self.socket = Socket()
            recv, queued = self.socket.recv, [event]
            self.socket.recv = lambda: json.dumps(queued.pop()) if queued else recv()
            with self.assertRaisesRegex(cdp.Stop, '^browser$'):
                self.inspect()

    def test_origin_path_verification_and_cleanup(self):
        for url, reason in ((URL+'s', 'wrong_url'), (URL.replace('/g/', '/g/other/'), 'wrong_url'),
                            (URL.replace('.com', '.com.invalid'), 'wrong_url'),
                            ('https://accounts.google.com/login', 'signin'),
                            ('https://accounts.google.com/challenge/1', 'verification')):
            self.socket = Socket()
            self.socket.url = url
            with self.assertRaisesRegex(cdp.Stop, '^'+reason+'$'):
                self.inspect()
            self.passive()
        self.socket = Socket()
        self.socket.close_ok = False
        self.socket.ax[1, 'dialog'] = [node('dialog', 55, 'Human verification')]
        with self.assertRaisesRegex(cdp.Stop, '^verification$'):
            self.inspect()
        self.assertNotIn((1, 'banner'), self.socket.probes())
        self.passive()
        self.sleep.assert_not_called()

    def test_partial_or_near_address_and_other_fields_never_establish_a_hit(self):
        self.socket.populate(1, 1, [['guest…@example.org\n' + TARGET]])
        self.assertEqual(self.inspect(), 'match')
        for address in ('x'+TARGET, TARGET+'.invalid', 'guest1@example.org',
                        'guest.1+list@example.org', 'guest1+other@example.org'):
            self.socket = Socket()
            self.socket.populate(1, 1, [['guest1+list@exa…', address]])
            self.assertEqual(self.inspect(), 'absent')
        for parts in ([], ['guest…@example.org'], ['a', 'guest1@exam...'],
                      ['guest1+list@…', 'a...@example.org'], [TARGET, 'other@example.org'],
                      ['a', TARGET + ' more'], ['a', 'prefix '+TARGET], [TARGET]):
            self.socket = Socket()
            self.socket.populate(1, 1, [parts])
            self.assertEqual(self.inspect(), 'incomplete_email')
        self.socket.ax[9, 'columnheader'][0] = node('columnheader', 14, 'Email address')
        self.assertEqual(self.inspect(), 'match')

    def test_incomplete_even_after_a_hit_or_a_missing_row(self):
        self.socket.populate(1, 3, [['guest…', TARGET], ['other…', 'other@example.org']])
        self.assertEqual(self.inspect(), 'incomplete_more_pages')
        self.passive()
        self.socket.ax[9, 'row'].pop()
        self.assertEqual(self.inspect(), 'incomplete_rows')
        self.socket = Socket()
        self.socket.ax[10, 'button'] = [node('button', 13, 'Next page')]
        self.assertEqual(self.inspect(), 'incomplete_pager')
        self.socket = Socket()
        self.socket.url += '?q=filter'
        self.assertEqual(self.inspect(), 'incomplete_filter')
        self.assertNotIn((9, 'row'), self.socket.probes())

    def test_large_first_page_and_conflicting_totals(self):
        rows = [['abbreviated…', f'row{i}@example.invalid'] for i in range(67)]
        rows[21] = ['guest1+…', TARGET]
        self.socket.populate(1, 94, rows)
        self.assertEqual(self.inspect(), 'incomplete_more_pages')
        self.assertEqual(sum(role == 'gridcell' for _, role in self.socket.probes()), 67)
        self.passive()
        self.socket = Socket()
        self.socket.ax[7, 'grid'] = [node('grid', 9, 'Members (3)')]
        self.assertEqual(self.inspect(), 'incomplete_range')

    def test_passive_transport_refuses_input_navigation_and_whole_page_reads(self):
        with cdp.owned_tab() as tab:
            for method in ('Input.dispatchMouseEvent', 'Runtime.evaluate', 'Page.navigate',
                           'Accessibility.getFullAXTree', 'DOM.getBoxModel', 'DOM.getNodeForLocation'):
                with self.assertRaisesRegex(cdp.Stop, '^browser$'):
                    tab._call(method, {})

    def test_changed_range_and_unsettled_controls_cannot_prove_coverage(self):
        def change(method, params):
            if params.get('role') == 'row':
                self.socket.ax[11, 'StaticText'] = [node('StaticText', 12, '1–2 of 3')]
                self.socket.ax[10, 'button'] = [node('button', 13, 'Next page')]
        self.socket.change = change
        self.assertEqual(self.inspect(), 'incomplete_pagination')
        self.passive()
        for key in ((10, 'status'), (7, 'navigation'), (9, 'columnheader')):
            self.socket = Socket()
            del self.socket.ax[key]
            self.assertTrue(self.inspect().startswith('incomplete_'))
            self.assertNotIn((9, 'row'), self.socket.probes())
            self.passive()

    def test_document_replacement_does_not_combine_evidence(self):
        def drift(method, params):
            if params.get('role') == 'grid':
                self.socket.root += 1
        self.socket.change = drift
        with self.assertRaisesRegex(cdp.Stop, '^account_missing$'):
            self.inspect()
        self.sleep.assert_called_once_with(1)
        self.assertNotIn((9, 'row'), self.socket.probes())
        self.passive()

    def test_close_failure_and_drift_never_return_a_result(self):
        self.socket.close_ok = False
        with self.assertRaisesRegex(cdp.Stop, '^browser$'):
            self.inspect()
        self.socket = Socket()
        def change(method, params):
            if params.get('role') == 'row':
                self.socket.ax[2, 'button'] = [node('button', 33, BUTTON.replace('personal', 'other'))]
        self.socket.change = change
        with self.assertRaisesRegex(cdp.Stop, '^account_conflict$'):
            self.inspect()
        self.passive()


class Pilot(Offline):
    def setUp(self):
        super().setUp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        self.store = Store(self.data)
        self.job = self.store.intake(OWNER, approved(2))[0]
        self.config = self.data / 'private.json'
        self.settings = dict(owners=[OWNER], manager=MANAGER)
        self.configure(enrollment='enabled')
        worker = enrollment.Worker(self.store, self.config, lambda *_: {'stop': 'loading'})
        worker.pilot(self.job, ITEM)
        with self.assertRaisesRegex(cdp.Stop, 'loading'):
            worker.run()
        self.configure(enrollment='off')

    def configure(self, **overrides):
        self.config.write_text(json.dumps(dict(self.settings, **overrides)))

    def cli(self, *, job=None, item=ITEM, code=0, extra=()):
        # Exercise the actual CLI parser, selector, lock, CDP transport,
        # output and exit status. Snapshot all files including lock and DB.
        def snapshot():
            return {p.name: (p.stat().st_mode, p.read_bytes(), p.stat().st_mtime_ns)
                    for p in self.data.iterdir()}
        before = snapshot()
        out, err = StringIO(), StringIO()
        args = ['inspect_pilot.py', '--config', str(self.config), '--data', str(self.data), *extra]
        with patch.object(sys, 'argv', args), patch.object(sys, 'stdin', StringIO(f'{job or self.job}\n{item}\n')), \
                redirect_stdout(out), redirect_stderr(err), patch.object(enrollment, 'Worker') as worker:
            status, message = 0, ''
            try:
                pilot.main()
            except SystemExit as error:
                status = error.code if type(error.code) is int else 1
                if status == 1:
                    message = str(error)
            worker.assert_not_called()
        self.assertEqual(snapshot(), before)
        self.agent.assert_not_called()
        self.assertEqual(status, code)
        output = out.getvalue() + err.getvalue() + message
        for value in ('@', self.job, ITEM, 'Synthetic', 'fresh', 'bound', 'guest', 'private.json'):
            self.assertNotIn(value, output)
        return output

    def test_off_and_unset_no_input_no_writes_no_retries(self):
        ready = 'account=verified group=verified view=verified\n'
        self.assertEqual(self.cli(), ready + 'coverage=complete members=match\n')
        self.passive()
        self.configure()
        self.socket = Socket()
        self.socket.populate(1, 2, [['guest…', TARGET]])
        self.assertEqual(self.cli(), ready + 'coverage=incomplete members=unknown reason=more_pages\n')
        self.passive()
        self.socket = Socket()
        self.socket.populate(1, 2, [['guest…\nother@example.org']])
        self.assertEqual(self.cli(), ready + 'coverage=incomplete members=unknown reason=more_pages\n')
        self.passive()
        self.socket = Socket()
        self.socket.populate(1, 1, [['guest…', 'another@example.org']])
        self.assertEqual(self.cli(), ready + 'coverage=complete members=absent\n')
        self.passive()
        self.socket = Socket()
        self.socket.ax[1, 'alert'] = [node('alert', 55, 'CAPTCHA')]
        self.assertEqual(self.cli(code=1), 'Inspection stopped: verification')
        self.passive()

    def test_rejects_other_pins_records_modes_commands_and_concurrency(self):
        for overrides in (dict(enrollment='enabled'), dict(enrollment=None), dict(owners=[MANAGER]),
                          dict(manager=OWNER), dict(owners=[OWNER, MANAGER])):
            self.configure(**overrides)
            self.cli(code=1)
        self.configure()
        self.cli(item='2'*64, code=1)
        self.cli(job='0'*32, code=1)
        self.cli(job=MANAGER, code=1)
        for command in ('resume', 'run', 'promote', 'recheck', 'submit', TARGET):
            self.cli(extra=[command], code=2)
        with self.store.processor_lock():
            self.assertIn('busy', self.cli(code=1))
        with patch.object(pilot, 'quiet_hours', return_value=True):
            self.assertIn('quiet_hours', self.cli(code=1))
        self.connect.assert_not_called()

    def test_refuses_other_stops_attempts_and_normal_mode(self):
        with self.store.connect() as db:
            db.execute("UPDATE control SET pause='verification'")
        self.cli(code=1)
        with self.store.connect() as db:
            db.execute("UPDATE control SET pause='loading', normal=1")
        self.cli(code=1)
        with self.store.connect() as db:
            db.execute("UPDATE control SET normal=0")
            db.execute("UPDATE enrollment SET attempt='possible'")
        self.cli(code=1)
        self.connect.assert_not_called()

    def test_transport_error_stays_private_and_closes_only_proven_tab(self):
        self.socket.change = lambda *_: (_ for _ in ()).throw(ValueError(TARGET))
        self.assertEqual(self.cli(code=1), 'Inspection stopped: browser')
        self.passive()
        self.socket = Socket()
        self.socket.recv = lambda: '{"id":1,"result":{}}'
        self.cli(code=1)
        self.assertEqual(len(self.socket.calls), 1)

    def worker(self):
        self.configure(enrollment='enabled')
        worker = enrollment.Worker(self.store, self.config)
        worker.resume()
        return worker

    def test_real_worker_fails_before_agent_and_preserves_receipt_vocabulary(self):
        for key, reason, receipt in (((1, 'navigation'), 'group_missing', 'browser'),
                                     ((2, 'button'), 'account_missing', 'browser'),
                                     ((7, 'grid'), 'view_missing', 'browser'),
                                     ((7, 'heading'), 'view_conflict', 'identity')):
            self.socket = Socket()
            self.socket.ax[key] = [] if key[1] != 'heading' else [node('heading', 8, 'Pending members')]
            with self.assertRaisesRegex(cdp.Stop, '^'+reason+'$'):
                self.worker().run()
            row = self.store.read(self.job)['items'][0]
            self.assertEqual((row['phase'], row['reason'], row['attempt']), ('paused', receipt, None))
            self.passive()

    def test_incomplete_or_disagreeing_local_results_prevent_dispatch(self):
        self.socket.populate(1, 1, [['guest…']])
        self.worker().run()
        self.assertEqual(self.store.read(self.job)['items'][0]['reason'], 'incomplete')
        self.passive()

    def test_enabled_worker_never_turns_pages_and_multipage_hit_stays_unresolved(self):
        self.socket.populate(1, 2, [['guest…', TARGET]])
        with patch.object(enrollment, 'hermes') as agent:
            self.worker().run()
        agent.assert_not_called()
        row = self.store.read(self.job)['items'][0]
        self.assertEqual((row['phase'], row['reason'], row['attempt']), ('held', 'incomplete', None))
        self.passive()

    def test_disagreement_prevents_attempt(self):
        with patch.object(enrollment, 'hermes', side_effect=lambda req, *_: reply(req, 'absent')) as agent:
            self.worker().run()
        agent.assert_called_once()
        row = self.store.read(self.job)['items'][0]
        self.assertEqual((row['reason'], row['attempt']), ('conflict', None))

    def test_local_match_just_before_submit_prevents_dispatch(self):
        self.socket.populate(1, 1, [['other…', 'other@example.org']])
        operations = []
        def answer(req, *_):
            operations.append(req['operation'])
            self.socket.populate(1, 1, [['guest…', TARGET]])
            return reply(req, 'absent' if len(operations) == 1 else 'member')
        with patch.object(enrollment, 'hermes', side_effect=answer):
            self.worker().run()
        self.assertEqual(operations, ['inspect', 'inspect'])
        self.assertEqual(self.store.read(self.job)['items'][0]['status'], 'member_found')

    def test_verification_at_second_local_gate_preserves_single_attempt(self):
        self.socket.populate(1, 1, [['other…', 'other@example.org']])
        def answer(req, *_):
            self.socket.ax[1, 'alert'] = [node('alert', 55, 'Human verification')]
            return reply(req, 'absent')
        with patch.object(enrollment, 'hermes', side_effect=answer) as agent:
            worker = self.worker()
            with self.assertRaisesRegex(cdp.Stop, 'verification'):
                worker.run()
            with self.assertRaisesRegex(cdp.Stop, 'verification'):
                worker.run()
        agent.assert_called_once()
        row = self.store.read(self.job)['items'][0]
        self.assertEqual((row['phase'], row['reason']), ('held', 'verification'))
        self.assertIsNotNone(row['attempt'])
