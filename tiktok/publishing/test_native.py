"""Regression tests for the GitHub-native publishing boundary."""
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock
from native import Buffer, caption, require_fresh, slot_time, CHANNELS

class Contracts(unittest.TestCase):
    def test_dst_and_existing_schedule(self):
        for platform, expected in (("tiktok",7),("facebook",9),("instagram",9)):
            winter=slot_time(date(2027,1,1),platform,1)
            summer=slot_time(date(2027,7,1),platform,1)
            self.assertEqual(winter.hour,expected)
            self.assertEqual(summer.hour,expected)
            self.assertNotEqual(winter.utcoffset(),summer.utcoffset())

    def test_tuesday_transfer_schedule(self):
        for platform, hour in (("tiktok",7),("facebook",9),("instagram",9)):
            for day in (date(2026,12,8),date(2027,7,6)):
                self.assertEqual(slot_time(day,platform,4).hour,hour)
            with self.assertRaisesRegex(ValueError,"Tuesday"):
                slot_time(date(2026,12,5),platform,4)

    def test_transfer_package_and_price_freshness(self):
        from native import require_transfer_fresh, validate_transfer_package
        now=datetime(2026,12,8,9,tzinfo=timezone.utc)
        due=now+timedelta(hours=5)
        ep={k:now.isoformat() for k in ("source_snapshot_at","model_computed_at","model_retrieved_at","price_source_updated_at")}
        ep.update(gameweek=14,next_gameweek=15,deadline=(due+timedelta(days=1)).isoformat(),
                  price_update_at=(due+timedelta(hours=8)).isoformat(),
                  slides=[{"kind":kind,"id":i,"price_target":60 if kind=="hold" else None} for i,kind in enumerate(["buy"]*4+["sell"]*4+["hold"]*4,1)],
                  players={str(i):{} for i in range(1,13)})
        audit={"groups":{"buy":4,"sell":4,"hold":4},"seconds":100,"frames":3000}
        require_transfer_fresh(ep,due,now)
        validate_transfer_package(ep,audit)
        with self.assertRaisesRegex(ValueError,"deadline"):
            require_transfer_fresh(dict(ep,price_update_at=due.isoformat()),due,now)
        with self.assertRaisesRegex(ValueError,"price clock"):
            require_transfer_fresh(dict(ep,price_source_updated_at=(now-timedelta(hours=1)).isoformat()),due,now)
        with self.assertRaisesRegex(ValueError,"twelve-player"):
            validate_transfer_package(dict(ep,slides=ep["slides"][:-1]),audit)
        with self.assertRaisesRegex(ValueError,"price target"):
            validate_transfer_package(dict(ep,slides=ep["slides"][:-1]+[dict(ep["slides"][-1],price_target=80)]),audit)
        self.assertIn("Edition: ",caption({"title":"Transfer Watch","text":"Price target progress is not probability. #FPL"},"tiktok",4,"a"*64))

    def test_stale_at_publication_not_generation(self):
        now=datetime(2027,1,1,10,tzinfo=timezone.utc)
        episode={k:(now-timedelta(hours=23)).isoformat() for k in ("source_snapshot_at","model_computed_at","model_retrieved_at")}
        episode.update(gameweek=14,next_gameweek=15)
        require_fresh(episode,now,now)
        with self.assertRaisesRegex(ValueError,"Stale"):
            require_fresh(episode,now+timedelta(hours=2),now)

    def test_blocked_evening(self):
        now=datetime.now(timezone.utc)
        ep={k:now.isoformat() for k in ("source_snapshot_at","model_computed_at","model_retrieved_at")}
        ep.update(gameweek=14,next_gameweek=15,publish_ready=False)
        with self.assertRaisesRegex(ValueError,"incomplete"):
            require_fresh(ep,now,now)

    def test_caption_keeps_caveats_and_limits_tags(self):
        social={"title":"GW15","text":"Forecasts are estimates. #FPL #FPL #GW15 #FantasyPremierLeague #One #Two #Three"}
        for platform in CHANNELS:
            result=caption(social,platform,1,"a"*64)
            self.assertIn("Forecasts are estimates",result)
            self.assertEqual(result.count("#"),5)
            self.assertIn("Edition: "+"a"*24,result)

    def test_existing_slot_blocks_duplicate(self):
        b=Buffer("fake")
        due=datetime(2027,1,1,12,tzinfo=timezone.utc)
        prior={"id":"old","dueAt":due.isoformat(),"text":"Existing independent post"}
        b.posts=Mock(return_value=iter([prior]))
        b.gql=Mock(side_effect=AssertionError("Must not call mutation"))
        self.assertEqual(b.schedule("tiktok",due,"a"*64,"caption",{"id":"asset"}),prior)
        b.gql.assert_not_called()

    def test_semantic_duplicate_across_days(self):
        b=Buffer("fake")
        due=datetime(2027,1,1,12,tzinfo=timezone.utc)
        prior={"id":"old","dueAt":(due-timedelta(days=1)).isoformat(),"text":"Edition: "+"a"*24}
        b.posts=Mock(return_value=iter([prior]))
        self.assertEqual(b.existing("facebook",due,"a"*64),prior)


    def test_preflight_refuses_wrong_buffer_destination(self):
        from unittest.mock import patch
        from run import verify_connections
        with patch("run.Buffer") as cls, patch("run.Instagram") as ig:
            b = cls.return_value
            b.gql.side_effect = [
                {"account": {"organizations": [{"id": "6b10c7324e7d59d54ca59304"}]}},
                {"channel": {"id": CHANNELS["tiktok"], "name": "other_account",
                             "service": "tiktok", "isDisconnected": False,
                             "isLocked": False, "isQueuePaused": False}},
            ]
            with self.assertRaisesRegex(ValueError, "Incorrect or unavailable"):
                verify_connections()
            b.posts.assert_not_called()
            ig.assert_not_called()

    def test_preflight_only_reads_verified_destinations(self):
        from unittest.mock import patch
        from run import verify_connections
        with patch("run.Buffer") as cls, patch("run.Instagram") as ig:
            b = cls.return_value
            def channel(platform, name):
                return {"channel": {"id": CHANNELS[platform], "name": name,
                    "service": platform, "isDisconnected": False,
                    "isLocked": False, "isQueuePaused": False}}
            b.gql.side_effect = [
                {"account": {"organizations": [{"id": "6b10c7324e7d59d54ca59304"}]}},
                channel("tiktok", "@fpl_vortex"), channel("facebook", "FPL Vortex"),
            ]
            b.posts.side_effect = lambda c: iter([])
            verify_connections()
            self.assertEqual(b.posts.call_count, 2)
            b.schedule.assert_not_called()
            b.upload.assert_not_called()
            ig.return_value.verify.assert_called_once()

if __name__=="__main__":
    unittest.main()
