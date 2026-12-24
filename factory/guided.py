"""Interactive intake for local projects. Keep automation on the explicit run command."""
from pathlib import Path

from . import live, providers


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
    mode = choose("What should we do with this idea?", {
        "brainstorm": "Compare three directions and recommend one",
        "build": "Develop this specific idea, starting with requirements",
        "plan": "Print an offline worksheet without calling a provider",
    })
    if not mode:
        return None
    if mode == "plan":
        return parser.parse_args(["plan", "--brief=" + brief])
    run = parser.parse_args(["run", "--interactive", "--brainstorm"])
    run.provider = live.select_provider()
    print(f"Local project using {run.provider}. The brief and role outputs go to your signed-in provider.")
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
