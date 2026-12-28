"""Bounded working-copy inventory. Never invoke Git, tools or project code."""
from contextlib import contextmanager
import os
import re
import stat
import time

DIRECTORY = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
SKIP = {"node_modules", "vendor", "dist", "build", "target", "__pycache__", "venv"}
ROLES = {"frontend", "backend", "api", "web", "app", "mobile", "server", "client",
         "worker", "blog", "generator", "docs", "infra", "services", "admin", "site"}
LIMIT = 64
MAX_FILE = 128 * 1024
PACKAGES = {
    "package.json": ("Node", ["package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock"]),
    "pyproject.toml": ("Python", ["poetry.lock", "uv.lock", "pdm.lock"]),
    "Cargo.toml": ("Rust", ["Cargo.lock"]),
    "go.mod": ("Go", ["go.sum"]),
    "composer.json": ("PHP", ["composer.lock"]),
    "Gemfile": ("Ruby", ["Gemfile.lock"]),
    "pubspec.yaml": ("Dart", ["pubspec.lock"]),
}
# All output text comes from this catalog, never from project content.
CONTROLS = {
    "dependencies": ("Dependency locks", "Medium", "Unpinned installs can drift between builds.",
                     "Check the package manager and commit its lockfile where appropriate."),
    "workflow": ("CI permissions", "Medium", "Jobs may depend on inherited token permissions.",
                 "Check job overrides and declare the minimum required workflow permissions."),
    "environment": ("Local configuration", "Medium", "Local settings could enter version control.",
                    "Verify ignore rules for local environment files and review tracked files separately."),
    "updates": ("Update policy", "Low", "Dependency updates can go unnoticed.",
                "Verify an update service or document a manual review cadence."),
    "ownership": ("Review owners", "Low", "Critical changes may lack a designated reviewer.",
                  "Check review routing and protected branch rules in the repository settings."),
    "disclosure": ("Disclosure policy", "Low", "Reporters may lack a private contact channel.",
                   "Document a private reporting process or verify the organization policy."),
    "license": ("License notice", "Info", "Reuse terms may be unclear.",
                "Verify distribution terms and add a notice if appropriate."),
}


def skill_catalog():
    """Public metadata for the workspace CLI and the optional delivery registry."""
    return {f"audit-{code}": dict(title=entry[0], version=1, stages=["AUDIT"],
                                  kind="control", capability="read", tokens=0)
            for code, entry in CONTROLS.items()}


@contextmanager
def descend(root, parts):
    fd = os.dup(root)
    try:
        for part in parts:
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def entries(fd, maximum):
    names = []
    with os.scandir(fd) as stream:
        for entry in stream:
            if len(names) >= maximum:
                raise ValueError("Directory limit reached.")
            names.append(entry.name)
    return sorted(names)


