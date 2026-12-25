"""Explicit, opt-in provider calls. Money limits use integer cents per attempt."""
import argparse
import json
import os
from http.client import HTTPException
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

from . import cancellation

APIS = {
    "openai": ("OPENAI_API_KEY", "https://api.openai.com/v1"),
    "anthropic": ("ANTHROPIC_API_KEY", "https://api.anthropic.com/v1"),
    "xai": ("XAI_API_KEY", "https://api.x.ai/v1"),
    "gemini": ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai"),
    "openrouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1"),
    "local": ("SHIPFACTORY_LOCAL_KEY", "http://127.0.0.1:11434/v1"),
}
COMMANDS = {
    "codex": ["codex", "exec", "--sandbox", "read-only", "--ephemeral", "--skip-git-repo-check", "-"],
    "claude": ["claude", "-p", "--tools", "", "--no-session-persistence"],
    "grok": ["grok", "--prompt-file"],
}
NAMES = ["mock", *APIS, *COMMANDS, "custom"]
TOKEN = re.compile(r"\b(?:sk-|xai-|gh[pousr]_|github_pat_|AIza)[\w-]{16,}")
ASSIGNMENT = re.compile(r"(?i)\b(?:bearer\s+|[\w-]*(?:api[_-]?key|password|secret|token)\b[\"']?\s*[:=]\s*[\"']?)[^\s,;\"]+")


class ProviderError(Exception):
    pass


def redact(text):
    for name, value in os.environ.items():
        if value and (name.endswith(("_KEY", "_TOKEN", "_PASSWORD", "_SECRET")) or name == "SHIPFACTORY_COMMAND"):
            text = text.replace(value, "[redacted]")
    return ASSIGNMENT.sub("[redacted]", TOKEN.sub("[redacted]", text))


def doctor():
    print("mock: ready (offline)")
    for name, (variable, _) in APIS.items():
        status = "set" if os.getenv(variable) else "unset"
        print(f"{name}: {variable} {status}")
    for name in COMMANDS:
        print(f"{name}: {'found' if shutil.which(name) else 'missing'}")
    print("custom: SHIPFACTORY_COMMAND", "set" if os.getenv("SHIPFACTORY_COMMAND") else "unset")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api_call(name, prompt, model, timeout, *, usage=None):
    variable, base = APIS[name]
    key = os.getenv(variable)
    if name == "local":
        base = os.getenv("SHIPFACTORY_BASE_URL", base).rstrip("/")
        url = urlsplit(base)
        loopback = url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
        if not url.hostname or url.username or url.query or url.fragment or (url.scheme != "https" and not loopback):
            raise ProviderError("Use an HTTPS base URL or HTTP loopback without embedded credentials.")
    elif not key:
        raise ProviderError(f"Set {variable} before using {name}.")
    if not model.strip():
        raise ProviderError("Specify --model for the selected API.")
    headers = {"Content-Type": "application/json"}
    data = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 2048}
    if usage is not None:
        data["max_tokens"] = 256
    if name == "anthropic":
        endpoint = "/messages"
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    else:
        endpoint = "/chat/completions"
        if key:
            headers["Authorization"] = f"Bearer {key}"
    request = Request(base + endpoint, data=json.dumps(data).encode(), headers=headers)
    with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
        if usage is None:
            result = json.load(response)
        else:
            raw = response.read(65537)
            if len(raw) > 65536:
                raise ProviderError("Response exceeds limit.")
            result = json.loads(raw)
            counts = result.get("usage", {})
            fields = ("input_tokens", "output_tokens") if name == "anthropic" else (
                "prompt_tokens", "completion_tokens")
            for key, field in zip(("input", "output"), fields):
                count = counts.get(field)
                if type(count) is int and 0 <= count <= 1000000:
                    usage[key] = count
    if name == "anthropic":
        return result["content"][0]["text"]
    return result["choices"][0]["message"]["content"]


