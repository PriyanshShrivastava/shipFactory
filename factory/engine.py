"""Single-writer run state with atomic checkpoints and reproducible artifact views."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import uuid

from . import cancellation, offline, live, providers, policy, skills, telemetry, terminal

STAGES = {
    "INTAKE": "Coordinator", "BRD": "Business Analyst", "PRD": "Product Manager",
    "DESIGN": "Designer", "ARCHITECTURE": "Architect", "SPRINT": "Scrum Master",
    "TEST_PLAN": "QA", "DEVELOPMENT": "Developer", "QA_REPORT": "QA",
    "REVIEW": "Reviewer", "PR_READY": "Coordinator", "RELEASE": "Release Manager",
    "RETRO": "Scrum Master",
}
GATES = {"PRD": "prd", "ARCHITECTURE": "architecture", "PR_READY": "merge", "RELEASE": "deploy"}
TERMINAL = {"complete", "cancelled", "budget_stop", "fix_limit"}
PLANNING = {"BRD": "idea", "PRD": "prd", "DESIGN": "design", "ARCHITECTURE": "architecture", "SPRINT": "sprint"}
COMMANDS = {"reject", "revise", "revoke", "tracker", "run", "pause", "resume", "status", "approve", "cancel"}


def atomic(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as file:
        tmp = Path(file.name)
        try:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    tmp.replace(path)


def event(state, kind, actor, stage, cost=0):
    state["events"].append({
        "timestamp": datetime.now(timezone.utc).isoformat(), "actor": actor,
        "stage": stage, "event": kind, "provider": state.get("provider", "mock"),
        "cost_cents": None if "provider" in state else 0, "allowance_cents": cost,
    })


def summary(state):
    next_stage = state["gate"] or state["next"] or "none"
    if "provider" in state:
        return (f"Run {state['id']} | {state['status']} | next {next_stage} | {state['provider']} | "
                f"reserved {state['spent']}/{state['budget']} cents | {state.get('pr_url', '')}")
    return (f"Run {state['id']} | {state['status']} | next {next_stage} | fixes {state['fixes']} | "
            f"simulated {state['spent']}/{state['budget']} cents | actual 0 cents")


def append_events(folder, events):
    """Complete the durable checkpoint prefix under the run lock, including a torn last write."""
    payload = b"".join((json.dumps(row) + "\n").encode() for row in events)
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(folder / "events.jsonl", flags, 0o600), "r+b") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Use a private regular event log.")
        existing = stream.read(len(payload) + 1)
        if not payload.startswith(existing):
            raise ValueError("Event log differs from the checkpoint. Preserve both files for inspection.")
        if len(existing) < len(payload):
            stream.write(payload[len(existing):])
            stream.flush()
            os.fsync(stream.fileno())


def export(folder, state):
    for name, body in state["artifacts"].items():
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.(md|patch)", name):
            raise ValueError("Invalid artifact path.")
        atomic(folder / name, body)
    append_events(folder, state["events"])
    if re.fullmatch("[a-f0-9]{12}", folder.name):
        from . import otlp
        otlp.write(folder, state)
    atomic(folder / "STATUS.md", summary(state) + "\n")
    warnings = [e["event"] for e in state["events"] if e["event"].startswith("budget ")]
    if "provider" in state:
        atomic(folder / "COST_REPORT.md", summary(state) + "\nActual billing unknown.\n" + "\n".join(warnings))
        return
    atomic(folder / "COST_REPORT.md", f"Offline mock. Actual cost 0 cents. Simulated charges "
           f"{state['spent']}/{state['budget']} cents.\n" + "\n".join(warnings) + "\n")


def save(folder, state):
    # This file is authoritative. Rebuild the other files after an interrupted export.
    atomic(folder / "state.json", json.dumps(state, indent=2) + "\n")
    export(folder, state)
    from . import history
    history.record(folder, state)


class Busy(ValueError):
    pass


@contextmanager
def locked(folder):
    try:
        import fcntl
    except ImportError:
        raise ValueError("Use macOS, Linux or WSL for offline runs.") from None
    with (folder / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Busy("Run is busy. Retry after this step.") from None
        yield


def record_transfers(state, stage):
    sources = {"diff": "DEVELOPMENT", "failure": state.get("repair_source"), "feedback": "Human"}
    for document, size in state.pop("delivered", {}).items():
        source = sources.get(document, document)
        sender = state.get("authors", {}).get(source, STAGES.get(source, source))
        event(state, "handoff", STAGES[stage], stage)
        state["events"][-1].update(sender=sender, document=document, characters=size)


def advance(folder, state):
    stage = state["next"]
    cost = state["step_cost"]
    if policy.scoped(state) and stage in {"INTAKE", "PR_READY"}:
        cost = 0
    denial = policy.authorize(state, STAGES[stage], stage, cost)
    if denial:
        state["status"] = "paused"
        event(state, denial, STAGES[stage], stage)
        print(f"Policy paused {stage}: {denial}.")
        return
    if state["spent"] + cost > state["budget"]:
        state["status"] = "budget_stop"
        event(state, "budget_stop", "Coordinator", stage)
        return
    real = "provider" in state
    actor = STAGES[stage]
    decisions = {}

    def audit(capability, denial):
        key = (capability, denial)
        if key in decisions:
            decisions[key]["occurrences"] += 1
        else:
            event(state, f"permission {capability}: {denial or 'allowed'}", actor, stage)
            decisions[key] = state["events"][-1]
            decisions[key]["occurrences"] = 1

    def log_skill(row, outcome):
        event(state, "skill", actor, stage)
        state["events"][-1].update(row, outcome=outcome)

    try:
        guidance, selection = None, []
        with policy.enforce(state, actor, audit):
            if real:
                live.preflight(state, stage)
                if stage in skills.ROLES:
                    guidance, selection = skills.prepare(state, stage)
                    for row in selection:
                        log_skill(row, row["outcome"])
                # Reserve before dispatch. A timeout or crash can still incur a charge.
                state["spent"] += cost
                event(state, "reserved", actor, stage, cost)
                save(folder, state)
                decisions.clear()  # Later checks must never mutate an exported decision.
            start = len(state["events"])
            try:
                with telemetry.observe(state["events"], actor, stage):
                    if real:
                        with cancellation.interruptible(folder, len(state["events"])):
                            body, passed = live.respond(stage, state, folder / "project", guidance)
                    else:
                        body, passed = offline.respond(stage, state, folder / "project")
            finally:
                # A role may stop on a failed test before its prompt is ever sent.
                if selection:
                    returned = any(e.get("tool") == "provider" and e.get("outcome") == "success"
                                   for e in state["events"][start:])
                    for row in selection:
                        if row["outcome"] == "prepared":
                            log_skill(row, "sent" if returned else "interrupted")
            if real:
                record_transfers(state, stage)
            cancellation.check()
    except policy.Denied:
        state["status"] = "paused"
        print(f"Policy paused {stage}. See events.jsonl for the permission decision.")
        return
    if real:
        body = providers.redact(body)
    # Persist only sanitized text. Configuration and process environments stay out of state.
    body = re.sub(r"(?i)\b(?:bearer\s+|(?:api[_-]?key|password|secret|token)\s*[:=]\s*)\S+",
                  "[redacted]", body)
    for key, value in os.environ.items():
        if key.endswith(("_KEY", "_TOKEN", "_SECRET", "_PASSWORD")) and len(value) >= 8:
            body = body.replace(value, "[redacted]")
    filename = "implementation.patch" if stage == "DEVELOPMENT" else stage + ".md"
    artifacts = state["artifacts"]
    if filename in artifacts:
        artifacts[f"attempt-{state['fixes']}-{filename}"] = artifacts[filename]
    artifacts[filename] = body
    if state.get("brainstorm"):
        state.pop("feedback", None)
        state.setdefault("authors", {})[stage] = actor
    event(state, "passed" if passed else "failed", STAGES[stage], stage, 0 if real else cost)
    if not real:
        state["spent"] += cost
    previous = state["spent"] - cost
    for level in (50, 80, 100):
        if previous * 100 < level * state["budget"] <= state["spent"] * 100:
            event(state, f"budget {level}%", "Coordinator", stage)
            print(f"Budget reached {level}%")
    if not passed:
        artifacts[f"BUG-{state['fixes'] + 1}.md"] = f"Developer follow-up for {stage}\n\n{body}\n"
        if state["fixes"] >= state["max_fixes"]:
            state["status"] = "fix_limit"
            event(state, "fix_limit", "Coordinator", stage)
            return
        event(state, "repair requested", "Coordinator", stage)
        state["repair_source"] = stage
        state["fixes"] += 1
        state["next"] = "DEVELOPMENT"
        return
    stages = list(STAGES)
    index = stages.index(stage) + 1
    state["next"] = stages[index] if index < len(stages) else None
    gates = GATES.copy()
    if state.get("brainstorm"):
        gates.update(PLANNING)
    if real:
        gates["DEVELOPMENT"] = "test"
        if state["github"]:
            gates["PR_READY"] = "publish"
    if stage in gates:
        state["gate"] = gates[stage]
        state["status"] = "waiting"
        event(state, "awaiting approval", "Coordinator", stage)
    elif not state["next"]:
        state["status"] = "complete"


def cancel_state(state):
    state["status"] = "cancelled"
    event(state, "cancelled", "Human", state["next"])


def request_cancel(folder):
    try:
        return execute(folder, "cancel")
    except Busy:
        (folder / cancellation.REQUEST).mkdir(mode=0o700, exist_ok=True)
        # A stage may release the lock between the first attempt and the marker write.
        try:
            return execute(folder, "cancel")
        except Busy:
            return None


def validate_revision(revision, *, answer=False):
    limit = 1100 if answer else 1800
    if not revision or not revision.strip() or len(revision) > limit:
        raise ValueError(f"Provide 1–{limit} characters for a planning gate.")
    if providers.redact(revision) != revision or "PRIVATE KEY-----" in revision or any(
        not char.isprintable() and char not in "\n\t" for char in revision
    ):
        raise ValueError("Remove credentials and control characters from the revision.")


def revise(state, gate, revision, *, reject=False, answer=False):
    if not state.get("brainstorm") or state["status"] != "waiting" or state["gate"] != gate:
        raise ValueError("Revise only the current planning gate of a brainstorm run.")
    stage = next((key for key, name in PLANNING.items() if name == gate), None)
    if not stage:
        raise ValueError("Choose a planning gate.")
    validate_revision(revision, answer=answer)
    artifacts = state["artifacts"]
    name = stage + ".md"
    if answer:
        # Replace only the direction we inserted. Never parse provider text as human input.
        offset = state.get("direction_lengths", {}).get(stage, 0)
        direction = f"## Human direction\n{revision.strip()}\n\n"
        revision = direction + artifacts[name][offset:]
    if not reject and artifacts[name].strip() == revision.strip():
        return
    version = state.get("revision", 0) + 1
    if version > 50:
        raise ValueError("Run revision limit reached.")
    artifacts[f"revision-{version}-{name}"] = artifacts[name]
    state["revision"] = version
    if answer:
        state.setdefault("direction_lengths", {})[stage] = len(direction)
    else:
        state.get("direction_lengths", {}).pop(stage, None)
    if reject:
        state.update(feedback=revision.strip(), status="running", gate=None, next=stage)
        del artifacts[name]
        event(state, "rejected", "Human", stage)
        return
    artifacts[name] = revision if answer else revision.strip() + "\n"
    state.setdefault("authors", {})[stage] = "Human"
    event(state, "revised", "Human", stage)


class CheckpointChanged(ValueError):
    pass


def execute(folder, command, gate=None, step=False, *, actor=None, capability=None, revision=None,
            test=None, expected_version=None, dashboard=False, preview_tree=None):
    with locked(folder):
        state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
        if expected_version is not None:
            if expected_version != len(state["events"]) or state["status"] not in {"waiting", "paused"}:
                approved = any(e.get("event") == "approved" and e.get("stage") == gate
                               for e in state["events"][expected_version:])
                detail = "This checkpoint was already approved." if approved else "No new decision was applied."
                current = state["gate"] or state["next"] or "none"
                raise CheckpointChanged(f"Run changed. {detail} Run is {state['status']}. Next step is {current}.")
            if dashboard:
                event(state, "dashboard confirmation", "Human", state["gate"] or state["next"])
        if command == "status":
            if state["status"] not in TERMINAL and (folder / cancellation.REQUEST).exists():
                cancel_state(state)
                save(folder, state)
            else:
                export(folder, state)
            return state
        if state["status"] in TERMINAL:
            raise ValueError(f"Run already ended with {state['status']}.")
        if command == "cancel" or (folder / cancellation.REQUEST).exists():
            cancel_state(state)
        elif command in {"revise", "reject", "answer"}:
            revise(state, gate, revision, reject=command == "reject", answer=command == "answer")
        elif command in {"hold", "restore"}:
            if (not dashboard or expected_version is None or not policy.scoped(state)
                    or actor not in STAGES.values() or capability not in policy.SCOPED):
                raise ValueError("Choose a registered role and capability in a scoped run.")
            held = state.setdefault("held_permissions", [])
            rule = dict(actor=actor, capability=capability)
            if command == "hold" and rule not in held:
                held.append(rule)
                kind = "held"
            elif command == "restore" and rule in held:
                held.remove(rule)
                denial = policy.effective(state, actor, capability, argv=state.get("test"),
                                          summarize_paths=capability in {"read", "edit"})
                if denial and denial != "path check required":
                    raise ValueError("Policy prevents restoration.")
                kind = "restored"
            else:
                raise ValueError("Permission state changed.")
            event(state, f"permission {capability} {kind} for {actor}", "Human", state["next"])
            save(folder, state)
            return state
        elif command == "retry":
            if (not dashboard or expected_version is None or state["status"] != "paused" or state.get("gate")
                    or state["next"] not in STAGES or state["next"] in {"QA_REPORT", "INTAKE"}):
                raise ValueError("This step requires terminal inspection.")
            event(state, "retry requested", "Human", state["next"])
            state["status"] = "running"
            step = True
        elif command == "revoke":
            if not policy.scoped(state) or actor not in {*STAGES.values(), "*"} or capability not in policy.SCOPED:
                raise ValueError("Revocation requires a version-2 run, registered actor and valid capability.")
            revoked = state.setdefault("revoked_permissions", [])
            rule = {"actor": actor, "capability": capability}
            if rule not in revoked:
                revoked.append(rule)
                event(state, f"permission {capability} revoked for {actor}", "Human", state["next"])
                save(folder, state)
            return state
        elif command == "pause":
            state["status"] = "paused"
            event(state, "paused", "Human", state["next"])
        elif command == "approve":
            if state["status"] != "waiting" or gate != state["gate"]:
                raise ValueError("Approval does not match the current waiting gate. Check status.")
            if preview_tree is not None:
                if (gate != "test" or dashboard or not re.fullmatch(r"[0-9a-f]{40,64}", preview_tree)
                        or state.get("tree") != preview_tree or "provider" not in state):
                    raise ValueError("Preview exception requires the current staged tree at test approval.")
                state["preview_exception"] = [preview_tree, state["fixes"]]
                event(state, "preview exception", "Human", "REVIEW")
            if state.get("guided") and gate == "sprint":
                state["test"] = live.test_arguments(test)
            elif test is not None:
                raise ValueError("Only a guided sprint approval accepts a test command.")
            if "provider" in state:
                live.verify(folder / "project", state)
                if gate == "publish":
                    denial = policy.authorize(state, "Coordinator", "publish", 0)
                    if denial:
                        event(state, denial, "Coordinator", "publish")
                        save(folder, state)
                        raise ValueError(f"Publication paused by policy: {denial}.")
                    def audit_publish(checked, result):
                        event(state, f"permission {checked}: {result or 'allowed'}", "Coordinator", "publish")
                    try:
                        with policy.enforce(state, "Coordinator", audit_publish):
                            with telemetry.observe(state["events"], "Coordinator", "publish"):
                                state["pr_url"] = telemetry.measure("publication", live.publish, folder / "project", state)
                    except (ValueError, OSError, subprocess.TimeoutExpired):
                        save(folder, state)
                        raise
                    event(state, "approved", "Human", gate)
                    state["gate"] = "merge"
                    save(folder, state)
                    return state
            else:
                offline.verify(folder / "project", state["issue"])
                if gate in ("merge", "deploy"):
                    offline.verify_result(folder / "project")
            event(state, "approved", "Human", gate)
            state["gate"] = None
            state["status"] = "running"
        else:
            if state["gate"]:
                state["status"] = "waiting"
            else:
                state["status"] = "running"
        save(folder, state)

    # Release the lock between steps so another process can pause or cancel.
    while state["status"] == "running":
        with locked(folder):
            state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
            if state["status"] != "running":
                break
            stage = state["next"]
            actor = STAGES[stage]
            previous_usage = len(state.get("usage", []))
            event(state, "stage started", actor, stage)
            state["events"][-1]["trigger"] = command
            try:
                with cancellation.scope(folder):
                    advance(folder, state)
                    cancellation.check()
            except cancellation.StageInterrupted:
                state["status"] = "paused"
                event(state, "dashboard confirmation", "Human", stage)
                event(state, "stage interrupted", actor, stage)
                event(state, "paused", "Human", stage)
            except cancellation.Cancelled:
                cancel_state(state)
            except (ValueError, OSError, subprocess.TimeoutExpired, providers.ProviderError, KeyError, TypeError):
                state["status"] = "paused"
                event(state, "stage error", actor, stage)
                save(folder, state)
                raise
            else:
                event(state, "stage ended", actor, stage)
                if len(state.get("usage", [])) > previous_usage:
                    usage = state["usage"][-1]
                    state["events"][-1].update(windows=usage["windows"], tokens=usage["input_tokens_estimate"])
                command = "advance"
            if step and state["status"] == "running":
                state["status"] = "paused"
                event(state, "paused", "Coordinator", state["next"])
            save(folder, state)
    return state


def register(commands):
    from . import tracker

    tracker.register(commands)
    start = commands.add_parser("run", help="Run offline or dispatch a real --task")
    live.register(start)
    start.add_argument("--brainstorm", action="store_true", help="Review ideas and plans before building")
    start.add_argument("--approve-spend", action="store_true", help="Approve scoped live run allowances")
    start.add_argument("--policy", type=Path, help="JSON capability policy and per-role cent limits")
    start.add_argument("--issue", type=int, help="Issue number, required for live runs")
    start.add_argument("--budget-cents", type=int, default=100)
    start.add_argument("--step-cents", type=int, default=1)
    start.add_argument("--max-fixes", type=int, default=2)
    start.add_argument("--fail-once", action="store_true", help="Exercise a real failing header assertion")
    start.add_argument("--interactive", action="store_true", help="Prompt at each gate")
    start.add_argument("--step", action="store_true", help="Pause after a single stage")
    for name in sorted(COMMANDS - {"run", "tracker"}):
        command = commands.add_parser(name)
        command.add_argument("id", help="Run ID printed by run")
        if name == "revoke":
            command.add_argument("actor", choices=sorted({"*", *STAGES.values()}))
            command.add_argument("capability", choices=sorted(policy.SCOPED))
        if name in {"revise", "reject"}:
            command.add_argument("gate", choices=PLANNING.values(), help="Read a replacement or rejection feedback from stdin")
        if name == "approve":
            command.add_argument("--accept-static-layout", metavar="TREE", help="Accept only title/layout differences on this reviewed tree at the test gate")
            command.add_argument("--test", help="Trusted command for a guided sprint")
            command.add_argument("gate", choices=sorted({*GATES.values(), *PLANNING.values(), "test", "publish"}))
        if name == "resume":
            command.add_argument("--interactive", action="store_true", help="Continue with prompts at each gate")
        if name in ("approve", "resume"):
            command.add_argument("--step", action="store_true")


def dispatch(args, parser):
    if args.command == "tracker":
        from . import tracker

        return tracker.dispatch(args)
    root = Path.cwd() / ".factory" / "runs"
    if root.is_symlink() or root.parent.is_symlink():
        parser.error("Use a local runs directory.")
    try:
        if args.command == "run":
            if not args.task and (args.skill_pack or args.skill_sha256 or args.skip_skill):
                parser.error("Skill options require a live task.")
            if not args.task and (args.repo or args.github or args.test or args.provider != "auto" or args.model):
                parser.error("Provide --task for live runs.")
            if args.task is None and args.issue is None:
                args.issue = 1
            if getattr(args, "guided", None) and not args.github:
                args.issue = uuid.uuid4().int % 1_000_000_000 + 1
            if args.issue is None or args.issue < 1 or min(args.budget_cents, args.step_cents, args.max_fixes) < 0:
                parser.error("Use a positive issue and nonnegative limits.")
            run_id = uuid.uuid4().hex[:12]
            folder = root / run_id
            state = dict(id=run_id, issue=args.issue, status="running", next="INTAKE", gate=None,
                         spent=0, budget=args.budget_cents, step_cost=args.step_cents,
                         max_fixes=args.max_fixes, fixes=0, fail_once=args.fail_once, events=[], artifacts={})
            if getattr(args, "guided", None):
                state["guided"] = args.guided
            if args.brainstorm:
                if not args.task or not args.approve_spend or len(args.task) > 1800:
                    parser.error("Use --brainstorm with a brief of 1–1800 characters and --approve-spend.")
                state["brainstorm"] = True
            if getattr(args, "guided_policy", None):
                state["policy"] = args.guided_policy
            elif args.policy:
                state["policy"] = policy.load(args.policy, set(STAGES.values()))
            if args.task:
                config = policy.with_managed_layers(state.get("policy"), set(STAGES.values()))
                if config:
                    state["policy"] = config
            if policy.scoped(state) and (not args.task or not args.approve_spend):
                parser.error("Version-2 policies require a live task and explicit --approve-spend.")
            if policy.scoped(state) and args.provider == "auto":
                parser.error("Version-2 policies require an explicit --provider.")
            if args.task is not None:
                live.configure(args, state)
            folder.mkdir(mode=0o700, parents=True)
            print(f"Run {run_id} in {folder}", flush=True)
            if state.get("guided"):
                print(f"Watch in another terminal: ./shipfactory dashboard {run_id}", flush=True)
                print("Use --controls in the same shell for planning decisions. Press Enter here to leave a decision pending.", flush=True)
                event(state, "approved", "Human", "spend")
            save(folder, state)
        else:
            folder = root / args.id
            if not re.fullmatch("[a-f0-9]{12}", args.id) or folder.is_symlink() or not folder.is_dir():
                parser.error("Unknown run. Use its ID from the original working directory.")
        if args.command == "cancel":
            state = request_cancel(folder)
            if state is None:
                print("Cancellation requested. Use status to confirm the run has stopped.")
                return
        else:
            revision = sys.stdin.read(1801) if args.command in {"revise", "reject"} else None
            state = execute(folder, args.command, getattr(args, "gate", None), getattr(args, "step", False),
                            actor=getattr(args, "actor", None), capability=getattr(args, "capability", None),
                            preview_tree=getattr(args, "accept_static_layout", None),
                            revision=revision, test=getattr(args, "test", None) if args.command == "approve" else None)
        while True:
            print(summary(state))
            if state["status"] != "waiting":
                break
            gate = state["gate"]
            version = len(state["events"])
            if state.get("brainstorm") and gate in PLANNING.values():
                stage = next(key for key, name in PLANNING.items() if name == gate)
                print(f"Review {folder / (stage + '.md')} before approval.")
                document = state["artifacts"][stage + ".md"]
                if len(document.strip()) > live.HANDOFF_LIMIT:
                    print(f"Full document retained locally. Roles receive the beginning and end "
                          f"({live.HANDOFF_LIMIT} characters total). The middle is omitted.")
                if gate == "sprint":
                    print(f"Build allowance remaining: {state['budget'] - state['spent']} cents. "
                          f"Reservation per step: {state['step_cost']} cents.")
            if state.get("guided"):
                print(f"Continue later: ./shipfactory resume {state['id']} --interactive")
            else:
                print(f"Next: ./shipfactory approve {state['id']} {gate}")
            if not getattr(args, "interactive", False):
                break
            if gate == "test" and state.get("guided"):
                print(f"Inspect {folder / 'implementation.patch'} before running project code.")
                print("Test arguments:", json.dumps(state["test"]))
                if input("Run these tests under your account? [y/N] ").strip().lower() not in {"y", "yes"}:
                    break
                state = execute(folder, "approve", gate, expected_version=version)
                continue
            if gate == "publish" and state.get("guided"):
                terminal.document("Draft for review", state["artifacts"]["PR_READY.md"])
                print(f"Inspect {folder / 'implementation.patch'} and the test evidence before pushing.")
                target = f"{state['github']} #{state['issue']}"
                print(f"Push {state['branch']} and create a draft targeting develop in {target}.")
                if input("Type publish to confirm, or press Enter to stop: ").strip() != "publish":
                    break
                state = execute(folder, "approve", gate, expected_version=version)
                print("Draft created for human review. Merge and deployment remain manual.")
                break
            if gate in ("test", "publish"):
                print("Inspect implementation.patch before authorizing test execution or publication.")
                break
            stage = next(name for name, value in (GATES | PLANNING).items() if value == gate)
            if gate == "merge":
                terminal.document("QA report", state["artifacts"]["QA_REPORT.md"])
                terminal.document("Independent review", state["artifacts"]["REVIEW.md"])
            terminal.document(f"{STAGES[stage]} · {gate.upper()} review", state["artifacts"][stage + ".md"])
            if state.get("guided") and gate in PLANNING.values():
                from . import guided
                options = {
                    "approve": "Continue to the next stage",
                    "revise": "Replace this document with your own text",
                    "reject": "Ask the author to revise using one stage allowance",
                    "answer": "Set or replace your answers and direction, then review again for free",
                }
                if len(document.strip()) > live.HANDOFF_LIMIT:
                    options["preview"] = "See the exact excerpt for downstream roles"
                while True:
                    choice = guided.choose(f"Review {gate}", options)
                    if choice != "preview":
                        break
                    terminal.document("Downstream excerpt", live.handoff_text(document))
                if not choice:
                    break
                if choice != "approve":
                    prompt = {"revise": "Replacement text", "reject": "Requested changes",
                              "answer": "Answers or direction (one line, up to 1100 characters)"}[choice]
                    revision = input(prompt + ": ")
                    if not revision.strip():
                        continue
                    try:
                        validate_revision(revision, answer=choice == "answer")
                    except ValueError as error:
                        print(error)
                        continue
                    state = execute(folder, choice, gate, revision=revision, expected_version=version)
                else:
                    test = guided.test_command() if gate == "sprint" else None
                    if gate == "sprint" and not test:
                        break
                    state = execute(folder, choice, gate, test=test, expected_version=version)
                continue
            if input(f"Approve {gate} checkpoint? [y/N] ").strip().lower() not in {"y", "yes"}:
                break
            state = execute(folder, "approve", gate, expected_version=version)
        if state["status"] in {"budget_stop", "fix_limit"}:
            sys.exit(1)
    except CheckpointChanged as error:
        print(error, file=sys.stderr)
        print(f"Check the dashboard or run ./shipfactory status {state['id']}", file=sys.stderr)
        sys.exit(2)
    except providers.ProviderError as error:
        parser.error(str(error))
    except (ValueError, OSError, subprocess.TimeoutExpired, KeyError, TypeError) as error:
        parser.error(str(error))
    except (KeyboardInterrupt, EOFError):
        sys.exit("Stopped. Use status with the printed run ID to inspect the last checkpoint.")
