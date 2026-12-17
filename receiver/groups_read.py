"""Deterministic English Groups checks. Only fixed result codes leave this module."""
from dataclasses import dataclass
import hashlib
import re
import time

from groups_cdp import Incomplete, MEMBERS, Stop, Tab, owned_tab
from meeple_receiver import plain_address

GROUP_NAME = 'Robotics Game Night - Working Group'
LANDMARK = GROUP_NAME + ' navigation links'
ACCOUNT = re.compile(r'Google Account:\s+[^@\s][^@]*?\s*\(([^()\s@]+@[^()\s@]+)\)')
BADGE = r'(?:\s+\d+|\s*\(\d+\))?\s*'
MEMBER_LABEL = re.compile(r'\s*Members' + BADGE)
OTHER_VIEW = re.compile(r'\s*(?:Pending members|Pending invitations|Join requests)' + BADGE)
NUMBER = r'([1-9][0-9]{0,2}(?:,[0-9]{3})+|[1-9][0-9]*)'
RANGE = re.compile(rf'{NUMBER}\s*[-–]\s*{NUMBER}\s+of\s+{NUMBER}')
MAX_ROWS = 100
WAIT = 1
# Keep local detail without extending the phone's closed receipt vocabulary.
REASONS = {
    'document_loading': 'browser', 'account_missing': 'browser', 'group_missing': 'browser',
    'view_missing': 'browser', 'account_conflict': 'identity', 'group_conflict': 'identity',
    'view_conflict': 'identity', 'wrong_url': 'identity', 'document_changed': 'identity',
}


def flag(node, key):
    values = [p['value']['value'] for p in node.get('properties', []) if p['name'] == key]
    if not values:
        return False
    if len(values) != 1:
        raise Stop('browser')
    # Pressed can be an AX tristate. Mixed is not evidence of a clear filter.
    if key == 'pressed' and values[0] in ('true', 'false', 'mixed'):
        return values[0] != 'false'
    if type(values[0]) is not bool:
        raise Stop('browser')
    return values[0]


def name(node):
    # Unnamed landmarks and status regions can omit their accessible name.
    value = node.get('name', {}).get('value', '')
    if not isinstance(value, str):
        raise Stop('browser')
    return value


def node_id(node):
    value = node['backendDOMNodeId']
    if type(value) is not int or value <= 0:
        raise Stop('browser')
    return value


def nodes(tab, scope, role):
    result = []
    for node in tab.query(scope, role):
        if node['ignored'] is True:
            continue
        if node['ignored'] is not False or node['role']['value'] != role or flag(node, 'hidden'):
            raise Stop('browser')
        result.append(node)
    return result


def notices(tab, root):
    # Never inspect whole-page text. Read only the scoped alerts/dialogs,
    # heading names and challenge-frame labels available on the visible UI.
    def check(label):
        if re.search(r'captcha|verif(?:y|ication)|not a robot|human check|unusual traffic|security check',
                     label, re.I):
            raise Stop('verification')
        return label

    labels = []
    dialog = False
    for role in ('Iframe', 'dialog', 'alert', 'heading', 'status'):
        for node in nodes(tab, root, role):
            labels.append(check(name(node)))
            dialog |= role == 'dialog'
            if role in ('dialog', 'alert', 'status'):
                labels.append(check(' '.join(static_text(tab, node))))
    text = ' '.join(labels).lower()
    if 'sign in' in text or 'sign-in' in text:
        raise Stop('signin')
    if re.search(r'too many requests|rate limit|try again later', text):
        raise Stop('limit')
    if re.search(r'access denied|do not have permission|don.t have permission', text):
        raise Stop('permission')
    if dialog:
        raise Stop('browser')


