"""Optional routing decisions. Gate advice never mutates approval state."""
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import time
from typing import Protocol

from .providers import redact
from .skills import FOCUSED


class DecisionEngine(Protocol):
    def score(self, query, options): ...
    def choose(self, query, options): ...
    def classify(self, query, labels): ...


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


class RulesDecisionEngine:
    def score(self, query, options):
        terms = set(words(query))
        return {name: len(terms.intersection(words(description))) for name, description in options.items()}

    def choose(self, query, options):
        scores = self.score(query, options)
        winner = max(scores, key=scores.get)
        return winner, scores[winner] / (sum(scores.values()) or 1)

    def classify(self, query, labels):
        return self.choose(query, labels)[0]


class Bm25DecisionEngine(RulesDecisionEngine):
    def score(self, query, options):
        docs = {key: Counter(words(text)) for key, text in options.items()}
        count = len(docs)
        mean = sum(sum(doc.values()) for doc in docs.values()) / count or 1
        scores = dict.fromkeys(docs, 0.0)
        for term in set(words(query)):
            frequency = sum(term in doc for doc in docs.values())
            weight = math.log(1 + (count - frequency + 0.5) / (frequency + 0.5))
            for key, doc in docs.items():
                k = 1.2 * (0.25 + 0.75 * sum(doc.values()) / mean)
                scores[key] += weight * 2.2 * doc[term] / (doc[term] + k)
        return scores


class JevDecisionEngine(RulesDecisionEngine):
    def request(self, query, options):
        from typesafe_sdk import Choice, RetryPolicy, TypeSafeClient
        with TypeSafeClient(model="jev-latest", timeout=5, retry=RetryPolicy(max_retries=0)) as client:
            response = client.system_one(
                state={"task": redact(query)[:1000]},
                questions={"route": Choice(instructions="Choose the most relevant option.",
                                           criteria={k: redact(v)[:200] for k, v in options.items()})},
            )
        return response.choices["route"]

    def choose(self, query, options):
        answer = self.request(query, options)
        return answer.choice, answer.confidence

    def score(self, query, options):
        return self.request(query, options).probabilities


def decide(state, kind, query, options):
    start = time.monotonic()
    remote = state.get("policy", {}).get("version") != 2 and os.getenv("SHIPFACTORY_JEV") == "1" and bool(os.getenv("TYPESAFE_API_KEY"))
    fallback = "disabled"
    chosen = None
    if remote and kind != "context" and len(options) > 1:
        try:
            threshold = float(os.getenv("SHIPFACTORY_THRESHOLD_" + kind.upper(), "0.8"))
            name, confidence = JevDecisionEngine().choose(query, options)
            if name in options and 0 <= threshold <= confidence <= 1:
                chosen, fallback = name, None
            else:
                fallback = "low confidence or invalid choice"
        except Exception:
            # Optional SDK exceptions may contain request details. Log only the category.
            fallback = "unavailable"
    if chosen is None:
        engine = Bm25DecisionEngine() if kind == "context" else RulesDecisionEngine()
        chosen, confidence = engine.choose(query, options)
    state.setdefault("decisions", []).append({
        "kind": kind, "options": list(options), "chosen": chosen, "confidence": confidence,
        "latency_ms": round((time.monotonic() - start) * 1000, 2),
        "cost_cents": None if remote and kind != "context" and len(options) > 1 else 0, "fallback": fallback,
    })
    if "artifacts" in state:
        rows = state["decisions"]
        rows[-1]["stage"] = state.get("next")
        state["artifacts"]["DECISIONS.md"] = (
            "# Routing decisions\n\n```json\n" + json.dumps(rows, indent=2) + "\n```\n"
        )
    return chosen


def route(state, stage, skill, context):
    task = state["task"]
    risk = decide(state, "triage", task, {
        "routine": "documentation text tests formatting",
        "sensitive": "security auth payments database migration permissions privacy",
    })
    tier = decide(state, "model", f"{stage} {risk}", {
        "strong": "sensitive development architecture review",
        "light": "routine brd design sprint retro",
    })
    if risk == "sensitive" or stage in {"DEVELOPMENT", "REVIEW"}:
        tier = "strong"
    state["selected_model"] = state["model"]
    if tier == "light" and state["provider"] not in {"codex", "claude"}:
        state["selected_model"] = redact(os.getenv("SHIPFACTORY_LIGHT_MODEL") or state["model"])
    # The stage owns its artifact. Additional skill selection can only add a second perspective.
    focus = skill if stage in FOCUSED else decide(state, "skill", task, {
        skill: "primary delivery task", "qa": "test reproduction regression evidence",
        "reviewer": "security privacy dependencies review",
    })
    gate = decide(state, "gate", task, {"standard": "routine", "escalate": "risk sensitive migration"})
    if context:
        chunks = context.split("\n\n")[:12]
        keys = {f"part{i}": part for i, part in enumerate(chunks)}
        # Source stays local. Remote routing sees only the selected risk/skill inputs.
        chosen = decide(state, "context", task, {k: " ".join(words(v)[:12]) for k, v in keys.items()})
        context = "\n\n".join([keys[chosen], *(v for k, v in keys.items() if k != chosen)])
    state["advice"] = f"Review focus: {focus}. Risk: {risk}. Gate advice: {gate}."
    if focus != skill:
        guide = Path(__file__).resolve().parents[1] / "plugins/shipfactory/skills" / f"factory-{focus}/SKILL.md"
        checklist = guide.read_text(encoding="utf-8").split("## Quality checklist", 1)[1].split("##", 1)[0]
        state["advice"] += " Secondary checklist: " + checklist.strip()
    if gate == "escalate":
        state["advice"] += " Flag the uncertainty explicitly for the human before the next approval."
    return skill, state["advice"] + "\n" + context
