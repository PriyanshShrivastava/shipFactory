"""Capture only local public examples. No user accounts or external requests."""
import os
from pathlib import Path
import subprocess
import sys

from .common import CONFIG, clean

OUT = Path("pr-evidence")


def capture(page, path, version):
    import markdown
    if version == "base":
        result = subprocess.run(["git", "show", "HEAD^1:" + path], capture_output=True, text=True)
        text = result.stdout if result.returncode == 0 else ""
    else:
        file = Path(path)
        text = file.read_text() if file.is_file() and not file.is_symlink() else ""
    html = markdown.markdown(text, extensions=["tables", "fenced_code"]) if path.endswith(".md") else text
    page.set_content('<meta http-equiv="Content-Security-Policy" content="default-src none; style-src \'unsafe-inline\'">'
                     '<style>body{font:18px/1.45 sans-serif;margin:40px}pre{white-space:pre-wrap}</style>' + clean(html))
    output = OUT / f"{Path(path).stem}-{version}.png"
    page.screenshot(path=str(output))
    return output


def visuals():
    from playwright.sync_api import sync_playwright
    from PIL import Image, ImageChops
    with sync_playwright() as client:
        browser = client.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(java_script_enabled=False, viewport=CONFIG["viewport"], offline=True)
        for path in CONFIG["pages"]:
            if not Path(path).is_file() or Path(path).is_symlink():
                continue
            base = capture(page, path, "base")
            head = capture(page, path, "head")
            with Image.open(base) as before, Image.open(head) as after:
                diff = ImageChops.difference(before.convert("RGB"), after.convert("RGB"))
                diff.save(OUT / f"{Path(path).stem}-diff.png")
        from .seeded import capture as capture_seeded
        capture_seeded(browser, OUT)
        browser.close()


def main():
    OUT.mkdir(exist_ok=True)
    for name, command in (("demo", ["./shipfactory", "demo"]), ("tests", ["./scripts/check"])):
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300,
                                text=True, errors="replace")
        (OUT / f"{name}.txt").write_text(f"Exit {result.returncode}\n" + clean(result.stdout)[-32000:])
    visuals()


if __name__ == "__main__":
    main()
