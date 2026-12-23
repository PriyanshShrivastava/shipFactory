import unittest
from factory.guardrails import checks, report


class Guardrails(unittest.TestCase):
    def test_all_controls_report_evidence(self):
        state = {"fixes": 1, "branch": "feat/12-run-abc", "artifacts": {"TEST-1.md": "Exit 0\npassed"}}
        good = checks(state, "public change", ["a.py"], True)
        self.assertTrue(all(status for status, _ in good.values()))
        state["fixes"] = 2
        bad = checks(state, "password=example-value", [".env"], False)
        self.assertTrue(all(not status for status, _ in bad.values()))
        evidence = report(bad)
        self.assertEqual(evidence.count("FAIL"), 4)
        self.assertNotIn("example-value", evidence)
