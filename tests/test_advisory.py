import json
import os
import subprocess
import unittest
from unittest.mock import patch

from evidence import report


@patch.dict(os.environ, GITHUB_REPOSITORY="owner/repo")
class AdvisoryAPI(unittest.TestCase):
    @patch("evidence.report.subprocess.run")
    def test_http_frames_and_comment_stdin(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, b'HTTP/2.0 200 OK\r\nX: test\r\n\r\n[{}]')
        self.assertEqual(report.api("commits/abc/pulls"), [{}])
        self.assertIn("GET", run.call_args.args[0])
        run.return_value = subprocess.CompletedProcess([], 0, b'HTTP/1.1 201 Created\n\n{"id":3}')
        payload = {"body": "private-fixture"}
        self.assertEqual(report.api("issues/3/comments", payload), {"id": 3})
        self.assertIn("POST", run.call_args.args[0])
        self.assertNotIn(payload["body"], str(run.call_args.args))
        self.assertEqual(json.loads(run.call_args.kwargs["input"]), payload)

    @patch("evidence.report.subprocess.run")
    def test_safe_failure_diagnostics(self, run):
        for path, payload, verb, label in (
            ("commits/abc/pulls", None, "GET", "find pull request"),
            ("pulls/3", None, "GET", "read pull request"),
            ("issues/3/comments?per_page=100", None, "GET", "list comments"),
            ("pulls/3/files?per_page=100", None, "GET", "list changed files"),
            ("commits/abc/check-runs", None, "GET", "read checks"),
            ("issues/3/comments", {}, "POST", "create evidence comment"),
            ("issues/comments/4", {}, "PATCH", "update evidence comment"),
        ):
            run.return_value = subprocess.CompletedProcess([], 1, b"HTTP/2.0 403 private-fixture\n\nprivate-fixture",
                                                           b"private-fixture")
            with self.assertRaises(SystemExit) as error:
                report.api(path, payload, verb)
            self.assertEqual(str(error.exception), f"GitHub API failed to {label} (HTTP 403).")

    @patch("evidence.report.subprocess.run")
    def test_transport_failures_keep_response_private(self, run):
        for output, message in [(b"private-fixture", "no HTTP response"),
                                (b"HTTP/2.0 200 OK\n\nprivate-fixture", "invalid JSON")]:
            run.return_value = subprocess.CompletedProcess([], 0, output)
            with self.assertRaises(SystemExit) as error:
                report.api("pulls/3")
            self.assertIn(message, str(error.exception))
            self.assertNotIn("private-fixture", str(error.exception))
        run.side_effect = subprocess.TimeoutExpired("private-fixture", 45)
        with self.assertRaisesRegex(SystemExit, "read pull request .*timeout"):
            report.api("pulls/3")
