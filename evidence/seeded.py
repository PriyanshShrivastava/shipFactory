"""Capture only the bundled synthetic demo, with no external browser requests."""
import os
from pathlib import Path
import threading

from factory import preview


def capture(browser, folder):
    root = Path(__file__).resolve().parents[1] / "examples/invoice-preview"
    files = preview.seed(preview.snapshot(root), "invoices", ["show_totals"])
    with preview.serve(files, 0, seeded=True) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        page = browser.new_page(viewport={"width": 880, "height": 520}, service_workers="block")
        try:
            url = f"http://127.0.0.1:{server.server_port}/"
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url) else route.abort())
            page.goto(url, timeout=8000)
            page.get_by_text("2 invoices · $420 total").wait_for(timeout=5000)
            page.screenshot(path=str(folder / "seeded-preview.png"), timeout=5000)
        finally:
            page.close()
            server.shutdown()
            thread.join(2)


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright
    with sync_playwright() as client:
        browser = client.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        capture(browser, Path.cwd())
        browser.close()
