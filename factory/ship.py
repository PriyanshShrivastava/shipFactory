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
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("Choose a regular plan file up to 64 KiB.")
    plan = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict) or set(plan) != set(STEPS):
        raise ValueError("Provide test, deploy, smoke and rollback command arrays.")
    for argv in plan.values():
        if not isinstance(argv, list) or not argv or any(type(arg) is not str or not arg for arg in argv):
            raise ValueError("Every release command must be a nonempty JSON argument array.")
    return plan


def run(plan, path, revision, timeout, execute=subprocess.run, before_deploy=None):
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
        if before_deploy:
            try:
                before_deploy(revision)
            except (ValueError, OSError, subprocess.SubprocessError):
                write("release", "checkout changed; deploy skipped")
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


def verify_release(revision):
    def git(*args):
        return subprocess.check_output(["git", *args], timeout=20, stderr=subprocess.DEVNULL,
                                       text=True).strip()
    if (git("rev-parse", "HEAD") != revision or git("status", "--porcelain")
            or git("rev-parse", "refs/remotes/origin/main") != revision):
        raise ValueError("Use a clean checkout at the approved origin/main release.")
    parents = git("rev-list", "--parents", "-1", revision).split()
    if len(parents) != 3:
        raise ValueError("Use a two-parent release merge.")
    git("merge-base", "--is-ancestor", parents[2], "refs/remotes/origin/develop")


def narrative(events, revision):
    """Use only fixed stage names, numeric exit statuses and a checked revision."""
    outcomes = {e["step"]: e["result"] for e in events if e["step"] in STEPS
                and (type(e["result"]) is int or e["result"] is None)}
    lines = ["# Release evidence", "", f"Approved revision `{revision}`", ""]
    for key in STEPS:
        status = "Not completed" if key not in outcomes else (
            "Passed" if outcomes[key] == 0 else "Failed or timed out")
        lines.append(f"- {key} · {status}")
    if all(outcomes.get(key) == 0 for key in ("test", "deploy", "smoke")) and "rollback" not in outcomes:
        lines.extend(["", "## Release notes", "The approved revision passed post-merge tests, deployment and smoke checks.",
                      "", "## Recording outline", "Show the release revision, demonstrate the approved change on "
                      "synthetic data, then show the smoke result."])
    elif any(row.get("result") == "checkout changed; deploy skipped" for row in events):
        lines.extend(["", "Deployment withheld. Restore the approved checkout and verify release ancestry."])
    elif outcomes.get("test") != 0:
        lines.extend(["", "Deployment withheld. Investigate test evidence before a new release."])
    else:
        failed = "Smoke verification" if outcomes.get("deploy") == 0 else "Deployment"
        action = ("Rollback returned success. Verify service health before another attempt."
                  if outcomes.get("rollback") == 0 else "Recovery unconfirmed. Escalate to the on-call maintainer immediately.")
        lines.extend(["", "## Incident", f"{failed} did not complete successfully.", action])
    return "\n".join(lines) + "\n"


def release(plan, evidence, revision, timeout):
    verify_release(revision)
    if evidence.parent.is_symlink():
        raise ValueError("Use a regular evidence directory.")
    if evidence.resolve().is_relative_to(Path.cwd().resolve()):
        raise ValueError("Keep evidence outside the checkout.")
    report = evidence.with_name(evidence.name + ".md")
    if evidence.exists() or evidence.is_symlink():
        raise ValueError("Choose a new evidence file.")
    with report.open("x", encoding="utf-8") as stream:
        result = run(plan, evidence, revision, timeout, before_deploy=verify_release)
        with evidence.open(encoding="utf-8") as source:
            events = [json.loads(line) for line in source]
        stream.write(narrative(events, revision))
    return result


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
        return release(load(args.plan), args.evidence, args.approve, args.timeout)
    except (ValueError, OSError, subprocess.SubprocessError):
        parser.error("Check the approved release merge, local remote refs, trusted plan and new external evidence path.")


if __name__ == "__main__":
    raise SystemExit(main())
