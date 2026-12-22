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

## Delivery skills

Both plugin hosts discover the same [skills directory](plugins/shipfactory/skills). Select a skill by its short description, then load only that skill's instructions. For example, ask for `factory-ba` with an issue or invoke `/shipfactory:factory-qa` with a revision and acceptance criteria.

The ten skills cover requirements, product scope, architecture, design, sequencing, development, QA, review, release and launch. Edit the [role guides](agents), [launch guide](scripts/launch.md) or [output contracts](scripts/package-skills.py), then run `python3 scripts/package-skills.py`. Run with `--check` to detect stale or missing files. The repository tests run this check too.

## Review a repository

Run one of these commands from the ShipFactory clone. Give it a local checkout you trust. Omit the path to review the current directory.

```sh
./shipfactory review ../my-app
./shipfactory review ../my-app --agent claude
```

The first command runs Codex in a read-only sandbox. The second limits Claude Code to file reading and search. Install and sign in to the chosen CLI first. Source context goes to that provider under your account and usage plan. Redirect stdout to a file outside the target to keep a report.

The [reviewer](plugins/shipfactory/skills/review/SKILL.md) traces behavior through callers, checks regression risks and defensive controls, and identifies duplicated business rules and inaccurate docs. Each confirmed finding includes a location, impact, minimal fix and regression test. The report lists skipped areas and unresolved questions. In a loaded plugin session, ask Codex for a ShipFactory review or run `/shipfactory:review` in Claude Code.

## Delivery flow

Use the role guides in order for a supervised change. Each role owns one artifact. Reference upstream decisions by ID and share only sanitized evidence. The implementation patch is the Git diff for the issue branch.

| Stage | Role | Primary artifact |
| --- | --- | --- |
| Define | [Business Analyst](agents/business-analyst.md) | `requirements.md` |
| Scope | [Product Manager](agents/product-manager.md) | `scope.md` |
| Design | [CTO / Architect](agents/cto-architect.md) | `architecture.md` |
| Design | [Designer](agents/designer.md) | `interaction.md` |
| Plan | [Scrum Master](agents/scrum-master.md) | `sequence.md` |
| Build | [Developer](agents/developer.md) | `implementation.patch` |
| Verify | [QA / Tester](agents/qa-tester.md) | `evidence.md` |
| Review | [Reviewer / Security](agents/reviewer-security.md) | `review.md` |
| Ship | [Release Manager](agents/release-manager.md) | `release.md` |

The planning skill can guide the flow in your existing coding assistant. Automated agent dispatch, provider routing, per-run budgets, and the optional Jev decision layer are roadmap items.

## Contributing

```sh
./scripts/setup
./scripts/check
```

Open an issue before a contributor PR. Start from the latest `develop` and target `develop`. The admin promotes `develop` to `main` weekly or every other week. Use a branch like `feat/123-export-csv`, `refact/parser` or `bugFix/save-draft`. The owner approves contributor changes and can merge their own PRs after checks pass.

See [the Codex guide](AGENTS.md), [Claude Code guide](CLAUDE.md) and [GitHub review instructions](.github/copilot-instructions.md) for assistant workflows. See [contributing](CONTRIBUTING.md) for the first-PR workflow, [repository protections](docs/repository-protection.md) for maintainer setup, and the [security policy](SECURITY.md) for private disclosure.

ShipFactory uses the [MIT license](LICENSE).

## Provider setup and diagnostics

Python 3.10+ includes the HTTP client. Run these from the clone. The first two commands work with the network disconnected.

```sh
./shipfactory doctor
echo 'Describe a CSV export test' | ./shipfactory ask
echo 'Describe a CSV export test' | ./shipfactory ask --provider local --model my-model --attempt-cents 1 --budget-cents 2
```

The default mock echoes sanitized input. Doctor lists installed commands and whether variables are present. It makes no authentication requests. For a hosted API, inject the selected environment variable through your shell or secret manager. Use the model ID supplied by your provider.

| Provider flag | Environment or prerequisite |
| --- | --- |
| `openai` | `OPENAI_API_KEY` |
| `anthropic` | `ANTHROPIC_API_KEY` |
| `xai` | `XAI_API_KEY` |
| `gemini` | `GEMINI_API_KEY` |
| `openrouter` | `OPENROUTER_API_KEY` |
| `local` | OpenAI-compatible server at `http://127.0.0.1:11434/v1`. Override with `SHIPFACTORY_BASE_URL`. Optional `SHIPFACTORY_LOCAL_KEY`. |
| `codex`, `claude`, `grok` | Install the matching CLI and sign in. Grok needs prompt-file support. Omit the model flag for CLI defaults. |
| `custom` | Set `SHIPFACTORY_COMMAND` to a trusted JSON argument array such as `["/usr/bin/cat"]`. Input arrives on stdin. |

For every live request set a conservative integer `--attempt-cents` allowance and a total `--budget-cents` per invocation. Retries count toward that limit. Defaults are `--timeout 60` seconds and `--retries 0` with at most five retries. Allowances are estimates. Set spending limits with the provider for billing enforcement. Retrying after a timeout can incur another charge.

Only submit text you may share with the selected provider. Known environment credentials and common token patterns are masked. Remove private data yourself before sending. CLI adapters run under your account in a temporary directory and can access local configuration. Review custom commands before enabling them. Use HTTPS for remote endpoints. Never place keys in arguments, tracked files or prompts.
