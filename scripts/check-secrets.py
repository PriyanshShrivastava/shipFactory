"""Reject likely provider credentials in tracked text without printing matches."""
import subprocess
import sys

pattern = r"(sk-|xai-|gh[pousr]_|github_pat_|AIza)[a-zA-Z0-9_-]{20,}|-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"
result = subprocess.run(["git", "grep", "--cached", "-IqlE", "-e", pattern, "--"])
if result.returncode == 0:
    sys.exit("Potential provider token or private key in staged files. Remove it before committing.")
if result.returncode != 1:
    sys.exit("Unable to check tracked files for secrets.")
