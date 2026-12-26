import json
import os
import subprocess
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factory import engine, live


class Dispatch(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / "run"
        self.folder.mkdir()
        self.state = dict(id="abc", issue=22, branch="feat/22-run-abc", source=None, github=None,
                          model="example", provider="local", test=[sys.executable, "test.py"],
                          task="Add a greeting", timeout=5, step_cost=1, budget=50, spent=0, events=[],
                          status="running", next="INTAKE", gate=None, max_fixes=2, fixes=0, artifacts={})

    def test_live_repair_and_draft(self):
        attempts = []
        def reply(provider, prompt, **kwargs):
            if "Stage DEVELOPMENT," in prompt:
                attempts.append(prompt)
                edit = "assert 1 == 2\n" if len(attempts) == 1 else {"old": "1 == 2", "new": "2 == 2"}
                return json.dumps({"files": {"test.py": edit}})
            if "Stage REVIEW," in prompt or "Stage QA_REPORT," in prompt:
                return '{"passed": true, "report": "checked"}'
            return "A stage result"

        engine.save(self.folder, self.state)
        with patch.object(live.providers, "generate", side_effect=reply):
            state = engine.execute(self.folder, "run")
            for gate in ("prd", "architecture", "test", "test", "merge", "deploy"):
                self.assertEqual(state["gate"], gate)
                state = engine.execute(self.folder, "approve", gate)
        self.assertEqual(state["status"], "complete")
        tools = [e for e in state["events"] if e["event"] == "tool finished"]
        self.assertEqual({e["tool"] for e in tools}, {"checkout", "provider", "edit", "tests", "guardrails"})
        self.assertEqual([e["outcome"] for e in tools if e["tool"] == "tests"], ["failure", "success"])
        self.assertEqual(sum(e["event"] == "repair requested" for e in state["events"]), 1)
        records = [json.loads(line) for line in (self.folder / "events.jsonl").read_text().splitlines()]
        self.assertEqual(state["events"], records)
        decisions = [e for e in state["events"] if e["event"] == "skill"]
        qa = [e["outcome"] for e in decisions if e["stage"] == "QA_REPORT" and e["skill"] == "qa-evidence"]
        self.assertEqual(qa, ["prepared", "interrupted", "prepared", "sent"])
        self.assertTrue(any(e["reason"] == "repair" and e["outcome"] == "sent" for e in decisions))
        self.assertEqual(sum(e["reason"] == "role" and e["outcome"] == "sent" for e in decisions),
                         sum(e["tool"] == "provider" for e in tools))
        self.assertIn("Exit 1", attempts[-1])
        repairs = [e for e in state["events"] if e.get("document") == "failure"]
        self.assertEqual([(e["sender"], e["actor"]) for e in repairs], [("QA", "Developer")])
        self.assertIn("Exit 0", state["artifacts"]["QA_REPORT.md"])
        self.assertTrue((self.folder / "project/test.py").exists())
        self.assertIn("Closes #22", state["artifacts"]["PR_READY.md"])
        self.assertIn("security: PASS", state["artifacts"]["GUARDRAILS.md"])

    def test_local_clone_and_publication(self):
        source = self.root / "source"
        live.setup(source, self.state)
        self.state.update(source=str(source), base=self.state["branch"], branch="feat/22-next")
        project = self.folder / "project"
        live.setup(project, self.state)
        self.state.update(parent=live.command(project, "git", "rev-parse", "HEAD"), github="owner/repo")
        live.edits(project, self.state, '{"files":{"hello.txt":"hello"}}')
        remote = self.root / "remote.git"
        live.command(self.root, "git", "init", "--bare", str(remote))
        real = live.command
        def fake(cwd, *args, **kwargs):
            if args[:2] == ("gh", "api"):
                return '{"state":"open"}'
            if args[:3] == ("gh", "pr", "list"):
                return "[]"
            if args[:3] == ("gh", "pr", "create"):
                self.assertIn("--draft", args)
                self.assertIn("Closes #22", kwargs["stdin"])
                event = self.root / "event.json"
                event.write_text(json.dumps({"pull_request": {"body": kwargs["stdin"]}}))
                policy = Path(__file__).resolve().parents[1] / "scripts/pr-policy.py"
                subprocess.run([sys.executable, policy, "--description"],
                               env={**os.environ, "GITHUB_EVENT_PATH": str(event)}, check=True)
                return "https://github.com/owner/repo/pull/23"
            if args[:2] == ("git", "push"):
                return real(cwd, "git", "push", str(remote), args[-1])
            if args[:2] == ("git", "commit"):
                return real(cwd, "git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args[1:])
            return real(cwd, *args, **kwargs)

        with patch.object(live, "command", side_effect=fake):
            self.assertTrue(live.publish(project, self.state).endswith("/23"))
        self.assertEqual(real(remote, "git", "branch", "--format=%(refname:short)"), self.state["branch"])
        self.assertFalse((source / "hello.txt").exists())

    def test_partial_file_edit(self):
        project = self.folder / "project"
        live.setup(project, self.state)
        path = project / "hello.txt"
        path.write_text("start\nkeep\noriginal\nkeep\n")
        for bad in ("replace all", {"old": "keep", "new": "lost"}):
            with self.assertRaises(ValueError):
                live.edits(project, self.state, json.dumps({"files": {"hello.txt": bad}}))
        change = {"old": "original", "new": "updated"}
        live.edits(project, self.state, json.dumps({"files": {"hello.txt": change}}))
        self.assertEqual(path.read_text(), "start\nkeep\nupdated\nkeep\n")

    def test_forbidden_edits(self):
        for path in ("../escape", ".git/config", ".env", "/etc/example", "secrets.txt"):
            with self.assertRaises(ValueError):
                live.edits(self.root, self.state, json.dumps({"files": {path: "x"}}))

    def test_fail_closed(self):
        engine.save(self.folder, self.state)
        with patch.object(live.providers, "generate", side_effect=live.providers.ProviderError("offline")):
            with self.assertRaises(live.providers.ProviderError):
                engine.execute(self.folder, "run")
        state = json.loads((self.folder / "state.json").read_text())
        self.assertEqual(state["spent"], 2)
        self.assertEqual(state["next"], "BRD")

    def test_brainstorm_revisions_and_build_gates(self):
        self.state["brainstorm"] = True
        engine.save(self.folder, self.state)
        prompts = {}

        def respond(provider, prompt, **kwargs):
            stage = prompt.split("Stage ")[-1].split(",")[0]
            prompts[stage] = prompt
            if stage == "DEVELOPMENT":
                return json.dumps({"files": {"app.py": "def total(items): return sum(items)\n",
                                             "test.py": "from app import total\nassert total([1, 2]) == 3\n"}})
            if stage in {"QA_REPORT", "REVIEW"}:
                return '{"passed":true,"report":"verified"}'
            return "Options and recommendation"

        with patch.object(live.providers, "generate", side_effect=respond) as generate:
            state = engine.execute(self.folder, "run")
            self.assertEqual(state["gate"], "idea")
            self.assertIn("three distinct options", prompts["BRD"])
            for invalid in ("", "a" * 1801, "password=synthetic"):
                with self.assertRaises(ValueError):
                    engine.execute(self.folder, "revise", "idea", revision=invalid)
            with self.assertRaises(ValueError):
                engine.execute(self.folder, "approve", "sprint")
            for _ in range(2):
                state = engine.execute(self.folder, "revise", "idea", revision="Build a sum calculator")
            self.assertEqual(state["revision"], 1)
            self.assertEqual(state["artifacts"]["revision-1-BRD.md"], "Options and recommendation")
            self.assertEqual(generate.call_count, 1)
            state = engine.execute(self.folder, "approve", "idea")
            state = engine.execute(self.folder, "reject", "prd", revision="Use integers only")
            self.assertEqual(generate.call_count, 3)
            self.assertEqual(state["gate"], "prd")
            self.assertIn("Use integers only", prompts["PRD"])
            self.assertEqual(state["artifacts"]["revision-2-PRD.md"], "Options and recommendation")
            messages = [e for e in state["events"] if e["event"] == "handoff"]
            self.assertEqual([e["document"] for e in messages], ["BRD", "BRD", "feedback"])
            self.assertTrue(all(e["sender"] == "Human" for e in messages))
            self.assertNotIn("Use integers only", json.dumps(messages))
            for gate in ("prd", "design", "architecture", "sprint"):
                self.assertEqual(state["gate"], gate)
                self.assertNotIn("DEVELOPMENT", prompts)
                state = engine.execute(self.folder, "approve", gate)
            self.assertIn("Build a sum calculator", prompts["PRD"])
            self.assertIn("Build a sum calculator", prompts["DEVELOPMENT"])
            self.assertEqual(state["gate"], "test")
            self.assertNotIn("QA_REPORT", prompts)
            state = engine.execute(self.folder, "approve", "test")
            self.assertEqual(state["gate"], "merge")
            self.assertIn("Exit 0", state["artifacts"]["QA_REPORT.md"])
            self.assertIn("PR_READY.md", state["artifacts"])

    def test_long_generated_documents_resume_and_approve_with_bounded_handoffs(self):
        self.state.update(brainstorm=True, guided="build")
        engine.save(self.folder, self.state)
        document = "Opening" + "x" * 1400 + "interior-only" + "y" * 900 + "Closing"
        with patch.object(live.providers, "generate", return_value=document) as generate:
            engine.execute(self.folder, "run")
            state = engine.execute(self.folder, "resume")
            self.assertEqual(state["gate"], "idea")
            self.assertEqual(generate.call_count, 1)
            for gate in ("idea", "prd", "design", "architecture"):
                state = engine.execute(self.folder, "approve", gate)
                prompt = generate.call_args.args[1]
                self.assertIn("Opening", prompt)
                self.assertIn("Closing", prompt)
                self.assertNotIn("interior-only", prompt)
            self.assertEqual(generate.call_count, 5)
            self.assertEqual(state["gate"], "sprint")
            self.assertEqual((self.folder / "BRD.md").read_text(), document)
            transfers = [e["characters"] for e in state["events"] if e["event"] == "handoff"]
            self.assertEqual(set(transfers), {1800})
            with self.assertRaises(ValueError):
                engine.execute(self.folder, "approve", "sprint")
            self.assertEqual(generate.call_count, 5)

    def test_direction_is_versioned_free_and_included_before_excerpt(self):
        self.state.update(brainstorm=True, guided="brainstorm")
        engine.save(self.folder, self.state)
        document = "## Human direction\nProvider text\n\n" + "z" * 2327
        with patch.object(live.providers, "generate", return_value=document) as generate:
            initial = engine.execute(self.folder, "run")
            for invalid in ("", "x" * 1101, "password=synthetic", "bad\x1b"):
                with self.assertRaises(ValueError):
                    engine.execute(self.folder, "answer", "idea", revision=invalid)
            engine.execute(self.folder, "answer", "idea", revision="First selection")
            answer = "a" * 1080 + "Final selection"
            state = engine.execute(self.folder, "answer", "idea", revision=answer)
            self.assertEqual(state["gate"], "idea")
            self.assertEqual(state["spent"], initial["spent"])
            self.assertEqual(generate.call_count, 1)
            self.assertEqual(state["artifacts"]["revision-1-BRD.md"], document)
            self.assertTrue(state["artifacts"]["BRD.md"].endswith(document))
            self.assertNotIn("First selection", state["artifacts"]["BRD.md"])
            state = engine.execute(self.folder, "approve", "idea")
            self.assertIn(answer, generate.call_args.args[1])
            self.assertNotIn(answer, json.dumps(state["events"]))
            self.assertEqual(state["gate"], "prd")
            self.assertEqual(generate.call_count, 2)

    def test_handoff_boundary(self):
        for size in (1799, 1800, 1801, 10000):
            text = "A" * (size - 1) + "Ω"
            excerpt = live.handoff_text(text)
            self.assertEqual(len(excerpt), min(size, 1800))
            self.assertTrue(excerpt.endswith("Ω"))
            self.assertEqual(text == excerpt, size <= 1800)
