"""Validate optional run policy and authorize stage capabilities before execution."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from fnmatch import fnmatchcase
import json
import os
import re
from pathlib import Path

from .providers import redact

CAPABILITIES = {"INTAKE": {"checkout"}, "DEVELOPMENT": {"edit"}, "QA_REPORT": {"test"}}
KNOWN = {"checkout", "edit", "test", "inference", "publish"}


def load(path, actors):
    with Path(path).open("rb") as file:
        payload = file.read(65537)
    if len(payload) > 65536:
        raise ValueError("Policy exceeds 64 KiB.")
    raw = json.loads(payload)
    if isinstance(raw, dict) and raw.get("version") == 2:
        return load_scoped(raw, actors)
    if not isinstance(raw, dict) or set(raw) - {"allowed", "actor_cents"}:
        raise ValueError("Policy accepts allowed and actor_cents.")
    allowed = raw.get("allowed", sorted(KNOWN))
    budgets = raw.get("actor_cents", {})
    if not isinstance(allowed, list) or any(type(item) is not str or item not in KNOWN for item in allowed):
        raise ValueError("Unknown policy capability.")
    validate_budgets(budgets, actors)
    return {"allowed": sorted(set(allowed)), "actor_cents": budgets}


def validate_budgets(budgets, actors):
    if not isinstance(budgets, dict) or any(
        actor not in actors or type(cap) is not int or cap < 0 for actor, cap in budgets.items()
    ):
        raise ValueError("Use registered actor names and nonnegative integer cent limits.")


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
    missing = [] if scoped(state) else sorted(required - set(rules["allowed"]))
    if missing:
        return "denied capability " + ", ".join(missing)
    cap = rules.get("actor_cents", {}).get(actor)
    if cap is not None:
        used = sum(event.get("allowance_cents", 0) for event in state["events"] if event["actor"] == actor)
        if used + cost > cap:
            return "actor allowance exceeded"
    return None


LAYERS = {"system", "organization", "repository", "run", "agent"}
SCOPED = KNOWN | {"read", "network", "github_read", "branch", "push", "create_pr", "spend", "secret", "handoff"}
RULE_FIELDS = {"actor", "capability", "effect", "repo", "branch", "provider", "paths", "argv", "expires"}


def scoped(state):
    return state.get("policy", {}).get("version") == 2


def load_scoped(raw, actors):
    layers = raw.get("layers")
    if (set(raw) - {"version", "layers", "actor_cents"} or
            not isinstance(layers, dict) or not layers or set(layers) - LAYERS):
        raise ValueError("Provide at least one recognized policy layer.")
    for rules in layers.values():
        if not isinstance(rules, list) or len(rules) > 200:
            raise ValueError("Each policy layer accepts up to 200 rules.")
        for rule in rules:
            validate_rule(rule, actors)
    budgets = raw.get("actor_cents", {})
    validate_budgets(budgets, actors)
    return raw


def validate_rule(rule, actors):
    if (not isinstance(rule, dict) or set(rule) - RULE_FIELDS or
            any(not isinstance(rule.get(field), str) for field in ("capability", "actor", "effect")) or
            rule["actor"] not in {*actors, "*"} or rule["capability"] not in SCOPED or
            rule["effect"] not in {"allow", "deny"}):
        raise ValueError("A rule needs a registered actor, supported capability and allow or deny effect.")
    for field in ("repo", "branch", "provider"):
        if field in rule and (not isinstance(rule[field], str) or
                              not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,179}", rule[field]) or
                              redact(rule[field]) != rule[field]):
            raise ValueError("Use an exact repository, branch or provider name.")
    if "paths" in rule:
        paths = rule["paths"]
        if (rule["capability"] not in {"read", "edit"} or not isinstance(paths, list) or
                not paths or len(paths) > 50 or any(
                    not isinstance(item, str) or not re.fullmatch(r"[A-Za-z0-9_*?./-]{1,180}", item)
                    or item.startswith("/") or ".." in item.split("/") or redact(item) != item for item in paths
                )):
            raise ValueError("Use relative path patterns for read and edit rules.")
    if "argv" in rule:
        argv = rule["argv"]
        if (rule["capability"] != "test" or not isinstance(argv, list) or not argv or len(argv) > 30
                or any(not isinstance(item, str) or not item or len(item) > 200
                       or item != redact(item) or any(ord(char) < 32 for char in item) for item in argv)):
            raise ValueError("Use an exact credential-free argument array for test rules.")
    elif rule["capability"] == "test" and rule["effect"] == "allow":
        raise ValueError("A test allowance must specify exact argv.")
    if "expires" in rule:
        if (rule["effect"] != "allow" or not isinstance(rule["expires"], str)
                or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", rule["expires"])):
            raise ValueError("Only allow rules can expire, using YYYY-MM-DDTHH:MM:SSZ.")
        datetime.fromisoformat(rule["expires"][:-1] + "+00:00")


def effective(state, actor, capability, *, path=None, argv=None, now=None, summarize_paths=False):
    """Deny wins. Every configured layer must contribute a matching allow."""
    if any((entry["actor"] in (actor, "*") and entry["capability"] == capability)
           for entry in state.get("revoked_permissions", [])):
        return "permission revoked"
    if {"actor": actor, "capability": capability} in state.get("held_permissions", []):
        return "permission held"
    if os.getenv("SHIPFACTORY_KILL_SWITCH") == "1":
        return "kill switch"
    now = now or datetime.now(timezone.utc)
    repo = state.get("github") or ("local" if state.get("source") else "new")
    target = {"repo": repo, "branch": state.get("base"), "provider": state.get("provider")}

    def matches(rule):
        return (rule["actor"] in (actor, "*") and rule["capability"] == capability
                and all(field not in rule or (rule[field].lower() == value.lower()
                        if field == "repo" else rule[field] == value) for field, value in target.items())
                and (summarize_paths or "paths" not in rule or path is not None and
                     any(fnmatchcase(path, pattern) for pattern in rule["paths"]))
                and ("argv" not in rule or rule["argv"] == argv)
                and ("expires" not in rule or now < datetime.fromisoformat(rule["expires"][:-1] + "+00:00")))

    needs_path = False
    for layer, rules in state["policy"]["layers"].items():
        matching = [rule for rule in rules if matches(rule)]
        if summarize_paths:
            # A path can only narrow a grant. Keep checking every layer for a hard block.
            scoped_effects = {rule["effect"] for rule in matching if "paths" in rule}
            matching = [rule for rule in matching if "paths" not in rule]
            if "deny" in scoped_effects:
                needs_path = True
            if "allow" in scoped_effects and not any(rule["effect"] == "allow" for rule in matching):
                needs_path = True
                if not matching:
                    continue
        if any(rule["effect"] == "deny" for rule in matching):
            return f"denied by {layer} policy"
        if not matching:
            return f"no matching {layer} allowance"
    return "path check required" if needs_path else None



class Denied(ValueError):
    pass


current = ContextVar("active scoped policy", default=None)


@contextmanager
def enforce(state, actor, audit):
    token = current.set((state, actor, audit) if scoped(state) else None)
    try:
        yield
    finally:
        current.reset(token)


def permitted(capability, *, path=None, argv=None, required=True):
    runtime = current.get()
    if runtime is None:
        return True
    state, actor, audit = runtime
    denial = effective(state, actor, capability, path=path, argv=argv)
    audit(capability, denial)
    if denial and required:
        raise Denied(f"{capability} {denial}")
    return not denial


def with_managed_layers(config, actors):
    """Pin additional independently supplied ceilings before the first tool call."""
    sources = {name: os.getenv("SHIPFACTORY_" + name.upper() + "_POLICY")
               for name in ("system", "organization", "repository")}
    if not any(value is not None for value in sources.values()):
        return config
    if not config or config.get("version") != 2:
        raise ValueError("Managed policy requires an explicit version-2 run policy.")
    layers = dict(config["layers"])
    caps = dict(config.get("actor_cents", {}))
    for name, value in sources.items():
        if value is None:
            continue
        path = Path(value)
        if name in layers or not path.is_absolute() or path.resolve() != path or not path.is_file():
            raise ValueError("Use distinct layers and absolute regular managed policy files.")
        extra = load(path, actors)
        if extra.get("version") != 2 or set(extra["layers"]) != {name}:
            raise ValueError("Each managed policy must supply only its designated layer.")
        layers[name] = extra["layers"][name]
        for actor, cap in extra.get("actor_cents", {}).items():
            caps[actor] = min(cap, caps.get(actor, cap))
    combined = load_scoped(dict(version=2, layers=layers, actor_cents=caps), actors)
    if len(json.dumps(combined)) > 131072:
        raise ValueError("Combined policy exceeds the dashboard limit.")
    return combined
