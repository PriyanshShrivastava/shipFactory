from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
ROLES = {
    "Business Analyst": "requirements.md",
    "Product Manager": "scope.md",
    "CTO / Architect": "architecture.md",
    "Designer": "interaction.md",
    "Scrum Master": "sequence.md",
    "Developer": "implementation.patch",
    "QA / Tester": "evidence.md",
    "Reviewer / Security": "review.md",
    "Release Manager": "release.md",
}
SECTIONS = [
    "Role", "Mission", "Inputs", "Outputs", "Procedure", "Quality bar",
    "Token rules", "Escalation rules", "Forbidden actions", "Handoff artifact",
]


class RoleGuideTests(unittest.TestCase):
    def test_required_sections_and_handoffs(self):
        files = sorted((ROOT / "agents").glob("*.md"))
        self.assertEqual(len(files), len(ROLES))
        owners = {}
        for path in files:
            with self.subTest(file=path.name):
                title, *sections = path.read_text(encoding="utf-8").split("\n## ")
                role = title.strip().removeprefix("# ")
                self.assertIn(role, ROLES)
                self.assertEqual([s.splitlines()[0] for s in sections], SECTIONS)
                for section in sections:
                    heading, _, content = section.partition("\n")
                    self.assertTrue(content.strip(), heading)
                artifact = ROLES[role]
                self.assertIn(f"You own `{artifact}`", sections[0])
                self.assertIn(f"Pass `{artifact}`", sections[-1])
                self.assertNotIn(artifact, owners)
                owners[artifact] = role
        self.assertEqual(set(owners.values()), set(ROLES))

    def test_readme_delivery_table(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        flow = readme.split("## Delivery flow\n", 1)[1].split("\n## ", 1)[0]
        links = re.findall(r"\[([^\]]+)\]\((agents/[\w-]+\.md)\) \| `([^`]+)`", flow)
        self.assertCountEqual([role for role, _, _ in links], ROLES)
        for role, path, artifact in links:
            self.assertEqual(artifact, ROLES[role])
            self.assertEqual((ROOT / path).read_text(encoding="utf-8").splitlines()[0], f"# {role}")
