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

    def test_permission_projection_excludes_unrecognized_fields_and_sensitive_values(self):
        details = [
            "permission handoff: allowed", "permission read: denied by system policy",
            "permission edit revoked for Developer", "permission push: permission revoked",
            "permission read: no matching agent allowance", "permission read: allowed private-fixture",
            "permission private-fixture: allowed", "permission read revoked for private-fixture",
        ]
        events = [dict(timestamp=STAMP, event=detail, actor="Human", occurrences=2,
                       path="private-fixture") for detail in details]
        usage = [dict(stage="PRD", input_tokens_estimate=42, model="private-fixture"),
                 dict(stage="DESIGN", input_tokens_estimate=8)]
        view = dashboard.project_state(dict(events=events, status="paused", usage=usage))
        self.assertEqual(view["estimated_input_tokens"], 50)
        self.assertEqual(view["events_omitted"], 3)
        self.assertEqual(view["events"][0]["capability"], "handoff")
        self.assertEqual(view["events"][1]["reason"], "denied by system policy")
        self.assertEqual(view["events"][2]["target"], "Developer")
        self.assertEqual(view["events"][3]["event"], "permission denied")
        self.assertEqual(view["events"][4]["occurrences"], 2)
        self.assertNotIn("private-fixture", json.dumps(view))
        for bad in [None, [], "private-fixture", [{}], [dict(stage="PRD", input_tokens_estimate=-1)]]:
            self.assertIsNone(dashboard.estimated_tokens(bad))

    def test_handoffs_and_attempts_are_bounded_and_private(self):
        def entry(kind, **fields):
            return dict(timestamp=STAMP, event=kind, actor="Reviewer", stage="REVIEW", **fields)

        events = [
            entry("stage started", trigger="advance"), entry("reserved", allowance_cents=3),
            entry("handoff", sender="QA", document="QA_REPORT", characters=120, text="private-fixture"),
            entry("handoff", sender="Human", document="private-fixture", characters=120),
            entry("handoff", sender="private-fixture", document="PRD", characters=2),
            entry("failed"), entry("stage ended", tokens=100, windows=2),
            entry("stage started", trigger="private-fixture"), entry("stage error"),
        ]
        view = dashboard.project_state(dict(events=events, status="paused", timeout=123))
        self.assertNotIn("private-fixture", json.dumps(view))
        first, retry = view["executions"]
        self.assertEqual(first["inputs"], 1)
        self.assertEqual(first["tokens"], 100)
        self.assertEqual(first["allowance"], 3)
        self.assertEqual(first["outcome"], "failed")
        self.assertEqual(retry["outcome"], "stage error")
        self.assertEqual(retry["ended"], STAMP)
        self.assertIsNone(retry["trigger"])
        self.assertEqual(view["timeout"], 123)
        self.assertFalse(view["guided"])
        self.assertTrue(dashboard.project_state(dict(events=[], status="waiting", guided="build"))["guided"])

    def test_policy_summary_is_role_specific_and_omits_scope_values(self):
        config = {"version": 2, "layers": {"agent": [
            {"actor": "Developer", "effect": "allow", "capability": "edit", "paths": ["private-fixture/*"]},
            {"actor": "QA", "effect": "allow", "capability": "test", "argv": ["private-fixture"]},
            {"actor": "*", "effect": "allow", "capability": "handoff"},
        ]}}
        view = dashboard.project_state(dict(status="paused", events=[], policy=config, test=["private-fixture"],
                                            revoked_permissions=[dict(actor="QA", capability="handoff")]))
        roles = {row["actor"]: row for row in view["permissions"]}
        self.assertEqual(roles["QA"]["grants"], ["test"])
        self.assertIn("handoff", roles["QA"]["denied"])
        self.assertIn("edit", roles["Developer"]["conditional"])
        self.assertNotIn("private-fixture", json.dumps(view))

    def test_file_summary_checks_every_layer_before_reporting_conditional(self):
        grant = dict(actor="Developer", capability="edit", effect="allow", paths=["private-fixture/*"])
        system = dict(actor="*", capability="edit", effect="allow")
        for rules, expected in [
            ([dict(system, effect="deny")], "denied"),
            ([system, dict(system, effect="deny")], "denied"),
            ([], "denied"),
            ([dict(system, actor="QA")], "denied"),
            ([dict(system, expires="2000-01-01T00:00:00Z")], "denied"),
            ([dict(system, provider="other")], "denied"),
            ([system], "conditional"),
        ]:
            for layers in (dict(agent=[grant], system=rules), dict(system=rules, agent=[grant])):
                with self.subTest(rules=rules, first=next(iter(layers))):
                    state = dict(policy=dict(version=2, layers=layers), status="paused", events=[])
                    view = dashboard.project_state(state)
                    row = next(role for role in view["permissions"] if role["actor"] == "Developer")
                    self.assertIn("edit", row[expected])
                    self.assertNotIn("private-fixture", json.dumps(view))
                    reason = dashboard.policy.effective(state, "Developer", "edit", path="private-fixture/a.py")
                    self.assertEqual(reason is None, expected == "conditional")
