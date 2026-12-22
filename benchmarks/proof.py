"""Record a keyless offline run and local context measurements."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from benchmarks.context import benchmark

ROOT = Path(__file__).resolve().parents[1]
GATES = ("prd", "architecture", "merge", "deploy")


def proof():
    # Set the routing switch off for the local retrieval benchmark.
    os.environ["SHIPFACTORY_JEV"] = "0"
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)

        def cli(*args):
            return subprocess.run(
                [str(ROOT / "shipfactory"), *args], cwd=directory,
                env={"PATH": os.environ["PATH"], "SHIPFACTORY_JEV": "0"},
                capture_output=True, text=True, check=True, timeout=30,
            )

        started = time.monotonic()
        cli("run", "--issue", "42", "--fail-once")
        folder = next((directory / ".factory" / "runs").iterdir())
        approved = []
        for gate in GATES:
            cli("approve", folder.name, gate)
            approved.append(gate)
        state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
        qa = (folder / "QA_REPORT.md").read_text(encoding="utf-8")
        if state["status"] != "complete" or not qa.startswith("PASS") or state["fixes"] != 1:
            raise RuntimeError("Offline proof did not meet its expected outcomes.")
        return {
            "scenario": "synthetic CSV header repair",
            "status": state["status"], "gates_approved": approved, "fixes": state["fixes"],
            "qa": qa.strip(), "actual_cost_cents": 0, "duration_seconds": round(time.monotonic() - started, 3),
            "context_retrieval": list(benchmark()),
        }


if __name__ == "__main__":
    print(json.dumps(proof(), indent=2))
