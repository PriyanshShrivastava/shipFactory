"""Exercise the dashboard in Chromium with a synthetic local run."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright, expect

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--screenshot", type=Path)
args = parser.parse_args()
repo = Path(__file__).resolve().parents[1]
cli = str(repo / "shipfactory")

with TemporaryDirectory() as tmp, sync_playwright() as playwright:
    def command(*args):
        return subprocess.run([cli, *args], cwd=tmp, text=True, capture_output=True, check=True)
    command("run", "--fail-once")
    run_id = next((Path(tmp) / ".factory/runs").iterdir()).name
    command("approve", run_id, "prd")
    command("approve", run_id, "architecture")
    checkpoint = Path(tmp) / ".factory/runs" / run_id / "state.json"
    state = json.loads(checkpoint.read_text())
    # Inject synthetic policy results into the disposable checkpoint for display checks.
    state["events"].append(dict(state["events"][-1], actor="Reviewer", stage="REVIEW",
                                event="handoff", sender="QA", document="QA_REPORT", characters=172))
    for outcome in ("permission handoff: allowed", "permission read: denied by repository policy"):
        state["events"].append(dict(state["events"][-1], actor="Reviewer", stage="REVIEW",
                                    event=outcome, occurrences=2, path="private-fixture"))
    checkpoint.write_text(json.dumps(state))
    with subprocess.Popen([cli, "dashboard", run_id, "--seconds", "60"], cwd=tmp, text=True,
                          stdout=subprocess.PIPE) as server:
        try:
            url = server.stdout.readline().split()[-1]
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 1050}, color_scheme="dark",
                                    accept_downloads=True)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            expect(page.locator("#checkpoint")).to_have_text("Approve merge")
            expect(page.locator("#fixes")).to_have_text("1")
            page.locator("#controls summary").click()
            expect(page.locator("#commands")).to_contain_text(f"./shipfactory approve {run_id} merge")
            page.locator("#controls summary").click()
            page.get_by_role("button", name="Executions").click()
            expect(page.locator("#executions article").first).to_contain_text("PR preparation")
            page.get_by_role("button", name="Handoffs").click()
            expect(page.locator("#events tr")).to_have_count(1)
            expect(page.locator("#events")).to_contain_text("QA → Reviewer")
            page.get_by_role("button", name="Permissions").click()
            expect(page.locator("#events tr")).to_have_count(2)
            page.get_by_role("button", name="All events").click()
            page.get_by_label("Search events").fill("repository policy")
            expect(page.locator("#events tr")).to_have_count(1)
            expect(page.locator("#events")).to_contain_text("permission denied · read")
            page.get_by_label("Search events").fill("failed")
            expect(page.locator("#events tr")).to_have_count(1)
            page.get_by_label("Search events").clear()
            with page.expect_download() as pending:
                page.get_by_role("button", name="Export JSON").click()
            export = json.loads(Path(pending.value.path()).read_text())
            assert export["events"][-1]["capability"] == "read"
            assert "private-fixture" not in json.dumps(export)
            assert export["gate"] == "merge" and "artifacts" not in export
            page.get_by_role("button", name="Switch theme").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "light")
            page.get_by_role("button", name="Switch theme").click()
            page.get_by_label("Event type").select_option("failed")
            expect(page.locator("#events tr")).to_have_count(1)
            page.get_by_label("Event type").select_option("")
            if args.screenshot:
                page.screenshot(path=args.screenshot)
            page.set_viewport_size({"width": 380, "height": 900})
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            command("approve", run_id, "merge")
            expect(page.locator("#checkpoint")).to_have_text("Approve deploy", timeout=7000)
            assert not errors, errors
            browser.close()
            print("Browser smoke passed: filters, export, theme, mobile width, and live checkpoint.")
        finally:
            server.terminate()
