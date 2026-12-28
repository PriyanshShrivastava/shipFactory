import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from factory import ship


class ReleaseRunner(unittest.TestCase):
    def test_rollback_and_incident_evidence(self):
        for failing, expected in (
            ("test", ["test"]), ("deploy", ["test", "deploy", "rollback"]),
            ("smoke", ["test", "deploy", "smoke", "rollback"]),
        ):
            with self.subTest(failing=failing), TemporaryDirectory() as tmp:
                plan = {key: [key] for key in ship.STEPS}
                path = Path(tmp) / "evidence.jsonl"
                calls = []

                def execute(argv, **kwargs):
                    calls.append(argv[0])
                    return subprocess.CompletedProcess(argv, int(argv[0] == failing))

                self.assertEqual(ship.run(plan, path, "a" * 40, 1, execute), 1)
                self.assertEqual(calls, expected)
                events = [json.loads(line) for line in path.read_text().splitlines()]
                self.assertEqual(events[-1]["step"], "release" if failing == "test" else "incident")
                with self.assertRaises(FileExistsError):
                    ship.run(plan, path, "a" * 40, 1, execute)

    def test_successful_smoke_does_not_rollback(self):
        with TemporaryDirectory() as tmp:
            plan = {step: [step] for step in ship.STEPS}
            path = Path(tmp) / "release"
            called = []
            def execute(argv, **kwargs):
                called.append(argv[0])
                return subprocess.CompletedProcess(argv, 0)
            self.assertEqual(ship.run(plan, path, "a" * 40, 1, execute), 0)
            self.assertEqual(called, ["test", "deploy", "smoke"])

    def test_merge_gate_and_real_smoke_failure(self):
        import os
        import sys
        from unittest.mock import patch
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo = root / "app"
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(["git", "-c", "user.name=Test", "-c",
                    "user.email=test@example.invalid", *args], cwd=repo, text=True).strip()
            git("init", "-q", "-b", "main")
            git("commit", "-q", "--allow-empty", "-m", "Base")
            git("switch", "-q", "-c", "develop")
            git("commit", "-q", "--allow-empty", "-m", "Release")
            git("update-ref", "refs/remotes/origin/develop", "HEAD")
            git("switch", "-q", "main")
            git("merge", "-q", "--no-ff", "develop", "-m", "Promotion")
            revision = git("rev-parse", "HEAD")
            git("update-ref", "refs/remotes/origin/main", "HEAD")
            plan = {k: [sys.executable, "-c", "print('private fixture')"] for k in ship.STEPS}
            plan["smoke"] = [sys.executable, "-c", "raise SystemExit(3)"]
            previous = Path.cwd()
            try:
                os.chdir(repo)
                self.assertEqual(ship.release(plan, root / "result", revision, 10), 1)
                report = (root / "result.md").read_text()
                self.assertIn("Smoke verification", report)
                self.assertIn("Rollback returned success", report)
                self.assertNotIn("private fixture", report)
                git("update-ref", "refs/remotes/origin/main", "HEAD^1")
                with patch.object(ship, "run") as run, self.assertRaises(ValueError):
                    ship.release(plan, root / "bad", revision, 10)
                run.assert_not_called()
            finally:
                os.chdir(previous)

    def test_success_notes_and_failed_rollback(self):
        events = [dict(step=stage, result=0) for stage in ("test", "deploy", "smoke")]
        self.assertIn("Recording outline", ship.narrative(events, "b"*40))
        events.append(dict(step="rollback", result=None))
        self.assertIn("Escalate", ship.narrative(events, "b"*40))
