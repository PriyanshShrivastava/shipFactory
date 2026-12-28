# Inspect a run in the browser

Run from the directory that owns the run checkpoint. Copy the printed run ID, then start the dashboard in a second terminal.

```sh
./shipfactory run --fail-once
./shipfactory dashboard RUN_ID
```

Open the printed loopback URL. The page streams recorded stage outcomes and the next approval. Filter events by search, actor, event type or severity. The JSON export contains the allowlisted run summary and events. Private stage documents stay out of exports. Expand **Run controls in your terminal** to see the checkpoint instructions and available commands. Choose one in the original working directory. A rejection reads feedback.md and a manual revision reads edited.md. The default browser view never submits actions. The export includes the local run ID. A browser refresh or export does not advance the run.

| Permission | Scope |
| --- | --- |
| Filesystem read | Packaged assets and one run's state.json below the working directory |
| Filesystem writes | None from the server. Export uses an explicit browser download. |
| Network | Loopback HTTP only, ephemeral port unless specified. Stops after 15 minutes by default. |
| Provider tools, GitHub access, secrets and external telemetry | None from the dashboard |
| Tokens and cost | Zero model requests |

The server caps the checkpoint at 8 MiB and shows the latest 1,000 events in the live window. The omitted count includes events outside that window or unsupported values. It rejects symlinked run path components and non-regular files. The export excludes task text, raw artifacts, URLs, models and command output. Recorded reservations are labelled as such. Live billing stays with the provider.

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

The default dashboard shows the latest attempt for each recorded step. Choose an agent or a stage for its outcome, input estimate when available and handoff count. **Review step** jumps to the current stage. **Executions** retains the attempt history. Refreshing the page never advances the run.

### Pair a tab for planning decisions

1. Press Enter at the guided decision to leave it pending. Start `./shipfactory dashboard RUN_ID --controls` from the run's working directory in a trusted interactive terminal. Use the same provider login or exported key as the original run. Keep keys out of the browser.
2. Open the printed loopback URL. Choose **Review step**, then **Connect browser**. Type the six characters shown in your tab into the dashboard terminal within 45 seconds. Press Enter to decline. Pair only a tab you control. Pairing gives this tab access to private planning documents and decisions that can consume the run allowance.
3. Read the selected step and use **Current step** to return to the pending gate. Check the shorter downstream excerpt for long plans. The latest document for each stage is available. Raw patches and test logs stay in the run folder. Masking is a precaution. Keep secrets out of briefs, documents and feedback.
4. Confirm each decision in the browser. The engine checks the run version and records the confirmation. A changed checkpoint requires a fresh decision. Leave the server running while work completes. The server defaults to 15 minutes. Set `--seconds 3600` for an hour.
5. Choose **Lock browser** when done. Refreshing loses the in-memory pairing. A newly confirmed tab replaces the previous pairing. Close old tabs to remove previously displayed content. Stop the server with Ctrl+C.

![Stage review using synthetic invoice data](stage-review.png)

| Decision | Effect |
| --- | --- |
| Approve | Continue from the waiting planning gate. Guided sprint approval prepares Python unittest discovery or npm test. Use the terminal for a custom command. |
| Revise | Replace the draft with up to 1,800 characters, retaining the previous version locally. No model call. |
| Answer | Set or replace up to 1,100 characters of direction above the document. No model call. |
| Reject | Send up to 1,800 characters of feedback to the author for regeneration under the existing stage allowance. |

Editing, answers and regeneration require a brainstorm or guided plan. Approval can start subsequent roles under the run's budget, permissions and timeout. Inspect the patch before approving tests with `./shipfactory resume RUN_ID --interactive` on a guided run. Test execution, publication, merge and deployment still require their separate CLI steps.

### Terminal-confirmed requests

**Request a run action** retains terminal confirmation for cancellation of a waiting or paused run and scoped permission revocation. It also supports planning approval and rejection without pairing. Type the exact request in the terminal within 45 seconds. Press Enter to decline. Use the CLI to cancel the whole active run.

Both POST routes require loopback, a matching origin and host, JSON and a dashboard header. Terminal requests are capped at 1 KiB and private requests at 8 KiB. Only one operation can be pending. The paired tab fetches one filtered document at a time, capped at 24,000 characters. The browser renders text without activating links, images or HTML. Private content and pairing values stay out of the event stream and telemetry exports. Viewing stages uses no inference. Use only on a trusted host and browser profile.

For a synthetic browser exercise with Playwright and Chromium installed, run `python3 scripts/stage-review-smoke.py`. Optionally set `CHROMIUM_PATH` to the browser executable and `STAGE_SCREENSHOT` to a PNG destination. The script uses a disposable run and a stub provider.

### Control a paused stage

With `--controls`, **Run one step** asks the server terminal to confirm the exact paused stage. It reserves the normal allowance and can edit the isolated checkout. The engine checks the event version and all policies again. It stops after one stage or at an earlier gate. Inspect intake and QA failures from the terminal because retrying those steps can clone or execute project code. Use **Run controls in your terminal** to continue.

For a scoped run, select a role and capability. **Hold permission** adds a temporary denial. **Restore held permission** removes only that hold and preserves path filters, expiry, other policy layers and permanent revocations. **Revoke permission** remains permanent for this run. Each operation needs a typed terminal confirmation. The Permissions tab shows scope categories and expiry with up to 100 matching role rules. Actual paths, commands and repository names stay private.

On a paired tab, open **Delivery summary** for a direct link to a published draft. It appears only for a matching GitHub repository and numeric PR. Following the link contacts GitHub. The URL stays out of telemetry. Artifact text cannot create links. Use a trusted local preview separately for rendered project content.

Pass `--preview-port 8080` alongside `--controls` to link a separate trusted preview you started on 127.0.0.1. Paired design, development, QA and delivery documents then include **Open local preview**. The dashboard makes no preview requests. Verify the port still belongs to your preview before following the link. Only link sanitized content. For an SSH session forward both ports.

### Inspect earlier events and pause an active role

On a paired tab choose **Earlier events** to page back through the sanitized audit trail 1,000 events at a time. Search and NDJSON export apply to the selected event page. **Latest events** returns to live telemetry. A changed run version also resets history. Executions appear on their start page with results from subsequent pages. The network, approval controls and JSON snapshot stay live.

For an active provider stage, choose **Pause active role** and confirm the specific stage. The request targets only the displayed reservation. Supported local subprocess groups are interrupted at a cancellation checkpoint. A remote request may still finish and incur cost. The recorded allowance stays reserved. Check the resulting status before retrying. A completed step cannot be undone. The editor checks for interruption before applying a returned change. Intake and PR preparation stay outside this control. Use the terminal to cancel an entire run.

![Synthetic recovery controls after pausing the product role](paused-role.png)
