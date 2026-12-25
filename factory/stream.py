"""Bounded loopback streaming for a single projected dashboard view."""
from http.server import ThreadingHTTPServer
from select import select
from threading import BoundedSemaphore, Event, Lock
import time


class DashboardServer(ThreadingHTTPServer):
    """Reserve workers for assets and control requests while streams are open."""

    def __init__(self, address, handler):
        self.workers = BoundedSemaphore(16)
        self.stopped = Event()
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self.workers.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.workers.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.workers.release()

    def server_close(self):
        self.stopped.set()
        super().server_close()

    def handle_error(self, request, client_address):
        # A tab can close in the middle of any response. Never print request data.
        pass


class Feed:
    interval = 0.5
    heartbeat = 10

    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.clients = BoundedSemaphore(4)
        self.lock = Lock()
        self.latest = None
        self.refresh_at = 0

    def read(self):
        # Share one bounded projection across tabs. Do not queue old snapshots
        # for a slow reader. A reconnect always gets the whole current view.
        with self.lock:
            if time.monotonic() >= self.refresh_at:
                self.latest = self.snapshot()
                self.refresh_at = time.monotonic() + self.interval
            return self.latest

    def serve(self, handler):
        if not self.clients.acquire(blocking=False):
            handler.send_error(503)
            return
        try:
            handler.send_response(200)
            handler.send_header("Content-Type", "text/event-stream")
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("X-Content-Type-Options", "nosniff")
            handler.send_header("Cross-Origin-Resource-Policy", "same-origin")
            handler.send_header("X-Accel-Buffering", "no")
            handler.send_header("Connection", "close")
            handler.end_headers()
            previous = None
            heartbeat_at = time.monotonic() + self.heartbeat
            while not handler.server.stopped.is_set():
                current = self.read()
                if current != previous:
                    handler.wfile.write(b"data: " + current + b"\n\n")
                    previous = current
                    heartbeat_at = time.monotonic() + self.heartbeat
                elif time.monotonic() >= heartbeat_at:
                    handler.wfile.write(b"event: heartbeat\ndata: {}\n\n")
                    heartbeat_at = time.monotonic() + self.heartbeat
                # EOF and additional input both end this single-request socket.
                if select([handler.connection], [], [], self.interval)[0]:
                    break
        except (OSError, ValueError):
            return
        finally:
            self.clients.release()
