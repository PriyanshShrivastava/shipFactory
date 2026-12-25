from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from factory import dashboard, preview, stream


@contextmanager
def serving(snapshot, submit=None):
    with preview.serve({"/index.html": b"ok"}, 0, snapshot=snapshot, submit=submit) as server:
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join(2)


def frame(response):
    data = response.readline()
    if not data.startswith(b"data: ") or response.readline() != b"\n":
        raise ValueError("Expected one event.")
    return json.loads(data[6:])


def action(url):
    request = Request(url + "/action", data=b"{}", headers={
        "Origin": url, "Content-Type": "application/json", "X-ShipFactory": "dashboard"})
    with urlopen(request, timeout=2) as reply:
        return reply.status


@patch.object(stream.Feed, "interval", 0.03)
class LocalStream(unittest.TestCase):
    def test_initial_change_heartbeat_reconnect_and_expiry(self):
        state = dict(status="running", task="private-fixture", events=[])

        def snapshot():
            return json.dumps(dashboard.project_state(state)).encode()

        with patch.object(stream.Feed, "heartbeat", 0.15), serving(snapshot) as url:
            with urlopen(url + "/events", timeout=3) as reply:
                self.assertEqual(reply.headers["Content-Type"], "text/event-stream")
                self.assertEqual(reply.headers["Cache-Control"], "no-store")
                initial = frame(reply)
                self.assertEqual(initial["status"], "running")
                self.assertNotIn("private-fixture", json.dumps(initial))
                self.assertEqual(reply.readline(), b"event: heartbeat\n")
                self.assertEqual(frame(reply), {})
                state["status"] = "paused"
                self.assertEqual(frame(reply)["status"], "paused")
            reconnect = urlopen(url + "/events", timeout=3)
            self.assertEqual(frame(reconnect)["status"], "paused")
        with reconnect:
            self.assertEqual(reconnect.read(), b"")

    def test_stream_bound_and_controls_while_connected(self):
        busy = threading.Lock()

        def submit(data):
            if not busy.acquire(blocking=False):
                return False
            time.sleep(0.04)
            busy.release()
            return True

        with serving(lambda: b"{}", submit) as url:
            clients = []
            try:
                for _ in range(4):
                    clients.append(urlopen(url + "/events", timeout=3))
                    self.assertEqual(frame(clients[-1]), {})
                with self.assertRaises(HTTPError) as failure:
                    urlopen(url + "/events", timeout=2)
                self.assertEqual(failure.exception.code, 503)
                with urlopen(url, timeout=2) as page:
                    self.assertEqual(page.read(), b"ok")
                with ThreadPoolExecutor(2) as pool:
                    self.assertEqual(list(pool.map(action, [url, url])), [202, 202])
                clients.pop().close()
                deadline = time.monotonic() + 2
                while True:
                    try:
                        with urlopen(url + "/events", timeout=3) as reopened:
                            self.assertEqual(frame(reopened), {})
                        break
                    except HTTPError as error:
                        if error.code != 503 or time.monotonic() > deadline:
                            raise
                        time.sleep(0.05)
            finally:
                for client in clients:
                    client.close()

    def test_host_origin_and_dashboard_only(self):
        with serving(lambda: b"{}") as url:
            for headers, code in (({"Host": "other.invalid"}, 400), ({"Origin": "https://other.invalid"}, 403)):
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(url + "/events", headers=headers), timeout=2)
                self.assertEqual(error.exception.code, code)
            with self.assertRaises(HTTPError) as error:
                action(url)
            self.assertEqual(error.exception.code, 501)
        with serving(None) as url:
            with self.assertRaises(HTTPError) as error:
                urlopen(url + "/events", timeout=2)
            self.assertEqual(error.exception.code, 404)
