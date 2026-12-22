# ShipFactory

**Idea in. Tested PR out.**

ShipFactory is an open-source AI software factory for indie builders and small teams. The starter provides a planning workflow and a contribution pipeline for taking an idea or an issue through implementation, testing, and human review.

## Get started

From a clone, use Python 3.10 or newer. The CLI runs offline and needs no API key.

```sh
./shipfactory demo
./shipfactory plan --brief "Let project coordinators export a filtered task list"
./shipfactory plan --brief-file ./brief.md
```

The demo shows a completed example. The `plan` command prints a worksheet you can fill in or hand to the model you already use.

- **Codex / ChatGPT desktop** — Open the clone as a project, then install **ShipFactory** from the repo marketplace in Plugins. Ask Codex to use the ShipFactory plan skill with your issue or idea. [OpenAI plugin documentation](https://developers.openai.com/plugins/build/plugins)
- **Claude Code** — From the clone, run `claude --plugin-dir "$PWD/plugins/shipfactory"`, then invoke `/shipfactory:plan` with your issue or idea. Use the absolute plugin path to load it while working in a different repository. [Claude Code plugin documentation](https://code.claude.com/docs/en/plugins)

## Review a repository

Run one of these commands from the ShipFactory clone. Give it a local checkout you trust. Omit the path to review the current directory.

```sh
./shipfactory review ../my-app
./shipfactory review ../my-app --agent claude
```

The first command runs Codex in a read-only sandbox. The second limits Claude Code to file reading and search. Install and sign in to the chosen CLI first. Source context goes to that provider under your account and usage plan. Redirect stdout to a file outside the target to keep a report.

The [reviewer](plugins/shipfactory/skills/review/SKILL.md) traces behavior through callers, checks regression risks and defensive controls, and identifies duplicated business rules and inaccurate docs. Each confirmed finding includes a location, impact, minimal fix and regression test. The report lists skipped areas and unresolved questions. In a loaded plugin session, ask Codex for a ShipFactory review or run `/shipfactory:review` in Claude Code.

## Delivery flow

| Stage | Roles | Artifact |
| --- | --- | --- |
| Define | Business analyst and product manager | Problem, scope, and testable acceptance criteria |
| Plan | Architect, designer, and scrum master | Approach, first PR, dependencies, and human approval |
| Build | Developer | Issue-linked topic branch or worktree and focused diff |
| Verify | QA and reviewer | Commands, results, and risk or rollback notes on the PR |
| Ship | Release manager | Human-reviewed merge and approved rollout |

The planning skill can guide the flow in your existing coding assistant. Automated agent dispatch, provider routing, per-run budgets, and the optional Jev decision layer are roadmap items.

## Contributing

```sh
./scripts/setup
./scripts/check
```

Open an issue before a contributor PR. Start from the latest `develop` and target `develop`. The admin promotes `develop` to `main` weekly or every other week. Use a branch like `feat/123-export-csv`, `refact/parser` or `bugFix/save-draft`. The owner approves contributor changes and can merge their own PRs after checks pass.

See [the Codex guide](AGENTS.md), [Claude Code guide](CLAUDE.md) and [GitHub review instructions](.github/copilot-instructions.md) for assistant workflows. See [contributing](CONTRIBUTING.md) for the first-PR workflow, [repository protections](docs/repository-protection.md) for maintainer setup, and the [security policy](SECURITY.md) for private disclosure.

ShipFactory uses the [MIT license](LICENSE).
