# Delivery plan · Export a task list

## Problem and scope

Project coordinators need to share current tasks with teammates who work in spreadsheets. Export the tasks they can already see, including the title and status. Importing tasks and scheduled exports are out of scope.

- A coordinator viewing a filtered list can download a CSV with exactly the visible tasks.
- The file has `title,status` headers and preserves Unicode and quoted values.
- An empty list yields a header-only CSV.
- A user cannot export tasks from a project they cannot access.

## Approach and first slice

Add an Export CSV action to the task list and reuse its filtering and access checks. Use a standard CSV writer and decide how to neutralize user text that spreadsheets could interpret as a formula. The first PR covers the download and its tests.

**Plan approval pending.** Confirm that export should follow active filters before implementation.

## Implementation and verification

| Criterion | Evidence to attach |
| --- | --- |
| Filtered results only | Endpoint test with two statuses and one active filter |
| Correct encoding and escaping | CSV round-trip test with Unicode, commas, quotes, and formula-like titles |
| Empty result | Test a filter that returns zero tasks |
| Access control | Authorization test with a user outside the project |

Work in an issue-linked branch after approval. Attach the test command and output plus a screenshot of the download action. Human review and CI are required before merge.

## Release handoff

Mention CSV download in release notes and verify it using a sample project with synthetic data. If exports show incorrect rows, revert the change to remove the export action and endpoint. Get human approval before deployment.
