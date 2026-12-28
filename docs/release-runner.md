# Verify an approved release

The release runner is a manual command for a trusted checkout. Review the release PR and merge it through the existing develop-to-main gate. Fetch main and develop from origin, then run from the root of a clean checkout at the approved two-parent release merge commit. The runner checks the local origin/main tip and verifies the second parent is in origin/develop history, both before tests and again before deployment. Use a full checkout. This ancestry check cannot verify GitHub reviews or detect stale local refs.

Create an external JSON plan mapping test, deploy, smoke and rollback to trusted command arrays. Keep the plan and evidence outside the checkout. Validate the rollback command in a non-production environment first. Commands run with the operator's local permissions. Approval applies to the exact revision and the plan the operator supplies.

```sh
python3 -m factory.ship --approve FULL_COMMIT --plan /path/release.json --evidence /path/release.jsonl
```

Tests must pass before deployment. Deployment or smoke failure triggers rollback and a deterministic incident result. The JSON lines contain revision, timestamps and step outcomes. Raw subprocess output is discarded. The evidence file is created exclusively. If interrupted by a process or machine failure, inspect its last started step and confirm the target's state before using a new evidence path.

Release notes should link the approved PR, test result and smoke evidence. A short recording can show the checked revision, the user-visible change and the smoke result after successful deployment. A companion Markdown file beside the JSONL contains fixed release notes and a recording outline when checks pass. Failures identify the failed phase and recommend recovery or escalation. The incident summary never guesses a root cause. Attach the sanitized evidence manually after review. No remote posting, deployment service selection or model calls are automatic.
