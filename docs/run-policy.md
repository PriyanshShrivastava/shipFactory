# Run governance

Pass `--policy ./policy.json` when creating a run. ShipFactory validates the file and copies the policy into the local checkpoint. Resume uses that snapshot. Keep the policy and checkpoint under the run owner's control.

## Version 2 scoped policy

This example permits local intake and then pauses at the business analyst stage before any provider call. Add an explicit allowance in each applicable layer for each operation you intend to authorize.

```json
{
  "version": 2,
  "layers": {
    "repository": [
      {"actor": "Coordinator", "capability": "checkout", "effect": "allow", "repo": "new"},
      {"actor": "Coordinator", "capability": "branch", "effect": "allow", "repo": "new"}
    ],
    "run": [
      {"actor": "Coordinator", "capability": "checkout", "effect": "allow", "repo": "new"},
      {"actor": "Coordinator", "capability": "branch", "effect": "allow", "repo": "new"}
    ]
  },
  "actor_cents": {"QA": 8, "Developer": 12}
}
```

```sh
./shipfactory run --task "Build a unit converter" --issue 42 \
  --test "python3 -m unittest discover" --provider local --model example \
  --policy ./policy.json --budget-cents 20 --step-cents 1 --approve-spend
./shipfactory revoke RUN_ID "Developer" edit
./shipfactory status RUN_ID
```

Every configured layer must contribute a matching allow. A matching deny or missing allowance in any layer blocks the operation. Recognized layers are `system`, `organization`, `repository`, `run` and `agent`. All configured layers come from the local policy file. An empty layer denies all actions. The registry in `factory/engine.py` supplies the actor names, and `"actor": "*"` matches all actors.

- Use exact `repo`, `branch` and `provider` values. A repository is `owner/repo` for GitHub, `local` for an existing local checkout or `new` for a new project. Repository names are case-insensitive. The branch selector refers to the configured base branch. Published changes still go to a generated issue branch.
- Use relative `paths` patterns for `read` and `edit`. Patterns match the full relative path, and `*` can cross directory separators. An edit to an existing file requires both permissions. A denied path blocks the whole edit batch before any file is written.
- An allow for `test` must contain the entire `argv` array, including executable and arguments. Match the parsed command exactly. Keep credentials out of the policy, task and command line.
- Allow rules may specify an absolute UTC `expires` timestamp in `YYYY-MM-DDTHH:MM:SSZ` format. Expired rules contribute no grant. A deny stays in force for the life of the run.

| Operation | Capabilities | Human control |
| --- | --- | --- |
| Prepare isolated local checkout | `checkout`, `branch` | Start the run |
| Fetch repository and validate linked GitHub issue | `network`, `github_read`, `secret` | Select the target at startup |
| Send a live model request | `inference`, `network`, `spend` | Explicit provider and `--approve-spend`. Configure run and per-role ceilings |
| Use configured API or signed-in session credentials | `secret` | Allow the actor and provider to use those credentials |
| Supply repository excerpts or staged diff to a role | `read`, plus `handoff` for the diff | Scope visible paths |
| Pass previous role artifacts and detailed test output | `handoff` | Allow that transfer separately. Use `read` scopes to control fresh source excerpts |
| Apply a batch of file changes | `edit`, plus `read` for existing files | Review the staged changes at the test gate |
| Execute tests | `test` with exact arguments | Approve the test gate |
| Open an issue-linked draft PR | `publish`, `network`, `github_read`, `secret`, `branch`, `push`, `create_pr` | Approve publication separately. Merge and deployment stay manual |

The checks are deterministic. They run before dispatch and at tool entry points, use no model tokens and apply to retries. Missing mandatory permissions pause dispatch or hold publication. Optional reads and handoffs omit the disallowed data. The event log records the time, role, stage and capability for decisions. Repeated outcomes within a stage include an occurrence count. Denial events omit the scoped paths, command and credential values. Scoped runs reserve the configured cents only on model stages. Reservations are estimates. Scoped runs use deterministic decision routing.

Revocation applies to one actor and capability or to all actors with quoted `"*"`. It persists across resume. Run it from the original working directory. An active step holds the run lock. If the command reports the run busy, retry between steps or after the current step stops. Set `SHIPFACTORY_KILL_SWITCH=1` to pause live operations at the next policy check in that process. A new run is required to grant permissions again.

These permissions govern ShipFactory's tool entry points on trusted projects. The approved test command runs project code under your OS account. An argument allowance gives that command access to any files and network operations the OS permits. Git and provider subprocesses can use local configuration, and earlier handoff artifacts may contain previously authorized excerpts. Use a disposable environment for untrusted code. To stop an entire run, use `cancel`. It can terminate supported local subprocesses. Revoking one permission still takes effect between steps. Centrally administered layers and named CI agent sets need separate implementation.

## Legacy policy

Existing files continue to work for both offline and live runs.

```json
{"allowed":["checkout","edit","test","inference"],"actor_cents":{"QA":8,"Developer":12}}
```

The legacy format controls whole stages. Both formats support cumulative per-role integer cent limits. Roles without a cap still share the run budget.
