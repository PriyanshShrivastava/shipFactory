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
