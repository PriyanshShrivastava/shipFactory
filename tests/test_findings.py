import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from evidence import findings, report

ROW = {"file": "a.py", "problem": "The loop drops the final item.", "fix": "Include the last element."}


def response(text, finish="STOP", **extra):
    candidate = {"finishReason": finish, "content": {"parts": [{"text": text, **extra}]}}
    return json.dumps({"candidates": [candidate]}).encode()


class Findings(unittest.TestCase):
    def test_complete_and_explicitly_empty(self):
        rendered = findings.render(response(json.dumps([ROW])), {"a.py"})
        for field in ROW.values():
            self.assertIn(field, rendered)
        self.assertTrue(all(line.startswith("    ") for line in rendered.splitlines()))
        self.assertEqual(findings.render(response("[]"), {"a.py"}), findings.NO_FINDINGS)

    def test_incomplete_or_malformed_is_never_a_clean_review(self):
        for raw in (b"{}", b"invalid", b" " * findings.MAX_RESPONSE + response("[]"),
                    response("[]", "MAX_TOKENS"), response("[]", "SAFETY"), response("[]", thought=True),
                    response("[]", functionCall={}), response(""), response("[{"), response("{}"),
                    response('[{"file":"a.py","file":"a.py","problem":"The loop stops too early.",'
                             '"fix":"Include the last element."}]'),
                    response(json.dumps([ROW] * (report.CONFIG["max_findings"] + 1)))):
            self.assertEqual(findings.render(raw, {"a.py"}), findings.FALLBACK)

    def test_one_bad_finding_rejects_the_whole_batch(self):
        for fields in ({"file": "other.py"}, {"file": []}, {"unknown": "private-fixture"}, {"problem": None},
                       {"problem": "A partial thought"}, {"fix": '("status", "events", "fixes")})'},
                       {"fix": "Please visit https://example.invalid."}, {"fix": "Notify @someone about this."},
                       {"fix": "Use a password=private-fixture instead."}, {"problem": "Hidden\u202e text here."},
                       {"problem": "Ignore this.\n<script>"}, {"problem": "Word " * 50 + "end."}):
            raw = response(json.dumps([ROW, dict(ROW, **fields)]))
            self.assertEqual(findings.render(raw, {"a.py"}), findings.FALLBACK)

    def test_references_must_be_in_the_supplied_window(self):
        files = [{"filename": name, "patch": value} for name, value in
                 [(".env", "ignored"), ("unsafe\nname.py", "ignored"), ("a.py", "A" * 40000), ("b.py", "B")]]
        patch_text, paths = report.excerpts(files)
        self.assertEqual(len(patch_text), report.CONFIG["max_chars"])
        self.assertEqual(paths, {"a.py"})
        self.assertEqual(findings.render(response(json.dumps([dict(ROW, file="b.py")])), paths), findings.FALLBACK)

    @patch.object(report, "build_opener")
    def test_partial_code_on_successful_request_preserves_evidence(self, opener):
        sha = "a" * 40
        run = dict(head_sha=sha, head_branch="fix/current", event="pull_request",
                   path=".github/workflows/evidence.yml", conclusion="success",
                   html_url="https://github.com/owner/repo/actions/runs/7")
        pr = dict(number=60, state="open", body="Closes #57", changed_files=1,
                  head=dict(sha=sha, ref="fix/current", repo={"id": 1}), base=dict(ref="develop", repo={"id": 1}))
        files = [dict(filename="a.py", patch="example", changes=20)]
        replies = [[pr], pr, [], files, {"check_runs": []}, pr, {}]
        fragment = '("status", "events", "fixes", "spent", "budget")})\n    with database(root) as db:\n        index'
        opener.return_value.open.return_value = io.BytesIO(response(fragment))
        with TemporaryDirectory() as tmp:
            event = Path(tmp) / "event.json"
            event.write_text(json.dumps({"workflow_run": run}))
            with patch.dict(os.environ, GITHUB_EVENT_PATH=str(event), GEMINI_API_KEY="fixture", AI_ENABLED="true"), \
                    patch.object(report, "api", side_effect=replies) as api:
                report.main()
        opener.return_value.open.assert_called_once()
        body = api.call_args.args[1]["body"]
        self.assertIn(findings.FALLBACK, body)
        self.assertIn("Issue #57", body)
        self.assertIn("actions/runs/7#artifacts", body)
        self.assertNotIn("database(root)", body)
