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
