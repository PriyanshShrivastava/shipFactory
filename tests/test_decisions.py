import json
import os
import unittest
from unittest.mock import patch

from factory import decisions as d


class Decisions(unittest.TestCase):
    def test_local(self):
        with patch.dict(os.environ, SHIPFACTORY_JEV="0"), patch.object(d.JevDecisionEngine, "choose") as call:
            state = {}
            self.assertEqual(d.decide(state, "context", "csv", {"a": "docs", "b": "export csv"}), "b")
            call.assert_not_called()
            self.assertEqual(state["decisions"][0]["cost_cents"], 0)

    def test_fallback_and_threshold(self):
        options = {"a": "export", "b": "save"}
        with patch.dict(os.environ, SHIPFACTORY_JEV="1", TYPESAFE_API_KEY="private-fixture",
                        SHIPFACTORY_THRESHOLD_SKILL="0.95"):
            for answer in (TimeoutError("private-fixture"), None, ("bad", 1), ("b", 0.9), ("b", 0.96)):
                with patch.object(d.JevDecisionEngine, "choose", side_effect=[answer]):
                    state = {}
                    actual = d.decide(state, "skill", "export", options)
                    self.assertEqual(actual, "b" if answer == ("b", 0.96) else "a")
                    self.assertNotIn("private-fixture", json.dumps(state))

    def test_advice_cannot_grant_approval(self):
        state = dict(task="permissions", provider="local", model="base", gate="prd")
        with patch.dict(os.environ, SHIPFACTORY_JEV="0"):
            d.route(state, "BRD", "ba", "example")
        self.assertEqual(state["gate"], "prd")
        self.assertEqual(len(state["decisions"]), 5)


class LiveRouting(unittest.TestCase):
    def test_dispatch_uses_selected_model_and_exports_trace(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from factory import engine, live

        with TemporaryDirectory() as temp, patch.dict(os.environ, SHIPFACTORY_JEV="0",
                                                       SHIPFACTORY_LIGHT_MODEL="economy"):
            folder = Path(temp).resolve()
            state = dict(id="example", issue=12, branch="feat/12-example", source=None, github=None,
                         provider="local", model="primary", task="documentation", test=["true"],
                         timeout=5, step_cost=1, spent=0, budget=50, events=[], artifacts={},
                         next="INTAKE", fixes=0, status="running", gate=None)
            engine.save(folder, state)
            with patch.object(live.providers, "generate", return_value="scope") as generate:
                engine.execute(folder, "run")
                self.assertEqual(generate.call_args.kwargs["model"], "economy")
                self.assertIn("Review focus:", generate.call_args.args[1])
                state = engine.execute(folder, "approve", "prd")
                self.assertEqual(generate.call_args.kwargs["model"], "primary")
            self.assertEqual(state["gate"], "architecture")
            trace = json.loads((folder / "DECISIONS.md").read_text().split("```json\n")[1].split("```")[0])
            self.assertEqual(trace, state["decisions"])
            self.assertTrue(any(d["kind"] == "model" and d["stage"] == "BRD" for d in trace))
