import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from factory import guided, preferences


class GuidedPreferences(unittest.TestCase):
    def setUp(self):
        home = TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.path = Path(home.name) / ".shipfactory" / "preferences.json"
        env = patch.dict(os.environ, {"HOME": home.name, "GEMINI_API_KEY": "test-only-value"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        sessions = patch.object(guided.live, "signed_in_providers", return_value=[])
        self.sessions = sessions.start()
        self.addCleanup(sessions.stop)

    def start(self, *answers):
        run = SimpleNamespace(provider="auto", model="", budget_cents=20, step_cents=1, timeout=30)
        args = SimpleNamespace(command="idea", brief="Plan a weekend trip")
        parser = SimpleNamespace(parse_args=lambda argv: run if argv[0] == "run" else argv)
        with patch("builtins.input", side_effect=answers):
            return guided.start(parser, args)

    def test_direct_brainstorm_remembers_only_pair_and_always_reconfirms(self):
        run = self.start("1", "test-only-value", "example/flash:2", "yes")
        self.assertTrue(run.approve_spend)
        self.assertEqual(run.guided, "brainstorm")
        self.assertEqual(json.loads(self.path.read_text()), dict(provider="gemini", model="example/flash:2"))
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.path.parent.stat().st_mode & 0o777, 0o700)
        self.sessions.reset_mock()
        self.sessions.return_value = ["claude"]
        self.assertIsNone(self.start("build", "n"))
        run = self.start("build", "y")
        self.assertEqual((run.provider, run.model), ("gemini", "example/flash:2"))
        self.sessions.assert_not_called()

    def test_multiple_providers_switch_and_once(self):
        os.environ["OPENAI_API_KEY"] = "second-value"
        run = self.start("build", "openai", "model-a", "change", "gemini", "model-b", "once")
        self.assertEqual((run.provider, run.model), ("gemini", "model-b"))
        self.assertFalse(self.path.exists())
        self.start("build", "gemini", "model-b", "y")
        self.sessions.return_value = ["claude"]
        run = self.start("build", "change", "claude", "once")
        self.assertEqual((run.provider, run.model), ("claude", ""))
        self.assertEqual(preferences.load(), ("gemini", "model-b"))

    def test_unavailable_preference_requires_selection(self):
        preferences.save("gemini", "example")
        del os.environ["GEMINI_API_KEY"]
        self.sessions.return_value = ["codex"]
        run = self.start("brainstorm", "gemini", "local", "other", "yes")
        self.assertEqual(run.provider, "local")
        self.assertEqual(preferences.load(), ("local", "other"))
        self.assertEqual(self.start("build", "once").model, "other")

    def test_missing_configuration_and_offline(self):
        del os.environ["GEMINI_API_KEY"]
        self.assertEqual(self.start("build", "plan")[0], "plan")
        self.sessions.reset_mock()
        self.assertEqual(self.start("plan")[0], "plan")
        self.sessions.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_ignore_corrupt_or_unsafe_preferences(self):
        preferences.save("gemini", "example")
        for raw in ("{", " " * 2049, '["a"]', '{"provider":[],"model":"a"}',
                    '{"provider":"gemini","model":"test-only-value"}'):
            self.path.write_text(raw)
            self.assertIsNone(preferences.load())
        target = self.path.with_name("other")
        self.path.rename(target)
        self.path.symlink_to(target)
        self.assertIsNone(preferences.load())
        preferences.save("gemini", "example")
        self.assertEqual(target.read_text(), raw)
        self.assertFalse(self.path.is_symlink())
        moved = self.path.parent.with_name("moved")
        self.path.parent.rename(moved)
        self.path.parent.symlink_to(moved, target_is_directory=True)
        self.assertIsNone(preferences.load())
        preferences.save("gemini", "another")
        self.assertNotIn("another", (moved / self.path.name).read_text())


class Discovery(unittest.TestCase):
    def test_session_probes_do_not_inherit_keys_or_terminal_input(self):
        env = {"HOME": "/example", "GEMINI_API_KEY": "test-only-value", "OTHER_SECRET": "private"}
        with patch.dict(os.environ, env, clear=True), patch("shutil.which", return_value=True), \
                patch("subprocess.run") as probe:
            probe.side_effect = [SimpleNamespace(returncode=0, stdout="ChatGPT", stderr=""),
                                 SimpleNamespace(returncode=0, stdout='{"loggedIn":true}')]
            self.assertEqual(list(guided.live.signed_in_providers()), ["codex", "claude"])
            for call in probe.call_args_list:
                self.assertEqual(call.kwargs["env"], {"HOME": "/example"})
                self.assertIsNotNone(call.kwargs["stdin"])
