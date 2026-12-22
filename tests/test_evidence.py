import io
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from evidence import report
from evidence.common import CONFIG, clean


class Evidence(unittest.TestCase):
    def test_workflows(self):
        root = Path(".github/workflows")
        trusted = (root / "advisory.yml").read_text()
        capture = (root / "evidence.yml").read_text()
        self.assertIn("ref: ${{ github.sha }}", trusted)
        self.assertNotIn("download-artifact", trusted)
        self.assertNotIn("secrets.", capture)
        self.assertIn("pr-evidence/*.png", capture)
        self.assertIn("pr-evidence/*.txt", capture)
        self.assertIn("retention-days: 7", capture)
        self.assertIn("README.md", CONFIG["pages"])
        self.assertGreater(CONFIG["max_chars"], 0)
        self.assertLessEqual(CONFIG["max_output_tokens"], 800)
        if shutil.which("ruby"):
            subprocess.run(["ruby", "-ryaml", "-e", "ARGV.each { |f| YAML.load_file(f) }",
                            str(root / "advisory.yml"), str(root / "evidence.yml")], check=True)

    def test_public_text(self):
        self.assertNotIn("example-value", clean("password=example-value"))
        self.assertNotIn("user:pass", clean("https://user:pass@example.invalid/"))
        files = [{"filename": ".env", "patch": "sensitive"}, {"filename": "a.py", "patch": "public"}]
        self.assertEqual(report.excerpts(files), "a.py\npublic")
        self.assertIn("GEMINI_API_KEY", report.advice([], ""))

    @patch.object(report, "build_opener")
    def test_single_capped_request(self, opener):
        response = {"candidates": [{"content": {"parts": [{"text": "@example password=example-value"}]}}]}
        opener.return_value.open.return_value = io.BytesIO(json.dumps(response).encode())
        findings = report.advice([{"filename": "a.py", "patch": "A" * 40000, "changes": 20}], "fixture")
        self.assertNotIn("@example", findings)
        self.assertNotIn("example-value", findings)
        call = opener.return_value.open
        call.assert_called_once()
        self.assertLess(len(call.call_args.args[0].data), CONFIG["max_chars"] + 1000)
