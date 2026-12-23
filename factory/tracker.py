"""Explicit, deterministic issue claims and safe status updates."""
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
import uuid

READY = "ready"
PROJECT_ITEMS = """
query($project: ID!, $field: String!, $endCursor: String) {
  node(id: $project) {
    ... on ProjectV2 {
      items(first: 100, after: $endCursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          isArchived
          status: fieldValueByName(name: $field) {
            ... on ProjectV2ItemFieldSingleSelectValue { name }
          }
          content {
            ... on Issue {
              number createdAt state
              repository { nameWithOwner }
              assignees(first: 1) { totalCount }
              labels(first: 100) {
                nodes { name }
                pageInfo { hasNextPage }
              }
            }
          }
        }
      }
    }
  }
}
"""
STATUS = {
    "waiting": "Waiting for a human decision",
    "paused": "Paused",
    "running": "In progress",
    "budget_stop": "Blocked by the run budget",
    "fix_limit": "Blocked by the repair limit",
    "cancelled": "Cancelled",
    "complete": "Run finished. Maintainer review and issue closure are separate.",
}


class GitHub:
    def __init__(self, repo, project=None, project_field="Status", project_ready="Ready"):
        if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo):
            raise ValueError("Use owner/repo.")
        if project and not re.fullmatch(r"[A-Za-z0-9-]+/[1-9][0-9]*", project):
            raise ValueError("Use --project OWNER/NUMBER.")
        self.repo = repo
        self.project = project
        self.project_field = project_field
        self.project_ready = project_ready

    def get(self, path, *args):
        cmd = ["gh", "api", f"repos/{self.repo}/{path}", *args]
        return self.read_json(cmd)

    @staticmethod
    def read_json(cmd):
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise ValueError("Tracker request failed. Check GitHub authentication and issue permissions.")
        return json.loads(result.stdout)

    def ready(self):
        if self.project:
            return self.ready_from_project()
        pages = self.get("issues?state=open&labels=ready&sort=created&direction=asc&per_page=100",
                         "--paginate", "--slurp")
        return [item["number"] for page in pages for item in page
                if "pull_request" not in item and not item["assignees"]
                and not any(label["name"] == "blocked" for label in item["labels"])]

    def ready_from_project(self):
        owner, number = self.project.split("/")
        project = self.read_json(["gh", "project", "view", number, "--owner", owner, "--format", "json"])
        pages = self.read_json([
            "gh", "api", "graphql", "--paginate", "--slurp", "-f", "query=" + PROJECT_ITEMS,
            "-f", "project=" + project["id"], "-f", "field=" + self.project_field,
        ])
        eligible = {}
        for page in pages:
            node = page.get("data", {}).get("node")
            if page.get("errors") or not node or "items" not in node:
                raise ValueError("Cannot read project items. Verify Projects read access.")
            for item in node["items"]["nodes"]:
                if not item or item["isArchived"] or (item["status"] or {}).get("name") != self.project_ready:
                    continue
                issue = item["content"] or {}
                if "number" not in issue or issue["state"] != "OPEN":
                    continue
                if issue["repository"]["nameWithOwner"].casefold() != self.repo.casefold():
                    continue
                labels = issue["labels"]
                if (issue["assignees"]["totalCount"] or labels["pageInfo"]["hasNextPage"]
                        or any(label["name"] == "blocked" for label in labels["nodes"])):
                    continue
                eligible[issue["number"]] = issue["createdAt"]
        return sorted(eligible, key=lambda number: (eligible[number], number))

    def sync(self, issue, run_id, status):
        marker = f"<!-- shipfactory-status {run_id} -->"
        body = f"{marker}\n**ShipFactory** · {STATUS[status]}"
        # Use the authenticated identity. An issue participant cannot forge ownership.
        result = subprocess.run(["gh", "api", "user", "--jq", ".login"],
                                capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise ValueError("Check GitHub authentication.")
        pages = self.get(f"issues/{issue}/comments?per_page=100", "--paginate", "--slurp")
        for comment in (item for page in pages for item in page):
            if comment["user"]["login"] == result.stdout.strip() and comment["body"].startswith(marker + "\n"):
                if comment["body"] != body:
                    self.get(f"issues/comments/{comment['id']}", "-X", "PATCH", "-f", f"body={body}")
                return
        self.get(f"issues/{issue}/comments", "-X", "POST", "-f", f"body={body}")


def database(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.execute("""CREATE TABLE IF NOT EXISTS leases (
        repo TEXT, issue INTEGER, token TEXT, expires INTEGER, run_id TEXT,
        PRIMARY KEY (repo, issue))""")
    return connection


def claim(tracker, db, ttl, now):
    # Fetch outside the write lock. The unique key serializes competing claims.
    for issue in tracker.ready():
        token = uuid.uuid4().hex
        with db:
            db.execute("DELETE FROM leases WHERE repo=? AND issue=? AND expires<=?",
                       (tracker.repo, issue, now))
            result = db.execute("INSERT OR IGNORE INTO leases VALUES (?, ?, ?, ?, NULL)",
                                (tracker.repo, issue, token, now + ttl))
            if result.rowcount:
                return {"issue": issue, "lease": token, "expires": now + ttl}
    return None


def renew(db, repo, issue, token, now, ttl):
    result = db.execute("UPDATE leases SET expires=? WHERE repo=? AND issue=? AND token=? AND expires>?",
                        (now + ttl, repo, issue, token, now))
    if result.rowcount != 1:
        raise ValueError("Lease has expired or belongs to a different worker.")


def sync(tracker, db, state, token, now, ttl):
    run_id = state.get("id", "")
    issue = state.get("issue")
    status = state.get("status")
    if (state.get("github") != tracker.repo or not re.fullmatch(r"[a-f0-9]{12}", run_id)
            or type(issue) is not int or issue < 1 or status not in STATUS):
        raise ValueError("Use a tracked run from the selected repository.")
    with db:
        renew(db, tracker.repo, issue, token, now, ttl)
        lease = db.execute("SELECT run_id FROM leases WHERE repo=? AND issue=?",
                           (tracker.repo, issue)).fetchone()
        if lease[0] and lease[0] != run_id:
            raise ValueError("This lease already belongs to another run.")
        db.execute("UPDATE leases SET run_id=? WHERE repo=? AND issue=?", (run_id, tracker.repo, issue))
        tracker.sync(issue, run_id, status)


def register(commands):
    tracker = commands.add_parser("tracker", help="Claim and sync a ready GitHub issue")
    tracker.add_argument("--repo", required=True)
    tracker.add_argument("--project", help="Read ready items from a GitHub project OWNER/NUMBER")
    tracker.add_argument("--project-field", default="Status", help="Single-select field for readiness")
    tracker.add_argument("--project-ready", default="Ready", help="Ready option in the project field")
    tracker.add_argument("--lease-db", type=Path,
                         default=Path.home() / ".local/state/shipfactory/leases.sqlite")
    tracker.add_argument("--ttl", type=int, default=1800)
    modes = tracker.add_subparsers(dest="mode", required=True)
    modes.add_parser("claim")
    heartbeat = modes.add_parser("heartbeat")
    heartbeat.add_argument("issue", type=int)
    heartbeat.add_argument("--lease", required=True)
    status = modes.add_parser("sync")
    status.add_argument("run_id")
    status.add_argument("--lease", required=True)


def dispatch(args):
    try:
        tracker = GitHub(args.repo, args.project, args.project_field, args.project_ready)
        if not 60 <= args.ttl <= 86400:
            raise ValueError("Lease TTL must be 60–86400 seconds.")
        db = database(args.lease_db)
        now = int(time.time())
        try:
            if args.mode == "claim":
                selected = claim(tracker, db, args.ttl, now)
                print(json.dumps(selected) if selected else "No ready issues.")
            elif args.mode == "heartbeat":
                with db:
                    renew(db, tracker.repo, args.issue, args.lease, now, args.ttl)
                print("Lease renewed.")
            else:
                if not re.fullmatch(r"[a-f0-9]{12}", args.run_id):
                    raise ValueError("Use a run ID.")
                path = Path(".factory/runs") / args.run_id / "state.json"
                state = json.loads(path.read_text(encoding="utf-8"))
                if state.get("id") != args.run_id:
                    raise ValueError("Run ID does not match the checkpoint.")
                sync(tracker, db, state, args.lease, now, args.ttl)
                print("Issue status synchronized.")
        finally:
            db.close()
    except (OSError, ValueError, subprocess.TimeoutExpired, sqlite3.Error) as exc:
        sys.exit(str(exc))
