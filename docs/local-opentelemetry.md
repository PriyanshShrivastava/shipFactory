# Read local OpenTelemetry signals

Start with `./shipfactory run --fail-once`. Use its ID in place of RUN_ID.

```sh
./shipfactory approve RUN_ID prd
./shipfactory approve RUN_ID architecture
python3 -m json.tool .factory/runs/RUN_ID/traces.otlp.jsonl
```

The failed test and the successful retry have separate tool spans. Match log records to spans by traceId and spanId. Each signal file holds one newline-terminated [OTLP JSON export request](https://opentelemetry.io/docs/specs/otel/protocol/file-exporter/). IDs are hex, timestamps are UTC nanoseconds, and integer values use decimal strings.

| File | Contents |
| --- | --- |
| traces.otlp.jsonl | Run, stage attempts and measured tool operations. An open span ends at the snapshot boundary with unset status and a recorded outcome. |
| logs.otlp.jsonl | Allowlisted event names, severity, times and structured fields for approvals, tools, handoffs and decisions. |
| metrics.otlp.jsonl | Gauges for budget, used allowance, estimated inputs when available, repairs and visible attempts. Allowance is simulated or reserved, never an invoice. |

Each checkpoint replaces each file atomically with owner-only permissions. These are snapshots, so ingest a finished run once to avoid duplicates. The underlying events.jsonl stays append-only. The most recent 1,000 input records are considered. The resource includes an omission count for older or unsupported records. A partial window can omit a parent stage. A crash can leave files at different checkpoints. Use `./shipfactory status RUN_ID` to refresh all three.

The standard-library exporter reads structured checkpoint metadata only. It never starts a collector, reads exporter environment settings, sends traffic, inspects machine identity or adds model calls. It excludes prompts, model names, commands, paths, responses and arbitrary fields. The original project artifacts and checkpoint are private working data. Keep the whole run directory private, especially when using a VM. No role gains additional access. A failed export warns without discarding the checkpoint.
