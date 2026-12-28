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


def preview_check(state, paths, read):
    """Check changed static entry pages without executing or serving project content."""
    from html.parser import HTMLParser

    class Page(HTMLParser):
        def __init__(self):
            super().__init__()
            self.title = self.content = self.in_title = False

        def handle_starttag(self, tag, attrs):
            if tag == "title":
                self.in_title = True
            if tag in ("body", "main"):
                self.content = True

        def handle_endtag(self, tag):
            if tag == "title":
                self.in_title = False

        def handle_data(self, text):
            if self.in_title and text.strip():
                self.title = True

    pages = [path for path in paths if path.lower().split("/")[-1] == "index.html"]
    if not pages:
        return True, "No static entry page changed."
    if len(pages) > 12:
        return False, "Split the change into at most twelve entry pages."
    failures = 0
    for path in pages:
        body = read(path)
        if body is None or len(body) > 128000:
            return False, "Preview evidence unavailable or oversized. Review the read scope."
        page = Page()
        try:
            page.feed(body)
            page.close()
        except (ValueError, AssertionError):
            return False, "Unable to parse a static entry page."
        failures += int(not (page.title and page.content))
    if failures:
        override = state.get("preview_exception")
        if override and override == [state.get("tree"), state["fixes"]]:
            return True, f"Human exception for {failures} static page checks on this attempt."
        return False, f"Add a nonempty title and body or main to {failures} static entry pages."
    return True, f"Verified titles and document structure on {len(pages)} static entry pages."
