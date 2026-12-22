import json
import unittest
from factory import context
from benchmarks.context import benchmark


class ContextTests(unittest.TestCase):
    def test_ranking_and_privacy(self):
        state = dict(task="invoice export", artifacts={}, fixes=0)
        files = [(name, "invoice password=private-example") for name in
                 [".env", "build/invoice.py", "secrets.yml", "report.py"]]
        files.extend([("unrelated", "noise"), ("invoice.py", "line\n" * 500 + "export invoice")])
        result = context.pack(state, "DEVELOPMENT", files)
        entries = json.loads(result)["files"]
        self.assertEqual([entry["path"] for entry in entries], ["invoice.py", "report.py"])
        self.assertGreater(entries[0]["lines"][0], 450)
        self.assertNotIn("private-example", result)

    def test_limits_and_usage(self):
        state = dict(task="invoice", artifacts={}, fixes=0, spent=4, model="demo")
        files = [(f"invoice{i}", "data " * 1000) for i in range(100)]
        for stage, limit in context.LIMITS.items():
            self.assertLessEqual(len(context.pack(state, stage, files)), limit)
        context.record(state, "DESIGN", "private input")
        self.assertIn("Reserved 4", state["artifacts"]["USAGE.md"])
        self.assertNotIn("private input", str(state))

    def test_benchmark(self):
        rows = list(benchmark())
        self.assertEqual(len(rows), 6)
        for row in rows:
            self.assertEqual(row["retrieval_tests_passed"], row["retrieval_tests"])
