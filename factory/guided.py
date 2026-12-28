"""Interactive intake for local projects. Keep automation on the explicit run command."""
import os
import re
from pathlib import Path

from . import live, policy, preferences, providers, terminal


def choose(question, options):
    terminal.menu(question, options)
    while True:
        answer = input("Choose a number or name, or press Enter to stop: ").strip().lower()
        if not answer:
            return None
        for number, name in enumerate(options, 1):
            if answer in {name, str(number)}:
                return name
        print("Choose one of the listed options.")


def positive_limit(label, default, maximum):
    while True:
        value = input(f"{label} [{default}]: ").strip() or str(default)
        if value.isascii() and value.isdecimal() and len(value) <= 9 and 1 <= int(value) <= maximum:
            return int(value)
        print(f"Choose a whole number from 1 to {maximum}.")


def select_guided(run, *, manual=False):
    saved = None if manual else preferences.load()
    ready = {name for name, (variable, _) in providers.APIS.items() if os.getenv(variable, "").strip()}
    if saved and (saved[0] in ready or saved[0] == "local"):
        run.provider, run.model = saved
        return True
    ready.update(live.signed_in_providers())
    choices = {"codex": "Sign in to this CLI first", "claude": "Sign in to this CLI first"}
    for name, (variable, _) in providers.APIS.items():
        choices[name] = f"Export {variable} in your shell before starting"
    choices["local"] = "Compatible server (optional key)"
    if os.getenv("SHIPFACTORY_BASE_URL", "").strip():
        ready.add("local")
    for name in ready:
        choices[name] = "Configured API" if name in providers.APIS else "Signed-in CLI"
    choices["plan"] = "Use an offline worksheet instead"
    available = ready | {"local"}
    if saved:
        if saved[0] in available:
            run.provider, run.model = saved
            return True
        print(f"Saved provider unavailable. {choices[saved[0]]}. Choose another provider or plan offline.")
        manual = True
    provider = next(iter(ready)) if not manual and len(ready) == 1 else None
    while True:
        if not provider:
            provider = choose("Which provider should handle this idea?", choices)
        if not provider:
            return False
        if provider == "plan":
            run.provider = "plan"
            return True
        if provider not in available:
            print(choices[provider] + ". Choose another option or restart after setup.")
            provider = None
            continue
        model = ""
        if provider in providers.APIS:
            model = input(f"{provider} model identifier (no keys, Enter to change provider): ").strip()
            if not model:
                provider = None
                continue
            if not preferences.valid_model(model):
                print("Enter a credential-free model identifier of up to 128 characters.")
                continue
        run.provider, run.model = provider, model
        return True


def settings(run):
    from .engine import STAGES

    if not select_guided(run, manual=True):
        return False
    if run.provider == "plan":
        return True
    run.budget_cents = positive_limit("Total estimated allowance in cents", run.budget_cents, 1000000)
    run.step_cents = positive_limit("Estimated cents per stage", min(run.step_cents, run.budget_cents), run.budget_cents)
    run.timeout = positive_limit("Provider timeout in seconds", run.timeout, 3600)
    path = input("Version-2 policy file [Enter for no custom policy]: ").strip()
    if path:
        source = Path(path).expanduser()
        if source.is_symlink() or not source.is_file():
            raise ValueError("Choose a regular policy file.")
        run.guided_policy = policy.load(source, set(STAGES.values()))
        if run.guided_policy.get("version") != 2:
            raise ValueError("Guided settings require a version-2 scoped policy.")
        print("Policy layers:", ", ".join(sorted(run.guided_policy["layers"])))
    else:
        run.guided_policy = None
        print("Using standard gates without a custom role policy.")
    return True


