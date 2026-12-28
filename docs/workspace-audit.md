# Audit local repositories

From ShipFactory, replace the path with a trusted checkout or the parent folder of several checkouts. Both `audit` and `--audit` work.

```sh
./shipfactory --audit ../projects
./shipfactory audit ../projects/backend --no-dashboard
```

The dashboard starts on an ephemeral IPv4 loopback port in the same process. Open the printed URL. Select a result to narrow the evidence list, or filter by repository and status. The activity log retains fast steps that may finish between Server-Sent Events updates. No external telemetry is sent. Anyone with access to the host's loopback port could see this view. For a trusted VM, use `--port 8765` and the [SSH forwarding instructions](run-dashboard.md). Keep the port private.

The server stays open for 900 seconds after export. Set `--seconds` from 1 to 3600 or press Ctrl-C to close it. Use `--no-dashboard` to export and exit. Audit reports are independent of build runs and their history. Open the saved `report.html` after the live session ends. The same private directory contains `report.md`, `report.json` and `activity.jsonl`. Remove the directory when you no longer need it.

## Coverage and interpretation

The auditor reads the current working copy, including local changes. It never invokes Git, loads repository plugins, follows checkout links, installs dependencies, runs code, writes into the workspace, contacts a remote repository or opens PRs. Use a stable working copy during the audit. This is a live inventory without snapshot isolation.

- Discovery stops at each `.git` directory. A nested `.git` file is counted separately and skipped to avoid duplicate worktrees. Pass a linked checkout directly to include it. Hidden directories, dependency and build folders, and symlinks are excluded during discovery. Nested repositories inside an admitted checkout are outside the discovery boundary.
- Repository IDs follow sorted relative paths. Only recognized project role words are displayed. Other names, original paths, source lines, remote URLs and workflow filenames stay out of the view. Workflow numbers refer to sorted YAML filenames.
- **Observed** indicates a file or declaration was present. **Review** indicates a missing signal with a suggested manual check. The severity describes review priority. **Unknown** means the relevant ecosystem or workflow was not observed. **Skipped** means a policy, file type or input limit prevented the check.
- Dependency checks pair root Node, Python, Rust, Go, PHP, Ruby and Dart manifests with adjacent lock or checksum files. Missing files can be appropriate for libraries or shared workspaces. The auditor does not resolve versions or consult advisories.
- CI checks look for a top-level permissions declaration in GitHub workflow YAML. Check job-level overrides, inherited permissions and actual scopes manually. A root ignore pattern cannot prove that no secrets are tracked. Update services, review owners, licenses and disclosure policies are presence checks and may be managed centrally.
- No application vulnerability detection, exploit testing, cloud discovery, credential extraction, automatic remediation or compliance certification is provided.

Discovery allows up to 32 checkouts, 16 directory levels, 8,192 scanned directories, 2,048 queued paths, 4,096 names per discovery folder and 15 seconds between directory checks. Control checks allow 60 seconds between repositories, 64 workflow directory entries and at most 128 KiB per inspected text file. Symlinked and multiply linked files are refused. A partial inventory or empty selection returns exit code 1 after the dashboard closes. Configuration errors return 2.

## Audit skills

Each control is a versioned, local read-only skill. Expand the evidence to see its identifier, version and result. The activity log records each decision by repository. Checks use zero model tokens. Optional provider ranking is shown separately. The shared `skills` command lists these controls when the delivery registry is installed.

To narrow a run, repeat `--skip-skill` with a control ID from `./shipfactory audit --help`. For example, `./shipfactory --audit ../projects --skip-skill audit-license` omits license inspection. Disabled controls remain visible as skipped and do not contribute to prioritization. Keep at least one control enabled. The flag cannot disable delivery gates or override read restrictions.

## Provider and permission boundaries

Offline is the default. For optional ranking, export the API credential in the shell using the [provider setup](../README.md#provider-setup-and-diagnostics). Never enter a key at the model prompt.

```sh
./shipfactory --audit ../projects --provider gemini
```

When at least two control categories need review, the CLI uses a matching saved model or asks for an identifier. Provide `--model` to override it. Approving sends only fixed category IDs, headings and aggregate counts to the selected API. The request has no repository names, paths, prompts from project files, source or raw evidence. Only an exact permutation of those IDs can affect ordering. Unusable responses leave the deterministic findings available. Noninteractive callers must explicitly supply `--approve-spend` to authorize a request. Other API adapters share the same restrictions.

There is one attempt, no retries, a 256 output token request limit, a 64 KiB response cap and a default 30-second network timeout. Set `--timeout` from 1 to 120 seconds. The default estimate is 1 cent against a 5-cent allowance. Set `--attempt-cents` and `--budget-cents` for your provider. A zero allowance blocks ranking. The dashboard displays reported input and output tokens when supplied and reserved cents. These estimates cannot guarantee the provider's invoice. Check the advisory status to distinguish a completed local inventory from a successful ranking.

Optional `--policy PATH` accepts [version 2 rules](run-policy.md). Every configured layer must permit a capability. A denial takes precedence. The `Auditor` needs `read` for the workspace root (`.`), discovery directories, markers and inspected paths relative to the workspace. Use `repo` set to `local` and omit branch selectors. The `Reviewer` needs `handoff`, `network`, `secret`, `inference` and `spend` for the selected provider. The reviewer allowance further restricts spending. No policy can grant project execution or mutation in audit mode.

Use `SHIPFACTORY_KILL_SWITCH=1` before invocation to deny access. Policy files are loaded at startup. Restart to change grants or interrupt the process to stop the audit. Requests already sent cannot be recalled.

### Reading coverage

The executive summary counts each repository and control pair once. Observed and Review have local evidence. Unknown and Skipped appear in the unassessed list. A low review count with unassessed controls requires follow-up. Priority counts describe configuration review effort. Confidence labels describe evidence quality, without assigning numeric probabilities. Use the per-run reference (for example `R01/audit-environment`) across JSON, HTML, Markdown and the live dashboard.

The environment check uses the last recognized root rule and accounts for direct negations. Complex Git patterns and nested ignore rules still need manual verification. Workflow numbers use sorted filenames without exporting private names. No new paths are inspected, commands executed or tokens spent.

![Synthetic audit coverage and confidence](audit-coverage.png)
