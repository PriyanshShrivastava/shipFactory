"""Bounded stage documents for one private dashboard tab."""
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


def filename(stage):
    return "implementation.patch" if stage == "DEVELOPMENT" else stage + ".md"


def saved_stages(state):
    return [stage for stage in engine.STAGES if filename(stage) in state["artifacts"]]


def editions(state, stage):
    """Only recognized checkpoint keys may be read. Never open a supplied file path."""
    name = filename(stage)
    previous = []
    pattern = re.compile(r"(revision|attempt)-(\d{1,3})-" + re.escape(name))
    for key in state["artifacts"]:
        match = pattern.fullmatch(key)
        if match:
            kind, index = match.groups()
            previous.append((int(index), key, f"{kind.title()} {index}"))
        if stage == "REVIEW" and re.fullmatch(r"GUARDRAILS-\d{1,3}\.md", key):
            index = int(key[11:-3])
            previous.append((index, key, f"Checks · attempt {index + 1}"))
    return [(name, "Latest")] + [(key, label) for _, key, label in sorted(previous, reverse=True)[:100]]


def document(state, stage, *, key=None, page=0):
    if stage not in engine.STAGES:
        raise ValueError
    artifacts = state["artifacts"]
    key = key or filename(stage)
    raw = artifacts.get(key)
    if not isinstance(raw, str):
        return None
    if stage == "DEVELOPMENT":
        return {"text": f"Staged implementation · {len(raw.splitlines())} patch lines. "
                        "Inspect implementation.patch locally before authorizing tests.", "limited": False}
    if stage in {"QA_REPORT", "REVIEW"} and not key.startswith("GUARDRAILS-"):
        # A previous attempt is numbered when the replacement is saved.
        attempt = state.get("fixes", 0)
        if key.startswith("attempt-"):
            attempt = int(key.split("-")[1]) - 1
        evidence = (artifacts.get(f"TEST-{attempt}.md") if stage == "QA_REPORT"
                    else artifacts.get(f"GUARDRAILS-{attempt}.md", artifacts.get("GUARDRAILS.md")))
        if isinstance(evidence, str) and raw.startswith(evidence):
            raw = raw[len(evidence):].strip() or "See local evidence for this attempt."
        elif stage == "QA_REPORT":
            raw = "See the local QA report for detailed test output."
    # Mask before pagination so a credential spanning two pages cannot leak.
    clean = sanitize(raw)
    pages = max(1, (len(clean) + MAX_DOCUMENT - 1) // MAX_DOCUMENT)
    if not 0 <= page < pages:
        raise ValueError
    masked = clean != raw or "[redacted]" in clean
    result = {"text": clean[page*MAX_DOCUMENT:(page+1)*MAX_DOCUMENT], "pages": pages,
              "masked": masked, "limited": pages > 1 or masked}
    if stage in engine.PLANNING and len(raw.strip()) > live.HANDOFF_LIMIT and not masked and not page:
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
