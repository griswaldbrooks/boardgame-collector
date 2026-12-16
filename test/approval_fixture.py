"""Loopback-only, single-use synthetic receiver for the phone integration test."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'receiver'))
from meeple_receiver import Store, make_server
from enrollment import Worker
from test_enrollment import reply, OWNER, ORIGIN, MANAGER


def scenario(root):
    config = root / 'fixture.json'
    config.write_text(json.dumps(dict(owners=[OWNER], manager=MANAGER, port=0, origin=ORIGIN, enrollment='enabled')))
    with make_server(Store(root), config) as server:
        print(server.server_port, flush=True)
        server.handle_request()  # Commit. The simulated phone loses its ACK.
    store = Store(root)
    with make_server(store, config) as server:
        print(server.server_port, flush=True)
        server.handle_request()  # Retry
        server.handle_request()  # GET stored
        job, = store.list_jobs()
        item = store.read(job['id'])['items'][0]
        script = iter(['absent', 'invited', 'pending', 'member'])
        worker = Worker(store, config, lambda req, lock: reply(req, next(script)))
        with patch('enrollment.quiet_hours', return_value=False):
            worker.pilot(job['id'], item['id'])
            worker.run()
            worker.promote()
            worker.run()
        server.handle_request()  # GET outcomes


with TemporaryDirectory() as tmp:
    scenario(Path(tmp))
