# Skill registry

The registry runs inside ShipFactory with the Python standard library. List the installed catalog with `./shipfactory skills --json`. Each entry describes its ID, version, supported stages and capability. A role supplies the existing primary stage instructions. A checklist contributes one short clause. The catalog also includes deterministic controls when the workspace audit module is present.

## Preview routing

```sh
./shipfactory skills --stage development --task "Fix a billing retry"
./shipfactory skills --stage test_plan --task "Verify the mobile signup form"
./shipfactory skills --stage qa_report --task "Test API pagination" --skip-skill edge-cases
./shipfactory skills --stage review --task "Check shared privacy rules" --json
```

The preview simulates a first attempt. It prints metadata only. It does not launch providers, contact a project, copy the task into a report or authorize execution. A live repair attempt gives regression checks priority.

| Stage | Guidance | Permission boundary |
| --- | --- | --- |
| Development | Minimal changes, shared rules, API contracts, clear documentation | Existing read and edit policy |
| Test planning and QA | Acceptance evidence, edge cases, retry behavior, interface evidence | Existing test command approval and role permissions |
| Review | Regression behavior, data minimization and compatibility | Existing staged evidence and guardrails |
| Workspace audit when installed | Versioned control evidence and explicit skips | Read-only checks with separate consent for optional aggregate ranking |

The provider receives the same selected clauses through the standard stage request. Checklists cannot request new tools, read project files, grant capabilities, trigger tests, publish, change gates or authorize spending. Built-in role instructions load from the packaged plugin and are cached per process. Standalone planning and repository review keep their own commands. No personal assistant configuration or third-party scripts are loaded automatically.

## How selection works

1. Apply policy, budget and preflight checks before preparing a live stage. The existing primary role remains mandatory.
2. Match distinct lowercase alphanumeric words in the first 4,096 characters of the task against the shipped keywords. Consider only skills for the current stage. A repair, a matching pack rule, a stage default and a keyword match have descending priority. Ties use the number of distinct matching words, then the skill ID.
3. Skip disabled skills. Append each remaining checklist at most once. Stop adding guidance after three entries or 480 UTF-8 bytes including the heading. Unmatched skills cost no prompt tokens. These checks replace the secondary focus checklist on the four supported stages.
4. Keep the provider, timeout, approval, retry and cost allowance of the existing stage. Selection adds no inference calls. The Skills tab estimates supplementary input from the bytes of each sent clause divided by four, rounded up. It excludes the base role. The overall prompt estimate already includes this guidance. Do not add it twice.

## Local and shared rule packs

Review a JSON file from a trusted source. Pin its expected SHA-256 digest independently. The following pin applies to the checked-in example with LF line endings.

```sh
./shipfactory skills --stage qa_report --task "Check the API" \
  --skill-pack examples/qa-skills.json \
  --skill-sha256 4ba5e8f95d7efbaf5132a28a3ed74e396d29a2bbe82730669b34578eeb79d62d
```

Use the same two flags with `./shipfactory --idea "Check the API"` or a live `run`. A version 1 pack contains 1–24 rules, each with a stage, a topic and a skill. For example, `{"stage":"QA_REPORT","topic":"api-contract","skill":"edge-cases"}` gives boundary checks priority when the task matches API keywords. Topic IDs must have keywords in the catalog. The selected skill must support the stage. A repeated `--skip-skill` takes precedence over any pack. For audit controls, use the audit command's own selection flags.

Only catalog IDs can be combined. Free-form prompts, commands, paths in rules, duplicate JSON keys, unknown fields and files above 8 KiB are rejected. The digest verifies file identity, not authorship. ShipFactory stores the validated rules, digest and exclusions with the run. Resume reuses them without reopening the file. To change the selection policy, start a new run. Keep the same ShipFactory release for reproducible built-in guidance.

## Evidence

The run dashboard's **Skills** tab supports search, actor filtering and NDJSON export. Local event logs and OpenTelemetry carry identifiers, versions, reasons and estimates. The dashboard projects only known identifiers and bounded values. It does not display pack locations, task text or raw instructions.

- **Prepared** means the stage selected guidance.
- **Sent** means the corresponding provider call returned successfully. This gives no assurance that the model followed the checklist.
- **Skipped** means the skill was disabled or exceeded the context allowance.
- **Interrupted** means no successful response was recorded. An early test failure, cancellation, timeout or tool denial can cause this. A timed-out request may still be billed.

No extra model is used to verify the model's own work. Inspect the test result, QA evidence and human approval separately.
