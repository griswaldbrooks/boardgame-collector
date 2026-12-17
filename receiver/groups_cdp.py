"""Local, passive Groups reader. No endpoints, page actions or selectors from the caller."""
from contextlib import ExitStack, contextmanager
from http.client import HTTPConnection
import json
import re
import signal
import socket
import time

PUBLIC = 'boardgamenightwg'
MEMBERS = f'https://groups.google.com/g/{PUBLIC}/members'
LOOPBACK = ('127.0.0.1', 9222)
TIMEOUT = 660
BUDGET = 600
RESERVE = 90
ROLES = frozenset({
    'banner', 'button', 'navigation', 'main', 'heading', 'grid', 'dialog', 'alert',
    'Iframe', 'group', 'status', 'StaticText', 'columnheader', 'row', 'gridcell',
    'searchbox', 'textbox', 'tab',
})


class Stop(Exception):
    """Only fixed, non-identifying codes cross the browser boundary."""


class Incomplete(Exception):
    """The account and group are known, but the list cannot be reconciled."""


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate field')
    return result


def quiet_hours():
    local = time.localtime()
    return 8 * 3600 - TIMEOUT <= local.tm_hour * 3600 + local.tm_min * 60 + local.tm_sec < 10 * 3600


@contextmanager
def deadline(seconds):
    # These are synchronous CLI operations. A per-read socket timeout alone
    # does not bound a stream of events or a slowly arriving response.
    def expired(*_):
        raise Stop('browser')

    previous = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


@contextmanager
def connection():
    # The only HTTP request discovers Chrome's browser socket, never its tabs.
    # Use a preconnected socket so proxy environment settings cannot reroute it.
    import websocket

    http = HTTPConnection(*LOOPBACK, timeout=5)
    try:
        http.request('GET', '/json/version')
        response = http.getresponse()
        if response.status != 200:
            raise Stop('browser')
        url = json.loads(response.read(16384), object_pairs_hook=unique)['webSocketDebuggerUrl']
    finally:
        http.close()
    if not re.fullmatch(r'ws://127\.0\.0\.1:9222/devtools/browser/[a-zA-Z0-9-]+', url):
        raise Stop('browser')
    with socket.create_connection(LOOPBACK, timeout=5) as stream:
        ws = websocket.WebSocket()
        ws.connect(url, socket=stream, suppress_origin=True, redirect_limit=0, timeout=5)
        if ws.status != 101:
            raise Stop('browser')
        yield ws


class Tab:
    """One browser socket, one newly created target, one attached session."""
    browser_methods = {'Target.createTarget', 'Target.attachToTarget', 'Target.closeTarget'}
    page_methods = {'DOM.getDocument', 'Accessibility.queryAXTree'}

    def __init__(self, ws):
        self.ws = ws
        self.sequence = 0
        self.session = None

    def _call(self, method, params, *, browser=False):
        if method not in (self.browser_methods if browser else self.page_methods):
            raise Stop('browser')
        self.sequence += 1
        request = dict(id=self.sequence, method=method, params=params)
        if not browser:
            if not self.session:
                raise Stop('browser')
            request['sessionId'] = self.session
        self.ws.send(json.dumps(request))
        attached = None
        while True:
            raw = self.ws.recv()
            if not isinstance(raw, str) or len(raw) > 2 * 1024 * 1024:
                raise Stop('browser')
            message = json.loads(raw, object_pairs_hook=unique)
            if 'id' not in message:
                event = message.get('method')
                details = message.get('params', {})
                if (event == 'Target.attachedToTarget' and method == 'Target.attachToTarget'
                        and details['targetInfo']['targetId'] == params['targetId'] and attached is None):
                    attached = details['sessionId']
                    continue
                if (event == 'Target.detachedFromTarget' and method == 'Target.closeTarget'
                        and details['sessionId'] == self.session):
                    continue
                # getDocument enables DOM events. A navigation can finish
                # while reading about:blank. verify() rechecks the root.
                if (event in ('DOM.documentUpdated', 'DOM.childNodeCountUpdated') and self.session
                        and message.get('sessionId') == self.session):
                    continue
                raise Stop('browser')
            if (message['id'] != self.sequence or message.get('sessionId') != request.get('sessionId')
                    or 'error' in message or not isinstance(message.get('result'), dict)):
                raise Stop('browser')
            if attached is not None and attached != message['result'].get('sessionId'):
                raise Stop('browser')
            return message['result']

    def create(self):
        target = self._call('Target.createTarget', {'url': MEMBERS}, browser=True)['targetId']
        if not isinstance(target, str) or not target:
            raise Stop('browser')
        return target

    def attach(self, target):
        result = self._call('Target.attachToTarget', dict(targetId=target, flatten=True), browser=True)
        self.session = result['sessionId']
        if not isinstance(self.session, str) or not self.session:
            raise Stop('browser')

    def document(self):
        return self._call('DOM.getDocument', {'depth': 0})['root']

    def query(self, scope, role):
        if role not in ROLES or type(scope) is not int or scope <= 0:
            raise Stop('browser')
        return self._call('Accessibility.queryAXTree', dict(backendNodeId=scope, role=role))['nodes']

    def advance(self, button):
        raise Incomplete('more_pages')

    def close(self, target):
        if self._call('Target.closeTarget', {'targetId': target}, browser=True).get('success') is not True:
            raise Stop('browser')


@contextmanager
def owned_tab(tab_type):
    try:
        with ExitStack() as connections:
            target = None
            failed = True
            try:
                with deadline(BUDGET - RESERVE):
                    tab = tab_type(connections.enter_context(connection()))
                    target = tab.create()
                    tab.attach(target)
                    yield tab
                    failed = False
            finally:
                if target:
                    try:
                        with deadline(5):
                            tab.close(target)
                    except Exception:
                        if not failed:
                            raise Stop('browser') from None
    except Stop:
        raise
    except Exception:
        raise Stop('browser') from None
