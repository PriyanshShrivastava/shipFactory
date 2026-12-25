"""Validate a complete advisory response before publishing any model text."""
import json
import re

from .common import CONFIG, clean


FALLBACK = "No validated advisory available. Review the linked evidence manually."
NO_FINDINGS = "No findings reported for the supplied excerpts. Manual review still applies."
MAX_RESPONSE = 65536
FIELDS = ("file", "problem", "fix")
SCHEMA = {
    "type": "array", "maxItems": CONFIG["max_findings"],
    "items": {"type": "object", "additionalProperties": False, "required": list(FIELDS),
              "properties": {field: {"type": "string"} for field in FIELDS}},
}


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate response field.")
    return obj


def sentence(value):
    """Conservatively accept short plain prose. Never repair or truncate unsafe content."""
    return (isinstance(value, str) and 12 <= len(value) <= 220 and value.isprintable()
            and value[0].isalpha() and value.endswith(".") and not value.endswith("..")
            and len(value.split()) >= 3 and clean(value) == value
            and not re.search(r"[<>{}\[\]`@#=;/\\]|\w{32,}|PRIVATE KEY|\.\.\.|…", value, re.I))


def render(raw, paths):
    if len(raw) > MAX_RESPONSE:
        return FALLBACK
    try:
        response = json.loads(raw, object_pairs_hook=unique_fields)
        candidate, = response["candidates"]
        if candidate["finishReason"] != "STOP":
            return FALLBACK
        part, = candidate["content"]["parts"]
        if part.get("thought") or set(part) - {"text", "thought", "thoughtSignature"}:
            return FALLBACK
        rows = json.loads(part["text"], object_pairs_hook=unique_fields)
        if not isinstance(rows, list) or len(rows) > CONFIG["max_findings"]:
            return FALLBACK
        lines = []
        for row in rows:
            if not isinstance(row, dict) or set(row) != set(FIELDS) or row["file"] not in paths:
                return FALLBACK
            if not sentence(row["problem"]) or not sentence(row["fix"]):
                return FALLBACK
            # Fixed indentation keeps every line inert in GitHub Markdown.
            lines.append(f"    {row['file']}\n    {row['problem']}\n    {row['fix']}")
        return "\n\n".join(lines) if lines else NO_FINDINGS
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return FALLBACK
