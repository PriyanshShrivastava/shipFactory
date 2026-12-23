"""Run an approved release plan with deterministic smoke checks and rollback."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess

STEPS = ("test", "deploy", "smoke", "rollback")


def load(path):
    plan = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict) or set(plan) != set(STEPS):
        raise ValueError("Provide test, deploy, smoke and rollback command arrays.")
    for argv in plan.values():
        if not isinstance(argv, list) or not argv or any(type(arg) is not str or not arg for arg in argv):
            raise ValueError("Every release command must be a nonempty JSON argument array.")
    return plan


def run(plan, path, revision, timeout, execute=subprocess.run):
    """Create a new evidence file and flush each transition before side effects."""
    with path.open("x", encoding="utf-8") as log:
        def write(step, result):
            log.write(json.dumps({"step": step, "result": result, "revision": revision,
                                  "time": datetime.now(timezone.utc).isoformat()}) + "\n")
            log.flush()
            os.fsync(log.fileno())

        def step(name):
            write(name, "started")
            try:
                result = execute(plan[name], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
                code = result.returncode
            except (OSError, subprocess.TimeoutExpired):
                code = None
            write(name, code)
            return code == 0

        if not step("test"):
            write("release", "test failed; deploy skipped")
            return 1
        try:
            if step("deploy") and step("smoke"):
                write("release", "smoke passed")
                return 0
        except KeyboardInterrupt:
            write("release", "interrupted after deployment began")
        restored = step("rollback")
        write("incident", "rollback passed" if restored else "rollback failed; human intervention required")
        return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--approve", required=True, help="Exact approved release commit")
    parser.add_argument("--evidence", required=True, type=Path, help="New evidence file")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    try:
        if not re.fullmatch("[0-9a-f]{40}", args.approve) or not 1 <= args.timeout <= 600:
            raise ValueError("Use the full commit and a 1–600 second timeout.")
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        dirty = subprocess.check_output(["git", "status", "--porcelain"], text=True)
        if head != args.approve or dirty:
            raise ValueError("Release requires a clean checkout at the approved commit.")
        return run(load(args.plan), args.evidence, head, args.timeout)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
