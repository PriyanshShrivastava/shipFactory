"""Optional desktop and mobile browser checks using only a temporary guided fixture."""
import json
import os
from pathlib import Path
import pty
import subprocess
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_guided import CLI, GuidedIntake


def smoke(page, url, launch, folder):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(7000)
    page.goto(launch, wait_until="domcontentloaded")
    page.locator("#jump-review").click()
    assert page.url == url and not page.locator("meta[name=local-review]").count()
    assert "Stage review" in page.locator("#detail").inner_text()
    artifact = page.locator("#artifact")
    page.locator("#decision-bar .approve").wait_for()
    assert "invoice" in artifact.inner_text()
    assert "invoice" not in page.request.get(url + "snapshot.json").text()
    second = page.context.new_page()
    second.goto(url, wait_until="domcontentloaded")
    second.locator("#artifact").wait_for(timeout=6000)
    assert "invoice" not in second.locator("#artifact").inner_text()
    second.close()
    if os.getenv("STAGE_SCREENSHOT"):
        page.locator("#review").screenshot(path=os.environ["STAGE_SCREENSHOT"])
    if os.getenv("CONTROLS_SCREENSHOT"):
        panel = page.locator("#requests")
        panel.get_by_role("button", name="Hold permission").wait_for()
        panel.screenshot(path=os.environ["CONTROLS_SCREENSHOT"])
    page.locator(".agent").filter(has_text="Business Analyst").click()
    assert page.locator("#stage-title").inner_text() == "Business requirements"
    artifact.get_by_text("[redacted]", exact=False).wait_for()
    assert not artifact.locator("img").count() and "sentinel" not in artifact.inner_text()
    assert not page.locator("#decision-bar button").count()
    page.locator("#current").click()
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#decision-bar .approve").wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for action, message, expected in [
        ("revise", "Revised invoice view", "Revised invoice view"),
        ("answer", "Start with PDFs", "Start with PDFs"),
        ("reject", "Include acceptance tests", "Stage result"),
    ]:
        page.locator("#decision-bar ." + action).click()
        page.locator("#revision").fill(message)
        page.locator("#confirm").click()
        artifact.get_by_text(expected, exact=False).wait_for()
        if action == "revise":
            page.get_by_label("Document version").select_option("1")
            artifact.get_by_text("Sprint 1 · Invoice tracker", exact=False).wait_for()
            assert not page.locator("#decision-bar button").count()
            page.get_by_label("Document version").select_option("0")
            artifact.get_by_text(expected, exact=False).wait_for()
    page.locator("#decision-bar .approve").click()
    assert "Remaining allowance" in page.locator("#consequence").inner_text()
    page.locator("#suite").select_option("python")
    page.locator("#confirm").click()
    artifact.get_by_text("patch lines", exact=False).wait_for()
    state = json.loads((folder / "state.json").read_text())
    assert state["gate"] == "test" and not page.locator("#decision-bar button").count()
    assert sum(e["event"] == "dashboard confirmation" for e in state["events"]) == 4
    page.locator("#pair").click()
    assert "patch lines" not in artifact.inner_text()
    assert not errors, errors
    print("Private launch, agent click, revisions, private documents, mobile layout, four decisions, test gate and lock passed.")


def main():
    fixture = GuidedIntake()
    fixture.setUp()
    master, slave = pty.openpty()
    try:
        fixture.cli("--idea", "Invoice tracker", answers="build\ny\n" + "approve\n" * 4 + "\n")
        folder, = (fixture.root / ".factory/runs").iterdir()
        checkpoint = folder / "state.json"
        state = json.loads(checkpoint.read_text())
        assert state["gate"] == "sprint"
        state["artifacts"]["BRD.md"] = "<img src=x>\npassword=sentinel"
        state["artifacts"]["SPRINT.md"] = """## Sprint 1 · Invoice tracker
Help freelancers see which invoices need a follow-up before the end of the week.

### Work planned
1. **Create an invoice** with a client, due date and amount.
2. **Flag overdue invoices** and sort them by days outstanding.
3. **Verify the totals** with sample invoices in paid, due and overdue states.

### Acceptance criteria
- A paid invoice leaves the overdue list immediately.
- The outstanding balance excludes paid invoices."""
        if os.getenv("CONTROLS_SCREENSHOT"):
            state["policy"] = {"version": 2, "layers": {"run": [
                {"actor": "*", "capability": cap, "effect": "allow"}
                for cap in ("inference", "secret", "network", "spend", "edit", "read", "handoff")]}}
        checkpoint.write_text(json.dumps(state))
        browser_hook = fixture.root / "test-browser"
        browser_hook.write_text('#!/bin/sh\nprintf "%s" "$1" > "$HOME/launch-url"\n')
        browser_hook.chmod(0o700)
        env = {"BROWSER": str(browser_hook) + " %s", "HOME": str(fixture.root), "PATH": str(fixture.root) + os.pathsep + os.environ["PATH"]}
        proc = subprocess.Popen([sys.executable, CLI, "dashboard", folder.name, "--controls", "--seconds", "90"],
                                cwd=fixture.root, env=env, stdin=slave, stdout=subprocess.PIPE, text=True)
        try:
            url = proc.stdout.readline().split()[1]
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
                page = browser.new_context(viewport={"width": 1280, "height": 950}).new_page()
                launch = (fixture.root / "launch-url").read_text()
                smoke(page, url, launch, folder)
                browser.close()
        finally:
            proc.terminate()
            proc.wait()
    finally:
        os.close(master)
        os.close(slave)
        fixture.doCleanups()


if __name__ == "__main__":
    main()
