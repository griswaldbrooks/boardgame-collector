"""Apply the skill's published CDP turns, templates and label patterns to synthetic data.

The JSON plans in SKILL.md specify the order and arguments of the model's
`browser_cdp` calls. The label cases below are independently specified
synthetic examples of the operator-confirmed English shapes: the account button
`Google Account: <display name> (<address>)`, with any whitespace before the
final address, and navigation labels that may carry a count badge. Static
fixtures cannot prove live Chrome names, model behavior, budget fit or cleanup.
"""
import json
from pathlib import Path
import re
import unittest


MANAGER = 'manager@example.invalid'
ACCOUNT = f'Google Account: Example Manager  \n({MANAGER})'
GROUP_REGION = 'Robotics Game Night - Working Group navigation links'


def published():
    skill = Path(__file__).parent / 'skills/bgn-enrollment/SKILL.md'
    blocks = re.findall(r'^```json\n(.*?)\n```', skill.read_text(), re.M | re.S)
    examples = list(map(json.loads, blocks))
    plan, = [example for example in examples if 'create' in example]
    startup, = [example['startup'] for example in examples if 'startup' in example]
    return plan, startup


class SkillExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, cls.startup = published()
        cls.labels = cls.plan['labels']

    def capture(self, kind, name):
        match = re.fullmatch(self.labels[kind], name)
        return match and match.groups()

    def replay(self, *pages):
        """Resolve each turn against a synthetic CDP scope, never a browser.

        The fixture exposes identical landmarks with or without an account
        button. Only a dependent query using the banner's backend ID can
        distinguish them. Replaced documents have disjoint node IDs.
        """
        probes = []
        for i in range(self.startup['maxPasses']):
            page = pages[i]
            root = page.get('root', 100)
            banner = root + 7
            # Key by (backendNodeId, role). Names are complete AX name values.
            regions = page.get('groups', [GROUP_REGION])
            scopes = {
                (root, 'banner'): [(banner, '')],
                (root, 'main'): [(root + 9, '')],
                (root, 'navigation'): [(root + 11, 'Menu'), (root + 12, ''), (root + 13, 'Other')] + [
                    (root + 14 + j, name) for j, name in enumerate(regions)],
                (root + 11, 'link'): [(root + 21, 'Robotics Game Night - Working Group')],
                (banner, 'button'): [(root + 31, 'Help')] + [
                    (root + 32 + j, name) for j, name in enumerate(page.get('accounts', [ACCOUNT]))],
            }
            ids, names, roots = {}, {}, []
            for turn in self.startup['turns']:
                # No call may depend on another result from the same turn.
                prior = ids.copy()
                for step in turn:
                    call = self.plan[step]
                    if call['method'] == 'DOM.getDocument':
                        ids[step] = page.get('end_root', root) if roots else root
                        roots.append(ids[step])
                        continue
                    params = call['params']
                    scope = prior[params['backendNodeId'][1:-1]]
                    probe = (scope, params['role'])
                    probes.append(probe)
                    nodes = scopes[probe]
                    if len(nodes) == 1:
                        ids[step] = nodes[0][0]
                    names[step] = [name for _, name in nodes]
            accounts = [n for n in names['buttons'] if n.startswith('Google Account') or '@' in n]
            if accounts and [self.capture('account', n) for n in accounts] != [(MANAGER,)]:
                return self.startup['badAccount'], probes
            groups = [n for n in names['navigation'] if self.capture('groupNavigation', n) is not None]
            if regions and len(groups) != 1:
                return self.startup['badGroup'], probes
            if groups and accounts and 'main' in ids and roots == [root, root]:
                return 'ready for view checks', probes
        return self.startup['unsettled'], probes

    def test_unnamed_banner_needs_a_scoped_button_read_even_on_a_ready_page(self):
        expected = [(100, 'banner'), (107, 'button'), (100, 'main'), (100, 'navigation')]
        self.assertEqual(self.replay({}), ('ready for view checks', expected))
        # Only the button response changes. A landmark-only read cannot tell.
        missing = dict(accounts=[])
        self.assertEqual(self.replay(missing, {}), ('ready for view checks', expected * 2))
        self.assertEqual(self.replay(missing, missing), ('loading', expected * 2))

    def test_document_replacement_invalidates_even_a_matching_button(self):
        replaced = dict(end_root=200)
        self.assertEqual(self.replay(replaced, dict(root=200, accounts=[]))[0], 'loading')
        state, probes = self.replay(replaced, dict(root=200))
        self.assertEqual(state, 'ready for view checks')
        self.assertEqual(probes[-4:], [(200, 'banner'), (207, 'button'), (200, 'main'), (200, 'navigation')])

    def test_conflicts_cannot_be_retried_into_a_match(self):
        # The matching link in the menu never proves the active group.
        link_only = dict(groups=[])
        self.assertEqual(self.replay(link_only, link_only)[0], 'loading')
        for regions in (['Other Club navigation links'], ['boardgamenightwg navigation links'],
                        [GROUP_REGION + ' extra'], [GROUP_REGION.lower()], [GROUP_REGION, GROUP_REGION]):
            with self.subTest(regions=regions):
                self.assertEqual(self.replay(dict(groups=regions))[0], 'context')
        for labels in ([ACCOUNT.replace('manager@', 'manager+tag@')], [ACCOUNT, ACCOUNT],
                       [ACCOUNT, 'other@example.invalid'], ['Google Account: Example']):
            with self.subTest(labels=labels):
                self.assertEqual(self.replay(dict(accounts=labels))[0], 'identity')

    def test_account_label_captures_exact_final_address(self):
        # The v0.3.10 pilot label had the address inside a longer name.
        for name in (f'Google Account: Example Manager ({MANAGER})',
                     f'Google Account: Example Manager  \n({MANAGER})',
                     f'Google Account: Example Manager\r\n({MANAGER})',
                     f'Google Account:\tExample Manager\t({MANAGER})',
                     f'Google Account: Example Manager (BGN)  \n({MANAGER})',
                     f'Google Account: Example\nManager ({MANAGER})'):
            with self.subTest(name=name):
                self.assertEqual(self.capture('account', name), (MANAGER,))
        # The pattern never folds case or tags; the exact comparison rejects these.
        self.assertEqual(self.capture('account', 'Google Account: X (Manager+tag@Example.invalid)'),
                         ('Manager+tag@Example.invalid',))

    def test_account_label_rejects_unrecognized_and_competing_evidence(self):
        for name in (MANAGER, f'({MANAGER})', f'Google Account ({MANAGER})',
                     f'Google Account: ({MANAGER})', f'Google Account:Example ({MANAGER})',
                     f'Other Account: Example ({MANAGER})', f'Compte Google : Example ({MANAGER})',
                     f'Google Account settings ({MANAGER})', 'Google Account: Example Manager',
                     f'Google Account: Example Manager {MANAGER}',
                     f'Google Account: Example Manager ({MANAGER}) switch',
                     f'Google Account: Example Manager ({MANAGER})\n',
                     f'Google Account: other@example.invalid ({MANAGER})',
                     f'Google Account: Example ({MANAGER}) ({MANAGER})',
                     f'Google Account: Example (({MANAGER}))',
                     f'Google Account: Example ({MANAGER} other@example.invalid)',
                     'Google Account: Example (manager@)', 'Google Account: Example (@example.invalid)',
                     'Google Account: Example (manager@ex@ample.invalid)', 'Google Account: Example ()'):
            with self.subTest(name=name):
                self.assertIsNone(self.capture('account', name))

    def test_view_labels_allow_count_badges_only(self):
        for name in ('Pending members', 'Pending members 3', 'Pending members (12)',
                     ' Pending members\n(2) '):
            with self.subTest(name=name):
                self.assertEqual(self.capture('pending', name), ())
        for view in ('Pending invitations', 'Join requests'):
            for name in (view, f'{view} 4', f'{view} (4)', f'{view}\n(4)', f' {view} '):
                with self.subTest(name=name):
                    self.assertEqual(self.capture('view', name), (view,))
        for name in (' Next page', 'Next page '):
            self.assertEqual(self.capture('next', name), ())

    def test_view_labels_reject_other_controls(self):
        for kind, names in (
                ('pending', ('Members', 'Pending', 'Pending members settings', 'pending members',
                             'Pending members (2) Join requests', 'Pending members (two)')),
                ('view', ('Pending invitation', 'Join request', 'Approve join requests',
                          'Pending invitations and Join requests', 'Join requests (2) Approve all',
                          'Pending invitations (-1)', 'join requests')),
                ('next', ('Next', 'Previous page', 'Next page (2)', 'Go to next page', 'Last page'))):
            for name in names:
                with self.subTest(kind=kind, name=name):
                    self.assertIsNone(self.capture(kind, name))

    def test_page_templates_stay_on_created_target_and_scoped_queries(self):
        # CDP's queryAXTree filters by the entire computed name and, without a
        # node, searches the whole document. getFullAXTree returns everything.
        calls = {k: v for k, v in self.plan.items() if k != 'labels'}
        self.assertEqual(calls.pop('create'), {'method': 'Target.createTarget', 'params': {'url': '<url>'}})
        self.assertEqual(calls.pop('close'),
                         {'method': 'Target.closeTarget', 'params': {'targetId': '<target>'}})
        self.assertEqual(calls.pop('document'), {'target_id': '<target>', 'method': 'DOM.getDocument',
                                                 'params': {'depth': 0}})
        for step, call in calls.items():
            with self.subTest(step=step):
                self.assertEqual(call['target_id'], '<target>')
                self.assertEqual(call['method'], 'Accessibility.queryAXTree')
                self.assertEqual(set(call['params']), {'backendNodeId', 'role'})
                self.assertRegex(call['params']['backendNodeId'], r'^<\w+>$')
