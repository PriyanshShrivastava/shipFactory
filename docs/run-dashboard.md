# Inspect a run in the browser

Run from the directory that owns the run checkpoint. Copy the printed run ID, then start the dashboard in a second terminal.

```sh
./shipfactory run --fail-once
./shipfactory dashboard RUN_ID
```

Open the printed loopback URL. The page streams recorded stage outcomes and the next approval. Filter events by search, actor, event type or severity. The JSON export contains the same allowlisted view as the page. Expand **Run controls in your terminal** to see the checkpoint instructions and available commands. Choose one in the original working directory. A rejection reads feedback.md and a manual revision reads edited.md. The default browser view never submits actions. The export includes the local run ID. A browser refresh or export does not advance the run.

| Permission | Scope |
| --- | --- |
| Filesystem read | Packaged assets and one run's state.json below the working directory |
| Filesystem writes | None from the server. Export uses an explicit browser download. |
| Network | Loopback HTTP only, ephemeral port unless specified. Stops after 15 minutes by default. |
| Provider tools, GitHub access, secrets and external telemetry | None from the dashboard |
| Tokens and cost | Zero model requests |

The server caps the checkpoint at 8 MiB and shows at most the latest 1,000 events. The omitted count includes events outside that window or unsupported values. It rejects symlinked run path components and non-regular files. The export excludes task text, raw artifacts, URLs, models and command output. Recorded reservations are labelled as such. Live billing stays with the provider.

Search the audit log by capability, decision or role. For example, search for `handoff` or choose **permission denied** under Event type. The browser and JSON export include recognized allows, denials, revocations, policy reasons, target roles and occurrence counts. A repeated decision may cover several files. Paths, arguments and policy text stay out of the view. The budget panel totals estimated input tokens for up to 1,000 complete usage rows. Missing or malformed usage leaves the estimate blank.

## Watch a run on a VM

Use Python 3.10+ and Git 2.28+ on Linux, macOS or WSL. On a headless VM, start from the directory containing the run. Use a private account and local disk. This example fixes the port and sets the maximum one-hour lifetime.

```sh
./shipfactory dashboard RUN_ID --port 8765 --seconds 3600
```

