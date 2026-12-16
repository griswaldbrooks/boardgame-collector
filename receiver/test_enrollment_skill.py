"""Apply the skill's published CDP templates and label patterns to synthetic data.

The JSON block in SKILL.md is the owned call-template contract the model copies
into `browser_cdp` calls. The label cases below are independently specified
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


def published():
    skill = Path(__file__).parent / 'skills/bgn-enrollment/SKILL.md'
    blocks = re.findall(r'^```json\n(.*?)\n```', skill.read_text(), re.M | re.S)
    plan, = [example for example in map(json.loads, blocks) if 'create' in example]
    return plan


class SkillExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = published()
        cls.labels = cls.plan['labels']

    def capture(self, kind, name):
        match = re.fullmatch(self.labels[kind], name)
        return match and match.groups()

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
        self.assertEqual(calls.pop('document')['params'], {'depth': 0})
        for step, call in calls.items():
            with self.subTest(step=step):
                self.assertEqual(call['target_id'], '<target>')
                self.assertEqual(call['method'], 'Accessibility.queryAXTree')
                self.assertEqual(set(call['params']), {'backendNodeId', 'role'})
                self.assertRegex(call['params']['backendNodeId'], r'^<\w+>$')