def start(parser, args):
    if args.command is None:
        action = choose("What would you like to work on?", {
            "idea": "Explore a problem or build a product",
            "review": "Review an existing repository",
            "continue": "Resume a project with its run ID",
            "demo": "Try a guided offline example",
        })
        if action is None:
            return None
        if action == "continue":
            return parser.parse_args(["resume", input("Run ID: ").strip(), "--interactive"])
        if action == "demo":
            return parser.parse_args(["run", "--interactive", "--fail-once"])
        args = parser.parse_args([action if action == "idea" else "inspect"])

    if args.command == "inspect":
        target = args.repo or Path(input("Repository directory [current directory]: ").strip() or ".")
        target = target.expanduser().resolve(strict=True)
        if not target.is_dir():
            raise ValueError("Choose a repository directory.")
        agent = live.select_provider()
        if input(f"Send repository context from {target} to {agent} for read-only review? [y/N] ").lower() in {"y", "yes"}:
            return parser.parse_args(["review", str(target), "--agent", agent])
        return None

    brief = (args.brief or input("What problem or idea do you have in mind? ")).strip()
    if not brief:
        return None
    if len(brief) > 1800 or providers.redact(brief) != brief or "PRIVATE KEY-----" in brief:
        raise ValueError("Use a credential-free brief of at most 1,800 characters.")
    modes = {
        "brainstorm": "Compare three directions and recommend one",
        "build": "Develop this specific idea, starting with requirements",
        "plan": "Print an offline worksheet without calling a provider",
    }
    modes["github"] = "Plan and build against an open GitHub issue on develop"
    mode = choose("What should we do with this idea?", {
        **{k: v for k, v in modes.items() if k != "github"},
        "settings": "Select a provider, budget, timeout and optional role policy",
        "github": modes["github"],
    })
    run = parser.parse_args(["run", "--interactive", "--brainstorm"])
    if mode == "settings":
        if not settings(run):
            return None
        mode = "plan" if run.provider == "plan" else choose("How should the team start?", modes)
    if mode == "github":
        target = input("Trusted GitHub repository (owner/repository): ").strip()
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}", target)
                or providers.redact(target) != target):
            raise ValueError("Enter a repository name without a URL or credentials.")
        issue = input("Open issue number: ").strip().removeprefix("#")
        if not re.fullmatch(r"[1-9][0-9]{0,8}", issue):
            raise ValueError("Choose a positive issue number.")
        run.github, run.issue = target, int(issue)
        mode = choose("How should the team start?", {k: modes[k] for k in ("brainstorm", "build")})
    if not mode:
        return None
    if mode != "plan" and run.provider == "auto" and not select_guided(run):
        return None
    while True:
        if mode == "plan" or run.provider == "plan":
            return parser.parse_args(["plan", "--brief=" + brief])
        destination = "Local project"
        if getattr(run, "github", None):
            destination = f"{run.github} #{run.issue} from develop"
            print("Read the issue status and clone develop. Selected source may go to the provider. "
                  "Testing and publishing a draft require separate approvals.")
        print(f"{destination} using {run.provider} ({run.model or 'session default'}). "
              "The brief and role outputs go to the selected provider.")
        print(f"Estimated allowance {run.budget_cents}¢ total, {run.step_cents}¢ per stage. "
              f"Provider timeout {run.timeout}s. Actual billing depends on your account.")
        answer = input("Start planning? [y = remember provider and model / once / change / settings / N] ").strip().lower()
        if answer in {"y", "yes", "once"}:
            if answer != "once":
                preferences.save(run.provider, run.model)
            break
        if answer == "change":
            if not select_guided(run, manual=True):
                return None
        elif answer == "settings":
            if not settings(run):
                return None
        elif answer in {"", "n", "no"}:
            return None
        else:
            print("Choose yes, once, change, settings or no.")
    for option in ("skill_pack", "skill_sha256", "skip_skill"):
        if hasattr(args, option):
            setattr(run, option, getattr(args, option))
    run.task = brief
    run.guided = mode
    run.approve_spend = True
    return run


def test_command():
    choice = choose("Which test suite should the team build and run after your test approval?", {
        "python": "python3 -m unittest discover -s tests",
        "node": "npm test",
        "custom": "Enter a trusted command and arguments",
    })
    if choice == "custom":
        return input("Test command: ").strip()
    return {"python": "python3 -m unittest discover -s tests", "node": "npm test"}.get(choice)
