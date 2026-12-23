import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from factory import dashboard

ROOT = Path(__file__).resolve().parents[1]
ID = "a" * 12
STAMP = "2026-12-23T00:00:00+00:00"


class DashboardTests(unittest.TestCase):
    def test_projects_only_allowlisted_values_and_caps_event_count(self):
        private = "private-fixture"
        event = dict(timestamp=STAMP, event="passed", actor="QA", stage="QA_REPORT",
                     provider="mock", model=private, allowance_cents=0, cost_cents=0, detail=private)
        events = [event] * dashboard.EVENT_LIMIT + [dict(event, actor=private, stage="<script>"),
                                                    dict(event, event=private), None]
        view = dashboard.project_state(dict(events=events, status="waiting", gate="merge",
                                            budget=100, spent=1, task=private, pr_url=private,
                                            artifacts={"report": private}))
        encoded = json.dumps(view)
        self.assertEqual(len(view["events"]), dashboard.EVENT_LIMIT - 2)
        self.assertEqual(view["events_omitted"], 5)
        self.assertNotIn(private, encoded)
        self.assertNotIn("<script>", encoded)
        self.assertEqual(view["gate"], "merge")
        self.assertIsNone(view["events"][-1]["actor"])

    def test_dashboard_handles_missing_corrupt_and_valid_checkpoints(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / ".factory" / "runs" / ID
            folder.mkdir(parents=True)
            state_file = folder / "state.json"
            command = [sys.executable, ROOT / "shipfactory", "dashboard", ID, "--seconds", "2"]
            with subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE, text=True) as process:
                url = process.stdout.readline().strip().split()[-1]

                def load():
                    with urlopen(url + "snapshot.json", timeout=2) as response:
                        self.assertEqual(response.headers["Content-Type"], "application/json")
                        self.assertEqual(response.headers["Cache-Control"], "no-store")
                        return json.load(response)

                self.assertIn("error", load())
                state_file.write_text("{")
                self.assertIn("error", load())
                state_file.write_text(json.dumps(dict(events=[], status="paused", next="BRD")))
                self.assertEqual(load()["status"], "paused")
                self.assertEqual(load()["events"], [])
                state_file.unlink()
                outside = root / "external.json"
                outside.write_text(json.dumps(dict(events=[], status="complete")))
                state_file.symlink_to(outside)
                self.assertIn("error", load())

                for request, code in (
                    (Request(url + "state.json"), 404),
                    (Request(url + "%2e%2e/snapshot.json"), 404),
                    (Request(url + "snapshot.json", method="POST"), 501),
                    (Request(url, headers={"Host": "other.example"}), 400),
                ):
                    with self.assertRaises(HTTPError) as error:
                        urlopen(request, timeout=2)
                    self.assertEqual(error.exception.code, code)
                    error.exception.close()
                self.assertEqual(process.wait(timeout=5), 0)
