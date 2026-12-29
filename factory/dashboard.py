"""Serve a bounded loopback dashboard with optional terminal-confirmed controls."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
import sys

from . import engine, policy, preview, providers, skills, telemetry

ASSETS = Path(__file__).parent / "dashboard_assets"
STATE_LIMIT = 8 * 1024 * 1024
EVENT_LIMIT = 1000
STATUSES = {"paused", "running", "waiting", *engine.TERMINAL}
GATES = {*engine.GATES.values(), *engine.PLANNING.values(), "test", "publish"}
ACTORS = {"Human", *engine.STAGES.values()}
EVENTS = {
    "stage interrupted", "retry requested", "repair requested", "dashboard confirmation", "revised", "reserved", "passed", "failed", "approved", "awaiting approval", "paused", "cancelled",
    "budget_stop", "fix_limit", "budget 50%", "budget 80%", "budget 100%",
    "kill switch", "actor allowance exceeded", "stage started", "stage ended", "stage error", "rejected", "preview exception",
}


def option(value, allowed):
    return value if isinstance(value, str) and value in allowed else None


def count(value):
    return value if type(value) is int and 0 <= value <= 2**31 - 1 else None


def timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.astimezone(timezone.utc).isoformat() if parsed.tzinfo else None
    except (ValueError, OverflowError):
        return None


DENIALS = {"permission revoked", "permission held", "kill switch"}
for layer in policy.LAYERS:
    DENIALS.update({f"denied by {layer} policy", f"no matching {layer} allowance"})


def permission_event(detail):
    """Project only known policy decisions. Never relay arbitrary checkpoint text."""
    if not isinstance(detail, str) or len(detail) > 160:
        return None
    for change in ("held", "restored"):
        prefix, found, target = detail.partition(f" {change} for ")
        cap = prefix.removeprefix("permission ")
        if found and prefix.startswith("permission ") and cap in policy.SCOPED and target in engine.STAGES.values():
            return dict(event=f"permission {change}", capability=cap, target=target)
    prefix, separator, result = detail.partition(": ")
    capability, revoked, target = prefix.removeprefix("permission ").partition(" revoked for ")
    if not prefix.startswith("permission ") or capability not in policy.SCOPED:
        return None
    if revoked:
        if not separator and target in {*engine.STAGES.values(), "*"}:
            return {"event": "permission revoked", "capability": capability, "target": target}
        return None
    if result == "allowed":
        return {"event": "permission allowed", "capability": capability}
    if result in DENIALS:
        return {"event": "permission denied", "capability": capability, "reason": result}
    return None


def estimated_tokens(rows):
    if not isinstance(rows, list) or not rows or len(rows) > EVENT_LIMIT:
        return None
    total = 0
    for row in rows:
        if not isinstance(row, dict) or not option(row.get("stage"), engine.STAGES):
            return None
        tokens = count(row.get("input_tokens_estimate"))
        if tokens is None:
            return None
        total += tokens
    return total


DOCUMENTS = {"BRD", "PRD", "DESIGN", "ARCHITECTURE", "SPRINT", "TEST_PLAN", "QA_REPORT",
             "REVIEW", "RELEASE", "diff", "failure", "feedback"}
TRIGGERS = {"retry", "run", "approve", "resume", "advance", "reject"}


def executions(events, active=None):
    rows = []
    for event in events:
        kind = event["event"]
        if (kind == "stage started" and event["stage"] in engine.STAGES
                and event["actor"] == engine.STAGES[event["stage"]]):
            if active:
                active["outcome"] = "interrupted"
            active = dict(stage=event["stage"], actor=event["actor"], started=event["timestamp"],
                          trigger=event["trigger"], ended=None, outcome="running", allowance=0, inputs=0)
            rows.append(active)
        elif active and event["stage"] == active["stage"]:
            if kind == "reserved":
                active["allowance"] = event["allowance_cents"]
            elif kind == "handoff":
                active["inputs"] += 1
            elif kind in {"passed", "failed", "budget_stop", "kill switch", "actor allowance exceeded"}:
                active["outcome"] = kind
            elif kind in {"stage ended", "stage error", "stage interrupted", "cancelled"}:
                active["ended"] = event["timestamp"]
                active["tokens"] = event.get("tokens")
                active["windows"] = event.get("windows")
                if kind != "stage ended":
                    active["outcome"] = kind
                elif active["outcome"] == "running":
                    active["outcome"] = "blocked"
                active = None
    return rows


def role_permissions(state):
    """Use the dispatch evaluator. Never imply access to an unspecified file."""
    config = state.get("policy")
    if not isinstance(config, dict) or config.get("version") != 2:
        return []
    if len(json.dumps(config)) > 131072:
        return []
    roles = sorted(set(engine.STAGES.values()))
    policy.load_scoped(config, roles)
    rows = []
    now = datetime.now(timezone.utc)
    for actor in roles:
        grants = []
        conditional = []
        denied = []
        for capability in sorted(policy.SCOPED):
            reason = policy.effective(state, actor, capability, argv=state.get("test"), now=now,
                                      summarize_paths=capability in {"read", "edit"})
            if reason == "path check required":
                conditional.append(capability)
            elif reason:
                denied.append(capability)
            else:
                grants.append(capability)
        held = [cap for cap in sorted(policy.SCOPED)
                if dict(actor=actor, capability=cap) in state.get("held_permissions", [])]
        scopes = []
        for layer, rules in sorted(config["layers"].items()):
            for rule in rules:
                if rule["actor"] not in {"*", actor}:
                    continue
                fields = sorted(set(rule) & {"repo", "provider", "branch", "paths", "argv"})
                expiry = rule.get("expires")
                scopes.append(dict(layer=layer, effect=rule["effect"], capability=rule["capability"],
                                   fields=fields, expires=expiry))
        rows.append(dict(actor=actor, held=held, scopes=scopes[:100], omitted=max(0, len(scopes)-100), grants=grants, conditional=conditional, denied=denied,
                         cap=count(config.get("actor_cents", {}).get(actor))))
    return rows


def project_events(records):
    events = []
    for raw in records:
        if not isinstance(raw, dict):
            continue
        stamp = timestamp(raw.get("timestamp"))
        kind = option(raw.get("event"), EVENTS)
        detail = raw.get("event")
        if isinstance(detail, str) and detail.startswith("denied capability "):
            kind = "permission denied"
        decision = permission_event(detail)
        if decision:
            kind = decision["event"]
            decision["occurrences"] = count(raw.get("occurrences")) or 1
        if detail == "skill":
            decision = skills.project(raw)
            if not decision or raw.get("actor") != engine.STAGES.get(raw.get("stage")):
                continue
            kind = "skill"
        elif detail == "tool finished":
            tool = option(raw.get("tool"), telemetry.TOOLS)
            outcome = option(raw.get("outcome"), telemetry.OUTCOMES)
            duration = count(raw.get("duration_ms"))
            if not tool or not outcome or duration is None or not option(raw.get("actor"), ACTORS):
                continue
            kind = "tool finished"
            decision = dict(tool=tool, outcome=outcome, duration_ms=duration)
        elif detail == "handoff":
            sender = option(raw.get("sender"), ACTORS)
            document = option(raw.get("document"), DOCUMENTS)
            size = count(raw.get("characters"))
            if not sender or not document or not size or not option(raw.get("actor"), ACTORS):
                continue
            kind = "handoff"
            decision = dict(sender=sender, document=document, characters=size)
        elif kind == "stage started":
            decision = {"trigger": option(raw.get("trigger"), TRIGGERS)}
        elif kind == "stage ended":
            decision = {"tokens": count(raw.get("tokens")), "windows": count(raw.get("windows"))}
        if not stamp or not kind:
            continue
        events.append({
            "timestamp": stamp, "event": kind, **(decision or {}),
            "stage": option(raw.get("stage"), {*engine.STAGES, *GATES}),
            "actor": option(raw.get("actor"), ACTORS),
            "provider": option(raw.get("provider"), providers.NAMES),
            "allowance_cents": count(raw.get("allowance_cents")),
            "cost_cents": count(raw.get("cost_cents")),
        })
    return events


def history_page(records, end):
    start = max(0, end - EVENT_LIMIT)
    events = project_events(records[start:end])
    rows = executions(events)
    # Each attempt belongs to its start page. Complete its summary across
    # the boundary without returning later events or duplicating attempts.
    if rows and not rows[-1]["ended"]:
        for offset in range(end, len(records), EVENT_LIMIT):
            later = project_events(records[offset:offset + EVENT_LIMIT])
            if executions(later, rows[-1]) or rows[-1]["ended"]:
                break
    return {"events": events, "executions": rows, "before": start}


def project_state(state):
    if not isinstance(state, dict) or not isinstance(state.get("events"), list):
        raise ValueError("Invalid run checkpoint.")
    events = project_events(state["events"][-EVENT_LIMIT:])
    reported_state = option(state.get("status"), STATUSES)
    if reported_state is None:
        raise ValueError("Invalid run status.")
    return {
        "version": len(state["events"]), "status": reported_state, "gate": option(state.get("gate"), GATES),
        "next": option(state.get("next"), engine.STAGES),
        "stages": engine.STAGES, "events": events,
        "events_omitted": len(state["events"]) - len(events),
        "provider": option(state.get("provider", "mock"), providers.NAMES),
        "spent": count(state.get("spent")), "budget": count(state.get("budget")),
        "fixes": count(state.get("fixes")),
        "estimated_input_tokens": estimated_tokens(state.get("usage")),
        "executions": executions(events),
        "permissions": role_permissions(state),
        "timeout": count(state.get("timeout")), "step_cost": count(state.get("step_cost")),
        "brainstorm": state.get("brainstorm") is True,
        "guided": state.get("guided") in ("build", "brainstorm"),
    }


def checkpoint(run_id):
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    descriptor = os.open(".", directory_flags)
    try:
        for part in (".factory", "runs", run_id):
            child = os.open(part, directory_flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open("state.json", flags, dir_fd=descriptor), "rb") as stream:
            properties = os.fstat(stream.fileno())
            if not stat.S_ISREG(properties.st_mode) or properties.st_size > STATE_LIMIT:
                raise ValueError("Checkpoint exceeds limits.")
            payload = stream.read(STATE_LIMIT + 1)
            if len(payload) > STATE_LIMIT:
                raise ValueError("Checkpoint exceeds limits.")
            return json.loads(payload)
    finally:
        os.close(descriptor)


def read_state(run_id):
    view = project_state(checkpoint(run_id))
    view["run_id"] = run_id
    return view


def register(commands):
    parser = commands.add_parser("dashboard", help="Inspect a local run in a browser (read-only by default)")
    parser.add_argument("id")
    parser.add_argument("--controls", action="store_true", help="Allow confirmed planning decisions and terminal requests")
    parser.add_argument("--no-open", action="store_true", help="Serve a summary URL only. With --controls, allow manual SSH browser pairing.")
    parser.add_argument("--preview-port", type=int, help="Link your own trusted loopback preview on this port")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--seconds", type=int, default=900)


def dispatch(args, parser):
    if not re.fullmatch("[a-f0-9]{12}", args.id) or not 0 <= args.port <= 65535 or not 1 <= args.seconds <= 3600:
        parser.error("Use a 12-character run ID, valid port, and duration of 1–3600 seconds.")
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        parser.error("Use macOS, Linux or WSL for the dashboard.")
    files = {f"/{name}": (ASSETS / name).read_bytes() for name in ("index.html", "dashboard.css", "network.js", "dashboard.js", "review.js", "review.css")}

    if args.preview_port is not None and (not args.controls or not 1 <= args.preview_port <= 65535):
        parser.error("Use --controls and a trusted preview port from 1 to 65535.")
    if args.controls and not sys.stdin.isatty():
        parser.error("Dashboard controls require an interactive terminal.")
    graphical = (sys.platform == "darwin" or os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
                 or os.environ.get("BROWSER"))
    desktop = graphical and not args.no_open and sys.stdin.isatty() and not os.environ.get("SSH_CONNECTION")

    def snapshot():
        try:
            view = read_state(args.id)
            if args.controls:
                controls.describe(view)
        except (OSError, ValueError, RecursionError, TypeError, KeyError, AttributeError):
            view = {"error": "Run unavailable. Check its ID, directory and checkpoint."}
        return json.dumps(view).encode("utf-8")

    try:
        from .dashboard_actions import Controls
        from .dashboard_launch import Launch
        with ThreadPoolExecutor(max_workers=1) as pool, tempfile.TemporaryDirectory() as tmp:
            controls = Controls(args.id, read_state, pool, checkpoint, args.preview_port,
                                writable=args.controls, manual=not desktop)
            launch = Launch(controls) if desktop else None
            with preview.serve(files, args.port, snapshot=snapshot, launch=launch,
                               submit=controls.submit if args.controls else None,
                               review=controls.review if desktop or args.controls else None) as server:
                print(f"Dashboard http://127.0.0.1:{server.server_port}/", flush=True)
                deadline = time.monotonic() + args.seconds
                if launch:
                    print("Opening agent documents in your browser. The URL above shows a summary only.", flush=True)
                    if not launch.open(tmp, server.server_port):
                        print("Open this private file within 60 seconds:", launch.path.as_uri(), flush=True)
                while time.monotonic() < deadline:
                    server.handle_request()
                    if launch and launch.challenge and time.monotonic() >= launch.deadline:
                        launch.clear()
    except KeyboardInterrupt:
        return
    except OSError:
        parser.error("Unable to bind the local dashboard port.")
