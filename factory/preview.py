"""Serve a bounded static preview from an explicit artifact directory."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import mimetypes
from pathlib import Path
import re
import time
from threading import Lock
from urllib.parse import unquote, urlsplit

from .providers import redact
from .preview_seed import seed, PACKS, FLAGS
from .stream import DashboardServer, Feed

ALLOWED = {".html", ".css", ".js", ".json", ".png", ".jpg", ".jpeg", ".webp", ".svg"}
LIMIT = 8 * 1024 * 1024
SAFE_PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
PRIVATE = re.compile(r"secret|credential|passwd|token|api[-_]?key", re.I)


def snapshot(directory):
    files = {}
    size = 0
    for path in sorted(directory.rglob("*")):
        relative = path.relative_to(directory)
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in ALLOWED:
            continue
        if any(not SAFE_PART.fullmatch(part) or PRIVATE.search(part) for part in relative.parts):
            continue
        if path.resolve() != path:
            continue
        if path.stat().st_nlink != 1:
            raise ValueError("Preview assets must be single-link files.")
        size += path.stat().st_size
        if size > LIMIT or len(files) >= 200:
            raise ValueError("Use a static preview under 8 MiB with at most 200 files.")
        data = path.read_bytes()
        if path.suffix.lower() in {".html", ".css", ".js", ".json", ".svg"}:
            text = data.decode("utf-8")
            if "PRIVATE KEY-----" in text or redact(text) != text:
                raise ValueError("Preview text contains a possible credential. Use sanitized artifacts.")
        files["/" + relative.as_posix()] = data
    if "/index.html" not in files:
        raise ValueError("Preview directory must contain a regular index.html.")
    return files


@contextmanager
def serve(files, port, *, snapshot=None, submit=None, review=None, seeded=False, launch=None):
    feed = Feed(snapshot) if snapshot is not None else None
    actions = Lock()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path == "/open" and launch is not None:
                address, port = self.server.server_address
                if (self.headers.get("Host") != f"{address}:{port}"
                        or self.headers.get("Origin") != "null"
                        or self.headers.get("Content-Type") != "application/x-www-form-urlencoded"
                        or self.headers.get_all("Content-Length") != ["71"]
                        or "Transfer-Encoding" in self.headers):
                    self.send_error(403)
                    return
                body = self.rfile.read(71)
                with actions:
                    session = launch.exchange(body)
                if not session:
                    self.send_error(403)
                    return
                marker = f'<meta name="local-review" content="{session}">'.encode()
                page = files["/index.html"].replace(b"</head>", marker + b"</head>", 1)
                self.send_asset("/index.html", page)
                return
            if submit is None and (self.path != "/review" or review is None):
                self.send_error(501)
                return
            address, port = self.server.server_address
            host = f"{address}:{port}"
            private = self.path == "/review" and review is not None
            if ((self.path != "/action" and not private) or self.headers.get("Host") != host
                    or self.headers.get("Origin") != f"http://{host}"
                    or self.headers.get("Content-Type") != "application/json"
                    or self.headers.get("X-ShipFactory") != "dashboard"
                    or "Transfer-Encoding" in self.headers):
                self.send_error(403)
                return
            length = self.headers.get("Content-Length", "")
            if not re.fullmatch(r"[0-9]{1,4}", length) or not 1 <= int(length) <= (8192 if private else 1024):
                self.send_error(413)
                return
            try:
                payload = self.rfile.read(int(length))
                with actions:
                    if len(payload) != int(length):
                        raise ValueError
                    data = json.loads(payload)
                    if private:
                        reply = review(data)
                    else:
                        reply = {} if submit(data) else None
                if reply is None:
                    self.send_error(409)
                    return
            except (ValueError, TypeError, KeyError, OSError, RecursionError, AttributeError):
                self.send_error(400)
                return
            body = json.dumps(reply).encode() if private else b""
            self.send_response(200 if private else 202)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            address, bound_port = self.server.server_address
            if self.headers.get("Host") != f"{address}:{bound_port}":
                self.send_error(400)
                return
            if self.path == "/events" and feed:
                origin = self.headers.get("Origin")
                if origin is not None and origin != f"http://{address}:{bound_port}":
                    self.send_error(403)
                    return
                feed.serve(self)
                return
            path = unquote(urlsplit(self.path).path)
            path = "/index.html" if path == "/" else path
            if path == "/snapshot.json" and snapshot is not None:
                data = snapshot()
            elif path in files:
                data = files[path]
            else:
                self.send_error(404)
                return
            self.send_asset(path, data)

        def send_asset(self, path, data):
            self.send_response(200)
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Type", mimetypes.guess_type(path)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            connections = "'self'" if snapshot is not None or seeded else "'none'"
            self.send_header("Content-Security-Policy",
                             f"default-src 'self'; connect-src {connections}; "
                             "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def setup(self):
            super().setup()
            self.connection.settimeout(2)

        def log_message(self, *args):
            pass

    server_type = DashboardServer if feed else HTTPServer
    with server_type(("127.0.0.1", port), Handler) as server:
        server.timeout = 0.5
        yield server


def register(commands):
    parser = commands.add_parser("preview", help="Serve a bounded local static preview")
    parser.add_argument("directory", type=Path, help="Directory containing public or synthetic static fixtures")
    parser.add_argument("--seed", choices=sorted(PACKS))
    parser.add_argument("--flag", action="append", choices=sorted(FLAGS), default=[])
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--seconds", type=int, default=300)


def dispatch(args, parser):
    if not 0 <= args.port <= 65535 or not 1 <= args.seconds <= 3600:
        parser.error("Use a valid port and a preview duration of 1–3600 seconds.")
    try:
        directory = args.directory.resolve(strict=True)
        if args.directory.is_symlink():
            raise ValueError("Select a regular preview directory.")
        files = seed(snapshot(directory), args.seed, args.flag)
        with serve(files, args.port, seeded=bool(args.seed)) as server:
            print(json.dumps({"url": f"http://127.0.0.1:{server.server_port}/",
                              "expires_in_seconds": args.seconds}), flush=True)
            deadline = time.monotonic() + args.seconds
            while time.monotonic() < deadline:
                server.handle_request()
    except (ValueError, OSError):
        parser.error("Preview unavailable. Check the directory, safe assets, fixture route and port.")
    except KeyboardInterrupt:
        return
