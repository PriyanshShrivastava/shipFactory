"""Serialize terminal requests and paired browser decisions for a pinned local run."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import re
import secrets
import select
import sys

from . import engine, policy, providers, stage_view


def allowed(view):
    if view["status"] not in {"waiting", "paused"}:
        return []
    actions = ["cancel"]
    if view.get("permissions"):
        actions.extend(["revoke", "hold", "restore"])
    if (view["status"] == "paused" and not view["gate"] and view.get("next") in engine.STAGES
            and view["next"] not in {"INTAKE", "QA_REPORT"}):
        actions.append("retry")
    if view["status"] == "waiting" and view["gate"] in engine.PLANNING.values():
        actions.append("approve")
        if view.get("brainstorm"):
            actions.append("reject")
    return actions


def missing_key(view):
    name = view.get("provider")
    if name in providers.APIS and name != "local":
        variable = providers.APIS[name][0]
        if not os.environ.get(variable, "").strip():
            return variable
    return None


def confirm(prompt):
    print(prompt, flush=True)
    if not select.select([sys.stdin], [], [], 45)[0]:
        return ""
    return sys.stdin.readline(1802).strip()


class Controls:
    def __init__(self, run_id, read, pool: ThreadPoolExecutor, checkpoint=None, preview_port=None, *,
                 writable=True, manual=True):
        self.writable = writable
        self.manual = manual
        self.run_id = run_id
        self.read = read
        self.pool = pool
        self.pending = None
        self.checkpoint = checkpoint
        self.preview_port = preview_port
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
            "session", "action", "stage", "gate", "confirmed", "version", "revision", "suite", "before", "edition", "page"
        }:
            return None
        session, action = data.get("session"), data.get("action")
        if not isinstance(session, str) or not re.fullmatch("[0-9a-f]{64}", session):
            return None
        if action != "read" and ("edition" in data or "page" in data):
            return None
        if not self.writable and action not in ("read", "lock", "earlier"):
            return None
        if action == "lock" and self.session and secrets.compare_digest(session, self.session):
            self.session = None
            return {}
        if action in {"interrupt", "earlier"}:
            if not self.session or not secrets.compare_digest(session, self.session):
                return None
            view = self.read(self.run_id)
            if type(data.get("version")) is not int or data["version"] != view["version"]:
                return None
            if action == "earlier":
                from .dashboard import history_page
                end = data.get("before")
                if type(end) is not int or not 0 < end <= view["version"]:
                    return None
                state = self.checkpoint(self.run_id)
                if len(state["events"]) != view["version"]:
                    return None
                return history_page(state["events"], end)
            if (data.get("confirmed") is not True or view["status"] != "running" or view["provider"] == "mock"
                    or not view["executions"] or view["executions"][-1]["outcome"] != "running"
                    or data.get("stage") != view["executions"][-1]["stage"]
                    or data["stage"] in {"INTAKE", "PR_READY"}):
                return None
            folder = Path.cwd() / ".factory" / "runs" / self.run_id
            (folder / f".pause-{view['version']}").mkdir(mode=0o700, exist_ok=True)
            return {"requested": True}
        if "before" in data or (action != "read" and self.pending is not None and not self.pending.done()):
            return None
        if action == "pair":
            if not self.manual or set(data) != {"session", "action"}:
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
        if action == "read":
            edition, page = data.get("edition", 0), data.get("page", 0)
            choices = stage_view.editions(state, stage)
            if (type(edition) is not int or not 0 <= edition < len(choices)
                    or type(page) is not int or not 0 <= page <= 350):
                return None
            doc = stage_view.document(state, stage, key=choices[edition][0], page=page)
            result = {"document": doc, "editions": [label for _, label in choices],
                      "stages": stage_view.saved_stages(state)}
            if self.writable and (variable := missing_key(view)):
                result["requiredVariable"] = variable
            if self.preview_port and stage in {"DESIGN", "DEVELOPMENT", "QA_REPORT", "PR_READY"}:
                result["previewPort"] = self.preview_port
            if stage == "PR_READY":
                target, url = state.get("github"), state.get("pr_url")
                if (isinstance(target, str) and re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]+", target)
                        and len(target) <= 140 and stage_view.sanitize(target) == target
                        and target.split("/")[1] not in (".", "..") and isinstance(url, str)
                        and re.fullmatch(r"https://github.com/" + re.escape(target) + r"/pull/[1-9][0-9]{0,9}", url)):
                    result["pull"] = url
            return result
        if action in ("approve", "reject") and missing_key(view):
            return None
        if stage_view.document(state, stage) is None or engine.PLANNING.get(stage) != view["gate"]:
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
        view["manual"] = self.manual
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
        if not self.writable or not isinstance(data, dict):
            return False
        if not self.manual:
            session = data.get("session")
            if (not self.session or not isinstance(session, str) or not session.isascii()
                    or not secrets.compare_digest(self.session, session)
                    or data.get("action") in ("approve", "reject")):
                return False
            data = {k: v for k, v in data.items() if k != "session"}
        if self.pending is not None and not self.pending.done():
            return False
        if set(data) - {"action", "version", "actor", "capability"}:
            return False
        view = self.read(self.run_id)
        action = data.get("action")
        if action in ("approve", "reject", "retry") and missing_key(view):
            return False
        if action not in allowed(view) or data.get("version") != view["version"]:
            return False
        actor, capability = data.get("actor"), data.get("capability")
        if action in {"revoke", "hold", "restore"}:
            if actor not in engine.STAGES.values() or not isinstance(capability, str) or capability not in policy.SCOPED:
                return False
        elif actor is not None or capability is not None:
            return False
        self.pending = self.pool.submit(self.apply, view, action, actor, capability)
        return True

    def apply(self, view, action, actor, capability):
        gate = view["gate"]
        target = f"{actor} {capability}" if actor else gate or view["status"]
        if action == "retry":
            target = view["next"]
        request = f"{action} {target}"
        try:
            answer = confirm(f"Run {self.run_id}. Type '{request}' within 45 seconds to confirm. "
                             "Planning decisions and retries may spend allowance and edit isolated files. "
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
