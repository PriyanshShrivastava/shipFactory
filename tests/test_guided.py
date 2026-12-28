import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


CLI = Path(__file__).resolve().parents[1] / "shipfactory"


class GuidedIntake(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        stub = self.root / "codex"
        stub.write_text(f"#!{sys.executable}\n" + r'''
import json, sys
if sys.argv[1] == "login":
    print("ChatGPT")
else:
    prompt = sys.stdin.read()
    if "Stage DEVELOPMENT," in prompt:
        assert "unittest" in prompt
        print(json.dumps({"files": {
            "invoice.py": "def subtotal(price, count):\n    return price * count\n",
            "tests/test_total.py": "import unittest\nfrom invoice import subtotal\nclass TestTotal(unittest.TestCase):\n    def test_sum(self): self.assertEqual(subtotal(9, 3), 27)\n"
        }}))
    elif "Stage QA_REPORT," in prompt or "Stage REVIEW," in prompt:
        print('{"passed":true,"report":"verified"}')
    elif "Develop the supplied idea directly" in prompt:
        print("Specific product")
    elif "Suggest three distinct options" in prompt:
        print("Three options")
    else:
        print("Stage result")
''')
        stub.chmod(0o700)

    def cli(self, *args, answers):
        result = subprocess.run([sys.executable, CLI, *args], cwd=self.root,
                                env={"HOME": str(self.root), "PATH": str(self.root) + os.pathsep + os.environ["PATH"]},
                                text=True, input=answers, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_offline_intake_and_declined_live_work(self):
        self.assertIn("Project brief", self.cli(answers="idea\nExpense tracker\nplan\n"))
        self.cli("--idea", "Expense tracker", answers="build\nn\n")
        self.cli("--review", ".", answers="n\n")
        self.assertFalse((self.root / ".factory").exists())

    def test_brainstorm_stops_before_product(self):
        output = self.cli("--idea", answers="Tool for tutors\nbrainstorm\ny\n\n")
        self.assertIn("Three options", output)
        self.assertIn("dashboard", output)
        self.assertNotIn("Review prd", output)

    def test_guided_build_resumes_and_requires_test_approval(self):
        output = self.cli("--idea", "Calculator", answers="build\ny\n" + "approve\n" * 5 + "python\nn\n")
        self.assertIn("Specific product", output)
        folder, = (self.root / ".factory/runs").iterdir()
        state = json.loads((folder / "state.json").read_text())
        self.assertEqual(state["gate"], "test")
        self.assertNotIn("QA_REPORT.md", state["artifacts"])
        self.cli(answers=f"continue\n{folder.name}\ny\nn\n")
        state = json.loads((folder / "state.json").read_text())
        self.assertEqual(state["gate"], "merge")
        self.assertIn("Exit 0", state["artifacts"]["QA_REPORT.md"])
        self.assertNotIn("Closes", state["artifacts"]["PR_READY.md"])

    def test_explicit_local_settings_apply_before_provider_dispatch(self):
        source = self.root / "rules.json"
        grants = [dict(actor="Coordinator", capability=cap, effect="allow") for cap in ["checkout", "branch"]]
        source.write_text(json.dumps(dict(version=2, layers=dict(run=grants))))
        output = self.cli("--idea", "Calculator", answers="settings\nlocal\nexample\n25\n2\n45\nrules.json\nbuild\ny\n")
        self.assertIn("Policy paused BRD", output)
        folder, = (self.root / ".factory/runs").iterdir()
        state = json.loads((folder / "state.json").read_text())
        self.assertEqual((state["provider"], state["model"]), ("local", "example"))
        self.assertEqual((state["budget"], state["step_cost"], state["timeout"]), (25, 2, 45))
        self.assertEqual(state["spent"], 0)
        source.unlink()
        self.assertIn("Policy paused BRD", self.cli("resume", folder.name, answers=""))

    def test_settings_do_not_implicitly_approve_spend(self):
        self.cli("--idea", "Calculator", answers="settings\nlocal\nexample\n\n\n\n\nbrainstorm\nn\n")
        self.assertFalse((self.root / ".factory").exists())

    def test_guided_skill_options_survive_resume_without_pack(self):
        pack = self.root / "local.json"
        pack.write_bytes((CLI.parent / "examples/qa-skills.json").read_bytes())
        pin = "4ba5e8f95d7efbaf5132a28a3ed74e396d29a2bbe82730669b34578eeb79d62d"
        self.cli("--idea", "API example", "--skill-pack", str(pack), "--skill-sha256", pin,
                 "--skip-skill", "api-contract", answers="build\ny\n\n")
        pack.unlink()
        folder, = (self.root / ".factory/runs").iterdir()
        self.cli("resume", folder.name, "--interactive", answers="approve\n" * 5 + "python\nn\n")
        state = json.loads((folder / "state.json").read_text())
        self.assertEqual(state["gate"], "test")
        self.assertNotIn(str(pack), json.dumps(state))
        rows = [e for e in state["events"] if e["event"] == "skill" and e["stage"] == "TEST_PLAN"]
        self.assertTrue(any(e["skill"] == "edge-cases" and e["reason"] == "pack"
                            and e["outcome"] == "sent" for e in rows))
        self.assertTrue(any(e["skill"] == "api-contract" and e["outcome"] == "skipped" for e in rows))

    def test_issue_delivery_stops_before_push_and_publishes_reviewed_tree(self):
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.root, text=True,
                                           env={"HOME": str(self.root), "PATH": os.environ["PATH"]}).strip()
        git("config", "--global", "user.name", "Fixture")
        git("config", "--global", "user.email", "fixture@example.invalid")
        git("init", "-q", "-b", "develop", "source")
        git("-C", "source", "commit", "--allow-empty", "-m", "Start")
        git("clone", "-q", "--bare", "source", "remote.git")
        git("config", "--global", f"url.{self.root}/remote.git.insteadOf", "https://github.com/demo/project.git")
        gh = self.root / "gh"
        gh.write_text(f"#!{sys.executable}\n" + r'''
import sys, json, pathlib
args = sys.argv[1:]
if args[0] == "api":
    assert args[1] == "repos/demo/project/issues/42"
    print('{"state":"open"}')
elif args[:2] == ["pr", "list"]:
    print("[]")
else:
    assert args[:2] == ["pr","create"] and "--draft" in args
    assert args[args.index("--base")+1] == "develop"
    assert args[args.index("--head")+1].startswith("feat/42-run-")
    (pathlib.Path.home() / "draft").write_text(sys.stdin.read())
    print("https://github.com/demo/project/pull/43")
''')
        gh.chmod(0o700)
        answers = "github\ndemo/project\n#42\nbuild\nonce\n" + "approve\n" * 5 + "python\ny\n\n"
        self.cli("--idea", "Private idea for an invoice subtotal", answers=answers)
        folder, = (self.root / ".factory/runs").iterdir()
        state = json.loads((folder / "state.json").read_text())
        self.assertEqual(state["gate"], "publish")
        self.assertEqual(git("-C", "remote.git", "branch", "--format=%(refname:short)"), "develop")
        for stage in ("PRD", "ARCHITECTURE", "DESIGN", "SPRINT", "QA_REPORT", "REVIEW"):
            self.assertIn(stage + ".md", state["artifacts"])
        self.cli("resume", folder.name, "--interactive", answers="publish\n")
        draft = (self.root / "draft").read_text()
        self.assertEqual(draft, state["artifacts"]["PR_READY.md"])
        self.assertIn("Refs #42", draft)
        self.assertIn("def subtotal", git("-C", "remote.git", "show", state["branch"] + ":invoice.py"))
        self.assertIn("Ran 1 test", state["artifacts"]["TEST-0.md"])
        self.assertNotIn("Private idea", draft)
        self.assertEqual(git("-C", "remote.git", "rev-parse", state["branch"] + "^{tree}"), state["tree"])
        self.assertEqual(json.loads((folder / "state.json").read_text())["gate"], "merge")

    def test_decline_issue_delivery_before_checkout(self):
        self.cli("--idea", "Calculator", answers="github\ndemo/project\n42\nbrainstorm\nn\n")
        self.assertFalse((self.root / ".factory").exists())
