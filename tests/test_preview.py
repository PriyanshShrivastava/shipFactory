from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import json
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

from factory.preview import snapshot

ROOT = Path(__file__).resolve().parents[1]


class PreviewTests(unittest.TestCase):
    def test_publishes_only_whitelisted_fixture_files_and_expires(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "index.html").write_text("<h1>Synthetic preview</h1>")
            (root / ".env").write_text("do not serve")
            (root / "record.html").symlink_to(root / "index.html")
            command = [sys.executable, ROOT / "shipfactory", "preview", tmp, "--seconds", "1"]
            with subprocess.Popen(command, cwd=tmp, stdout=subprocess.PIPE, text=True) as process:
                url = json.loads(process.stdout.readline())["url"]
                with urlopen(url, timeout=2) as page:
                    self.assertIn(b"Synthetic preview", page.read())
                    self.assertIn("connect-src 'none'", page.headers["Content-Security-Policy"])
                for path in (".env", "record.html", "%2e%2e/index.html"):
                    with self.assertRaises(HTTPError) as error:
                        urlopen(url + path, timeout=2)
                    self.assertEqual(error.exception.code, 404)
                    error.exception.close()
                self.assertEqual(process.wait(timeout=4), 0)

    def test_rejects_possible_credentials_in_text(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "index.html").write_text("password=private-fixture")
            with self.assertRaisesRegex(ValueError, "credential"):
                snapshot(root)
