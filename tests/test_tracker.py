from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factory import tracker


class FakeTracker:
    repo = "org/project"

    def ready(self):
        return [24]

    def sync(self, *args):
        self.latest = args


class TrackerTests(unittest.TestCase):
    def test_two_workers_cannot_both_claim_and_expiry_allows_retry(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "leases"

            def claim(now):
                with closing(tracker.database(path)) as db:
                    return tracker.claim(FakeTracker(), db, 60, now)

            with ThreadPoolExecutor(max_workers=2) as pool:
                winners = [result for result in pool.map(claim, [0, 0]) if result]
            self.assertEqual(len(winners), 1)
            self.assertIsNone(claim(59))
            self.assertNotEqual(claim(60)["lease"], winners[0]["lease"])

    def test_sync_only_passes_allowlisted_status_and_rejects_other_runs(self):
        state = {"github": "org/project", "id": "a" * 12, "issue": 24, "status": "waiting",
                 "task": "user private content", "artifacts": {"hidden": "private output"}}
        fake = FakeTracker()
        with TemporaryDirectory() as tmp, closing(tracker.database(Path(tmp) / "leases")) as db:
            lease = tracker.claim(fake, db, 60, 0)["lease"]
            tracker.sync(fake, db, state, lease, 5, 60)
            self.assertEqual(fake.latest, (24, "a" * 12, "waiting"))
            with self.assertRaisesRegex(ValueError, "another run"):
                tracker.sync(fake, db, dict(state, id="b" * 12), lease, 5, 60)
            with self.assertRaisesRegex(ValueError, "expired"):
                tracker.sync(fake, db, state, lease, 65, 60)

    def test_noop_status_does_not_write(self):
        client = tracker.GitHub("org/project")
        body = "<!-- shipfactory-status aaaaaaaaaaaa -->\n**ShipFactory** · Waiting for a human decision"
        comment = {"id": 1, "user": {"login": "owner"}, "body": body}
        with patch.object(tracker.subprocess, "run") as run, patch.object(
            client, "get", return_value=[[comment]]
        ) as get:
            run.return_value.returncode = 0
            run.return_value.stdout = "owner\n"
            client.sync(24, "a" * 12, "waiting")
            get.assert_called_once()
            client.sync(24, "a" * 12, "cancelled")
            self.assertEqual(get.call_args.args[:3], ("issues/comments/1", "-X", "PATCH"))
