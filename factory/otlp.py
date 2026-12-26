"""Local OpenTelemetry file exporter. No SDK configuration, sockets or resource detection."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import sys

from . import dashboard, engine

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
FIELDS = ("actor", "stage", "provider", "tool", "outcome", "duration_ms", "sender", "document",
          "characters", "trigger", "capability", "reason", "target", "occurrences", "allowance_cents",
          "cost_cents", "tokens", "windows", "skill", "version")
ERRORS = {"failed", "stage error", "permission denied", "budget_stop", "kill switch", "fix_limit",
          "actor allowance exceeded", "blocked", "interrupted", "cancelled"}


def attributes(**values):
    result = []
    for key, value in values.items():
        if value is None:
            continue
        field = "intValue" if type(value) is int else "stringValue"
        result.append({"key": "shipfactory." + key, "value": {field: str(value)}})
    return result


def nanos(timestamp):
    elapsed = datetime.fromisoformat(timestamp) - EPOCH
    value = ((elapsed.days * 86400 + elapsed.seconds) * 1000000 + elapsed.microseconds) * 1000
    if not 0 < value < 2**64:
        raise ValueError("Invalid telemetry timestamp.")
    return value


def envelope(signal, records, resource):
    group = {"scope": {"name": "shipfactory.engine"}, signal: records}
    suffix = {"spans": "Spans", "logRecords": "Logs", "metrics": "Metrics"}[signal]
    request = {"resource" + suffix: [{"resource": resource, "scope" + suffix: [group]}]}
    return json.dumps(request, separators=(",", ":")) + "\n"


def documents(run_id, state):
    if not re.fullmatch("[a-f0-9]{12}", run_id):
        raise ValueError("Invalid run ID.")
    # Use the same closed vocabulary and window as the browser. Policy configuration,
    # paths and authorization rules are not needed to reconstruct telemetry.
    view = dashboard.project_state({key: state.get(key) for key in
                                    ("events", "status", "spent", "budget", "fixes", "usage")})
    resource = {"attributes": [{"key": "service.name", "value": {"stringValue": "shipfactory"}},
                               *attributes(run_id=run_id, events_omitted=view["events_omitted"])]}
    trace = sha256(("shipfactory/" + run_id).encode()).hexdigest()[:32]
    spans, logs, metrics = [], [], []

    def span(name, key, start, end, outcome, parent=None, **fields):
        span_id = sha256((trace + "/" + key).encode()).hexdigest()[:16]
        code = 2 if outcome in ERRORS or outcome in {"failure", "error", "denied"} else (
            1 if outcome in {"complete", "passed", "success"} else 0)
        row = dict(traceId=trace, spanId=span_id, name=name, kind=1, startTimeUnixNano=str(start),
                   endTimeUnixNano=str(max(start, end)), status={"code": code},
                   attributes=attributes(outcome=outcome, **fields))
        if parent:
            row["parentSpanId"] = parent
        spans.append(row)
        return span_id

    events = view["events"]
    if events:
        end = nanos(events[-1]["timestamp"])
        root = span("shipfactory.run", "run", nanos(events[0]["timestamp"]), end, view["status"])
        parent = root
        attempts = iter(view["executions"])
        # A stage start and its tool calls share an attempt even when the same
        # role retries. Unfinished attempts are snapshots with unset status.
        for index, item in enumerate(events):
            kind, stage = item["event"], item["stage"]
            at = nanos(item["timestamp"])
            key = str(view["version"] - len(events) + index)
            if kind == "stage started" and stage in engine.STAGES and item["actor"] == engine.STAGES[stage]:
                attempt = next(attempts)
                finish = nanos(attempt["ended"]) if attempt["ended"] else end
                parent = span("stage." + stage, key, at, finish, attempt["outcome"], root,
                              actor=item["actor"], trigger=item["trigger"])
            linked = parent
            if kind == "tool finished":
                start = max(1, at - item["duration_ms"] * 1000000)
                linked = span("tool." + item["tool"], key, start, at, item["outcome"], parent,
                              actor=item["actor"], stage=stage)
            failed = kind in ERRORS or item.get("outcome") in {"failure", "error", "denied", "cancelled"}
            logs.append(dict(timeUnixNano=str(at), traceId=trace, spanId=linked,
                             severityNumber=17 if failed else 9, severityText="ERROR" if failed else "INFO",
                             body={"stringValue": kind},
                             attributes=attributes(**{field: item.get(field) for field in FIELDS})))
            if kind in {"stage ended", "stage error", "cancelled"}:
                parent = root

        gauges = {"budget_cents": view["budget"], "allowance_used_cents": view["spent"],
                  "estimated_input_tokens": view["estimated_input_tokens"], "repairs": view["fixes"],
                  "visible_attempts": len(view["executions"])}
        for name, value in gauges.items():
            if value is not None:
                point = {"timeUnixNano": str(end), "asInt": str(value)}
                metrics.append({"name": "shipfactory." + name, "gauge": {"dataPoints": [point]}})
    return {"traces": envelope("spans", spans, resource), "logs": envelope("logRecords", logs, resource),
            "metrics": envelope("metrics", metrics, resource)}


def write(folder, state):
    try:
        for name, payload in documents(folder.name, state).items():
            engine.atomic(folder / (name + ".otlp.jsonl"), payload)
    except (ValueError, OSError, TypeError, KeyError, OverflowError, RecursionError):
        print("Local OpenTelemetry export incomplete. Retry with status.", file=sys.stderr)
