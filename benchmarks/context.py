"""Run from repository root with python3 -m benchmarks.context."""
import argparse
import json
import math
import time

from factory.context import pack

TASKS = {
    "small": ("Rename export heading", ["export.py"]),
    "medium": ("Handle invoice pagination and retry", ["invoice.py", "pagination.py", "retry.py"]),
    "risky": ("Verify permission boundaries and migration rollback", ["permission.py", "migration.py"]),
}


def benchmark(use_jev=False):
    for size, (query, expected) in TASKS.items():
        names = expected + [f"notes{i}.md" for i in range(20)]
        files = [(name, "unrelated line\n" * 100 + name) for name in names]
        for mode in (["baseline", "ranked", "jev"] if use_jev else ["baseline", "ranked"]):
            start = time.perf_counter()
            state = dict(task=query, artifacts={}, fixes=0, provider="local", model="fixture")
            if mode == "jev":
                from factory.decisions import route
                route(state, "DEVELOPMENT", "developer", "")
            if mode == "baseline":
                context = json.dumps(files)
            else:
                context = pack(state, "DEVELOPMENT", files)
            yield {"task": size, "mode": mode, "tokens_estimate": math.ceil(len(context.encode()) / 4),
                   "time_ms": round((time.perf_counter() - start) * 1000, 3),
                   "cost_cents": None if mode == "jev" else 0,
                   "retrieval_tests_passed": sum(name in context for name in expected),
                   "retrieval_tests": len(expected), "review_findings": None, "human_corrections": None,
                   "decisions": state.get("decisions", [])}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--jev", action="store_true")
    print(json.dumps(list(benchmark(parser.parse_args().jev)), indent=2))
