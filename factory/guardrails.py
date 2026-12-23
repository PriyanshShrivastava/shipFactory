"""Deterministic checks for a staged change before model review and publication."""
import re

from .providers import redact


def checks(state, patch, paths, whitespace_ok):
    artifacts = state["artifacts"]
    qa = artifacts.get(f"TEST-{state['fixes']}.md", "")
    return {
        "qa": (qa.startswith("Exit 0\n"), "Configured tests must pass for this attempt."),
        "security": (redact(patch) == patch and "PRIVATE KEY-----" not in patch,
                     "Patch must exclude credential patterns."),
        "compliance": (bool(paths) and not any(
            any(part.startswith(".") for part in path.split("/"))
            for path in paths
        ), "At least one change is required; hidden paths need manual handling."),
        "review": (whitespace_ok and bool(re.fullmatch(r"feat/[1-9][0-9]*-run-[a-f0-9]+", state["branch"])),
                   "Require a clean staged diff and an issue-linked branch."),
    }


def report(results):
    return "# Deterministic guardrails\n\n" + "\n".join(
        f"- {name}: {'PASS' if passed else 'FAIL'}. {reason}"
        for name, (passed, reason) in results.items()
    ) + "\n"
