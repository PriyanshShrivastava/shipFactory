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

    def test_preview_checks_and_limited_exception(self):
        from factory.guardrails import preview_check
        from unittest.mock import Mock
        read = Mock(return_value="<title>Checkout</title><main>Pay</main>")
        state = dict(tree="a"*40, fixes=0)
        self.assertTrue(preview_check(state, ["a.py"], read)[0])
        read.assert_not_called()
        pages = ["public/index.html"]
        self.assertTrue(preview_check(state, pages, read)[0])
        read.return_value = "<html>private fixture</html>"
        result, reason = preview_check(state, pages, read)
        self.assertFalse(result)
        self.assertNotIn("fixture", reason)
        state["preview_exception"] = [state["tree"], 0]
        self.assertTrue(preview_check(state, pages, read)[0])
        read.return_value = None
        self.assertFalse(preview_check(state, pages, read)[0])
        state["fixes"] = 1
        read.return_value = "<body>"
        self.assertFalse(preview_check(state, pages, read)[0])
