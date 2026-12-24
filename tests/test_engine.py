import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from factory import engine


CLI = Path(__file__).resolve().parents[1] / "shipfactory"


class OfflineRun(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)

    def cli(self, *args, code=0, stdin=""):
        result = subprocess.run(
            [sys.executable, CLI, *args], cwd=self.root, input=stdin, text=True,
            capture_output=True, timeout=30, env={"PATH": os.environ["PATH"]},
        )
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return result.stdout

    def start(self, *args, **kwargs):
        output = self.cli("run", "--issue", "42", *args, **kwargs)
        self.folder = next((self.root / ".factory/runs").iterdir())
        self.run_id = self.folder.name
        return output

    def read(self):
        return json.loads((self.folder / "state.json").read_text())

    def test_restart_and_approvals(self):
        self.start("--step")
        self.assertIn("paused", self.cli("status", self.run_id))
        self.cli("resume", self.run_id)
        self.cli("pause", self.run_id)
        self.cli("approve", self.run_id, "prd", code=2)
        self.cli("resume", self.run_id)
        self.cli("approve", self.run_id, "deploy", code=2)
        for gate in ("prd", "architecture", "merge", "deploy"):
            self.assertEqual(self.read()["gate"], gate)
            self.cli("resume", self.run_id)
            self.assertEqual(self.read()["gate"], gate)
            self.cli("approve", self.run_id, gate)
            self.cli("approve", self.run_id, gate, code=2)
        state = self.read()
        self.assertEqual(state["status"], "complete")
        self.assertEqual([e["stage"] for e in state["events"] if e["event"] == "passed"], list(engine.STAGES))
        self.assertEqual(sum(e["event"] == "approved" for e in state["events"]), 4)
        for name in ("STATUS.md", "COST_REPORT.md", "events.jsonl", "implementation.patch", "QA_REPORT.md"):
            self.assertTrue((self.folder / name).read_text())
        self.assertFalse((self.root / ".git").exists())

    def test_repair(self):
        output = self.start("--interactive", "--fail-once", stdin="y\n" * 4)
        self.assertIn("complete", output)
        self.assertEqual(self.read()["fixes"], 1)
        self.assertIn("FAIL", (self.folder / "BUG-1.md").read_text())
        self.assertIn("PASS", (self.folder / "QA_REPORT.md").read_text())
        self.assertIn("FAIL", (self.folder / "attempt-1-QA_REPORT.md").read_text())

    def test_fix_limit(self):
        self.start("--interactive", "--fail-once", "--max-fixes", "0", stdin="y\ny\n", code=1)
        self.assertEqual(self.read()["status"], "fix_limit")
        self.assertFalse((self.folder / "PR_READY.md").exists())

    def test_budget(self):
        output = self.start("--interactive", "--budget-cents", "5", stdin="y\ny\n", code=1)
        for level in ("50%", "80%", "100%"):
            self.assertIn(level, output)
        self.assertEqual(self.read()["spent"], 5)
        self.assertEqual(self.read()["status"], "budget_stop")
        self.assertFalse((self.folder / "SPRINT.md").exists())

    def test_cancellation_and_checkpoint_recovery(self):
        self.start()
        (self.folder / "events.jsonl").unlink()
        self.cli("status", self.run_id)
        self.assertTrue((self.folder / "events.jsonl").exists())
        self.cli("cancel", self.run_id)
        self.cli("resume", self.run_id, code=2)
        self.assertEqual(self.read()["status"], "cancelled")
        self.cli("status", "../", code=2)

    def test_wrong_branch_and_lock(self):
        self.start()
        project = self.folder / "project"
        subprocess.run(["git", "switch", "-q", "develop"], check=True, cwd=project)
        self.cli("approve", self.run_id, "prd", code=2)
        self.assertFalse((self.folder / "DESIGN.md").exists())
        with engine.locked(self.folder):
            self.assertIn("Cancellation requested", self.cli("cancel", self.run_id))
        self.assertIn("cancelled", self.cli("status", self.run_id))
        self.cli("resume", self.run_id, code=2)

    def test_cancel_stops_active_local_provider_and_prevents_next_stage(self):
        ready = self.root / "provider-started"
        stub = self.root / "claude"
        stub.write_text(
            f"#!{sys.executable}\n"
            "from pathlib import Path\n"
            "import subprocess, sys, time\n"
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            f"Path({str(ready)!r}).touch()\n"
            "child.wait()\n"
        )
        stub.chmod(0o755)
        env = {"PATH": str(self.root) + os.pathsep + os.environ["PATH"]}
        with subprocess.Popen(
            [sys.executable, CLI, "run", "--idea", "Small fixture", "--issue", "42",
             "--test", "true", "--provider", "claude", "--timeout", "60"],
            cwd=self.root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        ) as worker:
            try:
                deadline = time.monotonic() + 8
                while not ready.exists() and time.monotonic() < deadline and worker.poll() is None:
                    time.sleep(0.05)
                self.assertTrue(ready.exists(), "The stub did not start")
                self.folder = next((self.root / ".factory/runs").iterdir())
                self.run_id = self.folder.name
                self.assertIn("Cancellation requested", self.cli("cancel", self.run_id))
                out, errors = worker.communicate(timeout=6)
                self.assertEqual(worker.returncode, 0, errors)
                self.assertIn("cancelled", out)
                state = self.read()
                self.assertEqual(state["status"], "cancelled")
                self.assertEqual(state["next"], "BRD")
                self.assertEqual(state["events"][-1]["event"], "cancelled")
                self.assertFalse((self.folder / "BRD.md").exists())
                self.cli("resume", self.run_id, code=2)
            finally:
                if worker.poll() is None:
                    worker.kill()
                    worker.wait()

    def test_redaction_before_checkpoint(self):
        self.start("--step")
        secret = "synthetic-value"
        with patch.dict(os.environ, TEST_API_KEY=secret), patch.object(
            engine.offline, "respond", return_value=(secret + " password=hidden", True)
        ):
            engine.execute(self.folder, "resume", step=True)
        for path in self.folder.iterdir():
            if path.is_file():
                self.assertNotIn(secret, path.read_text())
                self.assertNotIn("hidden", path.read_text())

    def test_append_only_audit_recovery_and_symlink_refusal(self):
        self.start("--step")
        log = self.folder / "events.jsonl"
        before = log.read_bytes()
        inode = log.stat().st_ino
        self.cli("resume", self.run_id)
        complete = log.read_bytes()
        self.assertEqual(inode, log.stat().st_ino)
        self.assertTrue(complete.startswith(before))
        self.assertGreater(len(complete), len(before))
        log.write_bytes(complete[:-4])
        self.cli("status", self.run_id)
        self.assertEqual(log.read_bytes(), complete)
        outside = self.root / "other"
        log.rename(outside)
        log.symlink_to(outside)
        self.cli("status", self.run_id, code=2)
        self.assertEqual(outside.read_bytes(), complete)
