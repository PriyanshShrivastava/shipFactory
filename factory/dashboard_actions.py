"""Serialize terminal requests and paired browser decisions for a pinned local run."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import secrets
import select
import sys

from . import engine, policy, stage_view


def allowed(view):
    if view["status"] not in {"waiting", "paused"}:
        return []
    actions = ["cancel"]
    if view.get("permissions"):
        actions.append("revoke")
    if view["status"] == "waiting" and view["gate"] in engine.PLANNING.values():
        actions.append("approve")
        if view.get("brainstorm"):
            actions.append("reject")
    return actions


def confirm(prompt):
    print(prompt, flush=True)
    if not select.select([sys.stdin], [], [], 45)[0]:
        return ""
    return sys.stdin.readline(1802).strip()


class Controls:
    def __init__(self, run_id, read, pool: ThreadPoolExecutor, checkpoint=None):
        self.run_id = run_id
        self.read = read
        self.pool = pool
        self.pending = None
        self.checkpoint = checkpoint
        self.session = None
        self.sequence = 0

    def pair(self, session, code):
        value = confirm(f"Run {self.run_id}. Pair only your own browser to read private documents and "
                        "confirm planning decisions that can spend this run's allowance. "
                        "Enter the browser code within 45 seconds, or press Enter to decline.")
        if not secrets.compare_digest(value.encode(), code.encode()):
            return "Pairing declined or expired."
        self.session = session
        return "Browser paired. Review each decision before confirming."

    def review(self, data):
        """Authenticated private POST. No document or session identifier enters the event feed."""
        if not isinstance(data, dict) or set(data) - {
            "session", "action", "stage", "gate", "confirmed", "version", "revision", "suite"
        }:
            return None
        session, action = data.get("session"), data.get("action")
        if not isinstance(session, str) or not re.fullmatch("[0-9a-f]{64}", session):
            return None
        if action == "lock" and self.session and secrets.compare_digest(session, self.session):
            self.session = None
            return {}
        if self.pending is not None and not self.pending.done():
            return None
        if action == "pair":
            if set(data) != {"session", "action"}:
                return None
            code = secrets.token_hex(3)
            self.pending = self.pool.submit(self.pair, session, code)
            return {"code": code}
        if not self.session or not secrets.compare_digest(session, self.session):
            return None
        if action == "paired":
            return {"paired": True}
        view = self.read(self.run_id)
        if type(data.get("version")) is not int or data["version"] != view["version"]:
            return None
        stage = data.get("stage")
        if not isinstance(stage, str) or stage not in engine.STAGES:
            return None
        state = self.checkpoint(self.run_id)
        if len(state["events"]) != view["version"]:
            return None
        doc = stage_view.document(state, stage)
        if action == "read":
            return {"document": doc}
        if doc is None or engine.PLANNING.get(stage) != view["gate"]:
            return None
        revision, test = stage_view.validate_decision(view, data)
        self.sequence += 1
        self.pending = self.pool.submit(self.decide, view, action, revision, test)
        return {"submitted": True}

    def decide(self, view, action, revision, test):
        try:
            folder = Path.cwd() / ".factory" / "runs" / self.run_id
            engine.execute(folder, action, view["gate"], revision=revision, test=test,
                           dashboard=True, expected_version=view["version"])
            return "Decision recorded. Check the current stage."
        except Exception:
            return "Decision stopped. Check the latest checkpoint before retrying."

    def describe(self, view):
        view["actions"] = allowed(view)
        view["decisions"] = self.sequence
        view["busy"] = self.pending is not None and not self.pending.done()
        view["capabilities"] = sorted(policy.SCOPED) if "revoke" in view["actions"] else []
        if self.pending is not None:
            if not self.pending.done():
                view["action_status"] = "Check the dashboard terminal for confirmation or progress."
                view["actions"] = []
            else:
                view["action_status"] = self.pending.result()

    def submit(self, data):
        if self.pending is not None and not self.pending.done():
            return False
        if not isinstance(data, dict) or set(data) - {"action", "version", "actor", "capability"}:
            return False
        view = self.read(self.run_id)
        action = data.get("action")
        if action not in allowed(view) or data.get("version") != view["version"]:
            return False
        actor, capability = data.get("actor"), data.get("capability")
        if action == "revoke":
            if actor not in engine.STAGES.values() or not isinstance(capability, str) or capability not in policy.SCOPED:
                return False
        elif actor is not None or capability is not None:
            return False
        self.pending = self.pool.submit(self.apply, view, action, actor, capability)
        return True

    def apply(self, view, action, actor, capability):
        gate = view["gate"]
        target = f"{actor} {capability}" if action == "revoke" else gate or view["status"]
        request = f"{action} {target}"
        try:
            answer = confirm(f"Run {self.run_id}. Type '{request}' within 45 seconds to confirm. "
                             "Planning decisions can start provider calls under the run allowance. "
                             "Long plans share only their beginning and end with downstream roles.")
            if answer != request:
                return "Request declined or expired."
            test = None
            if action == "approve" and view.get("guided") and gate == "sprint":
                test = confirm("Enter a trusted test command within 45 seconds. Execution requires separate approval.")
                if not test:
                    return "No test command received. Sprint retained."
            feedback = None
            if action == "reject":
                feedback = confirm("Enter revision feedback within 45 seconds, without credentials.")
                if not feedback:
                    return "No feedback received. Plan retained."
            if self.read(self.run_id)["version"] != view["version"]:
                return "Run changed. Review the latest checkpoint."
            folder = Path.cwd() / ".factory" / "runs" / self.run_id
            engine.execute(folder, action, gate, actor=actor, capability=capability, revision=feedback,
                           dashboard=True, expected_version=view["version"], test=test)
            return "Action recorded. Check the latest run status."
        except Exception:
            # Exceptions can contain local paths, command details or provider output.
            return "Action could not complete. Check the run locally before retrying."
