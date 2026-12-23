# Inspect a run in the browser

Run from the directory that owns the run checkpoint. Copy the printed run ID, then start the dashboard in a second terminal.

```sh
./shipfactory run --fail-once
./shipfactory dashboard RUN_ID
```

Open the printed loopback URL. The page refreshes every three seconds, shows recorded stage outcomes and the next approval, and filters events by search, actor, event type or severity. The JSON export contains the same allowlisted view as the page. Use the CLI for approvals and cancellation. A browser refresh or export does not advance the run.

| Permission | Scope |
| --- | --- |
| Filesystem read | Packaged assets and one run's state.json below the working directory |
| Filesystem writes | None from the server. Export uses an explicit browser download. |
| Network | Loopback HTTP only, ephemeral port unless specified. Stops after 15 minutes by default. |
| Provider tools, GitHub access, secrets and telemetry | None from the dashboard |
| Tokens and cost | Zero model requests |

The server caps the checkpoint at 8 MiB and shows at most the latest 1,000 events. The omitted count includes events outside that window or unsupported values. It rejects symlinked run path components and non-regular files. The export excludes task text, raw artifacts, URLs, models and command output. Recorded reservations are labelled as such. Live billing stays with the provider.

Stage states come from recorded checkpoint events. The dashboard does not infer missing start times, tool calls, handoffs or effective permissions. The current audit view is a snapshot. Append-only telemetry, complete agent activity, and scoped approvals and revocation remain in #45.

## Reproduce the browser evidence

The offline server uses Python's standard library. For the optional Chromium smoke test, install Playwright in a virtual environment and run:

```sh
python3 -m pip install playwright==1.56.0
python3 -m playwright install chromium --only-shell
python3 scripts/dashboard-smoke.py --screenshot /tmp/shipfactory-dashboard.png
```

The smoke test uses synthetic local data. It verifies filters, export, theme switching, mobile width and a checkpoint update without manual refresh.
