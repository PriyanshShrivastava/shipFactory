"""Run three scripted edits and record a sanitized, replayable offline delivery trace."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from factory import context, decisions
from benchmarks.proof import GATES, ROOT

TASKS = (
    ("bugfix", "Correct invoice subtotal", "invoice.py", "return price + count", "return price * count",
     "from invoice import subtotal; assert subtotal(9, 3) == 27"),
    ("feature", "Add overdue payment reminder", "payment.py", "return 'due'", "return 'late' if days > 0 else 'due'",
     "from payment import reminder; assert reminder(1) == 'late' and reminder(0) == 'due'"),
    ("refactor", "Simplify customer name", "customer.py", "return ' '.join([first, last])", "return first + ' ' + last",
     "from customer import name; assert name('Uma', 'Rao') == 'Uma Rao'"),
)
SOURCES = {
    "invoice.py": "def subtotal(price, count):\n    return price + count\n",
    "payment.py": "def reminder(days):\n    return 'due'\n",
    "customer.py": "def name(first, last):\n    return ' '.join([first, last])\n",
}


def sample():
    files = list(SOURCES.items()) + [("notes.md", "Sample release notes.\n" * 60)]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        env = {"PATH": os.environ["PATH"], "HOME": tmp, "GIT_CONFIG_NOSYSTEM": "1"}
        def run(*args):
            subprocess.run(args, cwd=root, env=env, check=True, timeout=10,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        run("git", "init", "-b", "develop")
        for name, content in files:
            (root / name).write_text(content)
        run("git", "add", ".")
        run("git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "-m", "Initial synthetic examples")
        for kind, task, name, old, new, check in TASKS:
            for mode in ("baseline", "ranked"):
                run("git", "switch", "-c", f"feat/{kind}-{mode}", "develop")
                start = time.monotonic()
                state = dict(task=task, artifacts={}, fixes=0, provider="local", model="fixture",
                             policy={"version": 2})
                if mode == "ranked":
                    decisions.route(state, "DEVELOPMENT", "developer", "")
                    payload = context.pack(state, "DEVELOPMENT", files)
                    windows = json.loads(payload)["files"]
                else:
                    windows = [dict(path=path, excerpt=body) for path, body in files]
                    payload = json.dumps({"files": windows})
                selected = any(w["path"] == name and old in w["excerpt"] for w in windows)
                elapsed = round((time.monotonic() - start) * 1000, 3)
                if not selected:
                    raise RuntimeError("Required edit context missing")
                target = root / name
                target.write_text(target.read_text().replace(old, new))
                run(sys.executable, "-B", "-E", "-s", "-c", check)
                run("git", "diff", "--check")
                run("git", "restore", "--", name)
                yield dict(task=kind, mode=mode, context_tokens_estimate=math.ceil(len(payload.encode()) / 4),
                           context_time_ms=elapsed, assertion_passed=True, provider_calls=0, cost_cents=0)


def recording():
    """Keep only verified gate names and outcomes. Never capture terminal output."""
    with tempfile.TemporaryDirectory() as tmp:
        start = time.monotonic()
        yield {"version": 2, "width": 82, "height": 16, "title": "ShipFactory offline delivery"}
        for gate in (None, *GATES):
            args = ["approve", folder.name, gate] if gate else ["run", "--issue", "42", "--fail-once"]
            subprocess.run([sys.executable, ROOT / "shipfactory", *args], cwd=tmp, check=True,
                           env={"HOME": tmp, "PATH": os.environ["PATH"]}, capture_output=True, timeout=30)
            folder, = (Path(tmp) / ".factory/runs").iterdir()
            state = json.loads((folder / "state.json").read_text())
            if state["gate"] not in (*GATES, None) or state["status"] not in {"waiting", "complete"}:
                raise RuntimeError("Unexpected fixture state")
            action = f"Approved {gate}" if gate else "Started offline repair"
            outcome = f"Waiting for {state['gate']}" if state["gate"] else "Complete"
            yield [round(time.monotonic() - start, 3), "o", f"{action:25}  {outcome}\r\n"]
        if state["status"] != "complete" or state["fixes"] != 1 or not state["artifacts"]["QA_REPORT.md"].startswith("PASS"):
            raise RuntimeError("Repair not verified")
        yield [round(time.monotonic() - start, 3), "o", "QA passed after one repair. No provider calls.\r\n"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true")
    if parser.parse_args().record:
        for frame in recording():
            print(json.dumps(frame))
    else:
        print(json.dumps(list(sample()), indent=2))