def document(tab, *, blank=False):
    root = tab.document()
    url = root['documentURL']
    if blank and url == 'about:blank':
        time.sleep(WAIT)
        root = tab.document()
        url = root['documentURL']
        if url == 'about:blank':
            raise Stop('document_loading')
    if re.search(r'/sorry/|/recaptcha/|/challenge/', url):
        raise Stop('verification')
    if url.startswith('https://accounts.google.com/'):
        raise Stop('signin')
    if not re.fullmatch(re.escape(MEMBERS) + r'(?:[?#].*)?', url):
        raise Stop('wrong_url')
    return root['backendNodeId'], url


def account(tab, root, manager):
    banners = nodes(tab, root, 'banner')
    if len(banners) > 1:
        raise Stop('account_conflict')
    if not banners:
        return False
    buttons = nodes(tab, node_id(banners[0]), 'button')
    candidates = [b for b in buttons if name(b).startswith('Google Account') or '@' in name(b)]
    if not candidates:
        return False
    match = ACCOUNT.fullmatch(name(candidates[0]))
    if len(candidates) != 1 or not match or match[1] != manager:
        raise Stop('account_conflict')
    return not flag(banners[0], 'busy') and not flag(candidates[0], 'busy')


def group(tab, root):
    regions = [n for n in nodes(tab, root, 'navigation') if 'navigation links' in name(n).lower()]
    if not regions:
        return False
    if len(regions) != 1 or name(regions[0]) != LANDMARK:
        raise Stop('group_conflict')
    return not flag(regions[0], 'busy')


@dataclass(frozen=True)
class Page:
    root: int
    url: str
    main: int
    grid: int
    badge: int | None


def view(tab, root, url):
    mains = nodes(tab, root, 'main')
    if len(mains) > 1:
        raise Stop('view_conflict')
    if not mains:
        return None
    main = node_id(mains[0])
    headings = nodes(tab, main, 'heading')
    grids = nodes(tab, main, 'grid')
    selected = [n for n in nodes(tab, main, 'tab') if flag(n, 'selected')]
    if (any(OTHER_VIEW.fullmatch(name(n)) for n in headings + grids + selected)
            or len(grids) > 1 or len(selected) > 1
            or any(not MEMBER_LABEL.fullmatch(name(n)) for n in selected)):
        raise Stop('view_conflict')
    if not grids or not name(grids[0]):
        return None
    grid = grids[0]
    # The group heading is neutral. A menu link, title or heading alone
    # cannot identify the grid whose rows we are about to read.
    if name(grid) != 'Group Members' and not MEMBER_LABEL.fullmatch(name(grid)):
        raise Stop('view_conflict')
    if flag(mains[0], 'busy') or flag(grid, 'busy'):
        return None
    count = re.search(r'\d+', name(grid))
    return Page(root, url, main, node_id(grid), int(count[0]) if count else None)


def verify(tab, manager, *, startup=False):
    for attempt in range(2 if startup else 1):
        if attempt:
            time.sleep(WAIT)
        root, url = document(tab, blank=startup and not attempt)
        notices(tab, root)
        # Always evaluate independent checks in order. A conflict overrides
        # missing controls. Never splice evidence across document loads.
        signed_in = account(tab, root, manager)
        correct_group = group(tab, root)
        page = view(tab, root, url)
        if document(tab) != (root, url):
            missing = 'document_loading' if startup else 'document_changed'
        elif not signed_in:
            missing = 'account_missing'
        elif not correct_group:
            missing = 'group_missing'
        elif not page:
            missing = 'view_missing'
        else:
            return page
    raise Stop(missing)


def require_one(items, reason):
    if len(items) != 1:
        raise Incomplete(reason)
    return items[0]


def static_text(tab, cell):
    return [line.strip() for n in nodes(tab, node_id(cell), 'StaticText')
            for line in name(n).splitlines() if line.strip()]


def email_field(parts, combined):
    # Use the final, standalone email field in the verified column. The
    # display line can itself resemble an address. Never mine a row name.
    if not parts or not plain_address(parts[-1]) or (combined and len(parts) < 2):
        raise Incomplete('email')
    for part in parts[:-1]:
        if '@' in part and '…' not in part and '...' not in part:
            raise Incomplete('email')
    return parts[-1].lower()


