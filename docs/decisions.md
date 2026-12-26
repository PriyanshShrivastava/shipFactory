# Optional routing

The live dispatcher detects this module. Offline runs stay local. Rules rank triage, model tier, secondary review focus and escalation advice. During development, test planning, QA and review the [skill registry](skill-registry.md) handles supplementary checklists locally and skips the secondary focus request. BM25 ranks context. Mandatory gates and the primary role remain fixed.

To opt in, install `typesafe-sdk==0.7.6` in the Python environment used by ShipFactory, supply `TYPESAFE_API_KEY` through a secret manager and set `SHIPFACTORY_JEV=1`. This sends sanitized task excerpts and option descriptions to TypeSafe. Set it to 0 to disable. Allow for up to five decisions within each stage estimate. Check actual costs in your account. SDK failures, absent credentials and uncertain results select local rules.

Set `SHIPFACTORY_THRESHOLD_SKILL`, `SHIPFACTORY_THRESHOLD_MODEL`, `SHIPFACTORY_THRESHOLD_TRIAGE`, `SHIPFACTORY_THRESHOLD_GATE` or `SHIPFACTORY_THRESHOLD_CONTEXT` between 0 and 1. The default is 0.8. Set `SHIPFACTORY_LIGHT_MODEL` to an optional less expensive model supported by the selected API. The original model handles development, review and sensitive work.

Inspect DECISIONS.md or the decisions array in state.json for candidate IDs, confidence, selection, latency, cost and fallback. Null means remote billing is unknown. Routing cannot authorize publication, tests, merges or deployment.
