"""Single-run defensive controls review with a private, live workspace dashboard."""
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import html
from http.client import HTTPException
import json
import os
from pathlib import Path
import secrets
import sys
import time
import threading
from urllib.error import HTTPError

from . import audit_controls as controls, policy, preferences, preview, providers


def register(commands):
    parser = commands.add_parser("audit", help="Review local repository controls and open a live dashboard")
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--provider", choices=providers.APIS, help="Optional ranking of aggregate review counts")
    parser.add_argument("--model", help="API model identifier, defaults to matching saved preference")
    parser.add_argument("--budget-cents", type=int, default=5)
    parser.add_argument("--attempt-cents", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--approve-spend", action="store_true", help="Authorize one aggregate ranking request")
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--skip-skill", action="append", default=[], choices=sorted(controls.skill_catalog()),
                        help="Omit one audit control for this invocation (repeatable)")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--seconds", type=int, default=900)
    parser.add_argument("--no-dashboard", action="store_true", help="Export and exit without a listener")


def initial(args):
    return dict(id=secrets.token_hex(6), phase="Discovering", total=0, repositories=[], skipped=Counter(),
                provider=args.provider or "offline", ranking=[], usage={}, reserved=0,
                budget=args.budget_cents if args.provider else 0, events=[], advisory="Off",
                permissions={"Read local controls": "Scoped" if args.policy else "Allowed",
                             "Run code, edit, publish": "Denied", "Send aggregate counts": "Off"})


def record(view, actor, action):
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    view["events"].append(dict(at=now, actor=actor, action=action))


def permission(state, role, capability, path=None):
    if policy.scoped(state):
        return policy.effective(state, role, capability, path=path) is None
    return os.getenv("SHIPFACTORY_KILL_SWITCH") != "1"


def rank(view, state, args, update):
    if not args.provider:
        return
    counts = Counter(check["code"] for repo in view["repositories"]
                     for check in repo["checks"] if check["status"] == "Review")

    def finish(status):
        view["advisory"] = status
        record(view, "Reviewer", status)

    if len(counts) < 2:
        return finish("No ranking needed")
    cap = state.get("policy", {}).get("actor_cents", {}).get("Reviewer", args.budget_cents)
    if not 1 <= args.attempt_cents <= min(args.budget_cents, cap):
        return finish("Budget stopped request")
    capabilities = ("handoff", "inference", "network", "secret", "spend")

    def authorized():
        return all(permission(state, "Reviewer", c) for c in capabilities)

    if not authorized():
        return finish("Denied by policy")
    variable = providers.APIS[args.provider][0]
    if args.provider != "local" and not os.getenv(variable, "").strip():
        print(f"Export {variable} in your shell to enable ranking.")
        return finish("Missing provider configuration")
    model = args.model
    if not model:
        saved = preferences.load()
        if saved and saved[0] == args.provider:
            model = saved[1]
        elif sys.stdin.isatty():
            model = input(f"{args.provider} model identifier (Enter to stay offline): ").strip()
    if not preferences.valid_model(model):
        return finish("No valid model selected")
    view["phase"] = "Reviewing"
    view["advisory"] = "Awaiting confirmation"
    update()
    if not args.approve_spend:
        if not sys.stdin.isatty() or input(
                f"Send only control counts to {args.provider} ({model}) once? "
                f"Estimate {args.attempt_cents}¢ of {args.budget_cents}¢. Actual billing may vary. [y/N] "
        ).strip().lower() not in {"y", "yes"}:
            return finish("Consent withheld")
    if not authorized():
        return finish("Denied by policy")
    prompt = ("Prioritize the following defensive governance review categories by likely impact and "
              "number of affected projects. Return only a JSON array of all supplied IDs, most important "
              "first. Each entry below contains an ID, category and count.\n" +
              json.dumps([(code, controls.CONTROLS[code][0], n) for code, n in sorted(counts.items())]))
    view["permissions"]["Send aggregate counts"] = "Approved once"
    view["reserved"] = args.attempt_cents
    view["advisory"] = "Ranking"
    record(view, "Human", "Approved one aggregate request")
    record(view, "Reviewer", "Ranking control counts")
    update()
    try:
        result = providers.api_call(args.provider, prompt, model, args.timeout, usage=view["usage"])
        order = json.loads(result)
        if (not isinstance(order, list) or len(order) != len(counts)
                or not all(isinstance(key, str) for key in order) or set(order) != set(counts)):
            raise ValueError
        view["ranking"] = order
        finish("Ranked")
    except HTTPError as error:
        error.close()
        finish("Request failed")
    except (ValueError, OSError, TypeError, KeyError, AttributeError, IndexError, RecursionError,
            HTTPException, providers.ProviderError):
        finish("Ranking unavailable")


