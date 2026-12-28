# Reproduce the public evidence

From the repository root, run `python3 -m benchmarks.proof` on macOS, Linux or WSL with Python 3.10+ and Git. It creates an isolated temporary project, drives all four offline approval gates and verifies that the deliberate CSV header defect was repaired. It then records file retrieval measurements for baseline and ranked context on three synthetic tasks. See the [raw sample](../benchmarks/offline-proof.json).

| Measurement | What it demonstrates |
| --- | --- |
| Offline fixture result | A real local patch and three QA assertions survived one deliberate failure and repair. |
| Approval trace | The walkthrough reached all four checkpoints. The proof script supplies the explicit local fixture approvals. |
| Context estimates | UTF-8 byte estimates and expected-file retrieval for baseline and ranked excerpts. They exclude model output. |
| Cost | Zero provider requests in the offline walkthrough and local benchmark. |

For a recording, start with Requirements and Setup in the README, show the four checkpoints, open the bug and QA reports, then display the JSON evidence. Keep the raw results alongside any published recording.

The existing repo and new-idea examples document live dispatch. The proof report measures the offline fixture only. Live provider quality, human correction rate and remote routing costs require a separate measured run. A separate public demo repository and published video remain open.

## Compare scripted changes

From the repository root run `python3 -m benchmarks.showcase`. It creates a disposable Git repository with three small Python modules and a synthetic notes file. For each task the baseline serializes the entire fixture. The ranked variant runs local decision routing and context selection. Both require the exact edit site, apply an identical scripted edit on separate branches, run one behavior assertion and check whitespace. No provider, network, secrets or production data are needed. Each command has a ten-second limit.

| Task | Full context estimate | Ranked estimate | Behavior assertion |
| --- | ---: | ---: | --- |
| Fix invoice subtotal | 425 | 50 | Both passed |
| Add a payment reminder | 425 | 46 | Both passed |
| Refactor customer name formatting | 425 | 51 | Both passed |

[Raw sample with selection time](../benchmarks/task-proof.json). Context estimates round UTF-8 bytes divided by four up to the next integer. The ranked path took longer to prepare in this sample. Both modes use zero billed tokens. The fixture deliberately contains unrelated text. These figures measure retrieval on these examples only. They cannot predict model quality, production latency or billing.

## Replay the approval trace

[Recorded terminal milestones](../benchmarks/delivery.cast) use the asciicast v2 format. Replay locally with `asciinema play benchmarks/delivery.cast` if installed. To generate a fresh trace, run `python3 -m benchmarks.showcase --record > delivery.cast`. The recorder drives the offline CSV repair fixture, verifies final QA and emits only fixed milestone labels and elapsed times. It excludes prompts, local paths, identifiers and subprocess output. Approvals are simulated for this disposable offline fixture.
