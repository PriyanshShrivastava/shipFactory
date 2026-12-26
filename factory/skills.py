"""Local stage guidance. Only shipped text can enter a provider prompt."""
from dataclasses import dataclass
from functools import lru_cache
import hashlib
from importlib.util import find_spec
import json
import math
import os
from pathlib import Path
import re
import stat

ROOT = Path(__file__).resolve().parents[1] / "plugins/shipfactory/skills"
ROLES = {
    "BRD": "ba", "PRD": "product", "DESIGN": "designer", "ARCHITECTURE": "cto",
    "SPRINT": "scrum", "TEST_PLAN": "qa", "DEVELOPMENT": "developer",
    "QA_REPORT": "qa", "REVIEW": "reviewer", "RELEASE": "release", "RETRO": "scrum",
}
DEV = ("DEVELOPMENT",)
QA = ("TEST_PLAN", "QA_REPORT")
REVIEW = ("REVIEW",)
FOCUSED = DEV + QA + REVIEW
MAX_BYTES = 480
MAX_CHECKS = 3
HEADING = "\n## Additional checks\n"


@dataclass(frozen=True)
class Check:
    title: str
    stages: tuple
    keywords: str
    instruction: str
    version: int = 1


CHECKS = {
    "small-change": Check("Minimal implementation", DEV, "",
        "Use the smallest change that meets the criteria. Reuse existing dependencies and preserve unrelated behavior."),
    "qa-evidence": Check("Acceptance evidence", QA, "",
        "Map each acceptance criterion to an expected result and evidence. Treat missing observations as unverified."),
    "regression": Check("Regression proof", DEV + QA + REVIEW, "bug regression fix failure retry",
        "Identify the failing behavior and the smallest regression test that distinguishes it from the intended result."),
    "api-contract": Check("API compatibility", FOCUSED, "api endpoint contract http graphql webhook json",
        "Compare request, response, error status and optional fields with callers. Cover empty and incompatible inputs."),
    "privacy": Check("Privacy boundaries", FOCUSED, "privacy pii user auth session permissions logs consent",
        "Check data minimization, authorization boundaries and redaction. Use synthetic fixtures and omit private values."),
    "interface": Check("Interaction evidence", QA + REVIEW, "ui frontend screen form dashboard mobile button",
        "Check keyboard access, viewport changes, loading and error states. Mark missing visual evidence unverified."),
    "repeatability": Check("Retry consistency", FOCUSED, "retry queue billing payment concurrent transaction",
        "Consider duplicate requests and partial failure. Verify exactly which state should persist across a retry."),
    "shared-rules": Check("Shared business rules", DEV + REVIEW, "refactor refactoring duplicate duplicated dry shared",
        "Compare duplicated rules across callers. Share logic only when the callers must change together."),
    "clear-writing": Check("Clear documentation", DEV + REVIEW, "docs documentation readme copy guide",
        "Prefer precise examples and verifiable claims. Check commands against actual options and remove filler."),
    "edge-cases": Check("Boundary conditions", QA + REVIEW, "input validation boundary import export csv pagination",
        "Cover empty, malformed and limit-sized input. Verify handling of the final partial page or batch."),
}
REASONS = {"role", "default", "task", "repair", "pack", "disabled", "limit"}
OUTCOMES = {"prepared", "sent", "skipped", "interrupted"}


def catalog():
    result = {}
    for role in sorted(set(ROLES.values())):
        result["factory-" + role] = dict(title=role, kind="role", version=1, capability="guidance",
                                          stages=[s for s in ROLES if ROLES[s] == role])
    for key, check in CHECKS.items():
        result[key] = dict(title=check.title, kind="checklist", version=check.version,
                           keywords=check.keywords.split(),
                           capability="guidance", stages=list(check.stages), tokens=estimate("\n- " + check.instruction))
    if find_spec("factory.audit_controls"):
        from .audit_controls import skill_catalog
        result.update(skill_catalog())
    return result


def estimate(text):
    return math.ceil(len(text.encode()) / 4)


@lru_cache(maxsize=len(ROLES))
def role_text(stage):
    return (ROOT / f"factory-{ROLES[stage]}" / "SKILL.md").read_text(encoding="utf-8")


def options(parser):
    parser.add_argument("--skip-skill", choices=sorted(CHECKS), action="append", default=[])
    parser.add_argument("--skill-pack", type=Path, help="Reviewed local JSON routing rules")
    parser.add_argument("--skill-sha256", help="Expected digest from a trusted source")


def register(commands):
    parser = commands.add_parser("skills", help="List installed skills or preview local stage routing")
    parser.add_argument("--stage", type=str.upper, choices=sorted(ROLES))
    parser.add_argument("--task", default="")
    parser.add_argument("--json", action="store_true")
    options(parser)


