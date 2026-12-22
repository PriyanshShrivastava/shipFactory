"""Verify the issue declared in a GitHub pull request."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys


def linked_issue(body):
    """Read the first nonblank line under the template's leading heading."""
    if not body:
        return None
    body = re.sub(r"<!--.*?(?:-->|\Z)", "", body, flags=re.DOTALL)
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    if len(lines) < 2 or lines[0].lower() != "## linked issue":
        return None
    match = re.fullmatch(
        r"(?:closes|fixes|resolves|refs) #([1-9][0-9]{0,9})",
        lines[1],
        flags=re.IGNORECASE,
    )
    return int(match[1]) if match else None


def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    issue = linked_issue(event["pull_request"].get("body"))
    if issue is None:
        sys.exit("Start the PR description with '## Linked issue' and put 'Closes #123' or 'Refs #123' beneath it.")

    repo = event["repository"]["full_name"]
    result = subprocess.run(
        ["gh", "api", f"repos/{repo}/issues/{issue}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        sys.exit(f"Could not verify issue #{issue}. Check the number and rerun if GitHub is unavailable.")
    if "pull_request" in json.loads(result.stdout):
        sys.exit(f"#{issue} is a pull request. Link an issue in this repository instead.")
    print(f"Verified issue #{issue}.")


if __name__ == "__main__":
    main()
