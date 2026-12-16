"""Exercise the skill's published CDP examples with synthetic AX responses.

Only the templates and label pattern come from the skill. The fixture supplies
CDP's subtree and equality semantics. This cannot test a model or live Chrome.
"""
import json
from pathlib import Path
import re
import unittest

import enrollment as e


MANAGER = 'manager@example.invalid'
LABEL = 'Google Account: Example Manager (manager@example.invalid)'


def node(role, name='', children=(), ignored=False):
    return dict(role=dict(value=role), name=dict(value=name), children=children, ignored=ignored)


def query(root, role, accessibleName=None):
    """Small queryAXTree oracle. A name filter compares the entire AX name."""
    if root['role']['value'] == role and (accessibleName is None or root['name']['value'] == accessibleName):
        yield root
    for child in root['children']:
        yield from query(child, role, accessibleName)


class SkillExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        skill = Path(__file__).parent / 'skills/bgn-enrollment/SKILL.md'
        blocks = re.findall(r'^```json\n(.*?)\n```', skill.read_text(), re.M | re.S)
        examples = [json.loads(block) for block in blocks]
        cls.plan, = [example for example in examples if 'create' in example]

    def setUp(self):
        self.ids = {'<target>': 'created-here', '<url>': e.MEMBERS}
        self.nodes = {}

    def call(self, step):
        # Only shallow document reads and scoped role queries are page calls.
        template = self.plan[step]
        params = {k: self.ids.get(v, v) for k, v in template['params'].items()}
        if step in ('create', 'close'):
            self.assertNotIn('target_id', template)
            return template['method'], params
        self.assertEqual(self.ids[template['target_id']], 'created-here')
        if template['method'] == 'DOM.getDocument':
            self.assertEqual(params, {'depth': 0})
            return self.document
        self.assertEqual(template['method'], 'Accessibility.queryAXTree')
        root = self.nodes[params.pop('backendNodeId')]
        return [n for n in query(root, **params) if not n['ignored']]

    def scope(self, placeholder, result):
        # AX backendDOMNodeId maps to a numeric DOM backendNodeId.
        backend_id = len(self.nodes) + 101
        self.nodes[backend_id] = result
        self.ids[placeholder] = backend_id

    def identify(self, *banners):
        # Decoys outside the banner include both a roster match and a button.
        main = node('main', children=[node('row', MANAGER), node('button', LABEL)])
        self.document = node('RootWebArea', children=[*banners, main])
        self.scope('<document>', self.call('document'))
        banners = self.call('banner')
        if len(banners) != 1:
            return False
        self.scope('<banner>', banners[0])
        labels = [n['name']['value'] for n in self.call('buttons')
                  if n['name']['value'].startswith('Google Account')]
        if len(labels) != 1:
            return False
        match = re.fullmatch(self.plan['labelPattern'], labels[0])
        return bool(match and match[1] == MANAGER)

    def test_bare_name_misses_long_label_but_scoped_button_identifies_manager(self):
        banner = node('banner', children=[node('button', 'Help'), node('button', LABEL)])
        self.assertEqual(list(query(banner, role='button', accessibleName=MANAGER)), [])
        self.assertTrue(self.identify(banner))

    def test_reject_near_matches_missing_and_ambiguous_evidence(self):
        button = node('button', LABEL)
        wrong = node('button', LABEL.replace(MANAGER, 'other@example.invalid'))
        self.assertFalse(self.identify())
        self.assertFalse(self.identify(node('banner', children=[button]), node('banner')))
        for children in ([], [wrong], [button, wrong], [button, button], [node('link', LABEL)],
                         [node('button', LABEL, ignored=True)], [node('button', MANAGER)],
                         [node('button', LABEL + ' extra')], [node('button', LABEL.replace('Google', 'Other'))]):
            self.assertFalse(self.identify(node('banner', children=children)))
        for value in ('x' + MANAGER, MANAGER + '.extra', MANAGER.upper(), 'manager+tag@example.invalid',
                      'manager@exampleXinvalid', 'manager@…', MANAGER + ') (' + MANAGER, ''):
            label = LABEL.replace(MANAGER, value)
            self.assertFalse(self.identify(node('banner', children=[node('button', label)])))

    def test_page_and_row_scope_exclude_other_panels(self):
        row = node('row', children=[node('gridcell', 'guest@example.invalid'), node('gridcell', 'Pending')])
        grid = node('grid', children=[row])
        main = node('main', children=[grid, node('row', MANAGER)])
        self.document = node('RootWebArea', children=[node('grid'), main])
        self.scope('<document>', self.call('document'))
        self.assertEqual(self.call('main'), [main])
        self.scope('<main>', main)
        self.assertEqual(self.call('grid'), [grid])
        self.scope('<grid>', grid)
        self.assertEqual(self.call('rows'), [row])
        self.scope('<row>', row)
        self.assertEqual([n['name']['value'] for n in self.call('cells')], ['guest@example.invalid', 'Pending'])

    def test_pending_views_and_next_button_are_scoped(self):
        invitations = node('tab', 'Pending invitations')
        requests = node('tab', 'Join requests')
        next_page = node('button', 'Next page')
        pager = node('navigation', children=[node('button', 'Previous page'), next_page])
        main = node('main', children=[invitations, requests, pager, node('button', 'Next page')])
        self.scope('<main>', main)
        self.scope('<pager>', pager)
        for view in (invitations, requests):
            self.ids['<view>'] = view['name']['value']
            self.assertEqual(self.call('tab'), [view])
        self.assertEqual(self.call('next'), [next_page])

    def test_create_and_close_address_only_new_target(self):
        self.assertEqual(self.call('create'), ('Target.createTarget', {'url': e.MEMBERS}))
        tabs = {'preexisting', 'created-here', 'other'}
        method, params = self.call('close')
        self.assertEqual(method, 'Target.closeTarget')
        tabs.remove(params['targetId'])
        self.assertEqual(tabs, {'preexisting', 'other'})
