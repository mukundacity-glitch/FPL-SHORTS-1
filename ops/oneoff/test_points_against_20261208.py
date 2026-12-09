import unittest
from datetime import timedelta
from unittest.mock import Mock, patch
import points_against_20261208 as sample


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.state = Mock()
        self.state.read.return_value = None
        self.buffer = Mock()
        self.buffer.posts.return_value = []
        self.due = sample.choose_due(sample.START + timedelta(minutes=10))

    def test_only_original_edition_and_both_channels(self):
        self.assertEqual(sample.ORIGINAL.date().isoformat(), "2026-12-08")
        self.assertEqual(sample.PLATFORMS, ("tiktok", "facebook"))
        self.assertEqual(sample.KEY, sample.edition(sample.ORIGINAL))
        with patch.object(sample, "verify_connections") as identity:
            sample.preflight(self.state, self.buffer)
            self.assertEqual(identity.call_count, 2)
        self.state.write.assert_not_called()

    def test_claim_prevents_replay(self):
        self.state.read.return_value = {"edition": sample.KEY}
        with self.assertRaisesRegex(ValueError, "already claimed"):
            sample.preflight(self.state, self.buffer)
        self.buffer.posts.assert_not_called()

    def test_existing_original_slot_blocks(self):
        self.buffer.posts.return_value = [{"dueAt": sample.ORIGINAL.isoformat(), "text": "other"}]
        with patch.object(sample, "verify_connections"), self.assertRaisesRegex(ValueError, "occupied"):
            sample.preflight(self.state, self.buffer)

    def test_existing_edition_at_another_time_blocks(self):
        self.buffer.posts.return_value = [{"dueAt": self.due.isoformat(), "text": "Edition: "+sample.KEY[:24]}]
        with patch.object(sample, "verify_connections"), self.assertRaisesRegex(ValueError, "occupied"):
            sample.preflight(self.state, self.buffer)

    def test_window_never_backdates_or_crosses_midnight(self):
        self.assertGreater(self.due, sample.START + timedelta(minutes=10))
        with self.assertRaises(ValueError):
            sample.choose_due(sample.END - timedelta(minutes=1))
        with self.assertRaises(ValueError):
            sample.choose_due(sample.START - timedelta(minutes=1))

    def test_publication_proof_rejects_queue_notification_missing_link_or_wrong_channel(self):
        platform = "tiktok"
        row = {"id": "p", "channelId": sample.CHANNELS[platform], "dueAt": self.due.isoformat(),
               "sentAt": self.due.isoformat(), "status": "sent", "schedulingType": "automatic",
               "text": "Edition: "+sample.KEY[:24], "externalLink": "https://www.tiktok.com/@fpl_vortex/video/1"}
        self.state.read.side_effect = lambda key: (
            {"edition": sample.KEY, "due": self.due.isoformat()} if key.endswith("-intent")
            else {"id": "p"} if key.endswith("-result") else None)
        self.buffer.posts.return_value = [row]
        self.assertEqual(sample.confirm_platform(self.buffer, self.state, platform, self.due)["id"], "p")
        for field, bad in (("status", "scheduled"), ("schedulingType", "notification"),
                           ("externalLink", None), ("channelId", "wrong"),
                           ("sentAt", (self.due + timedelta(minutes=26)).isoformat())):
            with self.subTest(field=field):
                old = row[field]
                row[field] = bad
                self.assertIsNone(sample.confirm_platform(self.buffer, self.state, platform, self.due))
                row[field] = old
        self.buffer.posts.return_value = [row, dict(row)]
        self.assertIsNone(sample.confirm_platform(self.buffer, self.state, platform, self.due))

    def test_pr_never_authorizes_live(self):
        with patch.dict(sample.os.environ, {"GITHUB_REPOSITORY": sample.REPO,
              "GITHUB_REF":"refs/heads/main", "GITHUB_EVENT_NAME":"pull_request"}):
            with self.assertRaisesRegex(ValueError, "approved main push"):
                sample.guard()


if __name__ == "__main__":
    unittest.main()
