"""Open an owner-only dashboard tab without putting a credential in a URL."""
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path


def open_tab(uri):
    """Keep provider keys out of the desktop launcher and its children."""
    allowed = {"HOME", "PATH", "USER", "TMPDIR", "LANG", "BROWSER", "DISPLAY",
               "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "XDG_CURRENT_DESKTOP",
               "DBUS_SESSION_BUS_ADDRESS"}
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-c",
             "import sys,webbrowser; sys.exit(0 if webbrowser.open_new_tab(sys.argv[1]) else 1)", uri],
            env={k: v for k, v in os.environ.items() if k in allowed},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


class Launch:
    """A local form exchanges one short-lived challenge for an in-memory session."""

    def __init__(self, controls):
        self.controls = controls
        self.path = None
        self.challenge = None
        self.deadline = 0

    def open(self, directory, port):
        self.path = Path(directory) / "dashboard.html"
        self.challenge = secrets.token_hex(32)
        self.deadline = time.monotonic() + 60
        # The browser command and history contain only the path of a transient
        # file in a private directory. No run data or session is written here.
        with self.path.open("x", encoding="ascii") as output:
            self.path.chmod(0o600)
            output.write(f"""<!doctype html><meta name="referrer" content="no-referrer">
<title>Opening ShipFactory</title>
<form method="post" action="http://127.0.0.1:{port}/open">
<input type="hidden" name="launch" value="{self.challenge}">
<button>Open Mission control</button></form>
<script>document.forms[0].submit()</script>""")
        return open_tab(self.path.as_uri())

    def clear(self):
        self.challenge = None
        if self.path:
            self.path.unlink(missing_ok=True)

    def exchange(self, body):
        if (not self.challenge or time.monotonic() >= self.deadline or
                not secrets.compare_digest(body, b"launch=" + self.challenge.encode("ascii"))):
            return None
        self.clear()
        self.controls.session = secrets.token_hex(32)
        return self.controls.session
