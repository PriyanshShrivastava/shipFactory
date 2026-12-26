"""Bounded stage documents for one explicitly paired dashboard tab."""
import re

from . import engine, live, providers

MAX_DOCUMENT = 24000
PRIVATE = re.compile(r"-----BEGIN [^-\n]*PRIVATE KEY-----.*?(?:-----END [^-\n]*PRIVATE KEY-----|\Z)", re.S)
CREDENTIAL = re.compile(
    r"(?i)\b(?:authorization|cookie|access[-_]?key|client[-_]?secret|password|passwd|token|secret|api[-_]?key)"
    r"""["']?\s*[:=]\s*[^\n]+|\b(?:https?|ssh|postgres(?:ql)?|mysql)://\S+|\b[A-Za-z0-9_+/=-]{36,}""")
TESTS = {"python": "python3 -m unittest discover -s tests", "node": "npm test"}


def sanitize(text):
    cleaned = "".join(c for c in text if c.isprintable() or c in "\n\t")
    return CREDENTIAL.sub("[redacted]", providers.redact(PRIVATE.sub("[redacted]", cleaned)))


def document(state, stage):
    if stage not in engine.STAGES:
        raise ValueError
    artifacts = state["artifacts"]
    if stage == "DEVELOPMENT":
        patch = artifacts.get("implementation.patch")
        if not isinstance(patch, str):
            return None
        return {"text": f"Staged implementation · {len(patch.splitlines())} patch lines. "
                        "Inspect implementation.patch locally before authorizing tests.", "limited": False}
    raw = artifacts.get(stage + ".md")
    if not isinstance(raw, str):
        return None
    if stage in {"QA_REPORT", "REVIEW"}:
        # Test logs and command output are private. Never send them with a narrative.
        evidence = (artifacts.get(f"TEST-{state.get('fixes', 0)}.md") if stage == "QA_REPORT"
                    else artifacts.get("GUARDRAILS.md"))
        if isinstance(evidence, str) and raw.startswith(evidence):
            raw = raw[len(evidence):].strip() or "See local evidence for this attempt."
        elif stage == "QA_REPORT":
            raw = "See the local QA report for detailed test output."
    clean = sanitize(raw[:MAX_DOCUMENT + 1024])
    limited = len(raw) > MAX_DOCUMENT or clean != raw or "[redacted]" in clean
    result = {"text": clean[:MAX_DOCUMENT], "limited": limited}
    if stage in engine.PLANNING and len(raw.strip()) > live.HANDOFF_LIMIT and not limited:
        result["excerpt"] = live.handoff_text(clean)
    return result


def validate_decision(view, data):
    action = data["action"]
    if (view["status"] != "waiting" or view["gate"] not in engine.PLANNING.values()
            or data.get("gate") != view["gate"] or data.get("confirmed") is not True):
        raise ValueError
    test = revision = None
    if action == "approve":
        if view["guided"] and view["gate"] == "sprint":
            test = TESTS[data["suite"]]
        elif "suite" in data:
            raise ValueError
        if "revision" in data:
            raise ValueError
    elif action in {"revise", "reject", "answer"} and view["brainstorm"] and "suite" not in data:
        revision = data["revision"]
        if not isinstance(revision, str) or sanitize(revision) != revision or "[redacted]" in revision:
            raise ValueError
        engine.validate_revision(revision, answer=action == "answer")
    else:
        raise ValueError
    return revision, test
