import io
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from evidence import report
from evidence.common import CONFIG, clean


class Evidence(unittest.TestCase):
    def test_workflows(self):
        root = Path(".github/workflows")
        trusted = (root / "advisory.yml").read_text()
        capture = (root / "evidence.yml").read_text()
        self.assertIn("ref: ${{ github.sha }}", trusted)
        self.assertNotIn("download-artifact", trusted)
        permissions = trusted.split("permissions:\n", 1)[1].split("concurrency:", 1)[0]
        self.assertEqual(set(permissions.splitlines()), {"  contents: read", "  checks: read", "  pull-requests: write"})
        self.assertIn("github.event.workflow_run.head_repository.id == github.event.repository.id", trusted)
        self.assertNotIn("pull_request_target", trusted)
        self.assertNotIn("secrets.", capture)
        self.assertIn("pr-evidence/*.png", capture)
        self.assertIn("pr-evidence/*.txt", capture)
        self.assertIn("retention-days: 7", capture)
        self.assertIn("README.md", CONFIG["pages"])
        self.assertGreater(CONFIG["max_chars"], 0)
        self.assertLessEqual(CONFIG["max_output_tokens"], 800)
        if shutil.which("ruby"):
            subprocess.run(["ruby", "-ryaml", "-e", "ARGV.each { |f| YAML.load_file(f) }",
                            str(root / "advisory.yml"), str(root / "evidence.yml")], check=True)

    def test_public_text(self):
        self.assertNotIn("example-value", clean("password=example-value"))
        self.assertNotIn("user:pass", clean("https://user:pass@example.invalid/"))
        files = [{"filename": ".env", "patch": "sensitive"}, {"filename": "a.py", "patch": "public"}]
        self.assertEqual(report.excerpts(files), ("a.py\npublic", {"a.py"}))
        self.assertIn("GEMINI_API_KEY", report.advice([], ""))

    @patch.object(report, "build_opener")
    def test_single_capped_request(self, opener):
        response = {"candidates": [{"content": {"parts": [{"text": "@example password=example-value"}]}}]}
        opener.return_value.open.return_value = io.BytesIO(json.dumps(response).encode())
        findings = report.advice([{"filename": "a.py", "patch": "A" * 40000, "changes": 20}], "fixture")
        self.assertEqual(findings, report.findings.FALLBACK)
        self.assertNotIn("@example", findings)
        self.assertNotIn("example-value", findings)
        call = opener.return_value.open
        call.assert_called_once()
        payload = json.loads(call.call_args.args[0].data)
        options = payload["generationConfig"]
        self.assertEqual(options["responseMimeType"], "application/json")
        self.assertEqual(options["responseJsonSchema"]["maxItems"], CONFIG["max_findings"])
        self.assertEqual(options["maxOutputTokens"], CONFIG["max_output_tokens"])
        self.assertLess(len(call.call_args.args[0].data), CONFIG["max_chars"] + 1000)

    def test_refresh_reuses_comment_without_second_model_call(self):
        import os
        from tempfile import TemporaryDirectory

        sha = "a" * 40
        pr = {"number": 5, "state": "open", "changed_files": 1, "body": "Closes #4",
              "head": {"sha": sha, "ref": "feat/run", "repo": {"id": 1}},
              "base": {"ref": "develop", "repo": {"id": 1}}}
        comment = {"id": 11, "body": "<!-- shipfactory-evidence -->\nOld",
                   "user": {"login": "github-actions[bot]"}}
        run = {"head_sha": sha, "head_branch": "feat/run", "event": "pull_request",
               "path": ".github/workflows/evidence.yml", "conclusion": "success",
               "html_url": "https://github.com/owner/repo/actions/runs/5"}
        with TemporaryDirectory() as temp:
            path = Path(temp) / "event.json"
            path.write_text(json.dumps({"workflow_run": run}))
            with patch.dict(os.environ, GITHUB_EVENT_PATH=str(path)), patch.object(
                report, "api", side_effect=[
                    [{key: value for key, value in pr.items() if key != "changed_files"}],
                    pr, [comment], [], {"check_runs": []}, pr, {},
                ]
            ) as api, patch.object(report, "advice") as advice:
                report.main()
                advice.assert_not_called()
                self.assertEqual(api.call_args_list[1].args, ("pulls/5",))
                self.assertIn("1 files", api.call_args.args[1]["body"])
                self.assertEqual(api.call_args.args[0], "issues/comments/11")
                self.assertEqual(api.call_args.kwargs["method"], "PATCH")
                self.assertIn("actions/runs/5#artifacts", api.call_args.args[1]["body"])
