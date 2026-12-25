"""Private, per-user defaults for guided ideas. No credentials or run authority."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import stat

from . import providers

FILE = "preferences.json"


def valid_model(model):
    return (isinstance(model, str) and bool(re.fullmatch(r"[\w][\w./:@+-]{0,127}", model))
            and providers.redact(model) == model)


def valid_pair(provider, model):
    if not isinstance(provider, str):
        return False
    if provider in providers.APIS:
        return valid_model(model)
    return provider in {"codex", "claude"} and model == ""


def private(info):
    return info.st_uid == os.getuid() and not info.st_mode & 0o077


@contextmanager
def directory(create=False):
    home = Path(os.environ.get("HOME", ""))
    if not home.is_absolute():
        raise OSError
    path = home / ".shipfactory"
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if not private(os.fstat(fd)):
            raise OSError
        yield fd
    finally:
        os.close(fd)


def load():
    try:
        with directory() as folder:
            fd = os.open(FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or not private(info) or info.st_nlink != 1:
                    raise ValueError
                raw = stream.read(2049)
        if len(raw) > 2048:
            raise ValueError
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict) or set(data) != {"provider", "model"} or not valid_pair(**data):
            raise ValueError
        return data["provider"], data["model"]
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):
        print("Ignoring unreadable or unsafe provider preferences.")
        return None


def save(provider, model):
    if not valid_pair(provider, model):
        raise ValueError("Invalid provider preference.")
    try:
        with directory(create=True) as folder:
            temp = ".pending-" + secrets.token_hex(12)
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=folder)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    json.dump(dict(provider=provider, model=model), stream)
                os.replace(temp, FILE, src_dir_fd=folder, dst_dir_fd=folder)
            finally:
                try:
                    os.unlink(temp, dir_fd=folder)
                except FileNotFoundError:
                    pass
    except OSError:
        print("Could not save private preferences. Using this selection for this run only.")
