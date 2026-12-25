# Search a workspace

Each save updates `.factory/history/runs.sqlite3` from allowlisted checkpoint data. Run `./shipfactory history` in the original working directory. A new or empty index also imports older readable runs on first query. Use `--rebuild` to refresh all entries, including after removing a run, upgrading or seeing a history warning. Rebuilding skips unreadable or unsafe checkpoints and reports their count.

| Filter | Meaning |
| --- | --- |
| `--run-id` | One twelve-character run ID |
| `--status` | Current saved status |
| `--actor` | Role that emitted an event, such as `"Business Analyst"` |
| `--tool`, `--outcome` | A single measured operation matching all requested fields, including actor |
| `--limit` | Newest 20 by default, from 1 to 100 |
| `--json` | Machine-readable summaries with omission counts |

For example, `./shipfactory history --tool tests --outcome failure` finds runs that had a failing test even if a subsequent retry passed. An outcome describes the tool call. A provider can return successfully while QA fails. The index stores one summary per run and distinct role, tool and outcome combinations from the most recent 1,000 input events. It omits private payloads, arguments, model names, paths and free text. Use the private run audit for older activity. The allowance is simulated or reserved in cents.

Keep the workspace on a private local disk, including on VMs. The directory must be owner-only and the database must be an owner-only regular file. The cache is disposable. If it is corrupt, stop writers, move the history directory aside and run `./shipfactory history --rebuild`. The original run files remain authoritative. A lock timeout or missing SQLite module warns without blocking delivery. Concurrent saves can miss an update during a long rebuild. Rebuild once writers are idle if warned. No new agent or browser permission is required.
