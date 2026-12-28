"""Bounded, local tool measurements. Never capture arguments, results or exceptions."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from time import monotonic_ns

from . import cancellation, policy

TOOLS = {"checkout", "provider", "edit", "tests", "guardrails", "publication"}
OUTCOMES = {"success", "failure", "error", "denied", "cancelled"}
_sink = ContextVar("run telemetry", default=None)


@contextmanager
def observe(events, actor, stage):
    token = _sink.set((events, actor, stage))
    try:
        yield
    finally:
        _sink.reset(token)


def measure(category, operation, *args, succeeded=None, **kwargs):
    """Record one completed operation at the next normal checkpoint."""
    if category not in TOOLS:
        raise ValueError("Unknown tool category.")
    sink = _sink.get()
    if sink is None:
        return operation(*args, **kwargs)
    events, actor, stage = sink
    start = monotonic_ns()
    outcome = "error"
    try:
        result = operation(*args, **kwargs)
        outcome = "success" if succeeded is None or succeeded(result) else "failure"
        return result
    except (cancellation.Cancelled, cancellation.StageInterrupted):
        outcome = "cancelled"
        raise
    except policy.Denied:
        outcome = "denied"
        raise
    finally:
        events.append(dict(timestamp=datetime.now(timezone.utc).isoformat(), actor=actor, stage=stage,
                           event="tool finished", tool=category, outcome=outcome,
                           duration_ms=(monotonic_ns() - start) // 1_000_000))
