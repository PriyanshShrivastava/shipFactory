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


class LiveContext(unittest.TestCase):
    def test_provider_receives_only_ranked_windows_and_metrics_survive_restart(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from factory import engine, live

        with TemporaryDirectory() as temp:
            folder = Path(temp).resolve()
            state = dict(id="example", issue=12, branch="feat/12-example", source=None, github=None,
                         provider="local", model="primary", task="invoice export", test=["true"],
                         timeout=5, step_cost=1, spent=0, budget=50, events=[], artifacts={},
                         next="INTAKE", fixes=0, status="running", gate=None)
            engine.save(folder, state)
            with patch.object(live.providers, "generate", return_value="scope") as generate:
                engine.execute(folder, "run")
                project = folder / "project"
                (project / "invoice.py").write_text("omitted prefix\n" + "line\n" * 499 + "invoice export")
                (project / "other.txt").write_text("unrelated sentinel")
                (project / ".env").write_text("invoice hidden sentinel")
                live.command(project, "git", "add", "invoice.py", "other.txt", ".env")
                engine.execute(folder, "approve", "prd")
                prompt = generate.call_args.args[1]
            self.assertIn("invoice.py", prompt)
            for excluded in ("omitted prefix", "unrelated sentinel", "hidden sentinel"):
                self.assertNotIn(excluded, prompt)
            state = engine.execute(folder, "status")
            row = state["usage"][-1]
            self.assertEqual(row["stage"], "ARCHITECTURE")
            self.assertEqual(row["windows"], 1)
            self.assertLessEqual(row["context_chars"], context.LIMITS["ARCHITECTURE"])
            self.assertGreater(row["input_tokens_estimate"], 0)
            self.assertIn("context chars", (folder / "USAGE.md").read_text())
