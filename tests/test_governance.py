import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from factory import engine, policy


class Governance(unittest.TestCase):
    def test_denied_stage_logs_and_never_dispatches(self):
        with TemporaryDirectory() as tmp:
            state = dict(next="DEVELOPMENT", provider="local", step_cost=2, spent=0, budget=50,
                         events=[], policy={"allowed": ["inference"], "actor_cents": {}})
            with patch.object(engine.live, "respond") as respond:
                engine.advance(Path(tmp), state)
            respond.assert_not_called()
            self.assertEqual(state["status"], "paused")
            self.assertEqual(state["spent"], 0)
            self.assertIn("edit", state["events"][-1]["event"])

    def test_role_budget_and_kill_switch(self):
        run = {"provider": "local", "events": [{"actor": "QA", "allowance_cents": 4}],
               "policy": {"allowed": ["test", "inference"], "actor_cents": {"QA": 5}}}
        self.assertEqual(policy.authorize(run, "QA", "QA_REPORT", 2), "actor allowance exceeded")
        self.assertIsNone(policy.authorize(run, "QA", "QA_REPORT", 1))
        with patch.dict("os.environ", SHIPFACTORY_KILL_SWITCH="1"):
            self.assertEqual(policy.authorize(run, "Coordinator", "publish", 0), "kill switch")


def rule(actor, capability, **scopes):
    return {"actor": actor, "capability": capability, "effect": "allow", **scopes}


def scoped(**layers):
    return {"version": 2, "layers": layers}


class ScopedGovernance(unittest.TestCase):
    def test_layer_intersection_and_expiry(self):
        from datetime import datetime, timezone

        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        state = {
            "github": "example/PROJECT", "base": "develop", "provider": "local",
            "policy": scoped(
                system=[rule("*", "read", repo="Example/Project", branch="develop", paths=["src/*"]),
                        rule("*", "read", effect="deny", paths=["src/private/*"])],
                agent=[rule("Developer", "read", provider="local", paths=["src/*"],
                            expires="2026-01-02T00:00:00Z")],
            ),
        }
        for actor, path, expected in [
            ("Developer", "src/visible.py", None),
            ("Developer", "src/private/code.py", "denied by system policy"),
            ("Reviewer", "src/visible.py", "no matching agent allowance"),
            ("Developer", "docs/intro.md", "no matching system allowance"),
        ]:
            self.assertEqual(policy.effective(state, actor, "read", path=path, now=now), expected)
        expired = now.replace(day=2)
        self.assertEqual(policy.effective(state, "Developer", "read", path="src/visible.py", now=expired),
                         "no matching agent allowance")

    def test_policy_load_rejects_unscoped_test_and_invalid_expiry(self):
        import json

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "policy.json"
            for allowance in [
                rule("QA", "test"),
                rule("QA", "test", argv=["pytest"], expires="tomorrow"),
                rule("QA", "test", argv=["pytest"], expires="2026-02-30T00:00:00Z"),
                rule("Developer", "edit", paths=["../src/*"]),
            ]:
                path.write_text(json.dumps(scoped(run=[allowance])))
                with self.assertRaises(ValueError):
                    policy.load(path, engine.STAGES.values())
            path.write_text(json.dumps(scoped(run=[rule("QA", "test", argv=["pytest"])])))
            self.assertEqual(policy.load(path, engine.STAGES.values())["version"], 2)

    def test_wrong_test_arguments_stop_before_dispatch_and_reservation(self):
        with TemporaryDirectory() as tmp:
            state = dict(next="QA_REPORT", provider="local", step_cost=2, spent=0, budget=50,
                         events=[], test=["pytest", "other"], policy=scoped(run=[
                             rule("QA", cap) for cap in ("spend", "inference", "network")
                         ] + [rule("QA", "test", argv=["pytest", "tests"])]))
            with patch.object(engine.live, "respond") as respond:
                engine.advance(Path(tmp), state)
            respond.assert_not_called()
            self.assertEqual(state["status"], "paused")
            self.assertEqual(state["spent"], 0)
            self.assertIn("permission test: no matching run allowance", state["events"][-1]["event"])

    def test_revocation_is_idempotent_and_blocks_next_dispatch(self):
        import json

        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            state = dict(id="abcdef123456", next="BRD", status="paused", gate=None,
                         provider="local", model="example", step_cost=2, spent=0, budget=50,
                         events=[], artifacts={}, policy=scoped(run=[
                             rule("Business Analyst", cap) for cap in ("spend", "network", "inference")
                         ]))
            engine.save(folder, state)
            for _ in range(2):
                engine.execute(folder, "revoke", actor="*", capability="inference")
            with patch.object(engine.live, "respond") as respond:
                engine.execute(folder, "resume")
            respond.assert_not_called()
            checkpoint = json.loads((folder / "state.json").read_text())
            self.assertEqual(checkpoint["spent"], 0)
            self.assertEqual(checkpoint["revoked_permissions"], [{"actor": "*", "capability": "inference"}])
            events = (folder / "events.jsonl").read_text()
            self.assertEqual(events.count("revoked for"), 1)
            self.assertIn("permission inference: permission revoked", events)

    def test_mixed_edit_is_denied_before_any_file_is_written(self):
        import json

        with TemporaryDirectory() as tmp:
            project = Path(tmp).resolve()
            state = {"policy": scoped(run=[rule("Developer", "edit", paths=["src/*"])])}
            answer = json.dumps({"files": {"src/new.py": "print(1)\n", "README.md": "hello\n"}})
            with policy.enforce(state, "Developer", lambda *_: None):
                with self.assertRaises(policy.Denied):
                    engine.live.edits(project, state, answer)
            self.assertEqual(list(project.iterdir()), [])

    def test_pending_cancellation_takes_precedence_over_revocation(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            state = dict(id="abcdef123456", next="BRD", status="paused", gate=None,
                         provider="local", model="example", spent=0, budget=50,
                         events=[], artifacts={}, policy=scoped(run=[]))
            engine.save(folder, state)
            (folder / engine.cancellation.REQUEST).mkdir()
            result = engine.execute(folder, "revoke", actor="Developer", capability="edit")
            self.assertEqual(result["status"], "cancelled")
            self.assertNotIn("revoked_permissions", result)
            self.assertEqual(engine.execute(folder, "status")["events"][-1]["event"], "cancelled")

    def test_checkout_context_skips_disallowed_files_before_read(self):
        with TemporaryDirectory() as tmp:
            project = Path(tmp).resolve()
            (project / "visible.py").write_text("visible")
            (project / "private.py").write_text("private")
            state = {"policy": scoped(run=[rule("Reviewer", "read", paths=["visible.py"])])}
            original_read = Path.read_text

            def read(path, **kwargs):
                self.assertEqual(path.name, "visible.py")
                return original_read(path, **kwargs)

            with (policy.enforce(state, "Reviewer", lambda *_: None),
                  patch.object(engine.live, "command", return_value="visible.py\0private.py\0"),
                  patch.object(Path, "read_text", read)):
                self.assertEqual(list(engine.live.files(project)), [("visible.py", "visible")])

    def test_publication_requires_all_permissions_before_any_git_or_github_command(self):
        state = {"policy": scoped(run=[
            rule("Coordinator", cap) for cap in ("publish", "network", "secret", "github_read", "branch", "push")
        ])}
        with (policy.enforce(state, "Coordinator", lambda *_: None),
              patch.object(engine.live, "command") as command):
            with self.assertRaisesRegex(policy.Denied, "create_pr"):
                engine.live.publish(Path("."), state)
        command.assert_not_called()
