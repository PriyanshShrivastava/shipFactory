import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factory import dashboard, engine, live, otlp, skills

CLI = Path(__file__).resolve().parents[1] / "shipfactory"
RULE = dict(stage="QA_REPORT", topic="api-contract", skill="edge-cases")


class Registry(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.pack = self.root / "reviewed.json"

    def store(self, data):
        raw = json.dumps(data).encode()
        self.pack.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def test_catalog_is_offline_and_preview_is_bounded(self):
        rows = skills.catalog()
        for stage, role in skills.ROLES.items():
            self.assertIn(stage, rows["factory-" + role]["stages"])
        result = subprocess.run([sys.executable, CLI, "skills", "--stage", "development",
                                 "--task", "private-example API retry regression", "--json"],
                                cwd=self.root, capture_output=True, text=True, check=True)
        self.assertNotIn("private-example", result.stdout)
        self.assertFalse((self.root / ".factory").exists())
        self.assertEqual(json.loads(result.stdout)[0]["skill"], "factory-developer")
        task = " ".join(check.keywords for check in skills.CHECKS.values())
        for stage in skills.FOCUSED:
            body, chosen = skills.select(stage, task, {})
            self.assertEqual((body, chosen), skills.select(stage, task, {}))
            self.assertLessEqual(len(body.encode()), 480)
            self.assertLessEqual(sum(c["outcome"] == "prepared" for c in chosen), 3)
            self.assertIn("limit", {c["reason"] for c in chosen})
            self.assertEqual(len(chosen), len({row["skill"] for row in chosen}))

    def test_digest_schema_and_link_checks(self):
        for obj in (dict(version=2, rules=[RULE]), dict(version=True, rules=[RULE]),
                    dict(version=1, rules=[dict(RULE, command="test")]),
                    dict(version=1, rules=[dict(RULE, stage="DEVELOPMENT")]),
                    dict(version=1, rules=[dict(RULE, topic="private-example")]),
                    dict(version=1, rules=[dict(RULE, skill="../anything")]),
                    dict(version=1, rules=[RULE] * 25), "x" * 8193):
            with self.assertRaisesRegex(ValueError, "format"):
                skills.read_pack(self.pack, self.store(obj))
        digest = self.store(dict(version=1, rules=[RULE]))
        with self.assertRaises(ValueError):
            skills.read_pack(self.pack, "0" * 64)
        link = self.root / "redirect"
        link.symlink_to(self.pack)
        with self.assertRaises(ValueError):
            skills.read_pack(link, digest)

    def test_pinned_pack_deduplicates_and_stays_local_on_resume(self):
        digest = self.store(dict(version=1, rules=[RULE, RULE]))
        parser = argparse.ArgumentParser()
        skills.options(parser)
        settings = skills.configure(parser.parse_args(["--skill-pack", str(self.pack), "--skill-sha256", digest]))
        self.pack.unlink()
        self.assertEqual(settings["rules"], [RULE])
        self.assertNotIn(str(self.root), json.dumps(settings))
        restored = json.loads(json.dumps(settings))
        body, chosen = skills.select("QA_REPORT", "API", restored)
        self.assertIn(skills.CHECKS["edge-cases"].instruction, body)
        self.assertEqual(chosen[0]["reason"], "pack")
        restored["disabled"] = ["edge-cases"]
        body, chosen = skills.select("QA_REPORT", "API", restored)
        self.assertNotIn(skills.CHECKS["edge-cases"].instruction, body)
        self.assertEqual(chosen[0]["outcome"], "skipped")
        self.assertEqual(chosen[0]["tokens"], 0)

    def test_provider_independent_prompt_and_repair(self):
        for name in ["gemini", "local", "openai", "anthropic", "codex", "claude"]:
            state = dict(model="sample", task="API docs", provider=name, artifacts={},
                         issue=1, test=["true"], fixes=1)
            for key in live.INPUTS["DEVELOPMENT"]:
                state["artifacts"][key + ".md"] = "Plan"
            with patch.dict(os.environ, SHIPFACTORY_JEV="0"), patch.object(live, "files", return_value=[]):
                prompt = live.prompt_for(self.root, state, "DEVELOPMENT", "")
            self.assertEqual(prompt.count(skills.CHECKS["regression"].instruction), 1)
            self.assertEqual(prompt.count(skills.CHECKS["small-change"].instruction), 1)
            self.assertNotIn("Secondary checklist:", prompt)

    def test_projection_rejects_forged_fields(self):
        event = dict(timestamp="2026-01-01T00:00:00+00:00", stage="DEVELOPMENT", actor="Developer",
                     event="skill", skill="small-change", version=1, reason="default", outcome="sent", tokens=27)
        state = dict(status="running", events=[dict(event, prompt="private-example")])
        for field in ("skill", "actor", "stage", "reason", "outcome", "version", "tokens"):
            state["events"].append(dict(event, **{field: "private-example"}))
        view = dashboard.project_state(state)
        self.assertEqual(len(view["events"]), 1)
        self.assertNotIn("private-example", json.dumps(view))
        logs = otlp.documents("a" * 12, state)["logs"]
        self.assertIn("small-change", logs)
        self.assertNotIn("private-example", logs)

    def test_spend_and_policy_stop_before_selection(self):
        for extra in (dict(budget=0), dict(budget=10, policy={"allowed": []})):
            state = dict(next="DEVELOPMENT", provider="local", spent=0, events=[], step_cost=1, **extra)
            with patch.object(skills, "prepare") as select, patch.object(live.providers, "generate") as generate:
                engine.advance(self.root, state)
            select.assert_not_called()
            generate.assert_not_called()
