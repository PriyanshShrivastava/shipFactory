import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from factory import engine, policy


class Governance(unittest.TestCase):
    def test_denied_stage_logs_and_never_dispatches(self):
        with TemporaryDirectory() as tmp:
            state = dict(next="DEVELOPMENT", provider="local", step_cost=2, spent=0, budget=50,
                         events=[], policy={"allowed": ["inference"], "actor_cents": {}})
            with patch.object(engine.live, "respond") as respond:
                engine.advance(Path(tmp), state)
            respond.assert_not_called()
            self.assertEqual(state["status"], "paused")
            self.assertEqual(state["spent"], 0)
            self.assertIn("edit", state["events"][-1]["event"])

    def test_role_budget_and_kill_switch(self):
        run = {"provider": "local", "events": [{"actor": "QA", "allowance_cents": 4}],
               "policy": {"allowed": ["test", "inference"], "actor_cents": {"QA": 5}}}
        self.assertEqual(policy.authorize(run, "QA", "QA_REPORT", 2), "actor allowance exceeded")
        self.assertIsNone(policy.authorize(run, "QA", "QA_REPORT", 1))
        with patch.dict("os.environ", SHIPFACTORY_KILL_SWITCH="1"):
            self.assertEqual(policy.authorize(run, "Coordinator", "publish", 0), "kill switch")
