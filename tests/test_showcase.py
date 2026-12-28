from unittest import TestCase
from unittest.mock import patch

from benchmarks import showcase


class Showcase(TestCase):
    @patch("factory.decisions.JevDecisionEngine.request", side_effect=AssertionError("unexpected provider"))
    def test_all_scenarios_stay_offline(self, provider):
        rows = list(showcase.sample())
        self.assertEqual(len(rows), 6)
        for task in ("bugfix", "feature", "refactor"):
            group = [row for row in rows if row["task"] == task]
            self.assertEqual([row["mode"] for row in group], ["baseline", "ranked"])
            self.assertTrue(all(row["assertion_passed"] and row["context_tokens_estimate"] > 0 for row in group))
        provider.assert_not_called()

    def test_recording_contains_only_fixture_milestones(self):
        header, *frames = showcase.recording()
        self.assertEqual(header["version"], 2)
        self.assertEqual(len(frames), 6)
        self.assertIn("one repair", frames[-1][2])
        self.assertFalse(any("/" in frame[2] for frame in frames))