def unique_object(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError
    return fields


def read_pack(path, digest):
    if not path or not digest or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Supply both a local pack and its trusted lowercase SHA-256 digest.")
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(path.expanduser(), flags), "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError
            raw = stream.read(8193)
        if len(raw) > 8192 or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        if (not isinstance(data, dict) or set(data) != {"version", "rules"}
                or type(data["version"]) is not int or data["version"] != 1
                or not isinstance(data["rules"], list) or not 1 <= len(data["rules"]) <= 24):
            raise ValueError
        rules = []
        for rule in data["rules"]:
            if not isinstance(rule, dict) or set(rule) != {"stage", "topic", "skill"}:
                raise ValueError
            key, topic, stage = rule["skill"], rule["topic"], rule["stage"]
            if (key not in CHECKS or stage not in CHECKS[key].stages or
                    topic not in CHECKS or not CHECKS[topic].keywords):
                raise ValueError
            if rule not in rules:
                rules.append(rule)
        return rules
    except (OSError, ValueError, TypeError, RecursionError, AttributeError):
        raise ValueError("Check the skill pack format, file type, size and trusted digest.") from None


def configure(args):
    settings = {"disabled": sorted(set(args.skip_skill))}
    if args.skill_pack or args.skill_sha256 is not None:
        settings.update(rules=read_pack(args.skill_pack, args.skill_sha256), digest=args.skill_sha256)
    return settings


def select(stage, task, settings, repair=False):
    """Rank matching static clauses once per stage. Never evaluate pack text or query a model."""
    words = set(re.findall(r"[a-z0-9]+", task[:4096].lower()))
    matches = {key: len(words.intersection(check.keywords.split())) for key, check in CHECKS.items()}
    preferred = {r["skill"] for r in settings.get("rules", [])
                 if r["stage"] == stage and matches[r["topic"]]}
    candidates = []
    for key, check in CHECKS.items():
        if stage not in check.stages:
            continue
        if repair and key == "regression":
            priority, reason = 4, "repair"
        elif key in preferred:
            priority, reason = 3, "pack"
        elif not check.keywords:
            priority, reason = 2, "default"
        elif matches[key]:
            priority, reason = 1, "task"
        else:
            continue
        candidates.append((-priority, -matches[key], key, reason))

    body = ""
    count = 0
    rows = []
    for _, _, key, reason in sorted(candidates):
        check = CHECKS[key]
        addition = (HEADING if not body else "") + "\n- " + check.instruction
        if key in settings.get("disabled", []):
            reason = "disabled"
        elif count >= MAX_CHECKS or len((body + addition).encode()) > MAX_BYTES:
            reason = "limit"
        else:
            body += addition
            count += 1
        skipped = reason in {"disabled", "limit"}
        rows.append(dict(skill=key, version=check.version, reason=reason,
                         outcome="skipped" if skipped else "prepared", tokens=0 if skipped else estimate(addition)))
    return body, rows


def prepare(state, stage):
    primary = role_text(stage)
    body, rows = select(stage, state["task"], state.get("skills", {}), bool(state.get("fixes")))
    rows.insert(0, dict(skill="factory-" + ROLES[stage], version=1, reason="role",
                        outcome="prepared", tokens=estimate(primary)))
    return primary + body, rows


def project(raw):
    """Rebuild dashboard metadata solely from known identifiers and bounded counters."""
    key, stage = raw.get("skill"), raw.get("stage")
    if not isinstance(key, str) or not isinstance(stage, str) or stage not in ROLES:
        return None
    check = CHECKS.get(key)
    if check is None and key != "factory-" + ROLES[stage]:
        return None
    if check and stage not in check.stages:
        return None
    reason, outcome, tokens = raw.get("reason"), raw.get("outcome"), raw.get("tokens")
    version = raw.get("version")
    if (not isinstance(reason, str) or reason not in REASONS or not isinstance(outcome, str)
            or outcome not in OUTCOMES or type(tokens) is not int or not 0 <= tokens <= 100000
            or type(version) is not int or not 1 <= version <= 999):
        return None
    return dict(skill=key, version=version, reason=reason, outcome=outcome, tokens=tokens)


def dispatch(args, parser):
    try:
        settings = configure(args)
    except ValueError as error:
        parser.error(str(error))
    if args.stage:
        _, rows = prepare({"task": args.task, "skills": settings}, args.stage)
    else:
        if args.task or args.skip_skill or args.skill_pack:
            parser.error("Use --stage to preview routing.")
        rows = [dict(skill=key, **meta) for key, meta in catalog().items()]
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            fields = [row["skill"], "v" + str(row["version"])]
            if "stages" in row:
                fields.extend([row["kind"], row["title"], ", ".join(row["stages"])])
            else:
                fields.extend([row["outcome"], row["reason"], f"~{row['tokens']} tokens"])
            print(" · ".join(fields))
