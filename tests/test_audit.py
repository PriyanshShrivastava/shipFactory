import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.request import urlopen

from factory import audit, preferences, providers

CLI = Path(__file__).resolve().parents[1] / "shipfactory"


class Audit(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "projects"
        self.private = "private-fixture-string"
        env = patch.dict(os.environ, {"HOME": temp.name, "GEMINI_API_KEY": self.private}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.parser = argparse.ArgumentParser()
        audit.register(self.parser.add_subparsers())
        self.api = ["--provider", "gemini", "--model", "example", "--approve-spend"]
        self.backend = self.project("backend")

    def project(self, name):
        path = self.root / name
        (path / ".git").mkdir(parents=True)
        (path / "package.json").write_text(self.private)
        return path

    def args(self, *options):
        return self.parser.parse_args(["audit", str(self.root), *options])

    def scan(self, *options):
        args = self.args(*options)
        view = audit.initial(args)
        audit.scan(self.root, args, view, lambda: None)
        self.assertNotIn(self.private, json.dumps(view))
        return view

    def test_workspace_no_calls_and_no_writes(self):
        frontend = self.project("services/frontend")
        (frontend / ".github/workflows").mkdir(parents=True)
        for file in ("package-lock.json", ".github/dependabot.yml", "CODEOWNERS", "LICENSE", "SECURITY.md"):
            (frontend / file).write_text("sample")
        (frontend / ".github/workflows/ci.yml").write_text("permissions: {}")
        (frontend / ".gitignore").write_text(".env\n")
        linked = self.root / "worktrees/other"
        linked.mkdir(parents=True)
        (linked / ".git").write_text("gitdir: ignored")
        (self.root / "alias").symlink_to(frontend, target_is_directory=True)
        self.project("node_modules/excluded")
        before = list(self.root.rglob("*"))
        with patch.object(providers, "api_call") as call, patch("subprocess.run") as execute:
            view = self.scan()
            call.assert_not_called()
            execute.assert_not_called()
        self.assertEqual(before, list(self.root.rglob("*")))
        self.assertEqual(view["skipped"], {"git files": 1, "links": 1})
        back, front = view["repositories"]
        self.assertEqual([back["label"], front["label"]], ["Backend", "Frontend"])
        self.assertEqual(back["checks"][0]["status"], "Review")
        self.assertEqual({c["status"] for c in front["checks"]}, {"Observed"})
        self.assertEqual(view["reserved"], 0)

    def test_symlinks_hardlinks_and_large_inputs_are_skipped(self):
        source = self.home / "outside"
        source.write_text(self.private)
        (self.backend / ".github").symlink_to(self.home, target_is_directory=True)
        (self.backend / ".gitignore").hardlink_to(source)
        (self.backend / "LICENSE").symlink_to(source)
        view = self.scan()
        self.assertEqual(view["phase"], "Partial")
        items = {c["code"]: c["status"] for c in view["repositories"][0]["checks"]}
        for key in ["license", "environment", "workflow"]:
            self.assertEqual(items[key], "Skipped")
        (self.backend / ".gitignore").unlink()
        (self.backend / ".gitignore").write_bytes(b".env\n" + b"a" * 131072)
        self.assertEqual(self.scan()["repositories"][0]["checks"][2]["status"], "Skipped")

    @patch.object(providers, "build_opener")
    def test_gemini_one_call_sends_only_counts_and_validates_order(self, opener):
        preferences.save("gemini", "saved-model")
        order = ["dependencies", "environment", "ownership", "disclosure", "updates", "license"]
        data = {"choices": [{"message": {"content": json.dumps(order)}}],
                "usage": {"prompt_tokens": 88, "completion_tokens": 22}}
        call = opener.return_value.open
        call.return_value = io.BytesIO(json.dumps(data).encode())
        view = self.scan("--provider", "gemini", "--approve-spend")
        self.assertEqual(view["ranking"], order)
        self.assertEqual(view["usage"], {"input": 88, "output": 22})
        self.assertEqual(view["reserved"], 1)
        call.assert_called_once()
        request = call.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], "saved-model")
        self.assertEqual(payload["max_tokens"], 256)
        self.assertIn("generativelanguage.googleapis.com", request.full_url)
        for value in [self.private, "backend", "package.json", str(self.root)]:
            self.assertNotIn(value, str(payload))

    @patch.object(providers, "api_call")
    def test_invalid_ranking_error_and_no_retry(self, call):
        call.side_effect = [json.dumps([self.private]), TimeoutError(self.private)]
        for _ in range(2):
            view = self.scan(*self.api)
            self.assertEqual(view["advisory"], "Ranking unavailable")
            self.assertEqual(view["ranking"], [])
        self.assertEqual(call.call_count, 2)

    @patch.object(providers, "api_call")
    def test_budget_consent_and_layer_denial(self, call):
        self.assertEqual(self.scan(*self.api, "--budget-cents", "0")["reserved"], 0)
        with patch("sys.stdin.isatty", return_value=True), patch("builtins.input", return_value="n"):
            self.assertEqual(self.scan(*self.api[:-1])["advisory"], "Consent withheld")
        path = self.home / "policy.json"
        allow = [dict(actor="*", capability=c, effect="allow")
                 for c in ("read", "handoff", "inference", "network", "secret", "spend")]
        deny = [dict(actor="Reviewer", capability="network", effect="deny"),
                dict(actor="Auditor", capability="read", effect="deny", paths=["backend/package.json"])]
        path.write_text(json.dumps(dict(version=2, layers=dict(run=allow, organization=allow + deny))))
        view = self.scan(*self.api, "--policy", str(path))
        self.assertEqual(view["advisory"], "Denied by policy")
        self.assertEqual(view["repositories"][0]["checks"][0]["status"], "Skipped")
        self.assertEqual(view["phase"], "Partial")
        call.assert_not_called()

    def test_cli_private_exports_and_dashboard(self):
        project = self.project(self.private)
        (project / ".github/workflows").mkdir(parents=True)
        name = project / ".github/workflows" / (self.private + ".yaml")
        name.write_text("<script>alert(0)</script>\n" + self.private)
        proc = subprocess.Popen([sys.executable, CLI, "--audit", self.root, "--seconds", "2"],
                                cwd=self.home, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            url = proc.stdout.readline().split()[1]
            self.assertTrue(url.startswith("http://127.0.0.1:"))
            self.assertIn("Complete", proc.stdout.readline())
            with urlopen(url, timeout=2) as site:
                self.assertIn(b"Control coverage", site.read())
            with urlopen(url + "events", timeout=2) as stream:
                data = stream.readline()
                self.assertNotIn(self.private.encode(), data)
                self.assertEqual(len(json.loads(data.removeprefix(b"data: "))["repositories"]), 2)
            out, err = proc.communicate(timeout=6)
            self.assertEqual(proc.returncode, 0)
            self.assertNotIn(self.private, out + err)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
        folder, = (self.home / ".shipfactory").glob("audit-*")
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        for file in ("report.md", "report.html", "report.json", "activity.jsonl"):
            path = folder / file
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(self.private, path.read_text())
            self.assertNotIn("<script>", path.read_text())

    def test_zero_repos_and_explicit_single_checkout(self):
        args = self.args()
        view = audit.initial(args)
        audit.scan(self.backend, args, view, lambda: None)
        self.assertEqual(view["total"], 1)
        empty = self.home / "empty"
        empty.mkdir()
        result = subprocess.run([sys.executable, CLI, "audit", empty, "--no-dashboard"], cwd=self.home,
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 1)
        self.assertIn("No repositories", result.stdout)

    def test_workflow_declarations_and_links(self):
        workflows = self.backend / ".github/workflows"
        workflows.mkdir(parents=True)
        path = workflows / "ci.yml"
        path.write_text("# permissions: {}\njobs:\n  test:\n    permissions: {}\n")
        self.assertEqual(self.scan()["repositories"][0]["checks"][1]["status"], "Review")
        path.write_text("permissions:\n  contents: read\n")
        self.assertEqual(self.scan()["repositories"][0]["checks"][1]["status"], "Observed")
        path.unlink()
        path.symlink_to(self.backend / "package.json")
        self.assertEqual(self.scan()["repositories"][0]["checks"][1]["status"], "Skipped")

    @patch.object(providers, "build_opener")
    def test_excessive_provider_response_is_not_persisted(self, opener):
        opener.return_value.open.return_value = io.BytesIO(b"x" * 65537)
        view = self.scan(*self.api)
        self.assertEqual(view["advisory"], "Ranking unavailable")
        self.assertEqual(view["usage"], {})
        self.assertEqual(view["reserved"], 1)
        self.assertEqual(view["ranking"], [])

    def test_symlinked_export_parent_is_refused(self):
        (self.home / ".shipfactory").symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(OSError):
            audit.export(self.scan())
        self.assertEqual(list(self.root.glob("audit-*")), [])

    def test_catalog_drives_controls_and_records_skips(self):
        (self.backend / "LICENSE").symlink_to(self.home / "outside")
        view = self.scan("--skip-skill", "audit-license")
        checks = view["repositories"][0]["checks"]
        self.assertEqual({row["skill"] for row in checks}, set(audit.controls.skill_catalog()))
        self.assertEqual(view["phase"], "Complete")
        self.assertEqual(view["skipped"], {})
        self.assertEqual(checks[-1]["evidence"], "Disabled for this audit")
        self.assertIn("audit-license v1 · Skipped", json.dumps(view["events"], ensure_ascii=False))
        self.assertIn("audit-license v1 · 0 model tokens", audit.report(view))
        with self.assertRaises(ValueError):
            self.scan(*(flag for name in audit.controls.skill_catalog() for flag in ("--skip-skill", name)))

    def test_control_coverage_and_reinclusion(self):
        source = self.backend / ".gitignore"
        source.write_text(".env\n#" + self.private + "\n!/.env\n")
        view = self.scan("--skip-skill", "audit-ownership")
        repo = view["repositories"][0]
        row = next(result for result in repo["checks"] if result["code"] == "environment")
        self.assertEqual(row["status"], "Review")
        self.assertIn("line 3", row["evidence"])
        self.assertIn("R01/audit-ownership", view["coverage"]["unassessed"])
        self.assertLess(view["coverage"]["assessed"], view["coverage"]["controls"])
        self.assertIn(row["confidence"], audit.report(view))
        self.assertNotIn(self.private, audit.report(view))
        source.write_text("!.env\n/.env\n")
        self.assertEqual(self.scan()["repositories"][0]["checks"][2]["status"], "Observed")