On your own computer, replace user and vm-host with your SSH destination and keep this command running.

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 user@vm-host
```

Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/). Use the same port at both ends and the numeric address because the dashboard validates the Host header. If busy, change both commands and the browser URL together. Leave port 8765 closed on the VM firewall. The service binds only to IPv4 loopback. Local users on a shared host can reach that socket, so use a trusted machine. There is no public authentication layer. Use a separate interactive SSH terminal on the VM for optional `--controls` confirmations.

## Live connection

**Local · Live** means the browser has received a Server-Sent Events snapshot from `/events`. The server shares a checkpoint read across subscribers at most twice per second, sends changed allowlisted views and emits a heartbeat after ten seconds without changes. Reconnecting sends the current snapshot, including the bounded history. Very fast steps can finish between reads. Use Replay to inspect them.

The dashboard allows four concurrent streams within a sixteen-worker limit. Other tabs can use the snapshot endpoint. **Local · 3s** means the browser has fallen back to three-second polling. Streaming clients retry after five fallback requests. A missing heartbeat for 25 seconds also triggers recovery. An unavailable checkpoint clears the map and disables downloads. All requests stay on the local origin. Closing the page releases its connection. The server lifetime still applies to open streams.

## Read the agent network

Each card shows the last recorded attempt for that role. QA can finish a test plan before starting its later test run. The orchestration ring shows the overall status. Cyan highlights work in progress, mint shows completed attempts, and amber marks a human gate. Select a card or the center to filter telemetry by role. Choose **Clear** to return to automatic focus. The stage counter uses the latest result per stage in the visible history, so a retry cannot count twice.

![Developer running with the local test provider](agent-network.png)

The motion control pauses the ring and connection effects. Reduced motion starts with those effects off. **Replay** steps through the recorded attempts at a fixed pace, including retries. It changes the map and focus panel only. Checkpoint, controls, and telemetry always refer to current data. A new snapshot stops playback. The animation itself indicates no progress. A running attempt means a start was checkpointed without a finish. A hard process exit can leave that state until you resume. A missing checkpoint or disconnected server clears the view.

## Follow a run

- **Tools** lists measured checkout, provider, edit, test, guardrail and publication operations when present. Durations use a monotonic clock. Rows appear on the next checkpoint, with a UTC finish time and a success, failure, denial, cancellation or error outcome. A successful provider call means it returned a response. Check **Executions** for the stage verdict. Tool events exclude commands, arguments, file paths, payloads, exception messages and output. A policy refusal before a tool starts appears under **Permissions**. Older runs have no backfilled timings.
- **Export JSON** downloads the bounded snapshot. **NDJSON** downloads the current filtered events in recorded order, or the attempt records in the Executions view. Keep downloads private. Both formats use the same allowlisted projection.

- **Handoffs** shows the sender, recipient, document category and character count for recorded deliveries. Search by either role. A returned provider call confirms that the document was supplied. Raw prompts and document bodies stay private. Runs that predate handoff instrumentation have no historical deliveries to display.
- **Executions** lists each recorded stage attempt, trigger, UTC start and close times, duration, outcome and reserved allowance. Model stages show estimated input tokens and source window counts when available. A reservation can precede a failed call. Hard process exits can leave a missing close time.
- **Permissions** shows the recorded decisions. Expand Role permissions for version-2 runs to inspect grants and denials for the current configuration, including the configured test arguments and revocations. File-specific scopes require an exact path at operation time. The dashboard uses its own process environment for the kill switch. Inspect the local policy for exact paths and expiry. Use the CLI to change run state.

The engine appends checkpoint events to events.jsonl under the run lock. It restores missing records from the checkpoint, completes a partial trailing write and refuses a mismatched prefix or linked file. Keep the checkpoint and event log private. The browser uses a bounded view of the checkpoint. Use the local event log for earlier records.

## Reproduce the browser evidence

The offline server uses Python's standard library. For the optional Chromium smoke test, install Playwright in a virtual environment and run:

```sh
python3 -m pip install playwright==1.56.0
python3 -m playwright install chromium --only-shell
python3 scripts/dashboard-smoke.py --screenshot /tmp/shipfactory-dashboard.png
```

The smoke test uses a disposable offline run with a real failed test and repair. It adds synthetic handoff, permission and active-stage data to exercise the map and log. It verifies selection, replay, reduced motion, filters, both downloads, theme switching, mobile width, live refresh and loss of the checkpoint.

## Local controls

Start `./shipfactory dashboard RUN_ID --controls` from the original working directory in a dedicated interactive terminal. The default command stays read-only. Control mode adds a loopback-only action endpoint for that run. It checks the origin and host, expects JSON with a dashboard header, limits the payload to 1 KiB and accepts one pending request at a time.

![Local controls at the product approval gate](dashboard-controls.png)

1. Read the document in the local run folder. Select the relevant action in the browser.
2. Check the printed run ID and action. Type the exact confirmation into the dashboard terminal within 45 seconds. Press Enter to decline. A changed checkpoint requires a fresh request.
3. For a revision, enter feedback in the terminal. A guided sprint approval also asks for a trusted test command. Keep credentials out of both. Check the audit log for the confirmation and resulting decision.

| Action | Scope |
| --- | --- |
| Approve or request revision | Current planning gate. A revision requires a brainstorm or guided run. The engine may start subsequent roles under existing budget, timeout and permissions. |
| Revoke | A registered role and one capability in a scoped run. No permission grants. |
| Cancel | A waiting or paused run. Use the CLI to interrupt an active subprocess. |

The server accepts no command text, feedback, provider keys or paths from the browser. Confirmed operations use the local engine and run lock. The dashboard makes no inference requests for rendering. Decisions can start work that continues past the server timeout. Keep the terminal open until the action completes. Test approval, remote publication, merge and deployment use the CLI.