def session_environment():
    return {k: v for k, v in os.environ.items() if k in {"HOME", "PATH", "LANG", "TMPDIR", "USER"}}


def cli_call(name, prompt, timeout):
    if name == "custom":
        try:
            command = json.loads(os.getenv("SHIPFACTORY_COMMAND", "null"))
        except ValueError:
            command = None
        if not isinstance(command, list) or not command or not all(isinstance(a, str) and a for a in command):
            raise ProviderError("Configure SHIPFACTORY_COMMAND as a JSON argument array.")
    else:
        command = COMMANDS[name]
        if name == "claude":
            command = [*command, "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}']
    with tempfile.TemporaryDirectory() as work:
        if name == "grok":
            path = Path(work) / "prompt.txt"
            path.write_text(prompt, encoding="utf-8")
            command = [*command, str(path)]
            prompt = ""
        env = session_environment()
        key = {"codex": "OPENAI_API_KEY", "grok": "XAI_API_KEY", "claude": "ANTHROPIC_API_KEY"}.get(name)
        if key and name not in {"codex", "claude"} and os.getenv(key):
            env[key] = os.environ[key]
        result = cancellation.run(command, input=prompt, cwd=work, env=env, capture_output=True,
                                encoding="utf-8", timeout=timeout)
        if result.returncode:
            raise ProviderError("CLI failed. Check authentication and supported options.")
        return result.stdout


def generate(name, prompt, *, model="", timeout=60, retries=0, attempt_cents=0, budget_cents=0):
    if name not in NAMES or timeout < 1 or not 0 <= retries <= 5 or min(attempt_cents, budget_cents) < 0:
        raise ProviderError("Check provider, positive timeout, retries (0–5) and nonnegative costs.")
    if name != "mock" and attempt_cents < 1:
        raise ProviderError("Set --attempt-cents and --budget-cents before using a live provider.")
    prompt = redact(prompt)
    if name == "mock":
        return "Offline mock response\n" + prompt
    for index in range(retries + 1):
        cancellation.check()
        if (index + 1) * attempt_cents > budget_cents:
            raise ProviderError("Attempt would exceed the configured budget.")
        try:
            if name in APIS:
                output = api_call(name, prompt, redact(model), timeout)
            else:
                output = cli_call(name, prompt, timeout)
            if not isinstance(output, str) or not output.strip():
                raise ProviderError("Empty response. Check model support.")
            return redact(output.strip())
        except HTTPError as exc:
            exc.close()
            if exc.code != 429 and exc.code < 500:
                raise ProviderError(f"HTTP {exc.code}. Check endpoint, model and credentials.") from None
        except FileNotFoundError:
            raise ProviderError("Missing executable. Run doctor to check installation.") from None
        except (OSError, subprocess.TimeoutExpired, HTTPException):
            pass
        except (ValueError, TypeError, KeyError, IndexError, OverflowError):
            raise ProviderError("Invalid configuration or response. Check provider format.") from None
    cancellation.check()
    raise ProviderError("Provider unavailable. Check connectivity, timeout and quota.")


def register(commands):
    commands.add_parser("doctor", help="Inspect CLI and key availability offline")
    ask = commands.add_parser("ask", help="Send stdin to a configured provider")
    ask.add_argument("--provider", choices=NAMES, default="mock")
    ask.add_argument("--model", default="")
    ask.add_argument("--timeout", type=int, default=60)
    ask.add_argument("--retries", type=int, default=0)
    ask.add_argument("--attempt-cents", type=int, default=0)
    ask.add_argument("--budget-cents", type=int, default=0)


def dispatch(args):
    if args.command == "doctor":
        return doctor()
    prompt = sys.stdin.read().strip()
    if not prompt:
        sys.exit("Supply a prompt on stdin.")
    try:
        print(generate(args.provider, prompt, model=args.model, timeout=args.timeout, retries=args.retries,
                       attempt_cents=args.attempt_cents, budget_cents=args.budget_cents))
    except ProviderError as error:
        sys.exit(str(error))
