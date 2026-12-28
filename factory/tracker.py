"""Explicit, deterministic issue claims and safe status updates."""
import json
import os
import stat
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
        self.repo = repo.casefold()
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
                and not any(label["name"].casefold() == "blocked" for label in item["labels"])]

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
                        or any(label["name"].casefold() == "blocked" for label in labels["nodes"])):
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
    path = path.parent.resolve() / path.name
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
            raise ValueError("Choose a private regular lease database.")
        if info.st_mode & 0o077:
            raise ValueError("Set your lease database permissions to 0600 before opening it.")
    finally:
        os.close(fd)
    connection = sqlite3.connect(path, timeout=10)
    connection.execute("""CREATE TABLE IF NOT EXISTS leases (
        repo TEXT, issue INTEGER, token TEXT, expires INTEGER, run_id TEXT,
        PRIMARY KEY (repo, issue))""")
    connection.execute("""CREATE TABLE IF NOT EXISTS completed (
        repo TEXT COLLATE NOCASE, issue INTEGER, run_id TEXT, PRIMARY KEY(repo, issue))""")
    connection.execute("""CREATE TABLE IF NOT EXISTS receipts (
        receipt TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL)""")
    return connection


def claim(tracker, db, ttl, now):
    # Fetch outside the write lock. The unique key serializes competing claims.
    for issue in tracker.ready():
        token = uuid.uuid4().hex
        with db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM completed WHERE repo=? AND issue=?", (tracker.repo, issue)).fetchone():
                continue
            db.execute("DELETE FROM leases WHERE repo=? COLLATE NOCASE AND issue=? AND expires<=?",
                       (tracker.repo, issue, now))
            if db.execute("SELECT 1 FROM leases WHERE repo=? COLLATE NOCASE AND issue=?",
                          (tracker.repo, issue)).fetchone():
                continue
            result = db.execute("INSERT OR IGNORE INTO leases VALUES (?, ?, ?, ?, NULL)",
                                (tracker.repo, issue, token, now + ttl))
            if result.rowcount:
                db.execute("DELETE FROM receipts WHERE token NOT IN (SELECT token FROM leases)")
                receipt = uuid.uuid4().hex
                db.execute("INSERT INTO receipts VALUES (?, ?)", (receipt, token))
                return {"issue": issue, "lease": f"local-{receipt}", "expires": now + ttl}
    return None


def renew(db, repo, issue, token, now, ttl):
    if re.fullmatch(r"local-[0-9a-f]{32}", token):
        row = db.execute("SELECT token FROM receipts WHERE receipt=?", (token[6:],)).fetchone()
        if not row:
            raise ValueError("Lease has expired or belongs to a different worker.")
        token = row[0]
    result = db.execute("UPDATE leases SET expires=? WHERE repo=? COLLATE NOCASE AND issue=? AND token=? AND expires>?",
                        (now + ttl, repo, issue, token, now))
    if result.rowcount != 1:
        raise ValueError("Lease has expired or belongs to a different worker.")


def sync(tracker, db, state, token, now, ttl):
    run_id = state.get("id", "")
    issue = state.get("issue")
    status = state.get("status")
    if (str(state.get("github")).casefold() != tracker.repo.casefold() or not re.fullmatch(r"[a-f0-9]{12}", run_id)
            or type(issue) is not int or issue < 1 or status not in STATUS):
        raise ValueError("Use a tracked run from the selected repository.")
    with db:
        renew(db, tracker.repo, issue, token, now, ttl)
        lease = db.execute("SELECT run_id FROM leases WHERE repo=? COLLATE NOCASE AND issue=?",
                           (tracker.repo, issue)).fetchone()
        if lease[0] and lease[0] != run_id:
            raise ValueError("This lease already belongs to another run.")
        db.execute("UPDATE leases SET run_id=? WHERE repo=? COLLATE NOCASE AND issue=?", (run_id, tracker.repo, issue))
        if db.execute("SELECT 1 FROM completed WHERE repo=? AND issue=?", (tracker.repo, issue)).fetchone():
            return
        tracker.sync(issue, run_id, status)
        if status == "complete":
            db.execute("INSERT INTO completed VALUES (?, ?, ?)", (tracker.repo, issue, run_id))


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
    requeue = modes.add_parser("requeue", help="Release a completed local claim for another review")
    requeue.add_argument("issue", type=int)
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
            elif args.mode == "requeue":
                with db:
                    deleted = db.execute("DELETE FROM completed WHERE repo=? AND issue=?", (tracker.repo, args.issue))
                    if deleted.rowcount != 1:
                        raise ValueError("Only completed work can be requeued.")
                    db.execute("DELETE FROM leases WHERE repo=? COLLATE NOCASE AND issue=?", (tracker.repo, args.issue))
                print("Released locally. Normal issue readiness still applies.")
            elif args.mode == "heartbeat":
                with db:
                    renew(db, tracker.repo, args.issue, args.lease, now, args.ttl)
                print("Lease renewed.")
            else:
                if not re.fullmatch(r"[a-f0-9]{12}", args.run_id):
                    raise ValueError("Use a run ID.")
                from .dashboard import checkpoint
                state = checkpoint(args.run_id)
                if state.get("id") != args.run_id:
                    raise ValueError("Run ID does not match the checkpoint.")
                sync(tracker, db, state, args.lease, now, args.ttl)
                print("Issue status synchronized.")
        finally:
            db.close()
    except (OSError, ValueError, subprocess.TimeoutExpired, sqlite3.Error, KeyError, TypeError):
        sys.exit("Tracker unavailable. Check access, lease expiry, checkpoint, queue and private database mode 0600.")
