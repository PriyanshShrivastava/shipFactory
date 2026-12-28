"""Small opt-in synthetic packs for local static review. Never open production data."""
import json

PACKS = {
    "empty": [],
    "invoices": [{"number": "INV-101", "amount": 180, "status": "Due"},
                 {"number": "INV-102", "amount": 240, "status": "Paid"}],
}
FLAGS = {"show_totals", "overdue_filter"}


def seed(files, pack, flags):
    if not pack and not flags:
        return files
    if pack not in PACKS or set(flags) - FLAGS:
        raise ValueError("Choose a supported seed and public flags.")
    name = "/shipfactory-fixture.json"
    if name in files:
        raise ValueError("The fixture route is already in use.")
    data = json.dumps(dict(records=PACKS[pack], flags={k: k in flags for k in sorted(FLAGS)})).encode()
    if len(files) >= 200 or sum(map(len, files.values())) + len(data) > 8 * 1024 * 1024:
        raise ValueError("The fixture exceeds the preview limit.")
    return {**files, name: data}
