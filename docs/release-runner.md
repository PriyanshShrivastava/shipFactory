# Verify an approved release

The release runner is a manual command for a trusted checkout. Review the release PR and merge it through the existing develop-to-main gate. Run from a clean checkout at the approved merge commit.

Create an external JSON plan mapping test, deploy, smoke and rollback to trusted command arrays. Keep the plan and evidence outside the checkout. Validate the rollback command in a non-production environment first. Commands run with the operator's local permissions. Approval applies to the exact revision and the plan the operator supplies.

```sh
python3 -m factory.ship --approve FULL_COMMIT --plan /path/release.json --evidence /path/release.jsonl
```

Tests must pass before deployment. Deployment or smoke failure triggers rollback and a deterministic incident result. The JSON lines contain revision, timestamps and step outcomes. Raw subprocess output is discarded. The evidence file is created exclusively. If interrupted by a process or machine failure, inspect its last started step and confirm the target's state before using a new evidence path.

Release notes should link the approved PR, test result and smoke evidence. A short recording can show the checked revision, the user-visible change and the smoke result after successful deployment. Hosted integration and incident-agent narration remain follow-ups.
