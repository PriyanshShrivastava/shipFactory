import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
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


class Publication(unittest.TestCase):
    def setUp(self):
        sha = "b" * 40
        self.pr = dict(number=63, state="open", body="Closes #62", changed_files=2,
                       head=dict(sha=sha, ref="fix/current", repo={"id": 1}),
                       base=dict(ref="develop", repo={"id": 1}))
        run = dict(head_sha=sha, head_branch="fix/current", event="pull_request",
                   path=".github/workflows/evidence.yml", conclusion="success",
                   html_url="https://github.com/owner/repo/actions/runs/7")
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "event.json"
        path.write_text(json.dumps({"workflow_run": run}))
        env = patch.dict(os.environ, GITHUB_EVENT_PATH=str(path), AI_ENABLED="true")
        env.start()
        self.addCleanup(env.stop)

    def test_first_comment_and_duplicate_delivery(self):
        responses = [[self.pr], self.pr, [], [], {"check_runs": []}, self.pr, {}]
        with patch.object(report, "api", side_effect=responses) as api, patch.object(
                report, "advice", return_value="Reviewed") as advice:
            report.main()
            advice.assert_called_once()
            post = api.call_args.args
            self.assertEqual(post[0], "issues/63/comments")
            self.assertIn("Issue #62", post[1]["body"])
            self.assertIn("Reviewed", post[1]["body"])
        comment = {"id": 12, "body": post[1]["body"], "user": {"login": "github-actions[bot]"}}
        with patch.object(report, "api", side_effect=[[self.pr], self.pr, [comment]]) as api, patch.object(
                report, "advice") as advice:
            report.main()
            advice.assert_not_called()
            self.assertEqual(api.call_count, 3)

    def test_fork_gets_summary_without_model_access(self):
        self.pr["head"]["repo"]["id"] = 2
        responses = [[self.pr], self.pr, [], [], {"check_runs": []}, self.pr, {}]
        with patch.object(report, "api", side_effect=responses) as api, patch.object(report, "advice") as advice:
            report.main()
            advice.assert_not_called()
            self.assertIn("Fork review skipped", api.call_args.args[1]["body"])

    def test_push_retarget_or_closure_during_review_cancels_publication(self):
        for latest in (dict(self.pr, state="closed"), dict(self.pr, head=dict(self.pr["head"], sha="c"*40)),
                       dict(self.pr, base=dict(self.pr["base"], ref="main"))):
            responses = [[self.pr], self.pr, [], [], {"check_runs": []}, latest]
            with patch.object(report, "api", side_effect=responses) as api, patch.object(report, "advice"):
                report.main()
                self.assertEqual(api.call_count, 6)
                self.assertEqual(api.call_args.args, ("pulls/63",))