def read_rows(tab, page, count):
    columns = nodes(tab, page.grid, 'columnheader')
    labels = [name(c).strip() for c in columns]
    indexes = [i for i, label in enumerate(labels) if label in ('Email', 'Email address')]
    combined = not indexes
    if combined:
        indexes = [i for i, label in enumerate(labels) if label == 'Member']
    index = require_one(indexes, 'column')
    rows = nodes(tab, page.grid, 'row')
    if len(rows) not in (count, count + 1):
        raise Incomplete('rows')
    if len(rows) == count + 1:
        headers = nodes(tab, node_id(rows[0]), 'columnheader')
        if list(map(node_id, headers)) != list(map(node_id, columns)):
            raise Incomplete('rows')
        rows = rows[1:]
    for row in rows:
        if flag(row, 'busy'):
            raise Incomplete('rows')
        cells = nodes(tab, node_id(row), 'gridcell')
        if len(cells) != len(columns) or flag(cells[index], 'busy'):
            raise Incomplete('rows')
        yield email_field(static_text(tab, cells[index]), combined)


def pagination(tab, page):
    if page.url != MEMBERS:
        raise Incomplete('filter')
    for role in ('searchbox', 'textbox'):
        for box in nodes(tab, page.main, role):
            if box.get('value', {}).get('value') != '':
                raise Incomplete('filter')
    if any((re.search('filter', name(b), re.I) and name(b) != 'Filter')
           or flag(b, 'pressed') for b in nodes(tab, page.main, 'button')):
        raise Incomplete('filter')
    pagers = nodes(tab, page.main, 'navigation') + nodes(tab, page.main, 'group')
    pager = require_one([n for n in pagers if name(n) in ('Pagination', 'Page navigation')], 'pager')
    status = require_one(nodes(tab, node_id(pager), 'status'), 'range')
    match = RANGE.fullmatch(' '.join(static_text(tab, status)))
    if not match or flag(pager, 'busy') or flag(status, 'busy'):
        raise Incomplete('range')
    first, last, total = (int(v.replace(',', '')) for v in match.groups())
    if (not first <= last <= total or last - first + 1 > MAX_ROWS
            or page.badge is not None and page.badge != total):
        raise Incomplete('range')
    buttons = nodes(tab, node_id(pager), 'button')
    next_page = require_one([b for b in buttons if name(b).strip() == 'Next page'], 'pager')
    if flag(next_page, 'disabled') != (last == total):
        raise Incomplete('pager')
    return first, last, total, node_id(next_page)


def members(tab, manager, email, page):
    expected, total, found = 1, None, False
    seen = set()
    while True:
        before = pagination(tab, page)
        first, last, current, button = before
        if first != expected or (total is not None and total != current):
            raise Incomplete('pagination')
        total = current
        for address in read_rows(tab, page, last - first + 1):
            digest = hashlib.sha256(address.encode()).digest()
            if digest in seen:
                raise Incomplete('duplicate')
            seen.add(digest)
            found |= address == email.lower()
        if pagination(tab, page) != before or len(seen) != last:
            raise Incomplete('pagination')
        if verify(tab, manager) != page:
            raise Stop('document_changed')
        if last == total:
            return 'match' if found else 'absent'
        expected = last + 1
        tab.advance(button)
        following = verify(tab, manager)
        if following.root != page.root:
            raise Stop('document_changed')
        page = following


def inspect_members(manager, email, *, tab_type=Tab):
    if not plain_address(manager) or not plain_address(email):
        raise Stop('identity')
    with owned_tab(tab_type) as tab:
        page = verify(tab, manager, startup=True)
        try:
            return members(tab, manager, email, page)
        except Incomplete as error:
            # Don't hide a challenge, identity change or redirect behind
            # missing rows. No loading retries after verified startup.
            if verify(tab, manager).root != page.root:
                raise Stop('document_changed')
            return 'incomplete_' + str(error)
