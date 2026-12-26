"""Display-only checkpoint typography. No terminal markup from run content."""
import os
import re
import shutil
import sys
import textwrap

from . import providers


def clean(text):
    plain = "".join(c for c in text if c.isprintable() or c in "\n\t")
    plain = re.sub(r"-----BEGIN [^-\n]*PRIVATE KEY-----.*?(?:-----END [^-\n]*PRIVATE KEY-----|\Z)",
                   "[redacted]", plain, flags=re.S)
    return providers.redact(plain)


def rich_console(width):
    if "NO_COLOR" in os.environ or os.environ.get("TERM") == "dumb":
        return None
    try:
        from rich.console import Console
    except ImportError:
        return None
    return Console(width=width, markup=False, highlight=False, emoji=False)


def document(title, body):
    body = clean(body)
    if not sys.stdout.isatty():
        print(body)
        return
    width = max(12, min(96, shutil.get_terminal_size().columns - 1))
    console = rich_console(width)
    if console:
        console.rule(title, style="cyan", align="left")
    else:
        print("\n" + title + "\n" + "-" * width)
    code = False
    for raw in body.splitlines():
        line = raw.expandtabs(4)
        if line.strip().startswith("```"):
            code = not code
            continue
        heading = not code and re.match(r"^#{1,6}\s+(.+)", line)
        bullet = not code and re.match(r"^(\s*)[-*+]\s+(.+)", line)
        style = "cyan" if code else ""
        indent = ""
        if heading:
            line = heading.group(1)
            style = "bold cyan"
            print()
        elif bullet:
            line = "  • " + bullet.group(2)
            indent = "    "
        elif code:
            line = "    " + line
            indent = "    "
        if not code:
            line = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", line)
        lines = textwrap.wrap(line, width, subsequent_indent=indent, replace_whitespace=False) or [""]
        for part in lines:
            if console:
                console.print(part, style=style, markup=False, highlight=False, emoji=False)
            else:
                print(part)
    print()


def menu(question, options):
    console = rich_console(min(96, shutil.get_terminal_size().columns)) if sys.stdout.isatty() else None
    if console:
        console.print(question, style="bold cyan")
    else:
        print(question)
    for number, (name, description) in enumerate(options.items(), 1):
        if console:
            from rich.text import Text
            console.print(Text.assemble((f"  {number}. ", "cyan"), (name, "bold"), " — ", description))
        else:
            print(f"  {number}. {name} — {description}")
