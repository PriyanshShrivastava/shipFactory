import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Skills(unittest.TestCase):
    def test_generated_skills_match_source(self):
        subprocess.run([sys.executable, ROOT / "scripts/package-skills.py", "--check"], check=True)

    def test_plugin_contracts(self):
        plugin = ROOT / "plugins/shipfactory"
        for host in (".claude-plugin", ".codex-plugin"):
            manifest = json.loads((plugin / host / "plugin.json").read_text(encoding="utf-8"))
            files = list((plugin / manifest.get("skills", "skills")).glob("factory-*/SKILL.md"))
            self.assertEqual(len(files), 10)
            for path in files:
                text = path.read_text(encoding="utf-8")
                self.assertTrue(text.startswith(f"---\nname: {path.parent.name}\ndescription: "))
                self.assertRegex(text, r"description: [^\n:]{30,150}\.\n---\n")
                for section in ("When to use", "Inputs", "Procedure", "Output schema",
                                "Quality checklist", "Token rules", "Stop conditions", "Example"):
                    self.assertIn(f"\n## {section}\n", text)
