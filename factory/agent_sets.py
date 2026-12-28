"""Bounded, manual CI checks for a trusted checkout. No provider or raw logs."""
import argparse
from datetime import datetime, timezone
import json
import os
import subprocess
import sys

from . import cancellation

SETS = {
    "qa": (sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_live.py"),
    "security": (sys.executable, "scripts/check-secrets.py"),
    "compliance": ("bash", "scripts/check-paths"),
    "review": ("git", "diff", "--check", "HEAD^1", "HEAD"),
    "incident": (sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_ship.py"),
}


def execute(names, limit, *, run=cancellation.run):
    def record(name, outcome):
        print(json.dumps(dict(timestamp=datetime.now(timezone.utc).isoformat(), actor=name,
                              trigger="manual", outcome=outcome, timeout=limit,
                              tokens=0, cents=0)), flush=True)

    if not names or set(names) - SETS.keys() or not 1 <= limit <= 180:
        raise ValueError("Choose registered sets and a timeout between 1 and 180 seconds.")
    for name in dict.fromkeys(names):
        if os.getenv("SHIPFACTORY_KILL_SWITCH") == "1":
            record(name, "denied")
            return 1
        record(name, "started")
        try:
            result = run(SETS[name], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, timeout=limit, env={
                             k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ})
            outcome = "passed" if result.returncode == 0 else "escalate"
        except (OSError, subprocess.TimeoutExpired):
            outcome = "escalate"
        record(name, outcome)
        if outcome != "passed":
            return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sets", nargs="+", choices=sorted(SETS))
    parser.add_argument("--timeout", type=int, default=90, choices=range(1, 181), metavar="SECONDS")
    args = parser.parse_args()
    raise SystemExit(execute(args.sets, args.timeout))
