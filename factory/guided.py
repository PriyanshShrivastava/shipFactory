"""Interactive intake for local projects. Keep automation on the explicit run command."""
from pathlib import Path

from . import live, policy, providers


def choose(question, options):
    print(question)
    for number, (name, description) in enumerate(options.items(), 1):
        print(f"  {number}. {name} — {description}")
    while True:
        answer = input("Choose a number or name, or press Enter to stop: ").strip().lower()
        if not answer:
            return None
        for number, name in enumerate(options, 1):
            if answer in {name, str(number)}:
                return name
        print("Choose one of the listed options.")


def positive_limit(label, default, maximum):
    value = input(f"{label} [{default}]: ").strip() or str(default)
    if not value.isascii() or not value.isdecimal() or len(value) > 9 or not 1 <= int(value) <= maximum:
        raise ValueError(f"Choose a whole number from 1 to {maximum}.")
    return int(value)


def settings(run):
    from .engine import STAGES

    choices = {"codex": "Signed-in CLI", "claude": "Signed-in CLI"}
    for name in providers.APIS:
        choices[name] = "Compatible server" if name == "local" else "API using environment credentials"
    provider = choose("Which provider should handle this run?", choices)
    if not provider:
        return False
    run.provider = provider
    if provider in providers.APIS:
        run.model = input("Model identifier: ").strip()
        if not run.model or len(run.model) > 128 or not run.model.isprintable() or providers.redact(run.model) != run.model:
            raise ValueError("Enter a credential-free model identifier.")
    run.budget_cents = positive_limit("Total estimated allowance in cents", run.budget_cents, 1000000)
    run.step_cents = positive_limit("Estimated cents per stage", run.step_cents, run.budget_cents)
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
    mode = choose("What should we do with this idea?", {
        **modes, "settings": "Select a provider, budget, timeout and optional role policy",
    })
    run = parser.parse_args(["run", "--interactive", "--brainstorm"])
    if mode == "settings":
        if not settings(run):
            return None
        mode = choose("How should the team start?", modes)
    if not mode:
        return None
    if mode == "plan":
        return parser.parse_args(["plan", "--brief=" + brief])
    if run.provider == "auto":
        run.provider = live.select_provider()
    print(f"Local project using {run.provider}. The brief and role outputs go to the selected provider.")
    print(f"Estimated allowance {run.budget_cents}¢ total, {run.step_cents}¢ per stage. "
          f"Provider timeout {run.timeout}s. Actual billing depends on your account.")
    if input("Start planning with this allowance? [y/N] ").strip().lower() not in {"y", "yes"}:
        return None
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