def scan(target, args, view, update):
    state = dict(source=True, provider=view["provider"])
    if args.policy:
        if args.policy.is_symlink() or not args.policy.is_file():
            raise ValueError
        state["policy"] = policy.load(args.policy, {"Auditor", "Reviewer"})
        if not policy.scoped(state):
            raise ValueError

    def allowed(parts):
        return permission(state, "Auditor", "read", "/".join(parts) or ".")

    if not allowed(()) or os.getenv("SHIPFACTORY_KILL_SWITCH") == "1":
        raise PermissionError
    if set(args.skip_skill) == set(controls.skill_catalog()):
        raise ValueError("Choose at least one control.")
    record(view, "Auditor", "Workspace discovery allowed")
    update()
    fd = os.open(target, controls.DIRECTORY)
    try:
        repos = controls.discover(fd, allowed, view["skipped"])
        view["total"] = len(repos)
        deadline = time.monotonic() + 60
        for number, parts in enumerate(repos, 1):
            if time.monotonic() >= deadline:
                view["skipped"]["limit"] += len(repos) - number + 1
                break
            view["phase"] = f"Checking R{number:02}"
            record(view, "Auditor", view["phase"])
            update()
            if not allowed(parts):
                view["skipped"]["denied"] += 1
                continue
            repo = controls.inspect_repo(fd, parts, number, allowed, view["skipped"], args.skip_skill)
            view["repositories"].append(repo)
            for row in repo["checks"]:
                record(view, "Auditor", f"{repo['id']} · {row['skill']} v{row['version']} · {row['status']}")
            update()
    finally:
        os.close(fd)
    for reason, count in view["skipped"].items():
        record(view, "Auditor", f"Excluded {count} · {reason}")
    if view["repositories"]:
        try:
            rank(view, state, args, update)
        except (KeyboardInterrupt, EOFError):
            view["advisory"] = "Cancelled"
            record(view, "Human", "Cancelled ranking")
    partial = any(view["skipped"][k] for k in ("denied", "unreadable", "unsafe", "limit"))
    view["phase"] = "Partial" if partial else "Complete"
    if not view["repositories"]:
        view["phase"] = "No repositories"
    rows = [row for repo in view["repositories"] for row in repo["checks"]]
    view["coverage"] = {
        "controls": len(rows),
        "assessed": sum(row["status"] in {"Observed", "Review"} for row in rows),
        "review_by_priority": dict(Counter(row["severity"] for row in rows if row["status"] == "Review")),
        "unassessed": [row["reference"] for row in rows if row["status"] in {"Skipped", "Unknown"}],
    }
    record(view, "Coordinator", view["phase"])


def report(view):
    lines = ["# Workspace audit " + view["id"], "", summary(view),
             "Root control signals only. Review missing declarations manually. No code was run.",
             f"Exclusions and limits: {dict(view['skipped'])}",
             f"Provider: {view['provider']} · {view['advisory']} · {view['reserved']}¢ reserved "
             f"of {view['budget']}¢ · reported tokens {view['usage'] or 'unavailable'}",
             "Review order: " + (", ".join(view["ranking"]) or "Default"), "", "## Permissions"]
    lines.extend(f"- {k}: {v}" for k, v in view["permissions"].items())
    for repo in view["repositories"]:
        lines += ["", f"## {repo['id']} {repo['label']}".rstrip(), ""]
        for item in repo["dependencies"]:
            lines.append(f"- {item['ecosystem']} · {item['manifest']} · {item['lock'] or 'No lock observed'}")
        for row in repo["checks"]:
            lines += ["", f"### {row['title']} · {row['status']} · {row['severity']}", f"{row['skill']} v{row['version']} · 0 model tokens", row["evidence"], f"{row['reference']} · {row['confidence']}"]
            if row["status"] == "Review":
                lines.extend([row["impact"], row["guidance"]])
    coverage = view.get("coverage")
    if coverage:
        lines[3:3] = [
            f"Assessed {coverage['assessed']} of {coverage['controls']} control results.",
            "Review priority counts · " + (", ".join(f"{key} {value}" for key, value in
                sorted(coverage['review_by_priority'].items())) or "None observed"),
            "Unassessed controls · " + (", ".join(coverage["unassessed"]) or "None"),
            "Priority reflects configuration follow-up. Missing evidence cannot establish an all-clear.",
        ]
    lines += ["", "## Activity"]
    lines.extend(f"- {e['at']} · {e['actor']} · {e['action']}" for e in view["events"])
    return "\n".join(lines) + "\n"


