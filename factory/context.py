"""Select stage-specific, redacted file windows without storing prompts in reports."""
from importlib.util import find_spec
import json
import math
import re

from .providers import redact

LIMITS = {"ARCHITECTURE": 9000, "DEVELOPMENT": 16000, "TEST_PLAN": 5000,
          "QA_REPORT": 5000, "REVIEW": 10000, "DESIGN": 4000}
SKIP = re.compile(r"(?i)(?:^|/)(?:\.|dist/|build/|coverage/|vendor/|node_modules/|target/|__pycache__/)|"
                  r"secret|credential|password|id_rsa|id_ed25519|\.(?:pem|key|p12|lock|env)$")
STOP = {"the", "and", "for", "with", "this", "from", "add", "fix", "new", "test", "tests", "file", "update"}


def terms(text):
    return set(re.findall(r"[a-z0-9]{3,}", text.lower())) - STOP


def ranked(query, stage, files):
    wanted = terms(query)
    matches = []
    for name, text in files:
        if SKIP.search(name) or redact(name) != name or "\0" in text or "PRIVATE KEY-----" in text:
            continue
        path_score = len(wanted & terms(name))
        lines = text.splitlines()
        if not lines:
            continue
        center = max(range(len(lines)), key=lambda i: len(wanted & terms(lines[i])))
        line_score = len(wanted & terms(lines[center]))
        if not (path_score or line_score):
            continue
        score = path_score * 4 + line_score
        if stage in {"TEST_PLAN", "QA_REPORT"} and "test" in name:
            score += 3
        start = max(0, center - 12)
        end = min(len(lines), center + 18)
        snippet = redact("\n".join(line[:240] for line in lines[start:end]))
        matches.append((score, name, start + 1, end, snippet))
    return sorted(matches, key=lambda m: (-m[0], m[1]))


def pack(state, stage, files):
    advice = state.get("advice", "")
    state["context_metrics"] = {"windows": 0, "context_chars": len(advice)}
    if stage not in LIMITS:
        return advice
    query = state["task"] + " " + state["artifacts"].get(f"BUG-{state['fixes']}.md", "")[:500]
    windows = []
    matches = ranked(query, stage, files)
    if matches and find_spec("factory.decisions"):
        from .decisions import decide
        # Keep filenames and snippets local. Only opaque candidate IDs enter the decision log.
        choices = {str(i): f"{row[1]} {row[4]}" for i, row in enumerate(matches[:8])}
        best = int(decide(state, "context", query, choices))
        matches.insert(0, matches.pop(best))
    for _, name, first, last, text in matches:
        entry = {"path": name, "lines": [first, last], "excerpt": text}
        candidate = json.dumps({"routing": advice, "files": windows + [entry]}, ensure_ascii=False)
        if len(candidate) <= LIMITS[stage]:
            windows.append(entry)
        if len(windows) == 16:
            break
    payload = json.dumps({"routing": advice, "files": windows}, ensure_ascii=False)
    state["context_metrics"] = {"windows": len(windows), "context_chars": len(payload)}
    return payload


def record(state, stage, prompt):
    usage = state.setdefault("usage", [])
    usage.append({**state.get("context_metrics", {"windows": 0, "context_chars": 0}),
                  "stage": stage, "input_tokens_estimate": math.ceil(len(prompt.encode()) / 4),
                  "model": redact(state.get("selected_model", state["model"])),
                  "reserved_cents": state["spent"]})
    total = sum(item["input_tokens_estimate"] for item in usage)
    state["artifacts"]["USAGE.md"] = (
        f"Estimated prompt tokens {total} using UTF-8 bytes divided by four. "
        f"Reserved {state['spent']} cents. Actual billing unknown.\n\n"
        + "\n".join(f"- {row['stage']} · {row['model']} · {row['input_tokens_estimate']} estimated tokens · "
                    f"{row['windows']} windows · {row['context_chars']} context chars" for row in usage)
    )
