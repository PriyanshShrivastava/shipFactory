# Claim and track a GitHub issue

Label an open, unassigned issue `ready`. Use `blocked` to exclude an issue. Claim explicitly, then start a run for the returned issue when ready.

```sh
./shipfactory tracker --repo owner/project claim
./shipfactory run --github owner/project --issue 24 --task "Describe the requested behavior" --test "python3 -m unittest discover"
./shipfactory tracker --repo owner/project heartbeat 24 --lease LEASE
./shipfactory tracker --repo owner/project sync RUN_ID --lease LEASE
```

Substitute the issue, lease, and run ID printed by the commands. Run the status sync from the same directory as the run. A lease defaults to 1,800 seconds. Renew it during long steps or human review. Claims are exclusive among processes using the same SQLite database with working file locks. This is a single-host coordinator. GitHub Projects fields and multi-host coordination are follow-up work.

Selection is oldest eligible issue first. SQLite serializes claims. Status sync binds one run to one lease and sends only a fixed status sentence and the opaque run ID. A retry finds the same comment and skips an identical update. A completed local run is still subject to human review. Close the issue through the agreed PR process.

| Operation | Input and authority | Local writes | Remote writes | Model spend |
| --- | --- | --- | --- | --- |
| Claim | Open issues, labels, assignees, GitHub Issues read access | Lease record | None | Zero |
| Renew | Issue and current lease token | Expiry | None | Zero |
| Sync | Run state and current lease token, GitHub Issues write access | Run binding and expiry | One status comment | Zero |

No tracker command runs a provider, reads project source, retries on a timer, or merges. If the tracker is unreachable, run status is still available locally. CI tests use a fake tracker.
