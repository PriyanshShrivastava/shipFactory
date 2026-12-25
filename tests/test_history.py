from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import unittest

CLI = Path(__file__).resolve().parents[1] / "shipfactory"


class History(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.index = self.root / ".factory/history/runs.sqlite3"

    def cli(self, *args, code=0):
        result = subprocess.run([CLI, *args], text=True, cwd=self.root, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def rows(self, *args):
        return json.loads(self.cli("history", "--json", *args))

    def test_filters_across_restarts_and_rebuild(self):
        self.assertEqual(self.rows(), [])
        rid = self.cli("run", "--fail-once").split()[1]
        self.cli("approve", rid, "prd")
        self.cli("approve", rid, "architecture")
        self.assertEqual(self.index.stat().st_mode & 0o777, 0o600)
        rows = self.rows("--status", "waiting", "--actor", "QA", "--tool", "tests", "--outcome", "failure")
        self.assertEqual([(r["run_id"], r["fixes"]) for r in rows], [(rid, 1)])
        self.assertEqual(self.rows("--actor", "Developer", "--outcome", "failure"), [])
        self.assertEqual(self.rows("--run-id", rid, "--rebuild"), rows)
        self.assertEqual(self.rows("--rebuild"), rows)
        self.cli("history", "--limit", "101", code=2)
        self.cli("history", "--run-id", "../", code=2)

    def test_save_uses_run_workspace_even_when_called_from_elsewhere(self):
        from factory import history

        folder = self.root / ".factory/runs/abcdef123456"
        folder.mkdir(parents=True)
        history.record(folder, dict(status="waiting", events=[]))
        self.assertTrue(self.index.is_file())
        self.assertEqual(self.rows()[0]["run_id"], folder.name)

    def test_private_metadata_concurrent_writers_and_bad_cache(self):
        with ThreadPoolExecutor(2) as pool:
            ids = list(pool.map(lambda _: self.cli("run").split()[1], range(2)))
        self.assertEqual({r["run_id"] for r in self.rows()}, set(ids))
        self.assertEqual(len(self.rows("--limit", "1")), 1)
        folder = self.root / ".factory/runs" / ids[0]
        checkpoint = folder / "state.json"
        state = json.loads(checkpoint.read_text())
        state["task"] = state["events"][0]["output"] = "private-fixture"
        checkpoint.write_text(json.dumps(state))
        self.rows("--rebuild")
        self.assertNotIn(b"private-fixture", self.index.read_bytes())
        db = sqlite3.connect(self.index)
        db.execute("UPDATE runs SET status='private-fixture'")
        db.commit()
        db.close()
        self.assertEqual(self.rows(), [])
        checkpoint.unlink()
        self.assertEqual(len(self.rows("--rebuild")), 1)

    def test_unsafe_paths_do_not_stop_dispatch_or_write_through_links(self):
        self.index.parent.mkdir(mode=0o700, parents=True)
        target = self.root / "untouched"
        target.write_text("private-fixture")
        self.index.symlink_to(target)
        self.assertIn("waiting", self.cli("run"))
        self.cli("history", code=2)
        self.index.unlink()
        self.index.parent.rmdir()
        self.index.parent.symlink_to(self.root)
        self.cli("history", code=2)
        self.assertEqual(target.read_text(), "private-fixture")
