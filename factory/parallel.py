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
