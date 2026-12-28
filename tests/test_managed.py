from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from factory import policy, agent_sets


class Managed(unittest.TestCase):
    def test_ceiling_and_conflicts(self):
        rule = dict(actor="Developer", capability="edit", effect="allow")
        config = dict(version=2, layers=dict(run=[rule]), actor_cents={"Developer": 9})
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "policy.json"
            path.write_text(json.dumps(dict(version=2, layers=dict(system=[dict(rule, paths=["src/*"])]),
                                            actor_cents={"Developer": 2})))
            with patch.dict(os.environ, {"SHIPFACTORY_SYSTEM_POLICY": str(path)}, clear=True):
                result = policy.with_managed_layers(config, {"Developer"})
                self.assertEqual(result["actor_cents"]["Developer"], 2)
                self.assertTrue(policy.effective({"policy": result}, "Developer", "edit", path="other"))
                self.assertIsNone(policy.effective({"policy": result}, "Developer", "edit", path="src/a"))
                for invalid in (None, result):
                    with self.assertRaises(ValueError):
                        policy.with_managed_layers(invalid, {"Developer"})

    def test_no_duplicate_fail_fast_and_kill(self):
        run = Mock()
        log = StringIO()
        with patch.dict(os.environ, {"PRIVATE_TOKEN": "fixture"}, clear=True), redirect_stdout(log):
            run.return_value.returncode = 0
            self.assertEqual(agent_sets.execute(["security", "security"], 10, run=run), 0)
            run.assert_called_once()
            self.assertNotIn("PRIVATE_TOKEN", run.call_args.kwargs["env"])
            run.return_value.returncode = 1
            self.assertEqual(agent_sets.execute(["review", "qa"], 10, run=run), 1)
            os.environ["SHIPFACTORY_KILL_SWITCH"] = "1"
            self.assertEqual(agent_sets.execute(["qa"], 10, run=run), 1)
            self.assertEqual(run.call_count, 2)
        self.assertEqual([json.loads(x)["outcome"] for x in log.getvalue().splitlines()],
                         ["started", "passed", "started", "escalate", "denied"])
