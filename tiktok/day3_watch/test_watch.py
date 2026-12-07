import unittest
from datetime import datetime,timezone,timedelta
from build import select
from produce import allocate,MAX
from publish_watch import due_for,identity,validate_fresh

class EvidenceStub:
    def qualified(self,limit,position=None):
        players=[{'id':p*10+i,'element_type':p} for p in (2,3,4) for i in range(5)]
        return [p for p in players if position is None or p['element_type']==position]
    def rank(self,p):return p['id']

class WatchTests(unittest.TestCase):
    def test_original_shortlist_order(self):
        groups=select(None,EvidenceStub())
        self.assertEqual([[p['id'] for p in players] for _,players in groups],[[24,23,22,21],[34,33,32,31],[44,43,42]])
    def test_duration_guard(self):
        self.assertLessEqual(sum(allocate([12]*11)),MAX)
        with self.assertRaises(ValueError):allocate([20]*11)
    def test_wednesday_dst(self):
        for dt,hour in [(datetime(2026,12,9,7,tzinfo=timezone.utc),11),(datetime(2027,7,7,7,tzinfo=timezone.utc),10)]:
            due=due_for(dt)
            self.assertEqual(due.astimezone(timezone.utc).hour,hour)
            self.assertEqual(due.hour,6)
            self.assertEqual(identity(due),identity(due_for(dt+timedelta(hours=1))))
        with self.assertRaises(ValueError):due_for(datetime(2026,12,6,12,tzinfo=timezone.utc))
    def test_stale_data_and_deadline(self):
        now=datetime(2026,12,9,7,tzinfo=timezone.utc);due=due_for(now)
        ep={'source_as_of':now.isoformat(),'deadline':(now+timedelta(days=1)).isoformat()}
        validate_fresh(ep,due,now)
        with self.assertRaises(ValueError):validate_fresh({**ep,'deadline':now.isoformat()},due,now)
        with self.assertRaises(ValueError):validate_fresh({**ep,'source_as_of':(now-timedelta(days=1)).isoformat()},due,now)
