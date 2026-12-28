from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from factory import dashboard, dashboard_actions, dashboard_launch, engine, preview, stage_view


class AgentDocuments(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = dict(id="abcdef123456", gate="prd", next="DESIGN", status="waiting", events=[],
                          artifacts={"PRD.md": "Private scope"}, budget=20, spent=0, fixes=0,
                          brainstorm=True, guided="build")
        pool = ThreadPoolExecutor(1)
        self.addCleanup(pool.shutdown)
        self.controls = dashboard_actions.Controls(
            self.state["id"], lambda _: dashboard.project_state(self.state), pool, lambda _: self.state,
            writable=False, manual=False)
        self.launch = dashboard_launch.Launch(self.controls)

    def test_one_use_launch_and_read_only_server(self):
        files = {"/index.html": b"<head></head>"}
        with preview.serve(files, 0, snapshot=lambda: b"{}", review=self.controls.review,
                           launch=self.launch) as server:
            origin = f"http://127.0.0.1:{server.server_port}"
            with patch.object(dashboard_launch, "open_tab") as opened:
                self.launch.open(self.root, server.server_port)
                opened.assert_called_once_with(self.launch.path.as_uri())
            self.assertEqual(self.launch.path.stat().st_mode & 0o777, 0o600)
            body = b"launch=" + self.launch.challenge.encode()

            def call(route, payload, source, code):
                worker = threading.Thread(target=server.handle_request)
                worker.start()
                try:
                    headers = {"Origin": source, "X-ShipFactory": "dashboard"}
                    if isinstance(payload, dict):
                        headers["Content-Type"] = "application/json"
                        payload = json.dumps(payload).encode()
                    try:
                        response = urlopen(Request(origin + route, data=payload, headers=headers), timeout=3)
                    except HTTPError as error:
                        response = error
                    with response:
                        self.assertEqual(response.status, code)
                        return response.read()
                finally:
                    worker.join(3)

            call("/open", body, "https://example.invalid", 403)
            call("/open", b"launch=" + b"z"*64, "null", 403)
            page = call("/open", body, "null", 200)
            self.assertFalse(self.launch.path.exists())
            session = self.controls.session
            self.assertIn(session.encode(), page)
            self.assertNotIn(body, page)
            call("/open", body, "null", 403)
            self.assertNotIn(session.encode(), call("/", None, origin, 200))
            data = dict(action="read", stage="PRD", version=0, session=session)
            self.assertIn(b"Private scope", call("/review", data, origin, 200))
            call("/action", {"action": "cancel"}, origin, 501)
            for action in ("approve", "revise", "answer", "reject", "interrupt", "pair"):
                call("/review", dict(data, action=action, confirmed=True, gate="prd"), origin, 409)
            call("/review", dict(action="lock", session=session), origin, 200)
            call("/review", data, origin, 409)

    def test_desktop_launcher_does_not_inherit_provider_credentials(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fixture-only"}), patch.object(
                dashboard_launch.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertTrue(dashboard_launch.open_tab("file:///example.html"))
            self.assertNotIn("GEMINI_API_KEY", run.call_args.kwargs["env"])
            self.assertNotIn("fixture-only", repr(run.call_args.args))

    def test_expired_launch_is_rejected(self):
        with patch.object(dashboard_launch, "open_tab"):
            self.launch.open(self.root, 12345)
        self.launch.deadline = 0
        self.assertIsNone(self.launch.exchange(b"launch=" + self.launch.challenge.encode()))
        self.assertIsNone(self.controls.session)

    def test_missing_key_preserves_gate_and_budget(self):
        self.controls.writable = True
        self.controls.session = "b"*64
        self.state["provider"] = "gemini"
        data = dict(action="read", stage="PRD", version=0, session=self.controls.session)
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.controls.review(data)["requiredVariable"], "GEMINI_API_KEY")
            for action in ("approve", "reject"):
                self.assertIsNone(self.controls.review(dict(data, action=action, confirmed=True, gate="prd")))
            self.assertFalse(self.controls.submit(dict(action="approve", version=0)))
            self.assertFalse(self.controls.submit(dict(action="cancel", version=0)))
            self.assertIsNone(self.controls.review(dict(action="pair", session=self.controls.session)))
        self.assertIsNone(self.controls.pending)
        self.assertEqual((self.state["gate"], self.state["spent"]), ("prd", 0))

    def test_editions_and_masking_across_pages(self):
        self.controls.session = "a"*64
        self.state["artifacts"].update({"revision-3-PRD.md": "Prior scope",
            "TEST_PLAN.md": "Test plan", "QA_REPORT.md": "private logs",
            "revision-3-other.md": "hidden",
            "PRD.md": "x " * 11998 + "password=fixture" + "\n" + "end " * 500})
        data = dict(action="read", stage="PRD", session=self.controls.session, version=0)
        reply = self.controls.review(data)
        self.assertEqual(reply["editions"], ["Latest", "Revision 3"])
        self.assertEqual(reply["stages"], ["PRD", "TEST_PLAN", "QA_REPORT"])
        self.assertEqual(reply["document"]["pages"], 2)
        for page in range(2):
            self.assertNotIn("fixture", json.dumps(self.controls.review(dict(data, page=page))))
        self.assertEqual(self.controls.review(dict(data, edition=1))["document"]["text"], "Prior scope")
        self.assertNotIn("private logs", stage_view.document(self.state, "QA_REPORT")["text"])
        for edition in [-1, True, 2, "../"]:
            self.assertIsNone(self.controls.review(dict(data, edition=edition)))
        self.assertIsNone(self.controls.review(dict(data, action="approve", edition=1)))

    def test_stale_terminal_does_not_repeat_browser_approval(self):
        self.state.update(status="paused", gate=None, spent=5)
        engine.event(self.state, "approved", "Human", "prd")
        engine.event(self.state, "stage error", "Designer", "DESIGN")
        engine.save(self.root, self.state)
        before = (self.root / "state.json").read_bytes()
        with self.assertRaisesRegex(engine.CheckpointChanged, "already approved.*paused.*DESIGN"):
            engine.execute(self.root, "approve", "prd", expected_version=0)
        self.assertEqual(before, (self.root / "state.json").read_bytes())
