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
