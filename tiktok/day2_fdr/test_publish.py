import unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
import os
from publish_fdr import due_for,identity,validate_fresh,live_guard

class PublishingContract(unittest.TestCase):
    def test_dst_6pm(self):
        for date,hour in [('2026-12-08',23),('2027-07-06',22)]:
            t=datetime.fromisoformat(date+'T20:00:00+00:00')
            due=due_for(t)
            self.assertEqual(due.hour,18)
            self.assertEqual(due.astimezone(timezone.utc).hour,hour)
            self.assertEqual(identity(due),identity(due_for(t+timedelta(minutes=20))))
        with self.assertRaises(ValueError):due_for(datetime(2026,12,5,20,tzinfo=timezone.utc))
    def test_rights_and_pr_gate(self):
        with patch.dict(os.environ,{'GITHUB_REPOSITORY':'mukundacity-glitch/FPL-SHORTS-1','GITHUB_REF':'refs/heads/main','GITHUB_EVENT_NAME':'schedule','MEDIA_RIGHTS_VERIFIED':'false'}):
            with self.assertRaises(ValueError):live_guard()
            with patch.dict(os.environ,{'MEDIA_RIGHTS_VERIFIED':'true','GITHUB_EVENT_NAME':'pull_request'}):
                with self.assertRaises(ValueError):live_guard()
            with patch.dict(os.environ,{'MEDIA_RIGHTS_VERIFIED':'true'}):
                live_guard()
    def test_freshness_and_deadline(self):
        now=datetime(2026,12,8,21,tzinfo=timezone.utc)
        due=due_for(now)
        ep={k:(now-timedelta(hours=1)).isoformat() for k in ('source_as_of','source_snapshot_at','model_computed_at','model_retrieved_at')}
        ep.update(gameweek=15,weeks=list(range(15,23)),deadline=(due+timedelta(days=1)).isoformat())
        validate_fresh(ep,due,now)
        for field,value in [('deadline',due.isoformat()),('source_as_of',(due-timedelta(hours=25)).isoformat())]:
            with self.assertRaises(ValueError):validate_fresh(dict(ep,**{field:value}),due,now)
if __name__=='__main__':unittest.main()
