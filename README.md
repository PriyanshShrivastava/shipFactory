# ShipFactory

**Idea in. Tested PR out.**

ShipFactory turns an idea or an issue into a change on an isolated branch. Inspect the patch before running tests. Once QA and review pass, you can authorize a linked draft PR.

[Managed policy files and manual CI groups](docs/run-policy.md#managed-inputs-and-ci) support role ceilings and bounded, zero-token checks.

## Quick start

Use Python 3.10+ and Git 2.28+ on macOS, Linux or WSL. Sign in to a supported coding CLI or [configure a provider](#provider-setup-and-diagnostics) before a live run.

```sh
git clone --branch develop https://github.com/PriyanshShrivastava/shipFactory.git
cd shipFactory
./shipfactory doctor
```

Start with `./shipfactory` and choose **idea**, **review**, **continue** or **demo**. You can also start directly.

```sh
./shipfactory --idea "Help freelancers get invoices paid on time"
./shipfactory --review ../my-app
./shipfactory --audit ../workspace
```

With **idea**, choose **brainstorm** to compare three directions, **build** to develop a specific solution or **plan** for an offline worksheet. Omit the text to enter your brief at the prompt. Guided review asks for the repository and confirmation before sharing context with your signed-in CLI.

**Brainstorm** and **build** check for supported signed-in sessions and configured API adapters. With only `GEMINI_API_KEY` exported, enter your Gemini model ID when asked. Never paste a key into a ShipFactory prompt. If several providers are configured, choose by name or number. A configured key or local server address indicates availability for selection. Discovery makes no inference request and cannot verify quota or model access.

Check the proposed provider, model and allowance before starting.

- **y** starts planning and remembers the provider and model in `~/.shipfactory/preferences.json` (private to your user, shared across projects). Signed-in sessions use their default model. Remove the file to reset.
- **once** starts this run without changing your preference. **change** lets you pick another provider or model. Press Enter at confirmation to stop.
- If your preferred provider is unavailable, choose another provider or **plan** offline. To use a missing API, export its named variable in the shell and restart. A local server is selectable without a key.
- Spending approval, policy, timeout, endpoints, credentials and budgets are never stored in preferences. Resume keeps the existing run configuration. Explicit `run`, `ask` and repository review keep their own provider selection.

Choose **settings** in the idea menu or at confirmation to select a signed-in CLI, a compatible local server or an API with [environment credentials](#provider-setup-and-diagnostics). Enter the model identifier for API and local servers. Keep credentials out of the answers. Set the total allowance, per-stage estimate and timeout, then optionally select a [version-2 policy](docs/run-policy.md). The validated policy is copied into this run and survives resume. The example policy deliberately pauses before inference. Use the permissions dashboard to see the decision. A blank policy choice uses the standard gates without additional role restrictions.

For live work, confirm the provider and estimated allowance. Review requirements, product scope, design, architecture and sprint in order. Approve, replace the document, or send feedback to the author. At sprint approval choose Python, Node or a trusted test command. Inspect the patch before agreeing to run project code. Press Enter at a decision to stop, then use **continue** with the printed run ID. Run `./shipfactory dashboard RUN_ID` in a desktop terminal to open the private read-only tab. Select an agent to see its documents. Add `--controls` in the same shell as your provider setup to make planning decisions.

### Take a guided idea to a GitHub draft

Start with `./shipfactory --idea "Add an invoice total with rounding tests"`. Choose **github** and enter a trusted `owner/repository` and an open issue number. Choose **build** or **brainstorm**. Use **settings** first for custom limits. You need an authenticated GitHub CLI, Git HTTPS access, a configured Git identity and a remote `develop` branch. Include the intended scope in the brief. The issue lookup verifies status only.

1. Confirm the destination and provider allowance. The coordinator reads the issue and clones develop. Approved source context can reach the provider. Use trusted projects only. Tests run locally without an OS sandbox.
2. Approve or revise the brief, requirements, design, architecture and sprint. Choose a test suite, inspect the staged patch and approve execution separately.
3. After tests, QA and review pass, inspect the draft and evidence in the run folder. Press Enter to pause or type `publish` to authorize the topic push and draft PR. The draft links the issue with `Refs` until a maintainer verifies coverage. Review the changes for private content before pushing. No merge or deployment is automated.

The local **build** and **brainstorm** choices still use an isolated branch and generated tracking number. They never publish. The [stage review example](docs/agent-documents.png) shows a synthetic sprint. Reproduce the entire GitHub path offline with `python3 -m unittest discover -s tests -p test_guided.py`. It uses a local Git remote and simulated provider and GitHub responses.

**Change an existing project** using its committed develop branch. Substitute the checkout path and its trusted test command. Use `--base main` for a main-based project.

```sh
./shipfactory run --repo ../my-app --task "Add input validation and regression tests" --issue 43 --test "python3 -m unittest discover"
```

Follow the approval commands printed at each checkpoint. Local runs share selected context with the chosen provider. To publish, replace `--repo ../my-app` with `--github owner/project` and use an open issue in that repository. See [live setup and gates](#run-a-real-task).

### Read checkpoints in the terminal

Interactive reviews wrap text to your terminal width and separate headings, lists, code and handoff previews. The built-in formatter needs no dependencies. For styled checkpoint rules and menus, enable Rich in a virtual environment.

```sh
python3 -m venv ~/.venvs/shipfactory
source ~/.venvs/shipfactory/bin/activate
python3 -m pip install 'rich>=13,<16'
./shipfactory run --interactive --fail-once
```

Use `NO_COLOR=1` for the plain renderer. Redirected output retains Markdown without added styling. The formatter displays text only. It does not render external resources, change saved documents, advance gates or make provider calls.

### Try the offline exercise

```sh
./shipfactory run --interactive --fail-once
```

Review each checkpoint and enter `y` four times. The first test catches a missing CSV header. A repair produces a passing diff.

```text
complete | next none | fixes 1 | simulated 15/100 cents | actual 0 cents
```

| Command | Use it for | Requires |
| --- | --- | --- |
| `run --interactive` | Exercise real Git and QA with a fixed task | Local tools |
| `plan` | Prepare a custom worksheet | Python |
| `review` | Inspect a checkout | Signed-in coding assistant |
| `ask` | Send text to a provider | Mock, local server, subscription CLI or API credentials |
| `share ID` | Copy a Markdown run card | Local run state |

API adapters include OpenAI, Anthropic, Gemini, xAI, OpenRouter and compatible local servers. The offline demo uses a fixed fixture. External publication and deployment remain human decisions.

Run `./shipfactory share RUN_ID` with the printed ID. Live task text and project identifiers stay private. Add `--public-pr` to include a recorded PR after checking repository visibility with GitHub CLI. See the [synthetic expense example and launch checklist](docs/launch.md).

[![Built with ShipFactory](https://img.shields.io/badge/Built_with-ShipFactory-23544e)](https://github.com/PriyanshShrivastava/shipFactory)

See [the reproducible proof and raw measurements](docs/public-proof.md) for the offline run, [terminal recording](benchmarks/delivery.cast) and [three scripted task comparisons](benchmarks/task-proof.json).

## Requirements and setup

| Task | Requirements |
| --- | --- |
| Offline delivery run | macOS, Linux or Windows with WSL, Python 3.10+, Git 2.28+ and a writable directory |
| Contributor checks and hooks | Bash, Git and Python as above |
| Assistant review | A trusted checkout and the selected assistant CLI installed and authenticated |

The exercise uses the Python standard library, an isolated local Git repository and a deterministic mock provider. After cloning, you can disconnect the network. No account, keys, package installation, Docker or Git identity setup is required for this exercise.

```sh
git clone --branch develop https://github.com/PriyanshShrivastava/shipFactory.git
cd shipFactory
python3 --version
git --version
./shipfactory run --interactive --fail-once
```

If you already have the project, run the last command from the updated clone. If the executable bit is missing, use `python3 shipfactory run --interactive --fail-once`.

### What to expect

1. Copy the printed run ID. Review the product scope and architecture, answering `y` at each gate to proceed.
2. The developer writes a CSV exporter on an isolated issue branch. With `--fail-once`, the first implementation omits the header. QA executes three Python assertions, records the failure, and requests a repair. The next attempt must pass before review.
3. Inspect the patch, QA report and review before approving the simulated merge and deployment. The final summary should show `complete`, `fixes 1` and `actual 0 cents`. Omit `--fail-once` for the direct path.

The exercise uses a built-in task and simulated decisions. The diff and test results come from the local fixture. PR preparation, merge and deployment produce local records only. The command never contacts GitHub, pushes code or deploys a service. The fixture issue number is local to this exercise.

### Resume after a break

Answering no or pressing Enter leaves a gate waiting. Reuse the same working directory. The following commands show a second run with separate approval steps. Replace the example ID with the value printed on your machine.

```sh
./shipfactory run --issue 42
RUN_ID=123456789abc
./shipfactory status "$RUN_ID"
./shipfactory approve "$RUN_ID" prd
./shipfactory approve "$RUN_ID" architecture
./shipfactory approve "$RUN_ID" merge
./shipfactory approve "$RUN_ID" deploy
./shipfactory status "$RUN_ID"
```

Use `./shipfactory pause "$RUN_ID"` between stages and `./shipfactory resume "$RUN_ID"` after a pause or interruption. Add `--step` to run, approve or resume to stop after one stage. Resume preserves pending approvals. Use `./shipfactory cancel "$RUN_ID"` to end an unfinished run and keep its evidence. If a stage is busy, the command records a cancellation request. Local provider and test processes check it at most every 200 ms and stop their subprocess group. In-flight API, routing, and publication calls keep their existing timeouts. Their results cannot start another stage once cancellation is observed. Use `status` to confirm the recorded outcome.

### Local OpenTelemetry

Each new run writes private `traces.otlp.jsonl`, `logs.otlp.jsonl` and `metrics.otlp.jsonl` files in `.factory/runs/<id>/`. Run `./shipfactory status RUN_ID` to regenerate them from an older checkpoint. Inspect the [OTLP file format and privacy limits](docs/local-opentelemetry.md). The built-in file exporter needs no collector, API key or extra packages. It ignores remote exporter configuration.

### Evidence and troubleshooting

Each run has a private directory at `.factory/runs/<id>/` under the directory where you started. Inspect `implementation.patch`, `QA_REPORT.md`, `REVIEW.md`, `BUG-1.md` after a failure, and `events.jsonl` for decisions and costs. The Git fixture lives in `project/`. Treat `state.json` as the authoritative checkpoint. The status command regenerates reports from it, so keep personal notes elsewhere.

- **Budget stop** — `--budget-cents 100 --step-cents 1` are the default simulated amounts. Reports mark 50%, 80% and 100%. The next step stops if it would exceed the cap.
- **Fix limit** — `--max-fixes 2` permits two repairs. Use `--fail-once --max-fixes 0` to see a failed run. Budget and fix stops return exit code 1. Start a new run to change limits.
- **Run busy** — Another process is checkpointing. Retry after it finishes. For an unknown ID, check your directory. For a changed fixture, inspect the branch and restore the expected revision before resuming.

## Search local run history

```sh
./shipfactory history
./shipfactory history --actor QA --tool tests --outcome failure
./shipfactory history --status waiting --limit 10 --json
./shipfactory history --rebuild
```

Use the returned run ID with `./shipfactory dashboard RUN_ID`. The [SQLite history index](docs/local-history.md) lives under `.factory/history/` in your working directory. Python's standard `sqlite3` module handles storage. No database service or network connection is needed. Use `--rebuild` after an upgrade to include all earlier runs.

## Inspect a run

From the run's working directory, start `./shipfactory dashboard RUN_ID`. The desktop tab opens automatically. The printed loopback URL shows a summary. Mission control streams local changes with Server-Sent Events. For a headless Linux VM, use [SSH port forwarding](docs/run-dashboard.md#watch-a-run-on-a-vm) to keep the dashboard private. Select any agent to inspect its latest stage and filter the telemetry log. Choose **Replay** to see fast attempts in sequence. Replay does no work and spends no tokens. The dashboard is read-only by default.

![Active development during a run with a local stub provider](docs/agent-network.png)

For a key-free demo, run `./shipfactory run --fail-once`. Open its dashboard, then approve `prd` and `architecture` using the commands under **Run controls in your terminal**. Choose **Tools** and filter by **Needs attention** to see the first failed test. Clear that filter to see the repair and passing test. Download the filtered rows with **NDJSON** or the bounded snapshot with **Export JSON**. All telemetry stays local.

![Read-only dashboard showing an offline run at the merge approval gate](docs/run-dashboard.png)

Use **Handoffs** for recorded exchanges between roles, **Executions** for individual attempts and timing, and **Permissions** for role policy and decisions. Search for a capability such as `handoff` to see recorded permission decisions. The budget panel shows estimated input tokens when usage data is available. The merge screenshot includes synthetic permission and handoff events.

### Review plans in the browser

Press Enter at the current decision to leave the guided prompt. From the directory where you started the run, use a terminal with the same provider login or exported key. Replace `RUN_ID` with the printed ID.

```sh
./shipfactory dashboard RUN_ID --controls
```

Use the automatically opened tab. Select an agent to jump to its saved documents. Switch between outputs for the same agent, choose a saved version or use **Current step** to decide. A failed stage can have no document. Earlier stages remain available. On guided plans, **Revise** replaces the draft, **Answer** adds direction, **Reject** requests a new draft and **Approve** advances the run. Confirm the decision in the browser. Approval and rejection can use the existing provider allowance. **Lock documents** clears the display. Restart the dashboard to reopen private documents after locking or refreshing. On a VM, use the [SSH instructions](docs/run-dashboard.md#watch-a-run-on-a-vm).

If you already approved in the browser, the old terminal prompt is stale. Check `./shipfactory status RUN_ID` before doing anything else. If the next agent is paused, use `./shipfactory resume RUN_ID --interactive` in a shell with provider access. A retry can reserve another stage allowance. You can read saved documents without a provider key.

Tests, publication, merge and deployment keep their separate CLI gates. Cancellation and permission revocation still require terminal confirmation. [See the controls and privacy guide](docs/run-dashboard.md#local-controls).

![Stage review with a synthetic sprint plan](docs/agent-documents.png)

The default server reads one local checkpoint and packaged assets. Browser export contains allowlisted metadata. See the [dashboard guide](docs/run-dashboard.md) for the permissions matrix, limits and browser smoke test.

## Run a real task

Use a trusted local project, or supply a GitHub repository for publication. The local command clones the committed base into the run folder. Your original working tree stays separate. Omit both repository options for a new local idea. Provide an issue number and the exact test command you trust.

```sh
./shipfactory run --task "Add CSV export and regression tests" --repo ../my-app --issue 42 --test "python3 -m unittest discover -s tests"
./shipfactory run --idea "Build a small unit converter CLI and unittest suite" --issue 43 --test "python3 -m unittest discover"
./shipfactory run --github owner/project --issue 42 --task "Handle empty exports" --test "npm test"
```

The default base is develop. Pass `--base main` for a project based on main. The GitHub path requires signed-in `gh`, Git HTTPS access, a configured commit identity and an existing open issue. Use `gh auth setup-git` if necessary. Run from a private directory outside the target when using an absolute path to the executable.

Automatic selection checks for a ChatGPT login first, then a signed-in Claude Code session. Use `--provider claude` or `--provider codex` to pin a CLI. Select an API explicitly with `--provider openai --model MODEL_ID` or another configured API below. Selected source excerpts, task text and evidence go to that provider. Review your data sharing permissions first. Each live stage reserves `--step-cents` before starting, including failed attempts. Set a conservative estimate and `--budget-cents`. Actual charges depend on the account. Default timeout is 180 seconds.

Follow each printed approval command. Read the PRD and architecture first. At **test**, inspect the staged diff in the isolated project and install any needed dependencies there. The test command executes project code under your OS account with a temporary home and minimal environment. Use a disposable VM for untrusted projects. The developer supplies full contents for new files and a unique old/new block for each existing file. Hidden paths, deletions and binary edits are outside this adapter's scope.

A failed test or negative QA/reviewer verdict returns evidence to the developer and requires another test approval. At **publish**, check the target and diff. Approval pushes only the issue branch and opens a linked draft PR. Local-only runs stop at a PR draft artifact. **Merge** and **deploy** are human confirmations that advance the checklist. Perform those actions separately. Use the status, pause, resume and cancel commands above for recovery.

### Static review evidence

During live review a deterministic gate checks changed `index.html` pages for a title and a body or main element. It reads at most 12 staged pages of 128,000 bytes each under Reviewer read policy. It never serves or executes HTML. No matching page means no additional content reads. The gate adds zero inference tokens. Inspect `GUARDRAILS-N.md` for the current attempt. Failures enter the bounded developer repair loop before model review.

For a deliberately different document structure only, inspect the patch and obtain the staged tree with `git -C .factory/runs/RUN_ID/project write-tree`. At test approval use `./shipfactory approve RUN_ID test --accept-static-layout TREE` to record a human layout exception on that tree and attempt. **This also authorizes the configured project tests.** Missing read permission, size limits, test failures, credential checks and independent review still block delivery. The static gate does not assess rendered behavior.

## Scope a live run

Use a [version-2 run policy](docs/run-policy.md) to limit role access by capability, repository, base branch, provider, path, exact test command and expiry. Add `--policy ./policy.json --approve-spend` and an explicit provider to the live run command. Every configured layer must allow the operation. Denials and revocations are recorded in `events.jsonl`.

| Permission | What it controls |
| --- | --- |
| Read and edit | Repository excerpts shared with roles and paths the developer may change |
| Test | Exact command and arguments, after human approval |
| Inference, network, spend and secret | Provider dispatch, estimated allowances and use of configured credentials |
| Handoff | Previous role artifacts and detailed evidence shared with another role |
| GitHub and publication | Issue lookup, issue branch push and draft PR creation after approval |

Run `./shipfactory revoke RUN_ID "Developer" edit` from the run's working directory to remove that capability before subsequent steps. Scoped runs use deterministic routing and skip provider dispatch when mandatory permissions fail. The policy governs ShipFactory's tools. Use a disposable environment for untrusted project code.

## Local previews

[Try the seeded preview](docs/local-preview.md#seeded-example) with `./shipfactory preview examples/invoice-preview --seed invoices --flag show_totals`.

Use the [local static preview guide](docs/local-preview.md) to review a build with synthetic data and no cloud credentials.

## Planning and assistant setup

```sh
./shipfactory demo
./shipfactory plan --brief "Let project coordinators export a filtered task list"
./shipfactory plan --brief-file ./brief.md
```

The demo shows a completed example. The `plan` command prints a worksheet you can fill in or hand to the model you already use.

- **Codex / ChatGPT desktop** — Open the clone as a project, then install **ShipFactory** from the repo marketplace in Plugins. Ask Codex to use the ShipFactory plan skill with your issue or idea. [OpenAI plugin documentation](https://developers.openai.com/plugins/build/plugins)
- **Claude Code** — From the clone, run `claude --plugin-dir "$PWD/plugins/shipfactory"`, then invoke `/shipfactory:plan` with your issue or idea. Use the absolute plugin path to load it while working in a different repository. [Claude Code plugin documentation](https://code.claude.com/docs/en/plugins)

## Inspect and configure skills

List registered roles and checklists or preview a selection offline. No API key, model call or project checkout is needed.

```sh
./shipfactory skills
./shipfactory skills --stage qa_report --task "Verify API pagination and retry behavior"
./shipfactory skills --stage development --task "Refactor shared billing rules" --json
```

Development, test planning, QA and review add up to three relevant checklists within 480 UTF-8 bytes per request. They share the existing provider call. Run `./shipfactory dashboard RUN_ID` and choose **Telemetry → Skills** to inspect role, stage, version, selection reason and estimated additional input tokens. A sent checklist records guidance. Test results and evidence establish whether the change passed.

Use `--skip-skill ID` on a live `run` or `--idea` to omit an optional checklist. See [routing, permissions and pinned local packs](docs/skill-registry.md) and the [example QA pack](examples/qa-skills.json). The registry lists local audit controls when the workspace audit module is installed.

![Filtered skill activity from a synthetic QA run](docs/skill-activity.png)

## Delivery skills

Both plugin hosts discover the same [skills directory](plugins/shipfactory/skills). Select a skill by its short description, then load only that skill's instructions. For example, ask for `factory-ba` with an issue or invoke `/shipfactory:factory-qa` with a revision and acceptance criteria.

The ten skills cover requirements, product scope, architecture, design, sequencing, development, QA, review, release and launch. Edit the [role guides](agents), [launch guide](scripts/launch.md) or [output contracts](scripts/package-skills.py), then run `python3 scripts/package-skills.py`. Run with `--check` to detect stale or missing files. The repository tests run this check too.

## Audit a workspace

Run one read-only inventory across a local folder of Git checkouts. Python 3.10+ on macOS, Linux or WSL is enough for offline use. No project installation, GitHub access or API key is required.

```sh
./shipfactory --audit ../workspace
```

Open the printed loopback URL. Select any matrix cell to see the evidence and follow-up. The dashboard shows control coverage, dependency file pairs, skipped checks, permissions and timestamped activity. Close it with Ctrl-C after the report path appears. The Markdown, JSON, HTML and activity exports remain under `~/.shipfactory/audit-RUN_ID/`.

**Optional Gemini ranking** uses your exported `GEMINI_API_KEY`. Choose a model at the prompt or reuse a saved Gemini preference. Confirm the estimate before sending only control categories and counts. This step can reorder the review list. The local evidence stays unchanged.

```sh
./shipfactory --audit ../workspace --provider gemini
```

[Read the coverage summary](docs/workspace-audit.md#reading-coverage) to distinguish observed declarations, review items, skipped controls and unknown results.

The seven checks cover dependency locks, CI permission declarations, environment ignore patterns, dependency updates, ownership, reporting policy and license notices. They inspect root configuration in each working copy. They cannot establish application security, validate dependency versions or confirm remote branch protection. See [audit coverage, permissions, costs and limitations](docs/workspace-audit.md).

![Synthetic workspace control matrix with project filters, evidence and live activity](docs/workspace-audit.png)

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

The offline engine demonstrates these handoffs with a fixed task. For a custom issue, use the role guides with your coding assistant.

For ready-label claims, status updates and manual requeue after completion, see the [tracker guide and permissions table](docs/tracker.md).


## Contributing

PRs include test output and visual evidence. Maintainers can enable advisory review with the `GEMINI_API_KEY` Actions secret and disable it with `SHIPFACTORY_AI_REVIEW=false`. See [review setup and cost limits](docs/pr-evidence.md).

```sh
./scripts/setup
./scripts/check
```

Open an issue before a contributor PR. Start from the latest `develop` and target `develop`. The admin promotes `develop` to `main` weekly or every other week. Use a branch like `feat/123-export-csv`, `refact/parser` or `bugFix/save-draft`. The owner approves contributor changes and can merge their own PRs after checks pass.

See [the Codex guide](AGENTS.md), [Claude Code guide](CLAUDE.md) and [GitHub review instructions](.github/copilot-instructions.md) for assistant workflows. See [contributing](CONTRIBUTING.md) for the first-PR workflow, [repository protections](docs/repository-protection.md) for maintainer setup, and the [security policy](SECURITY.md) for private disclosure.

ShipFactory uses the [MIT license](LICENSE).

### Post-merge verification

[Run an approved release](docs/release-runner.md) from the clean origin/main merge. The runner verifies ancestry twice, applies the trusted plan, and records test, deploy, smoke and rollback evidence plus a private Markdown incident summary or release notes. No automatic deployment or posting occurs on merge.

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

## Advance multiple local runs

Use `./shipfactory batch RUN_ID_1 RUN_ID_2 --jobs 2` from the runs' original working directory. Each worker advances one existing run in its own checkout. Waiting and terminal runs are left alone. The command prints each run's state so you can open its evidence and act on pending approvals. Budgets, test permissions and publication gates remain per run. Resolve conflicts in a reviewed topic branch.

Before combining branches in a trusted local checkout, run `./shipfactory conflicts PATH FIRST_SHA SECOND_SHA` with full commit IDs and Git 2.38+. This performs a simulated merge in a temporary bare clone. Exit 1 requires manual resolution and new tests. Exit 2 indicates an invalid or unavailable check. Each Git command has a 60-second limit. No branch writes, provider calls or remote access. The manual command copies reachable local history temporarily, so allow disk space for the clone.

Use `./shipfactory supersede OLD_ID NEW_ID` for distinct unpublished runs of the same GitHub issue, base and repository. The first ID is the cancellation target. Check its status before proceeding. Replacement work retains all gates. A push cancels superseded CI jobs and triggers fresh checks. The metadata workflow uses read-only GitHub access and never checks out fork code. It can escalate conflicts for manual resolution. It cannot cancel a process on a separate laptop.


## Brainstorm and approve a build

From a trusted working directory, sign in to a supported CLI and describe your users, constraints and timeline. This example creates a local project. Use an open issue and `--github owner/repo` for draft publication.

```sh
./shipfactory run --brainstorm --idea "Suggest three small tools for freelance tutors. One weekend, Python standard library, local storage." \
  --issue 50 --test "python3 -m unittest discover -s tests" \
  --budget-cents 30 --step-cents 1 --timeout 180 --approve-spend
```

Read the printed BRD file. Approve the recommendation or replace it with the selected brief before approving. In the following commands replace RUN_ID with the printed ID.

```sh
echo "Build a local lesson fee calculator for tutors with Python unittest coverage." | ./shipfactory revise RUN_ID idea
./shipfactory approve RUN_ID idea
./shipfactory dashboard RUN_ID
```

Use [browser review](#review-plans-in-the-browser) for planning decisions or follow the printed terminal commands in the same directory. The gates are **idea → PRD → design → architecture → sprint and remaining budget → test → publication (GitHub only) → merge → deploy**. Sprint approval starts test planning and development. Inspect the patch before authorizing test execution. Merge and deployment remain manual.

![Synthetic local run at sprint approval](docs/brainstorm.png)

At any of the first five gates, replace the current document with `./shipfactory revise RUN_ID GATE < edited.md` using the printed lowercase gate name. The engine saves the previous version and stays at the gate. Keep manual replacements within 1,800 characters. Revisions cost zero model calls. Use cancel to abandon a plan.

**Reviewing a long plan** works on existing runs too. Use `./shipfactory resume RUN_ID --interactive` from the original working directory. Approving preserves the whole plan locally. Each downstream role that receives a plan gets up to 1,800 characters per document. Longer plans keep the first 1,200 characters and the ending with a marker for omitted material. In guided review, choose **preview** to inspect this excerpt before approval.

Use **answer** at any guided planning gate to add answers to open questions or specify a direction. Enter one line of up to 1,100 characters without credentials. Your direction appears first, so it fits in the excerpt. Using **answer** again replaces that direction. This saves a local revision and returns to the same gate without calling a provider. Review and **approve** separately to start the next stage. If a critical constraint is in the omitted middle, restate it in your direction or **revise** the document before continuing.

To send a document back to its author, pipe the requested changes to `./shipfactory reject RUN_ID GATE`. For example, `echo "Limit the MVP to offline use" | ./shipfactory reject RUN_ID prd` archives the rejected version, reruns Product using the approved brief and your feedback, and pauses again at PRD approval. Each rejection uses one new stage allowance. Earlier approvals stay in place. The run accepts up to 50 revisions or rejections.

Live roles exchange approved plan excerpts, the staged patch and test or review failures. A returned provider call records the sender, receiving role, document category and character count in events.jsonl. Read the local documents for detail. A handoff records the supplied context, without claiming that the model followed it.

Planning consumes the existing stage allowances. The startup flag authorizes estimated reservations within the run budget. Actual charges depend on the provider. Scoped policies must allow handoffs for roles consuming earlier plans. The workflow shares bounded artifacts sequentially. It requires a live provider for custom ideas. The offline exercise still uses its fixed fixture.

### Recover a paused run

Open `./shipfactory dashboard RUN_ID --controls` to pause an active role, page through historical events, retry one eligible paused stage, hold or restore a scoped role permission, or inspect a published draft from the private tab. Review the requested action in the dashboard terminal. [Recovery, approval boundaries and private evidence](docs/run-dashboard.md#control-a-paused-stage) · [Synthetic controls](docs/run-controls.png)
