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

if __name__=="__main__":
    unittest.main()
