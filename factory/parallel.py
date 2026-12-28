"""Resume independent runs with a bounded number of concurrent workers."""
from concurrent.futures import ThreadPoolExecutor
import json
import re


def resume(root, run_ids, jobs, execute):
    if not 1 <= jobs <= 8:
        raise ValueError("Choose between one and eight workers.")
    if len(set(run_ids)) != len(run_ids):
        raise ValueError("List each run only once.")
    folders = []
    for run_id in run_ids:
        folder = root / run_id
        if not re.fullmatch("[a-f0-9]{12}", run_id) or folder.is_symlink() or not folder.is_dir():
            raise ValueError(f"Unknown run ID: {run_id}")
        folders.append(folder)

    def worker(folder):
        try:
            state = execute(folder, "status")
            if state["status"] in {"waiting", "cancelled", "complete", "fix_limit", "budget_stop"}:
                return state["id"], state["status"]
            state = execute(folder, "resume")
            return state["id"], state["status"]
        except Exception:
            # Provider and repository errors can contain task or credential details.
            return folder.name, "error"

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = dict(pool.map(worker, folders))
    print(json.dumps(results, indent=2))
    return any(result in {"error", "fix_limit", "budget_stop"} for result in results.values())


def supersede(old, new):
    """Request cancellation only for matching linked work, never authorize the replacement."""
    from pathlib import Path
    from . import dashboard, engine

    if old == new or not all(re.fullmatch("[0-9a-f]{12}", key) for key in (old, new)):
        raise ValueError("Choose two distinct run IDs.")
    previous, replacement = (dashboard.checkpoint(key) for key in (old, new))
    if (previous.get("id") != old or replacement.get("id") != new or not previous.get("github")
            or any(previous.get(key) != replacement.get(key) for key in ("github", "issue", "base"))
            or replacement.get("status") not in {"running", "paused", "waiting"}
            or previous.get("pr_url") or replacement.get("pr_url")):
        raise ValueError("Choose unpublished runs for the same GitHub repository, base and issue.")
    if previous["status"] == "cancelled":
        return "Already cancelled"
    result = engine.request_cancel(Path.cwd() / ".factory" / "runs" / old)
    return "Cancellation requested" if result is None else "Cancelled"


def conflicts(repo, first, second):
    """Evaluate two committed revisions in a disposable bare clone without touching the index."""
    import os
    import subprocess
    import tempfile

    if (not repo.is_dir() or repo.is_symlink() or first == second or
            not all(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", ref) for ref in (first, second))):
        raise ValueError("Use a trusted checkout and two distinct full commit identifiers.")
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(PATH=os.environ["PATH"], HOME=tmp, GIT_CONFIG_NOSYSTEM="1",
                   GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0")
        def git(*args):
            return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args],
                                  cwd=tmp, env=env, timeout=60, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        if git("clone", "--no-local", "--bare", "--", str(repo.resolve()), "check.git"):
            raise ValueError("Cannot prepare an isolated conflict check.")
        for ref in (first, second):
            if git("-C", "check.git", "cat-file", "-e", ref + "^{commit}"):
                raise ValueError("Select reachable commits from local branches.")
        code = git("-C", "check.git", "merge-tree", "--write-tree", first, second)
        if code not in (0, 1):
            raise ValueError("Cannot evaluate the merge. Check for common history and Git 2.38+.")
        return bool(code)
