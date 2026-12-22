"""Render public Markdown exclusively from allowed run metadata."""
from datetime import datetime
import json
from pathlib import Path
import re
import sys

from .engine import STAGES


def card(state):
    events = state["events"]
    passed = {e["stage"] for e in events if e["event"] == "passed"}
    roles = list(dict.fromkeys(actor for stage, actor in STAGES.items() if stage in passed))
    live = "provider" in state
    title = "Private software task" if live else "Export task titles and statuses as CSV"
    cost = "See provider billing" if live else "$0 offline"
    proof = "Pending"
    if "QA_REPORT" in passed and state["status"] == "complete":
        proof = "Test command and QA passed" if live else "3 assertions passed"
    duration = "Pending"
    if events:
        delta = datetime.fromisoformat(events[-1]["timestamp"]) - datetime.fromisoformat(events[0]["timestamp"])
        duration = f"{max(0, int(delta.total_seconds()))} seconds including approvals"
    artifacts = [stage for stage in STAGES if stage in passed]
    pr = "Private" if live else "Local exercise"
    return f"""### {title}

- Roles: {', '.join(roles) or 'Pending'}
- Elapsed: {duration}
- Cost: {cost}
- Tests: {proof}
- PR: {pr}
- Artifacts: {', '.join(artifacts) or 'Pending'}

[![Built with ShipFactory](https://img.shields.io/badge/Built_with-ShipFactory-23544e)](https://github.com/PriyanshShrivastava/shipFactory)"""


def show(run_id, public_pr):
    root = Path.cwd() / ".factory/runs"
    if not re.fullmatch("[a-f0-9]{12}", run_id):
        sys.exit("Use the 12-character run ID.")
    try:
        state = json.loads((root / run_id / "state.json").read_text(encoding="utf-8"))
        output = card(state)
        if public_pr:
            url = state.get("pr_url", "")
            match = re.fullmatch(r"https://github.com/([\w.-]+/[\w.-]+)/pull/[0-9]+", url)
            if not match or match[1] != state.get("github"):
                sys.exit("No matching GitHub PR recorded.")
            import subprocess
            result = subprocess.run(["gh", "api", "repos/" + match[1], "--jq", ".visibility"],
                                    capture_output=True, text=True, timeout=15)
            if result.returncode or result.stdout.strip() != "public":
                sys.exit("Could not verify public visibility.")
            output = output.replace("- PR: Private", "- PR: " + url)
        print(output)
    except (ValueError, OSError, KeyError, TypeError):
        sys.exit("Check the run ID and the original working directory.")
