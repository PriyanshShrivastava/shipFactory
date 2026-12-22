import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from factory import providers as p


class Providers(unittest.TestCase):
    def setUp(self):
        self.key = "private" + "-fixture-value"
        self.options = dict(model="example", budget_cents=2, attempt_cents=1)
        env = {key: self.key for key, _ in p.APIS.values()}
        context = patch.dict(os.environ, env)
        context.start()
        self.addCleanup(context.stop)

    def test_doctor_and_mock(self):
        output = subprocess.check_output([sys.executable, "shipfactory", "doctor"], text=True)
        self.assertIn("OPENAI_API_KEY set", output)
        self.assertNotIn(self.key, output)
        self.assertNotIn(self.key, p.generate("mock", self.key))
        self.assertNotIn("sensitive", p.redact('{"api_key": "sensitive"}'))

    @patch.object(p, "build_opener")
    def test_wire_formats_and_redaction(self, opener):
        for provider in p.APIS:
            if provider == "anthropic":
                body = {"content": [{"text": self.key}]}
            else:
                body = {"choices": [{"message": {"content": self.key}}]}
            opener.return_value.open.return_value = io.BytesIO(json.dumps(body).encode())
            result = p.generate(provider, self.key, **self.options)
            request = opener.return_value.open.call_args.args[0]
            self.assertNotIn(self.key.encode(), request.data)
            self.assertEqual(result, "[redacted]")
            self.assertIn(self.key, str(request.headers))

    @patch.object(p, "build_opener")
    def test_errors_and_retry_budget(self, opener):
        call = opener.return_value.open
        call.side_effect = HTTPError("url", 401, self.key, {}, None)
        with self.assertRaises(p.ProviderError) as caught:
            p.generate("openai", "test", **self.options)
        self.assertNotIn(self.key, str(caught.exception))
        call.reset_mock()
        call.side_effect = TimeoutError(self.key)
        with self.assertRaisesRegex(p.ProviderError, "budget"):
            p.generate("openai", "test", retries=3, **self.options)
        self.assertEqual(call.call_count, 2)

    def test_cli_stubs(self):
        with TemporaryDirectory() as temp:
            for name in p.COMMANDS:
                stub = Path(temp) / name
                stub.write_text('#!/bin/sh\nif [ "$1" = "--prompt-file" ]; then cat "$2"; else cat; fi\n')
                stub.chmod(0o755)
                with patch.dict(os.environ, PATH=temp + os.pathsep + os.environ["PATH"]):
                    self.assertEqual(p.generate(name, "hello", **self.options), "hello")

    def test_custom_is_explicit_and_literal(self):
        with patch.dict(os.environ, SHIPFACTORY_COMMAND="echo unsafe"):
            with self.assertRaises(p.ProviderError):
                p.generate("custom", "hello", **self.options)
        argv = [sys.executable, "-c", "import sys; print(sys.argv[1])", "$(echo example)"]
        with patch.dict(os.environ, SHIPFACTORY_COMMAND=json.dumps(argv)):
            self.assertEqual(p.generate("custom", "hello", **self.options), argv[-1])