def discover(root, allowed, skipped):
    """Stop at checkout boundaries. Count exclusions separately from incomplete scans."""
    repos = []
    queue = [()]
    visited = 0
    deadline = time.monotonic() + 15
    while queue:
        parts = queue.pop()
        visited += 1
        if visited > 8192 or time.monotonic() > deadline:
            skipped["limit"] += len(queue) + 1
            break
        try:
            with descend(root, parts) as fd:
                if not allowed(parts + (".git",)):
                    skipped["denied"] += 1
                    continue
                try:
                    marker = os.stat(".git", dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    marker = None
                if marker:
                    if stat.S_ISDIR(marker.st_mode) or (not parts and stat.S_ISREG(marker.st_mode)):
                        if len(repos) < 32:
                            repos.append(parts)
                        else:
                            skipped["limit"] += 1
                    elif stat.S_ISREG(marker.st_mode):
                        skipped["git files"] += 1
                    else:
                        skipped["unsafe"] += 1
                    continue
                for name in entries(fd, 4096):
                    if name.startswith(".") or name in SKIP:
                        continue
                    child = parts + (name,)
                    if not allowed(child):
                        skipped["denied"] += 1
                        continue
                    mode = os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode
                    if stat.S_ISLNK(mode):
                        skipped["links"] += 1
                    elif stat.S_ISDIR(mode):
                        if len(child) > 16 or len(queue) >= 2048:
                            skipped["limit"] += 1
                        else:
                            queue.append(child)
        except (OSError, ValueError):
            skipped["unreadable"] += 1
    return sorted(repos)


class Unavailable(Exception):
    pass


def inspect_repo(root, parts, number, allowed, skipped, disabled=()):
    words = parts[-1].lower().split("-") if parts else []
    label = " ".join(words).title() if len(words) <= 3 and set(words) <= ROLES else ""
    repo = {"id": f"R{number:02}", "label": label, "checks": [], "dependencies": []}

    def inspect(path, *, text=False, listing=False):
        components = tuple(path.split("/"))
        if any(not allowed(parts + components[:i]) for i in range(1, len(components) + 1)):
            skipped["denied"] += 1
            raise Unavailable
        try:
            with descend(root, parts + components[:-1]) as fd:
                name = components[-1]
                if listing:
                    with descend(fd, (name,)) as folder:
                        return entries(folder, LIMIT)
                meta = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1:
                    raise ValueError
                if not text:
                    return True
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as stream:
                    info = os.fstat(stream.fileno())
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                        raise ValueError
                    raw = stream.read(MAX_FILE + 1)
                    if len(raw) > MAX_FILE:
                        raise ValueError
                    return raw.decode("utf-8")
        except FileNotFoundError:
            return None
        except (ValueError, OSError):
            skipped["unreadable"] += 1
            raise Unavailable from None

    def presence(paths):
        found = next((path for path in paths if inspect(path)), None)
        return ("Observed", found) if found else ("Review", "No standard file observed")

    def dependencies():
        missing = []
        for path, (ecosystem, locks) in PACKAGES.items():
            if inspect(path):
                lock = next((file for file in locks if inspect(file)), None)
                repo["dependencies"].append({"ecosystem": ecosystem, "manifest": path, "lock": lock})
                if not lock:
                    missing.append(path)
        if missing:
            return "Review", "No adjacent lock for " + ", ".join(missing)
        if not repo["dependencies"]:
            return "Unknown", "No supported root manifest"
        return "Observed", "Adjacent lock or checksum file present"

    def workflow():
        names = inspect(".github/workflows", listing=True) or []
        files = [name for name in names if name.endswith((".yml", ".yaml"))]
        if not files:
            return "Unknown", "No workflow YAML observed"
        for index, name in enumerate(sorted(files), 1):
            source = inspect(".github/workflows/" + name, text=True)
            if source is None:
                skipped["unreadable"] += 1
                raise Unavailable
            if not re.search(r"^permissions[ \t]*:", source, re.M):
                return "Review", f"Workflow {index} of {len(files)} lacks a top-level permissions declaration"
        return "Observed", f"Top-level declaration in {len(files)} workflows"

    def environment():
        source = inspect(".gitignore", text=True) or ""
        for number, line in reversed(list(enumerate(source.splitlines(), 1))):
            if line.rstrip() in {"!.env", "!/.env", "!.env*", "!/.env*", "!*"}:
                return "Review", f".gitignore line {number} re-includes the environment file"
            if line.rstrip() in {".env", "/.env", ".env*", "/.env*"}:
                return "Observed", f".gitignore line {number} contains an environment pattern"
        return "Review", "No standard root environment exclusion observed"

    probes = {
        "dependencies": dependencies, "workflow": workflow, "environment": environment,
        "updates": lambda: presence([".github/dependabot.yml", ".github/dependabot.yaml",
                                     "renovate.json", ".github/renovate.json"]),
        "ownership": lambda: presence([".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS"]),
        "disclosure": lambda: presence(["SECURITY.md", ".github/SECURITY.md", "docs/SECURITY.md"]),
        "license": lambda: presence(["LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING"]),
    }
    for skill, metadata in skill_catalog().items():
        code = skill.removeprefix("audit-")
        probe = probes[code]
        title, severity, impact, guidance = CONTROLS[code]
        try:
            if skill in disabled:
                status, evidence = "Skipped", "Disabled for this audit"
            else:
                status, evidence = probe()
        except Unavailable:
            status, evidence = "Skipped", "Access restricted or input outside safe limits"
        confidence = {"Observed": "Direct observation", "Review": "Needs human confirmation",
                      "Unknown": "Insufficient evidence", "Skipped": "No assessment"}[status]
        repo["checks"].append(dict(code=code, skill=skill, version=metadata["version"],
                                   confidence=confidence, reference=f"{repo['id']}/{skill}",
                                   title=title, status=status, evidence=evidence,
                                   severity=severity if status == "Review" else "Info",
                                   impact=impact, guidance=guidance))
    return repo
