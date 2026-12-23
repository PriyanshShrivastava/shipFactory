# Run governance

Pass `--policy ./policy.json` at run creation. The validated policy is stored in the checkpoint, so resume uses the same permissions and allowances.

```json
{"allowed":["checkout","edit","test","inference"],"actor_cents":{"QA":8,"Developer":12}}
```

Stage and actor names come from the engine registry. Policy decisions use explicit capabilities and cumulative integer cent allowances. Omitted role caps fall back to the existing run budget. No model selects or overrides policy.

| Stage or action | Capability | Effect |
| --- | --- | --- |
| Intake | checkout | Create the isolated checkout |
| Development | edit | Apply bounded text edits to the isolated checkout |
| QA report | test | Execute the configured command after approval |
| Live role dispatch | inference | Use the selected provider with scoped input |
| Draft publication | publish | Push the issue branch and create a draft after approval |

A denial pauses the run or holds the publication gate and records the reason in the event log. Start a new run to change a policy. Set `SHIPFACTORY_KILL_SWITCH=1` for a process to pause live dispatch at its next policy check. Already-running commands retain their configured timeouts. Named CI agent sets and OS-level isolation remain follow-ups.
