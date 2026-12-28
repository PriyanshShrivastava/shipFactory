"""Cooperative run cancellation and process-group cleanup for local commands."""
from contextlib import contextmanager
from contextvars import ContextVar
import os
import signal
import subprocess
import time

REQUEST = ".cancel-requested"
marker = ContextVar("cancellation marker", default=None)


pause = ContextVar("active stage pause marker", default=None)


class StageInterrupted(Exception):
    pass


@contextmanager
def interruptible(folder, version):
    signal_path = folder / f".pause-{version}"
    token = pause.set(signal_path)
    try:
        check()
        yield
    finally:
        pause.reset(token)
        try:
            signal_path.rmdir()
        except OSError:
            pass


class Cancelled(Exception):
    pass


@contextmanager
def scope(folder):
    token = marker.set(folder / REQUEST)
    try:
        check()
        yield
    finally:
        marker.reset(token)


def check():
    path = marker.get()
    if path is not None and path.exists():
        raise Cancelled()
    request = pause.get()
    if request is not None and request.exists():
        raise StageInterrupted()


def run(args, *, timeout, input=None, capture_output=False, **kwargs):
    path = marker.get()
    if path is None:
        return subprocess.run(args, timeout=timeout, input=input, capture_output=capture_output, **kwargs)

    check()
    if capture_output:
        kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if input is not None:
        kwargs["stdin"] = subprocess.PIPE
    deadline = time.monotonic() + timeout
    with subprocess.Popen(args, start_new_session=True, **kwargs) as process:
        try:
            while True:
                check()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(args, timeout)
                try:
                    stdout, stderr = process.communicate(input, timeout=min(remaining, 0.2))
                    check()
                    return subprocess.CompletedProcess(args, process.returncode, stdout, stderr)
                except subprocess.TimeoutExpired:
                    input = None  # communicate retains any unsent input.
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise
