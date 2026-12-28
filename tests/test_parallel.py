from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from factory import parallel


class ParallelTests(unittest.TestCase):
    def test_runs_overlap_and_waiting_run_is_skipped(self):
        ids = ["1" * 12, "2" * 12, "3" * 12]
        barrier = Barrier(2)

        def execute(folder, command):
            if command == "status":
                status = "waiting" if folder.name == ids[2] else "paused"
            else:
                self.assertNotEqual(folder.name, ids[2])
                barrier.wait(timeout=3)
                status = "waiting"
            return {"id": folder.name, "status": status}

        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as output:
            root = Path(tmp)
            for run_id in ids:
                (root / run_id).mkdir()
            self.assertFalse(parallel.resume(root, ids, 2, execute))
            self.assertEqual(json.loads(output.getvalue()), dict.fromkeys(ids, "waiting"))

    def test_invalid_batches_start_no_workers(self):
        def execute(*args):
            self.fail("Unexpected worker")

        for ids, jobs in ((["../outside"], 1), (["a" * 12] * 2, 1), (["a" * 12], 99)):
            with self.assertRaises(ValueError):
                parallel.resume(Path("."), ids, jobs, execute)

    def test_supersede_is_scoped_and_repeatable(self):
        from unittest.mock import patch
        first, second = "1"*12, "2"*12
        base = dict(github="team/app", issue=1, base="develop", status="paused")
        one, two = dict(base, id=first), dict(base, id=second)
        with patch("factory.dashboard.checkpoint", side_effect={first: one, second: two}.__getitem__), \
                patch("factory.engine.request_cancel", return_value=None) as cancel:
            two["issue"] = 2
            with self.assertRaises(ValueError):
                parallel.supersede(first, second)
            cancel.assert_not_called()
            two["issue"] = 1
            self.assertEqual(parallel.supersede(first, second), "Cancellation requested")
            one["status"] = "cancelled"
            self.assertEqual(parallel.supersede(first, second), "Already cancelled")
            cancel.assert_called_once()

    def test_conflict_escalation_keeps_index(self):
        import subprocess
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(["git", "-c", "user.name=Test", "-c",
                                                "user.email=test@example.invalid", *args], cwd=root,
                                               text=True).strip()
            git("init", "-q", "-b", "base")
            for name in ["base", "one", "two"]:
                if name != "base":
                    git("switch", "-q", "-c", name, "base")
                (root / "sample").write_text(name)
                git("add", "sample")
                git("commit", "-q", "-m", name)
            one, two, base = [git("rev-parse", ref) for ref in ("one", "two", "base")]
            self.assertTrue(parallel.conflicts(root, one, two))
            self.assertFalse(parallel.conflicts(root, base, one))
            self.assertEqual(git("status", "--porcelain"), "")
            self.assertEqual(git("rev-parse", "HEAD"), two)
