from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from factory import dashboard, dashboard_actions, engine, preview, stage_view


class StageReview(unittest.TestCase):
    def setUp(self):
        self.state = dict(id="abcdef123456", gate="prd", next="DESIGN", status="waiting", events=[],
                          artifacts={"PRD.md": "Private example"}, budget=20, spent=0, fixes=0,
                          brainstorm=True, guided="build")
        pool = ThreadPoolExecutor(1)
        self.addCleanup(pool.shutdown)
        self.controls = dashboard_actions.Controls(self.state["id"], lambda _: dashboard.project_state(self.state),
                                                   pool, lambda _: self.state)
        self.request = dict(action="read", stage="PRD", session="a" * 64, version=0)

    def pair(self, answer="f1e2d3"):
        with patch.object(dashboard_actions.secrets, "token_hex", return_value="f1e2d3"), \
                patch.object(dashboard_actions, "confirm", return_value=answer):
            self.assertEqual(self.controls.review(dict(action="pair", session=self.request["session"])),
                             {"code": "f1e2d3"})
            self.controls.pending.result()

    def test_private_pairing_and_lock(self):
        self.assertIsNone(self.controls.review(self.request))
        self.pair("")
        self.assertIsNone(self.controls.review(self.request))
        self.pair()
        self.assertIsNone(self.controls.review(dict(self.request, session="b" * 64)))
        self.assertIsNone(self.controls.review(dict(self.request, stage="../config")))
        self.assertEqual(self.controls.review(self.request)["document"]["text"], "Private example")
        snapshot = dashboard.project_state(self.state)
        self.controls.describe(snapshot)
        for value in ("Private example", self.request["session"], "f1e2d3"):
            self.assertNotIn(value, json.dumps(snapshot))
        self.controls.review(dict(self.request, action="lock"))
        self.assertIsNone(self.controls.review(self.request))

    def test_revision_is_versioned_and_terminal_cannot_approve_old_document(self):
        self.pair()
        request = dict(self.request, action="revise", revision="Updated scope", confirmed=True, gate="prd")
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "cwd", return_value=Path(tmp)):
            folder = Path(tmp) / ".factory" / "runs" / self.state["id"]
            folder.mkdir(parents=True)
            engine.save(folder, self.state)
            self.assertTrue(self.controls.review(request)["submitted"])
            self.assertIn("recorded", self.controls.pending.result())
            self.state = json.loads((folder / "state.json").read_text())
            self.assertEqual(self.state["artifacts"]["PRD.md"].strip(), "Updated scope")
            self.assertEqual([e["event"] for e in self.state["events"]], ["dashboard confirmation", "revised"])
            self.assertIsNone(self.controls.review(request))
            with self.assertRaisesRegex(ValueError, "Run changed"):
                engine.execute(folder, "approve", "prd", expected_version=0)

    def test_invalid_decisions(self):
        self.pair()
        request = dict(self.request, action="approve", confirmed=True, gate="prd")
        self.assertIsNone(self.controls.review(dict(request, version=False)))
        self.assertIsNone(self.controls.review(dict(request, stage="BRD")))
        self.assertIsNone(self.controls.review(dict(request, command="test")))
        for changes in [dict(confirmed=False), dict(gate="architecture"), dict(action="cancel"),
                        dict(action="answer", revision="a " * 551), dict(action="revise", revision=" "),
                        dict(action="reject", revision="password=fixture"), dict(suite="node")]:
            with self.assertRaises(ValueError):
                self.controls.review(dict(request, **changes))
        for gate in ("test", "merge", "publish", "deploy"):
            self.assertRaises(ValueError, stage_view.validate_decision, dict(self.state, gate=gate),
                              dict(request, gate=gate))
        view = dict(self.state, gate="sprint")
        for suite in ("python", "node"):
            self.assertEqual(stage_view.validate_decision(view, dict(request, gate="sprint", suite=suite)),
                             (None, stage_view.TESTS[suite]))
        with self.assertRaises((ValueError, KeyError)):
            stage_view.validate_decision(view, dict(request, gate="sprint", suite="custom shell"))

    def test_document_boundaries(self):
        artifacts = self.state["artifacts"]
        artifacts.update({"implementation.patch": "raw changes", "TEST-0.md": "raw logs",
                          "QA_REPORT.md": "raw logs\nSafe narrative", "PRD.md": "password=fixture\n" +
                          "https://example.invalid/private\n" + "-----BEGIN " + "PRIVATE KEY-----\nfixture"})
        self.assertNotIn("raw", stage_view.document(self.state, "DEVELOPMENT")["text"])
        self.assertEqual(stage_view.document(self.state, "QA_REPORT")["text"], "Safe narrative")
        doc = stage_view.document(self.state, "PRD")
        self.assertTrue(doc["limited"])
        self.assertNotIn("fixture", doc["text"])
        self.assertNotIn("private", doc["text"])
        artifacts["PRD.md"] = "a word " * 500
        self.assertIn("excerpt", stage_view.document(self.state, "PRD"))
        artifacts["PRD.md"] *= 10
        doc = stage_view.document(self.state, "PRD")
        self.assertTrue(doc["limited"])
        self.assertLessEqual(len(doc["text"]), stage_view.MAX_DOCUMENT)

    def test_private_endpoint_boundaries(self):
        self.pair()
        with preview.serve({}, 0, snapshot=lambda: b"{}", submit=self.controls.submit,
                           review=self.controls.review) as server:
            origin = f"http://127.0.0.1:{server.server_port}"
            data = json.dumps(self.request).encode()
            for source, body, expected in [("https://example.invalid", data, 403), (origin, b"x" * 8193, 413),
                                           (origin, b"{}", 409), (origin, data, 200)]:
                worker = threading.Thread(target=server.handle_request)
                worker.start()
                request = Request(origin + "/review", data=body, headers={
                    "Origin": source, "X-ShipFactory": "dashboard", "Content-Type": "application/json"})
                try:
                    response = urlopen(request, timeout=3)
                except HTTPError as error:
                    response = error
                with response:
                    self.assertEqual(response.status, expected)
                    if expected == 200:
                        self.assertEqual(response.headers["Cache-Control"], "no-store")
                        self.assertIn(b"Private example", response.read())
                    else:
                        self.assertNotIn(b"Private example", response.read())
                worker.join(3)

    def test_paired_pull_url_is_pinned_and_private(self):
        self.pair()
        self.controls.preview_port = 8080
        self.state.update(github="team/project", pr_url="https://github.com/team/project/pull/2")
        self.state["artifacts"]["PR_READY.md"] = "Approved"
        read = dict(self.request, stage="PR_READY")
        self.assertEqual(self.controls.review(read)["previewPort"], 8080)
        self.assertEqual(self.controls.review(read)["pull"], self.state["pr_url"])
        self.assertNotIn("team/project", json.dumps(dashboard.project_state(self.state)))
        self.state.update(pr_url="https://github.com/team/other/pull/2")
        self.assertNotIn("pull", self.controls.review(read))

    def test_hold_restore_and_permanent_denial(self):
        rule = dict(actor="Developer", capability="edit")
        self.state.update(policy=dict(version=2, layers=dict(run=[dict(rule, effect="allow", paths=["src/*"])])))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            engine.save(folder, self.state)
            def apply(action, version):
                return engine.execute(folder, action, dashboard=True, expected_version=version, **rule)
            state = apply("hold", 0)
            self.assertEqual(dashboard.policy.effective(state, **rule, path="src/main.py"), "permission held")
            self.assertEqual(dashboard.project_state(state)["events"][-1]["event"], "permission held")
            state = apply("restore", 2)
            self.assertIsNone(dashboard.policy.effective(state, **rule, path="src/main.py"))
            self.assertTrue(dashboard.policy.effective(state, **rule, path="other.py"))
            apply("hold", 4)
            apply("revoke", 6)
            with self.assertRaisesRegex(ValueError, "prevents restoration"):
                apply("restore", 8)

    def test_retry_one_step_without_replaying_tests(self):
        self.state.update(status="paused", gate=None)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for stage in ["QA_REPORT", "INTAKE", "DESIGN"]:
                self.state["next"] = stage
                engine.save(folder, self.state)
                view = dashboard.project_state(self.state)
                if stage != "DESIGN":
                    self.assertNotIn("retry", dashboard_actions.allowed(view))
                    with self.assertRaises(ValueError):
                        engine.execute(folder, "retry", dashboard=True, expected_version=0)
                    continue
                self.assertIn("retry", dashboard_actions.allowed(view))
                with patch.object(engine, "advance") as advance:
                    result = engine.execute(folder, "retry", dashboard=True, expected_version=0)
                    advance.assert_called_once()
                    self.assertEqual(result["status"], "paused")
                    self.assertEqual(dashboard.project_state(result)["executions"][0]["trigger"], "retry")

    def test_active_interrupt_is_bound_to_the_reserved_attempt(self):
        from factory import cancellation
        self.pair()
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "cwd", return_value=Path(tmp)):
            folder = Path(tmp) / ".factory" / "runs" / self.state["id"]
            folder.mkdir(parents=True)
            self.state.update(provider="local", task="Plan", step_cost=2, status="paused", gate=None,
                              next="DESIGN", brainstorm=False)
            engine.save(folder, self.state)
            def provider(*args):
                self.state = json.loads((folder / "state.json").read_text())
                version = len(self.state["events"])
                request = dict(self.request, action="interrupt", stage="DESIGN", confirmed=True, version=version)
                self.assertIsNone(self.controls.review(dict(request, version=version-1)))
                self.assertIsNone(self.controls.review(dict(request, confirmed=False)))
                self.assertIsNone(self.controls.review(dict(request, stage="BRD")))
                self.assertTrue(self.controls.review(request)["requested"])
                cancellation.check()
                self.fail("The next stage must not start")
            with patch.object(engine.live, "respond", side_effect=provider):
                result = engine.execute(folder, "resume")
            self.assertEqual((result["next"], result["status"], result["spent"]), ("DESIGN", "paused", 2))
            self.assertEqual(dashboard.project_state(result)["executions"][-1]["outcome"], "stage interrupted")
            self.assertFalse(list(folder.glob(".pause-*")))

    def test_historical_page_is_projected_and_versioned(self):
        self.pair()
        for _ in range(1200):
            engine.event(self.state, "passed", "QA", "QA_REPORT")
        self.state["events"][123]["private"] = "private-fixture"
        self.state["events"][199].update(event="stage started", trigger="advance")
        self.state["events"][200].update(event="reserved", allowance_cents=3)
        self.state["events"][202].update(event="stage ended", tokens=15)
        self.state["events"][203].update(event="stage started", trigger="advance")
        data = dict(self.request, action="earlier", before=200, version=1200)
        page = self.controls.review(data)
        self.assertEqual(len(page["events"]), 200)
        self.assertEqual(page["before"], 0)
        attempt, = page["executions"]
        self.assertEqual((attempt["outcome"], attempt["allowance"], attempt["tokens"]), ("passed", 3, 15))
        self.assertEqual(attempt["ended"], self.state["events"][202]["timestamp"])
        self.assertEqual(len(dashboard.project_state(self.state)["executions"]), 1)
        self.assertNotIn("private-fixture", json.dumps(page))
        self.assertIsNone(self.controls.review(dict(data, before=-1)))
        self.assertIsNone(self.controls.review(dict(data, version=1199)))
