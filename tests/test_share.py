import unittest
from factory.share import card


class Share(unittest.TestCase):
    def test_live_card_excludes_untrusted_fields(self):
        event = dict(stage="QA_REPORT", event="passed", actor="private", timestamp="2026-01-01T00:00:00Z")
        state = dict(provider="private", task="private", github="private", pr_url="private",
                     events=[event, dict(event, stage="private")], artifacts={"private": "private"}, status="complete")
        output = card(state)
        self.assertNotIn("private", output)
        self.assertIn("Test command and QA passed", output)

    def test_partial_card(self):
        output = card(dict(events=[], status="waiting"))
        self.assertIn("Tests: Pending", output)
        self.assertIn("Built_with", output)
