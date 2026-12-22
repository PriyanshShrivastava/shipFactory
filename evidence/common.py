import json
from pathlib import Path
import re

from factory.providers import redact

CONFIG = json.loads(Path(__file__).with_name("config.json").read_text())


def clean(text):
    text = re.sub(r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)",
                  "[redacted]", text, flags=re.S)
    text = re.sub(r"https?://[^/\s]+@", "[redacted]@", text)
    return redact(text)
