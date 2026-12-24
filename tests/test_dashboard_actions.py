from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from factory import dashboard, dashboard_actions, engine, preview


class DashboardActions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.state = dict(id="abcdef123456", gate="prd", next="DESIGN", status="waiting", events=[],
                          artifacts={}, budget=20, spent=0, fixes=0, policy={"version": 2, "layers": {"run": []}})
        engine.save(self.folder, self.state)

    def test_revocation_and_stale_checkpoint(self):
        with ThreadPoolExecutor(1) as pool:
            # Use a fresh private run directory inside the fixture.
            directory = self.folder / ".factory" / "runs" / self.state["id"]
            directory.mkdir(parents=True)
            engine.save(directory, self.state)

            def view(run_id):
                return dashboard.project_state(json.loads((directory / "state.json").read_text()))

            controls = dashboard_actions.Controls(self.state["id"], view, pool)
            payload = dict(action="revoke", actor="Developer", capability="edit", version=0)
            with patch.object(Path, "cwd", return_value=self.folder), patch.object(
                dashboard_actions, "confirm", return_value="revoke Developer edit"
            ):
                self.assertTrue(controls.submit(payload))
                self.assertIn("recorded", controls.pending.result())
                self.assertFalse(controls.submit(payload))
            saved = json.loads((directory / "state.json").read_text())
            self.assertEqual(saved["revoked_permissions"], [dict(actor="Developer", capability="edit")])
            self.assertEqual(saved["events"][0]["event"], "dashboard confirmation")
            with self.assertRaisesRegex(ValueError, "Run changed"):
                engine.execute(directory, "cancel", expected_version=0)

    def test_decline_and_forbidden_gates(self):
        with ThreadPoolExecutor(1) as pool, patch.object(dashboard_actions, "confirm", return_value=""), \
                patch.object(engine, "execute") as execute:
            controls = dashboard_actions.Controls("id", lambda _: dashboard.project_state(self.state), pool)
            self.assertTrue(controls.submit(dict(action="approve", version=0)))
            self.assertIn("declined", controls.pending.result())
            for gate in ("publish", "merge", "deploy", "test"):
                self.state["gate"] = gate
                self.assertFalse(controls.submit(dict(action="approve", version=0)))
            execute.assert_not_called()

    def test_local_action_endpoint_rejects_foreign_origin_and_large_requests(self):
        received = []
        with preview.serve({}, 0, snapshot=lambda: b"{}", submit=lambda data: received.append(data) or True) as server:
            origin = f"http://127.0.0.1:{server.server_port}"
            for source, body, expected in [("https://example.invalid", b"{}", 403),
                                           (origin, b"x" * 1025, 413), (origin, b"{}", 202)]:
                worker = threading.Thread(target=server.handle_request)
                worker.start()
                request = Request(origin + "/action", data=body, headers={
                    "Origin": source, "X-ShipFactory": "dashboard", "Content-Type": "application/json"})
                try:
                    response = urlopen(request, timeout=3)
                except HTTPError as error:
                    response = error
                with response:
                    self.assertEqual(response.status, expected)
                worker.join(3)
            self.assertEqual(received, [{}])
