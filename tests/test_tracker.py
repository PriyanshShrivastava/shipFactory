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

    def test_default_label_queue_claim_heartbeat_and_human_gate(self):
        client = tracker.GitHub("org/project")

        def issue(number, **fields):
            return {"number": number, "assignees": [], "labels": [{"name": "ready"}], **fields}

        pages = [[issue(1, pull_request={}), issue(2, assignees=[{}]),
                  issue(3, labels=[{"name": "ready"}, {"name": "Blocked"}])], [issue(4), issue(5)]]
        with TemporaryDirectory() as tmp, closing(tracker.database(Path(tmp) / "db")) as db, patch.object(
            client, "get", return_value=pages
        ) as api:
            lease = tracker.claim(client, db, 60, 0)
            self.assertEqual(lease["issue"], 4)
            api.assert_called_once_with("issues?state=open&labels=ready&sort=created&direction=asc&per_page=100",
                                        "--paginate", "--slurp")
            with db:
                tracker.renew(db, client.repo, 4, lease["lease"], 50, 60)
            self.assertEqual(tracker.claim(client, db, 60, 61)["issue"], 5)
            state = dict(github=client.repo, issue=4, id="b"*12, status="waiting", task="private task")
            api.return_value = [[]]
            with patch.object(tracker.subprocess, "run") as run:
                run.return_value.returncode = 0
                run.return_value.stdout = "owner"
                tracker.sync(client, db, state, lease["lease"], 70, 60)
            api.assert_called_with("issues/4/comments", "-X", "POST", "-f",
                                   "body=<!-- shipfactory-status bbbbbbbbbbbb -->\n"
                                   "**ShipFactory** · Waiting for a human decision")

    def test_project_queue_filters_other_repos_and_pages(self):
        client = tracker.GitHub("org/project", "org/3")

        def row(number, date="2026-12-23", repo="org/project", status="Ready", archived=False,
                state="OPEN", labels=()):
            return {"isArchived": archived, "status": {"name": status}, "content": {
                "number": number, "createdAt": date, "state": state,
                "repository": {"nameWithOwner": repo}, "assignees": {"totalCount": 0},
                "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": name} for name in labels]},
            }}

        pages = [{"data": {"node": {"items": {"nodes": entries}}}} for entries in (
            [row(5), row(6, repo="org/other"), row(7, status="Done")],
            [row(2, "2026-12-22"), row(8, labels=["blocked"]), row(9, archived=True),
             row(10, state="CLOSED"), {"isArchived": False, "status": {"name": "Ready"}, "content": {}}],
        )]
        with patch.object(client, "read_json", side_effect=[{"id": "project-node"}, pages]) as read:
            self.assertEqual(client.ready(), [2, 5])
        self.assertIn("--paginate", read.call_args.args[0])

    def test_expired_receipt_and_completed_run_do_not_replay(self):
        from unittest.mock import Mock
        queue = FakeTracker()
        queue.sync = Mock()
        state = dict(github="Org/Project", issue=24, id="b"*12, status="complete")
        with TemporaryDirectory() as tmp, closing(tracker.database(Path(tmp) / "db")) as db:
            old = tracker.claim(queue, db, 60, 0)["lease"]
            new = tracker.claim(queue, db, 60, 61)["lease"]
            self.assertTrue(new.startswith("local-"))
            with self.assertRaises(ValueError):
                tracker.sync(queue, db, state, old, 62, 60)
            queue.sync.assert_not_called()
            tracker.sync(queue, db, state, new, 62, 60)
            tracker.sync(queue, db, state, new, 63, 60)
            queue.sync.assert_called_once_with(24, state["id"], "complete")
            self.assertIsNone(tracker.claim(queue, db, 60, 250))

    def test_alias_and_remote_failure_are_safe(self):
        from unittest.mock import Mock
        queue = FakeTracker()
        queue.sync = Mock(side_effect=[ValueError("offline"), None])
        with TemporaryDirectory() as tmp, closing(tracker.database(Path(tmp) / "db")) as db:
            lease = tracker.claim(queue, db, 60, 0)["lease"]
            queue.repo = "ORG/project"
            self.assertIsNone(tracker.claim(queue, db, 60, 1))
            state = dict(github="org/project", issue=24, id="c"*12, status="complete")
            with self.assertRaises(ValueError):
                tracker.sync(queue, db, state, lease, 2, 60)
            tracker.sync(queue, db, state, lease, 3, 60)
            self.assertEqual(queue.sync.call_count, 2)
