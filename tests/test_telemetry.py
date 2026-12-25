import json
import unittest

from factory import cancellation, dashboard, policy, telemetry


class Measurements(unittest.TestCase):
    def test_records_metadata_only_in_scope_and_preserves_exceptions(self):
        events = []
        marker = "private-fixture"

        def stop(error):
            raise error

        with telemetry.observe(events, "Developer", "DEVELOPMENT"):
            self.assertEqual(telemetry.measure("provider", str, marker), marker)
            for error in [cancellation.Cancelled, policy.Denied, ValueError]:
                with self.assertRaises(error):
                    telemetry.measure("edit", stop, error(marker))
            with self.assertRaises(ValueError):
                telemetry.measure(marker, str, marker)
        telemetry.measure("checkout", str, marker)
        self.assertEqual([e["outcome"] for e in events], ["success", "cancelled", "denied", "error"])
        self.assertNotIn(marker, json.dumps(events))
        self.assertTrue(all(e["duration_ms"] >= 0 for e in events))
        self.assertTrue(all(e["actor"] == "Developer" for e in events))

    def test_dashboard_rejects_untrusted_tool_fields(self):
        marker = "private-fixture"
        entry = dict(timestamp="2026-01-01T00:00:00Z", event="tool finished", actor="QA", stage="QA_REPORT",
                     tool="tests", outcome="failure", duration_ms=42, output=marker)
        events = [entry, dict(entry, tool=marker), dict(entry, actor=marker), dict(entry, outcome=marker)]
        events.extend(dict(entry, duration_ms=value) for value in (-1, True, 1.1, 2**31, marker))
        view = dashboard.project_state(dict(status="paused", events=events))
        self.assertNotIn(marker, json.dumps(view))
        self.assertEqual(len(view["events"]), 1)
        self.assertEqual(view["events"][0]["duration_ms"], 42)
