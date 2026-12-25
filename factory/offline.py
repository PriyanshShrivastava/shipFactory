"""Deterministic task used to exercise the delivery loop without external services."""
import os
from pathlib import Path
import subprocess
import sys

from . import telemetry

BRIEF = "Export task titles and statuses as CSV. Keep the header for an empty list."
BASE = '''def export(tasks):
    raise NotImplementedError
'''
IMPLEMENTATION = '''import csv
import io


def export(tasks):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["title", "status"])
    writer.writerows(tasks)
    return output.getvalue()
'''
CHECKS = '''
assert export([]) == "title,status\\r\\n"
assert export([("Café, east", "open")]) == 'title,status\\r\\n"Café, east",open\\r\\n'
assert export([('Say "hi"', 'done')]) == 'title,status\\r\\n"Say ""hi""",done\\r\\n'
'''


def git(project, *args):
    # Ignore inherited Git worktree/index settings and user hooks in the disposable repo.
    env = {"PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CEILING_DIRECTORIES": str(project.parent)}
    result = subprocess.run(
        ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "user.name=Fixture",
         "-c", "user.email=fixture@example.invalid", *args],
        cwd=project, env=env, capture_output=True, text=True, timeout=10,
    )
    if result.returncode:
        raise ValueError("Fixture Git operation failed. Check Git installation and project integrity.")
    return result.stdout.strip()


def branch(issue):
    return f"feat/{issue}-csv-export"


def setup(project, issue):
    project.mkdir(exist_ok=True)
    if project.is_symlink() or (project / ".git").is_symlink():
        raise ValueError("Unsafe fixture directory.")
    source = project / "export.py"
    if not (project / ".git").exists():
        git(project, "init", "-q", "-b", "develop")
    if git(project, "branch", "--show-current") == "develop":
        if not source.exists():
            with source.open("x", encoding="utf-8") as file:
                file.write(BASE)
        if source.is_symlink() or source.read_text(encoding="utf-8") != BASE:
            raise ValueError("Unexpected fixture contents.")
        if not git(project, "branch", "--list", "develop"):
            git(project, "add", "export.py")
            git(project, "commit", "-qm", "Initialize CSV fixture")
        git(project, "switch", "-c", branch(issue))
    verify(project, issue)


def verify(project, issue):
    if project.is_symlink() or not (project / ".git").is_dir() or (project / ".git").is_symlink():
        raise ValueError("Missing or unsafe project directory.")
    if git(project, "branch", "--show-current") != branch(issue):
        raise ValueError("Restore the issue branch before continuing.")
    if (project / "export.py").is_symlink():
        raise ValueError("Unexpected export.py link.")


def implementation(fail):
    if fail:
        return IMPLEMENTATION.replace('    writer.writerow(["title", "status"])\n', "")
    return IMPLEMENTATION


def develop(project, fail):
    path = project / "export.py"
    if path.read_text(encoding="utf-8") not in (BASE, IMPLEMENTATION, implementation(True)):
        raise ValueError("Unexpected changes to the fixture. Restore it before retrying.")
    temporary = project / ".export.tmp"
    temporary.unlink(missing_ok=True)
    with temporary.open("x", encoding="utf-8") as file:
        file.write(implementation(fail))
    temporary.replace(path)
    return git(project, "diff", "--no-ext-diff", "--no-color", "develop", "--", "export.py") + "\n"


def check(project, fail):
    # Execute only the known fixture held in memory, never arbitrary checkout code.
    source = implementation(fail)
    if (project / "export.py").read_text(encoding="utf-8") != source:
        raise ValueError("Fixture differs from the generated revision.")
    result = subprocess.run([sys.executable, "-I", "-S", "-"], input=source + CHECKS,
                            encoding="utf-8", cwd=project, capture_output=True, timeout=10)
    if result.returncode == 0:
        return True, "PASS. Three assertions passed for empty input, Unicode with commas and embedded quotes."
    if fail and "AssertionError" in result.stderr:
        return False, "FAIL AC1. Empty input returned no header. Expected title,status followed by CRLF."
    raise ValueError("Unexpected QA error. Verify the local Python runtime.")


def verify_result(project):
    if (project / "export.py").read_bytes() != IMPLEMENTATION.encode():
        raise ValueError("Fixture changed since QA. Restore the tested revision.")
    if git(project, "status", "--porcelain") != "M export.py":
        raise ValueError("Unexpected project changes. Restore the tested revision.")


def respond(stage, state, project):
    """Return artifact text and verdict. Only QA and review may request another attempt."""
    issue = state["issue"]
    fail = state["fail_once"] and state["fixes"] == 0
    if stage == "INTAKE":
        telemetry.measure("checkout", setup, project, issue)
        return f"Local fixture issue #{issue}. {BRIEF}", True
    verify(project, issue)
    if stage == "DEVELOPMENT":
        if state["fixes"] and f"BUG-{state['fixes']}.md" not in state["artifacts"]:
            raise ValueError("Repair requires a recorded bug.")
        return telemetry.measure("edit", develop, project, fail), True
    if stage == "QA_REPORT":
        passed, report = telemetry.measure("tests", check, project, fail, succeeded=lambda result: result[0])
        return report, passed
    if stage in {"REVIEW", "PR_READY", "RELEASE", "RETRO"}:
        verify_result(project)
    outputs = {
        "BRD": "AC1. Always emit title,status headers. AC2. Preserve Unicode, commas and quotes.",
        "PRD": "Export existing task pairs in input order. AC1 and AC2 are required. Import is excluded.",
        "DESIGN": "export(tasks) returns CSV text with CRLF endings. An empty list yields headers only.",
        "ARCHITECTURE": "Use csv.writer and StringIO with no filesystem access. Revert the patch to roll back.",
        "SPRINT": f"Implement export.py on {branch(issue)}, verify AC1 and AC2, then review the diff.",
        "TEST_PLAN": "Check empty input, Café with a comma and a quoted title against literal CSV strings.",
        "REVIEW": "PASS. Only export.py changed and matches the tested implementation. Standard library only. "
                  "Spreadsheet formula handling remains outside this synthetic fixture.",
        "PR_READY": f"Closes #{issue}\n\nExport task pairs as CSV. See implementation.patch, QA_REPORT.md and REVIEW.md. "
                    "Local draft only.",
        "RELEASE": "After deployment approval, verify the empty export and quoted rows. Revert on mismatch. "
                   "This offline exercise does not publish a release.",
        "RETRO": f"Completed the CSV exercise with {state['fixes']} repair attempts. Keep the header regression test.",
    }
    return outputs[stage], True
