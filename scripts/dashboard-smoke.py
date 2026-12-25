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
            expect(page.locator("#live")).to_have_text("Local · Live")
            fallback = browser.new_page()
            fallback.add_init_script("window.EventSource = undefined")
            fallback.goto(url)
            expect(fallback.locator("#live")).to_have_text("Local · 3s")
            expect(fallback.locator("#checkpoint")).to_have_text("Approve merge")
            expect(page.locator("#fixes")).to_have_text("1")
            expect(page.locator("#total")).to_have_text("11 / 13")
            expect(page.locator("#focus")).to_have_text("Human")
            page.locator(".agent").filter(has_text="Developer").click()
            expect(page.locator("#actor")).to_have_value("Developer")
            expect(page.locator("#focus")).to_have_text("Developer")
            page.locator("#reset").click()
            page.get_by_role("button", name="Pause motion").click()
            page.get_by_role("button", name="Replay").click()
            expect(page.locator("#playback")).to_contain_text("Replay 1 /")
            expect(page.locator("#focus")).to_have_text("Business Analyst")
            expect(page.locator("#checkpoint")).to_have_text("Approve merge")
            page.get_by_role("button", name="Stop").click()
            page.get_by_role("button", name="Enable motion").click()
            page.get_by_role("button", name="Tools").click()
            expect(page.locator("#events tr")).to_have_count(5)
            page.get_by_label("Severity").select_option("attention")
            expect(page.locator("#events tr")).to_have_count(1)
            with page.expect_download() as filtered:
                page.get_by_role("button", name="NDJSON").click()
            row = json.loads(Path(filtered.value.path()).read_text())
            assert row["tool"] == "tests" and row["outcome"] == "failure" and row["duration_ms"] >= 0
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
            expect(fallback.locator("#checkpoint")).to_have_text("Approve deploy", timeout=7000)
            fallback.close()
            page.emulate_media(reduced_motion="reduce")
            expect(page.get_by_role("button", name="Enable motion")).to_be_visible()
            # Exercise a running snapshot and loss of the checkpoint in this disposable run.
            active = json.loads(checkpoint.read_text())
            active.update(status="running", gate=None, next="RETRO")
            active["events"].append(dict(active["events"][-1], event="stage started", stage="RETRO",
                                         actor="Scrum Master", trigger="approve"))
            checkpoint.write_text(json.dumps(active))
            expect(page.locator("#focus")).to_have_text("Scrum Master", timeout=7000)
            expect(page.locator("#detail")).to_contain_text("Running")
            checkpoint.unlink()
            expect(page.locator("#core-state")).to_have_text("Offline", timeout=7000)
            expect(page.locator("#export")).to_be_disabled()
            expect(page.locator("#events tr")).to_have_count(0)
            assert not errors, errors
            browser.close()
            print("Browser smoke passed: network, replay, telemetry, downloads, theme, mobile, live and offline states.")
        finally:
            server.terminate()