def summary(view):
    count = sum(row["status"] == "Review" for repo in view["repositories"] for row in repo["checks"])
    return f"{view['phase']} · {len(view['repositories'])} repositories · {count} items to review"


def export(view):
    markdown = report(view)
    sections = []
    for line in markdown.splitlines():
        heading = len(line) - len(line.lstrip("#"))
        tag = f"h{heading}" if heading in (1, 2, 3) else "p"
        if line:
            sections.append(f"<{tag}>{html.escape(line[heading:].strip())}</{tag}>")
    page = ('<!doctype html><meta charset="utf-8"><title>Workspace audit</title>'
            '<style>body{max-width:84ch;margin:3em auto;padding:1em;font:16px/1.5 system-ui}'
            'h2{border-top:1px solid;padding-top:1em}p{margin:.3em 0}</style>' + ''.join(sections))
    files = {"report.md": markdown, "report.html": page, "report.json": json.dumps(view, indent=2),
             "activity.jsonl": "".join(json.dumps(e) + "\n" for e in view["events"])}
    with preferences.directory(create=True) as home:
        folder = "audit-" + view["id"]
        os.mkdir(folder, 0o700, dir_fd=home)
        with controls.descend(home, (folder,)) as fd:
            for name, body in files.items():
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                with os.fdopen(os.open(name, flags, 0o600, dir_fd=fd), "w", encoding="utf-8") as stream:
                    stream.write(body)
    return folder


@contextmanager
def dashboard(args, snapshot):
    if args.no_dashboard:
        yield
        return
    path = Path(__file__).parent / "dashboard_assets"
    assets = {"/index.html": (path / "audit.html").read_bytes()}
    for name in ("audit.css", "audit.js"):
        assets["/" + name] = (path / name).read_bytes()
    with preview.serve(assets, args.port, snapshot=snapshot) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            print(f"Dashboard http://127.0.0.1:{server.server_port}/", flush=True)
            yield
        finally:
            server.shutdown()
            thread.join()


def dispatch(args, parser):
    if not hasattr(os, "O_DIRECTORY") or not hasattr(os, "O_NOFOLLOW"):
        parser.error("Use macOS, Linux or WSL for a workspace audit.")
    if (not 0 <= args.port <= 65535 or not 1 <= args.seconds <= 3600 or not 1 <= args.timeout <= 120
            or not 0 <= args.budget_cents <= 1000000 or not 1 <= args.attempt_cents <= 1000000
            or (not args.provider and (args.model or args.approve_spend))):
        parser.error("Check audit provider, timeout, budget, port and duration.")
    view = initial(args)
    payload = json.dumps(view).encode()

    def update():
        nonlocal payload
        payload = json.dumps(view).encode()

    try:
        if args.workspace.expanduser().is_symlink():
            raise ValueError
        target = args.workspace.expanduser().resolve(strict=True)
        if (Path.home() / ".shipfactory").resolve().is_relative_to(target):
            parser.error("Choose a workspace separate from the private report directory.")
        with dashboard(args, lambda: payload):
            scan(target, args, view, update)
            folder = export(view)
            update()
            print(summary(view), "·", view["advisory"], flush=True)
            print(f"Reports ~/.shipfactory/{folder}/", flush=True)
            if not args.no_dashboard and view["repositories"]:
                print(f"Dashboard available for {args.seconds}s. Press Ctrl-C to close.", flush=True)
                try:
                    threading.Event().wait(args.seconds)
                except KeyboardInterrupt:
                    pass
    except (KeyboardInterrupt, EOFError):
        sys.exit(130)
    except (ValueError, OSError, RuntimeError):
        parser.error("Audit unavailable. Check read permission, workspace, policy, home directory and port.")
    if view["phase"] != "Complete":
        sys.exit(1)
