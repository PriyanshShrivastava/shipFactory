import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factory import otlp

CLI = Path(__file__).resolve().parents[1] / "shipfactory"


def signals(files):
    return (json.loads(files["traces"])["resourceSpans"][0]["scopeSpans"][0]["spans"],
            json.loads(files["logs"])["resourceLogs"][0]["scopeLogs"][0]["logRecords"],
            json.loads(files["metrics"])["resourceMetrics"][0]["scopeMetrics"][0]["metrics"])


class LocalTelemetry(unittest.TestCase):
    def test_offline_restart_and_repair(self):
        with TemporaryDirectory() as tmp:
            def run(*args):
                subprocess.run([CLI, *args], cwd=tmp, check=True, capture_output=True,
                               env={"PATH": os.environ["PATH"], "OTEL_EXPORTER_OTLP_ENDPOINT": "private-fixture"})

            run("run", "--fail-once")
            folder, = (Path(tmp) / ".factory/runs").iterdir()

            def read():
                return {name: (folder / (name + ".otlp.jsonl")).read_text() for name in ("traces", "logs", "metrics")}

            first = signals(read())[0]
            run("approve", folder.name, "prd")
            run("approve", folder.name, "architecture")
            files = read()
            spans, logs, metrics = signals(files)
            self.assertEqual(first[0]["traceId"], spans[0]["traceId"])
            self.assertEqual(first[1]["spanId"], spans[1]["spanId"])
            self.assertRegex(spans[0]["traceId"], "^[0-9a-f]{32}$")
            ids = {s["spanId"] for s in spans}
            self.assertEqual(len(ids), len(spans))
            self.assertTrue(all(s["parentSpanId"] in ids for s in spans[1:]))
            self.assertTrue(all(row["spanId"] in ids for row in logs))
            self.assertTrue(all(int(s["startTimeUnixNano"]) <= int(s["endTimeUnixNano"]) for s in spans))
            tests = [s for s in spans if s["name"] == "tool.tests"]
            self.assertEqual([s["status"]["code"] for s in tests], [2, 1])
            self.assertNotEqual(tests[0]["parentSpanId"], tests[1]["parentSpanId"])
            self.assertIn("shipfactory.repairs", [m["name"] for m in metrics])
            for path in folder.glob("*.otlp.jsonl"):
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            run("status", folder.name)
            self.assertEqual(files, read())

    def test_allowlist_cap_and_no_network(self):
        marker = "private-fixture"
        entry = dict(event="passed", timestamp="2026-01-01T00:00:00Z", stage="PRD",
                     actor="Product Manager", model=marker, output=marker)
        state = dict(status="paused", events=[entry]*1000 + [dict(entry, event=marker)], task=marker)
        with patch("socket.socket", side_effect=AssertionError), patch.dict(os.environ, OTEL_RESOURCE_ATTRIBUTES=marker):
            files = otlp.documents("a"*12, state)
        self.assertNotIn(marker, str(files))
        self.assertEqual(len(signals(files)[1]), 999)
        self.assertIn("events_omitted", files["logs"])
        self.assertEqual(signals(otlp.documents("a"*12, dict(status="running", events=[]))), ([], [], []))
