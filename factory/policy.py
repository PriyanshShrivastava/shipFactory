"""Validate optional run policy and authorize stage capabilities before execution."""
import json
import os
from pathlib import Path

CAPABILITIES = {"INTAKE": {"checkout"}, "DEVELOPMENT": {"edit"}, "QA_REPORT": {"test"}}
KNOWN = {"checkout", "edit", "test", "inference", "publish"}


def load(path, actors):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or set(raw) - {"allowed", "actor_cents"}:
        raise ValueError("Policy accepts allowed and actor_cents.")
    allowed = raw.get("allowed", sorted(KNOWN))
    budgets = raw.get("actor_cents", {})
    if not isinstance(allowed, list) or any(type(item) is not str or item not in KNOWN for item in allowed):
        raise ValueError("Unknown policy capability.")
    if not isinstance(budgets, dict) or any(
        actor not in actors or type(cap) is not int or cap < 0 for actor, cap in budgets.items()
    ):
        raise ValueError("Use registered actor names and nonnegative integer cent limits.")
    return {"allowed": sorted(set(allowed)), "actor_cents": budgets}


def authorize(state, actor, stage, cost):
    if "provider" in state and os.getenv("SHIPFACTORY_KILL_SWITCH") == "1":
        return "kill switch"
    rules = state.get("policy")
    if rules is None:
        return None
    required = CAPABILITIES.get(stage, set()).copy()
    if stage == "publish":
        required.add("publish")
    elif "provider" in state and stage not in {"INTAKE", "PR_READY"}:
        required.add("inference")
    missing = sorted(required - set(rules["allowed"]))
    if missing:
        return "denied capability " + ", ".join(missing)
    cap = rules["actor_cents"].get(actor)
    if cap is not None:
        used = sum(event.get("allowance_cents", 0) for event in state["events"] if event["actor"] == actor)
        if used + cost > cap:
            return "actor allowance exceeded"
    return None
