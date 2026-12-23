import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pr_policy", ROOT / "scripts/pr-policy.py")
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


class PlanningTests(unittest.TestCase):
    def cli(self, *args):
        return subprocess.run(
            [sys.executable, ROOT / "shipfactory", *args],
            cwd=ROOT.parent,
            text=True,
            capture_output=True,
        )

    def test_demo(self):
        result = self.cli("demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Plan approval pending", result.stdout)
        self.assertIn("Evidence to attach", result.stdout)

    def test_plan_from_text(self):
        result = self.cli("plan", "--brief", "CSV export\n# heading")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("    CSV export\n    # heading", result.stdout)
        self.assertIn("## Implementation and verification", result.stdout)

    def test_plan_from_utf8_file(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "brief.md"
            path.write_text("Export résumé", encoding="utf-8")
            result = self.cli("plan", "--brief-file", str(path))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Export résumé", result.stdout)

    def test_empty_brief(self):
        result = self.cli("plan", "--brief", "   ")
        self.assertEqual(result.returncode, 2)
        self.assertIn("the brief must contain text", result.stderr)

    def test_plugin_package(self):
        catalog = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text(encoding="utf-8"))
        entry = catalog["plugins"][0]
        package = ROOT / entry["source"]["path"]
        for host in (".codex-plugin", ".claude-plugin"):
            manifest = json.loads((package / host / "plugin.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["name"], entry["name"])
            skills = package / manifest.get("skills", "skills")
            self.assertTrue((skills / "plan/SKILL.md").is_file())
            self.assertTrue((skills / "plan/delivery-plan.md").is_file())


class PullRequestPolicyTests(unittest.TestCase):
    def test_explicit_issue_link(self):
        self.assertEqual(policy.linked_issue("## Linked issue\r\n\r\nFixes #45\r\n## Summary"), 45)
        self.assertEqual(policy.linked_issue("<!-- intro -->\n## Linked issue\nRefs #17"), 17)

    def test_rejects_placeholders_and_incidental_references(self):
        for body in (
            None,
            "## Linked issue\nCloses #",
            "## Linked issue\n#17",
            "## Linked issue\n<!-- Closes #17 -->\n## Summary",
            "## Summary\nCloses #17",
            "## Linked issue\nCloses other/repo#17",
            "## Linked issue\nCloses #17 and #18",
        ):
            with self.subTest(body=body):
                self.assertIsNone(policy.linked_issue(body))

    description = (
        "\n\n## Problem and expected outcome\n\nExports should report a useful error.\n\n"
        "## Changes and scope\n\nValidate the destination before writing.\n\n"
        "## Verification\n\nRan the export tests.\n\n"
        "## Risks and rollout\n\nRevert the commit to restore the earlier behavior.\n\n"
        "## Reviewer notes\n\nStart with the invalid-path test."
    )

    def test_description_rejects_template_markers_empty_and_fenced_headings(self):
        template = (ROOT / ".github/pull_request_template.md").read_text(encoding="utf-8")
        for body in (
            template,
            self.description.replace("Ran the export tests.", "TBD"),
            self.description.replace("Ran the export tests.", "- [x]"),
            self.description + "\n## Verification\nDuplicate.",
            "```md\n" + self.description + "\n```",
        ):
            with self.subTest(body=body), self.assertRaisesRegex(SystemExit, "Verification"):
                policy.check_description(body)
        policy.check_description(self.description)

    def test_owner_must_still_describe_the_change(self):
        self.pr.update(user={"login": "Owner"}, body=None)
        with self.assertRaisesRegex(SystemExit, "PR template"):
            self.check()

    def setUp(self):
        self.pr = {
            "number": 18, "title": "Export data", "body": "## Linked issue\nRefs #17" + self.description,
            "user": {"login": "contributor"}, "head": {"ref": "feat/export", "sha": "new"},
        }
        self.review = {"user": {"login": "owner"}, "state": "APPROVED", "commit_id": "new"}

    def check(self, issue=None, reviews=None):
        with patch.object(policy, "github", side_effect=[issue, reviews]):
            policy.check_policy("owner/repo", self.pr, "owner")

    def test_owner_is_exempt_from_issue_and_review(self):
        self.pr.update(user={"login": "Owner"}, body=self.description)
        for branch in ("feat/export", "refact/save", "docs/22-help", "bugFix/save", "fix/save"):
            self.pr["head"]["ref"] = branch
            self.check()
        self.pr["head"]["ref"] = "main"
        with self.assertRaisesRegex(SystemExit, "branch"):
            self.check()

    def test_branch_and_pr_text_apply_to_every_owner_pr(self):
        self.pr.update(number=2, user={"login": "PriyanshShrivastava"})
        for branch in ("codex/shipfactory-starter", "claude/starter", "feat/123-codex-docs", "fix/claude"):
            self.pr["head"]["ref"] = branch
            with self.assertRaisesRegex(SystemExit, "branch"):
                policy.check_policy("PriyanshShrivastava/shipFactory", self.pr, "PriyanshShrivastava")
        self.pr["head"]["ref"] = "feat/1-shipfactory-starter"
        for field, value in (("title", "Codex"), ("body", "Made by CLAUDE")):
            with patch.dict(self.pr, {field: value}), self.assertRaisesRegex(SystemExit, "assistant names"):
                policy.check_policy("PriyanshShrivastava/shipFactory", self.pr, "PriyanshShrivastava")

    def test_contributor_needs_prior_open_issue(self):
        for issue in ({"pull_request": {}}, {"state": "closed"}):
            with self.assertRaisesRegex(SystemExit, "open issue"):
                self.check(issue)
        self.pr["body"] = "## Linked issue\nRefs #19" + self.description
        with self.assertRaisesRegex(SystemExit, "open issue"):
            self.check({"state": "open"})

    def test_latest_owner_approval_required(self):
        self.check({"state": "open"}, [self.review])
        for reviews in ([], [dict(self.review, commit_id="old")],
                        [dict(self.review, user={"login": "someone"})],
                        [self.review, dict(self.review, state="DISMISSED")]):
            with self.assertRaisesRegex(SystemExit, "approve"):
                self.check({"state": "open"}, reviews)


class ReviewTests(unittest.TestCase):
    def test_review_launches_with_target_and_propagates_failure(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "example project"
            target.mkdir()
            for agent, restriction in (("codex", "read-only"), ("claude", "Read,Glob,Grep")):
                stub = Path(directory) / agent
                stub.write_text('#!/bin/sh\npwd\nfor arg do echo "$arg"; done\ncat\nexit 7\n')
                stub.chmod(0o755)
                result = subprocess.run(
                    [sys.executable, ROOT / "shipfactory", "review", target, "--agent", agent],
                    env={**os.environ, "PATH": directory + os.pathsep + os.environ["PATH"]},
                    text=True, capture_output=True,
                )
                self.assertEqual(result.returncode, 7, result.stderr)
                self.assertIn(str(target.resolve()), result.stdout)
                self.assertIn(restriction, result.stdout)
                self.assertIn("ShipFactory repository reviewer", result.stdout)
