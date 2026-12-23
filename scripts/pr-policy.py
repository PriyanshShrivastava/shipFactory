"""Validate pull request descriptions, issue links and review decisions."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys


REQUIRED_SECTIONS = (
    "Problem and expected outcome",
    "Changes and scope",
    "Verification",
    "Risks and rollout",
    "Reviewer notes",
)


def visible_body(body):
    return re.sub(r"<!--.*?(?:-->|\Z)", "", body or "", flags=re.DOTALL)


def check_description(body):
    sections = {}
    heading = None
    fence = None
    for line in visible_body(body).splitlines():
        block = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if block and block[1].startswith(fence) and not block[2].strip():
                fence = None
        elif block:
            fence = block[1]
        else:
            match = re.fullmatch(r" {0,3}##[ \t]+(.+?)[ \t]*", line)
            if match:
                heading = match[1].casefold()
                sections.setdefault(heading, []).append([])
                continue
        if heading:
            sections[heading][-1].append(line)

    incomplete = []
    for section in REQUIRED_SECTIONS:
        entries = sections.get(section.casefold(), [])
        content = "\n".join(entries[0]).strip() if len(entries) == 1 else ""
        content = re.sub(r"(?m)^\s*[-*+]\s+\[[ xX]\]\s*$", "", content).strip()
        if (not re.search(r"[^\W_]", content) or
                re.fullmatch(r"(?:[-*+][ \t]+)?(?:todo|tbd|n/?a|none)[.!]?", content, re.I)):
            incomplete.append(section)
    if incomplete:
        sys.exit("Fill in each section of the PR template once: " + ", ".join(incomplete)
                 + ". Explain any skipped checks or inapplicable items.")


def linked_issue(body):
    """Read the first nonblank line under the template's leading heading."""
    if not body:
        return None
    body = visible_body(body)
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    if len(lines) < 2 or lines[0].lower() != "## linked issue":
        return None
    match = re.fullmatch(
        r"(?:closes|fixes|resolves|refs) #([1-9][0-9]{0,9})",
        lines[1],
        flags=re.IGNORECASE,
    )
    return int(match[1]) if match else None


BRANCH = re.compile(
    r"(?:feat|feature|refact|refactor|docs|bugFix|bugfix|fix|hotfix|test|chore|ci|build|perf|style|release|revert)"
    r"/[a-z0-9]+(?:-[a-z0-9]+)*"
)


RESERVED_NAME = re.compile(r"codex|claude", re.IGNORECASE)


def check_branch(branch, author=""):
    dependency = author == "dependabot[bot]" and branch.startswith("dependabot/")
    if RESERVED_NAME.search(branch) or not (BRANCH.fullmatch(branch) or dependency):
        sys.exit("Use a task-based branch such as feat/123-export-csv or bugFix/save-draft. See CONTRIBUTING.md.")


def github(path):
    result = subprocess.run(
        ["gh", "api", "--paginate", "--slurp", path],
        capture_output=True, text=True, check=False, timeout=60,
    )
    if result.returncode:
        sys.exit(f"Could not verify {path}. Check the issue number or retry the workflow.")
    pages = json.loads(result.stdout)
    if isinstance(pages[0], list):
        return [item for page in pages for item in page]
    return pages[0]


def check_policy(repo, pr, owner):
    author = pr["user"]["login"]
    check_branch(pr["head"]["ref"], author)
    if RESERVED_NAME.search(pr["title"] + "\n" + (pr.get("body") or "")):
        sys.exit("Keep the PR title and description focused on the change. Remove assistant names.")

    check_description(pr.get("body"))

    # The repository owner is the sole admin. Never infer privileges from the event sender.
    if author.casefold() == owner.casefold():
        return

    number = linked_issue(pr.get("body"))
    if not number:
        sys.exit("Put Closes #123 or Refs #123 under the opening ## Linked issue heading.")
    issue = github(f"repos/{repo}/issues/{number}")
    if "pull_request" in issue or issue["state"] != "open" or number >= pr["number"]:
        sys.exit("Link an open issue in this repository created before this PR.")

    reviews = github(f"repos/{repo}/pulls/{pr['number']}/reviews?per_page=100")
    decisions = [
        review for review in reviews
        if review["user"] and review["user"]["login"].casefold() == owner.casefold()
        and review["state"] in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}
    ]
    if not decisions or decisions[-1]["state"] != "APPROVED" or decisions[-1]["commit_id"] != pr["head"]["sha"]:
        sys.exit(f"Waiting for @{owner} to approve the latest commit.")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--branch":
        return check_branch(sys.argv[2])
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    if sys.argv[1:] == ["--description"]:
        return check_description(event["pull_request"].get("body"))
    repo = event["repository"]["full_name"]
    pr = github(f"repos/{repo}/pulls/{event['pull_request']['number']}")
    if pr["head"]["sha"] != event["pull_request"]["head"]["sha"]:
        sys.exit("The branch changed. Use the latest run.")
    check_policy(repo, pr, event["repository"]["owner"]["login"])


if __name__ == "__main__":
    main()
