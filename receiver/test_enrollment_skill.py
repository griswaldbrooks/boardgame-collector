"""Check the skill's published CDP turns, templates and label patterns on synthetic data.

The JSON plans in SKILL.md specify the order and arguments of the model's
`browser_cdp` calls. The label cases below are independently specified
synthetic examples of the operator-confirmed English shapes: the account button
`Google Account: <display name> (<address>)`, with any whitespace before the
final address, the group's navigation landmark, and navigation labels that may
carry a count badge. The stop decisions are prose the model interprets, so
these fixtures cannot prove them, live Chrome names, budget fit or cleanup.
"""
import json
from pathlib import Path
import re
import unittest


MANAGER = 'manager@example.invalid'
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

    def test_startup_reads_banner_buttons_in_a_later_turn_and_rechecks_the_document(self):
        # The pilot stopped after a landmark scan alone. CDP scopes a query by
        # a backendNodeId that an earlier result returned, so buttons under
        # the unnamed banner need their own turn after the banner query, and
        # Members content under main its own turn after main.
        turns = self.startup['turns']
        startup_scope = {'panel': 'main'}
        self.assertEqual((turns[0], turns[-1]), (['document'], ['document']))
        known, probes = set(), []
        for turn in turns:
            prior = set(known)
            for step in turn:
                call = self.plan[step]
                known.add(step)
                if call['method'] == 'DOM.getDocument':
                    continue
                scope = call['params']['backendNodeId'][1:-1]
                scope = startup_scope.get(scope, scope)
                with self.subTest(step=step):
                    self.assertIn(scope, prior)
                probes.append((scope, call['params']['role']))
        self.assertCountEqual(probes, [('document', 'banner'), ('banner', 'button'),
                                       ('document', 'main'), ('document', 'navigation'),
                                       ('main', 'heading'), ('main', 'grid'), ('main', 'tab')])
        order = {step: i for i, turn in enumerate(turns) for step in turn}
        self.assertLess(order['buttons'], order['navigation'])
        self.assertLess(order['navigation'], order['main'])
        self.assertEqual(self.plan['cellText']['params'], {'backendNodeId': '<emailCell>', 'role': 'StaticText'})

    def test_group_qualified_grid_name_is_exact_and_separate_from_heading(self):
        self.assertEqual(self.capture('membersGrid', 'Group Members'), ())
        for other in ('Group members', 'Group Members (2)', ' Group Members', 'Group Members ',
                      'Pending Group Members', 'Group Members settings', 'Join requests', GROUP_REGION):
            self.assertIsNone(self.capture('membersGrid', other))

    def test_group_region_label_requires_the_exact_display_name_landmark(self):
        self.assertEqual(self.capture('groupNavigation', GROUP_REGION), ())
        # The display name differs from the slug. A link or substring is no proof.
        for name in ('', 'Menu', 'Robotics Game Night - Working Group', 'boardgamenightwg navigation links',
                     'Other Club navigation links', GROUP_REGION + ' extra', ' ' + GROUP_REGION,
                     GROUP_REGION.lower(), f'{GROUP_REGION} {GROUP_REGION}'):
            with self.subTest(name=name):
                self.assertIsNone(self.capture('groupNavigation', name))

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

    def test_members_label_allows_count_badges_and_never_matches_another_view(self):
        for name in ('Members', 'Members 12', 'Members (12)', ' Members\n(3) '):
            with self.subTest(name=name):
                self.assertEqual(self.capture('members', name), ())
        # Neutral headings prove nothing; other views must not pass as Members.
        for name in ('', 'Group members', 'Members settings', 'members', 'Members (twelve)',
                     'Members (-1)', 'Members 12 Pending members', 'Pending members',
                     'Pending invitations (2)', 'Join requests'):
            with self.subTest(name=name):
                self.assertIsNone(self.capture('members', name))
        # Each other view's label is recognized as that view, so it can conflict.
        self.assertEqual(self.capture('pending', 'Pending members (2)'), ())
        for view in ('Pending invitations', 'Join requests'):
            self.assertEqual(self.capture('view', f'{view} 4'), (view,))
            self.assertIsNone(self.capture('members', f'{view} 4'))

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
