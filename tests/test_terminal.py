import io
import os
import unittest
from unittest.mock import patch

from factory import terminal


class Screen(io.StringIO):
    def isatty(self):
        return True


class Terminal(unittest.TestCase):
    def test_fallback_wraps_without_color_and_keeps_code(self):
        with patch("sys.stdout", new_callable=Screen) as output, patch.dict(
                os.environ, NO_COLOR="1", COLUMNS="28"):
            terminal.document("Sprint", "# Scope\n- **Keep** " + "readable " * 8 + "\n```\na ** b\n```")
            rendered = output.getvalue()
            self.assertIn("• Keep", rendered)
            self.assertIn("a ** b", rendered)
            self.assertNotIn("\x1b", rendered)
            self.assertLessEqual(max(map(len, rendered.splitlines())), 27)

    def test_redirected_plain_markdown_and_redaction(self):
        with patch("sys.stdout", new_callable=io.StringIO) as output:
            terminal.document("Title", "## Hi\n- Item\npassword=private-example\x1b[2J")
            rendered = output.getvalue()
            self.assertTrue(rendered.startswith("## Hi\n- Item"))
            self.assertNotIn("private-example", rendered)
            self.assertNotIn("\x1b", rendered)

    def test_rich_text_is_literal(self):
        with patch("sys.stdout", new_callable=Screen) as output, patch.dict(os.environ, TERM="xterm", clear=True):
            if terminal.rich_console(80) is None:
                self.skipTest("Optional Rich renderer unavailable")
            terminal.document("Review", "[link=example]text[/link] :wave:\n# Plan\n- Ready")
            terminal.menu("Choose", {"approve": "Advance"})
            displayed = output.getvalue()
            self.assertIn("[link=example]", displayed)
            self.assertIn(":wave:", displayed)
            self.assertIn("approve", displayed)
            self.assertNotIn("\x1b]8", displayed)
