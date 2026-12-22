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
