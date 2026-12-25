"""Private, disposable SQLite index. Checkpoints remain authoritative."""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import re
import stat
import sys

from . import dashboard, telemetry

IDENTIFIER = re.compile("[0-9a-f]{12}")
ROOT = Path(".factory")
SUMMARY = ("run_id", "status", "updated", "fixes", "spent", "budget", "events_omitted")


def private(path, directory=False):
    info = path.lstat()
    valid = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    if not valid or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Unsafe history storage.")


@contextmanager
def database(root):
    import sqlite3

    directory = root / "history"
    path = directory / "runs.sqlite3"
    if root.is_symlink() or (root / "runs").is_symlink():
        raise ValueError("Unsafe run root.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    private(directory, directory=True)
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        pass
    private(path)
    for suffix in ("-journal", "-wal", "-shm"):
        try:
            private(Path(str(path) + suffix))
        except FileNotFoundError:
            pass
    try:
        with closing(sqlite3.connect(path, timeout=0.4)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY, status TEXT, updated TEXT, fixes INTEGER,
                spent INTEGER, budget INTEGER, events_omitted INTEGER)""")
            db.execute("""CREATE TABLE IF NOT EXISTS activity (
                run_id TEXT, actor TEXT, tool TEXT, outcome TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS by_run ON activity(run_id, actor, tool, outcome)")
            db.execute("CREATE INDEX IF NOT EXISTS recent ON runs(updated DESC, run_id)")
            yield db
    except sqlite3.Error:
        raise ValueError("Local history unavailable.") from None


def index(db, run_id, view):
    rows = view["events"]
    updated = rows[-1]["timestamp"] if rows else None
    db.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?)",
               (run_id, view["status"], updated, view["fixes"], view["spent"], view["budget"], view["events_omitted"]))
    db.execute("DELETE FROM activity WHERE run_id=?", (run_id,))
    activity = {(row["actor"], row.get("tool"), row.get("outcome")) for row in rows if row["actor"]}
    db.executemany("INSERT INTO activity VALUES (?,?,?,?)", ((run_id, *row) for row in activity))


def record(folder, state):
    root = folder.parent.parent
    if root.name != ".factory" or folder.parent.name != "runs" or not IDENTIFIER.fullmatch(folder.name):
        return
    try:
        view = dashboard.project_state({key: state.get(key) for key in ("status", "events", "fixes", "spent", "budget")})
        with database(root) as db:
            index(db, folder.name, view)
    except (ImportError, ValueError, OSError, TypeError, OverflowError, RecursionError):
        print("Local history unavailable. Retry with history --rebuild.", file=sys.stderr)


def rebuild(db):
    # Hold the write transaction while reading so a concurrent checkpoint writer
    # can refresh this index after the rebuild, never the other way around.
    db.execute("DELETE FROM activity")
    db.execute("DELETE FROM runs")
    runs = ROOT / "runs"
    skipped = 0
    if runs.is_dir():
        for folder in runs.iterdir():
            if IDENTIFIER.fullmatch(folder.name):
                try:
                    view = dashboard.read_state(folder.name)
                except (ValueError, OSError, TypeError, RecursionError, KeyError, AttributeError, OverflowError):
                    skipped += 1
                    continue
                index(db, folder.name, view)
    if skipped:
        print(f"Skipped {skipped} unavailable checkpoints.", file=sys.stderr)


def search(db, args):
    filters, params = [], []
    for field in ("run_id", "status"):
        value = getattr(args, field)
        if value:
            filters.append(field + " = ?")
            params.append(value)
    activity = ["activity.run_id = runs.run_id"]
    for field in ("actor", "tool", "outcome"):
        value = getattr(args, field)
        if value:
            activity.append(field + " = ?")
            params.append(value)
    if len(activity) > 1:
        filters.append("EXISTS (SELECT 1 FROM activity WHERE " + " AND ".join(activity) + ")")
    where = " AND ".join(filters) or "1"
    query = "SELECT " + ",".join(SUMMARY) + " FROM runs WHERE " + where + " ORDER BY updated DESC, run_id LIMIT ?"
    for row in db.execute(query, (*params, args.limit)):
        # Treat the on-disk cache as untrusted even in a private working directory.
        run_id, status, stamp, *counts = row
        if not isinstance(run_id, str) or not IDENTIFIER.fullmatch(run_id) or status not in dashboard.STATUSES:
            continue
        yield dict(zip(SUMMARY, (run_id, status, dashboard.timestamp(stamp), *map(dashboard.count, counts))))


def register(commands):
    parser = commands.add_parser("history", help="Search this workspace's private SQLite run history")
    parser.add_argument("--rebuild", action="store_true", help="Refresh from existing local checkpoints")
    parser.add_argument("--run-id")
    parser.add_argument("--status", choices=sorted(dashboard.STATUSES))
    parser.add_argument("--actor", choices=sorted(dashboard.ACTORS))
    parser.add_argument("--tool", choices=sorted(telemetry.TOOLS))
    parser.add_argument("--outcome", choices=sorted(telemetry.OUTCOMES))
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--json", action="store_true")


def dispatch(args, parser):
    if not 1 <= args.limit <= 100 or (args.run_id is not None and not IDENTIFIER.fullmatch(args.run_id)):
        parser.error("Choose a limit of 1–100 and a 12-character run ID.")
    try:
        with database(ROOT) as db:
            if args.rebuild or not db.execute("SELECT 1 FROM runs LIMIT 1").fetchone():
                rebuild(db)
            rows = list(search(db, args))
    except (ImportError, OSError, ValueError, TypeError, OverflowError):
        parser.error("History unavailable. Check Python SQLite support, private storage and locks.")
    if args.json:
        print(json.dumps(rows))
    elif not rows:
        print("No matching runs.")
    else:
        print("RUN ID        STATUS       LAST EVENT (UTC)     REPAIRS   USED/CAP (cents)")
        for row in rows:
            stamp = (row["updated"] or "-")[:19]
            print(f"{row['run_id']}  {row['status']:<12} {stamp:19}  {row['fixes']!s:<9} {row['spent']}/{row['budget']}")
