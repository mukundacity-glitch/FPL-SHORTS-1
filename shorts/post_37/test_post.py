import unittest
from datetime import datetime,timedelta,timezone
from data import assess,rank_players,upcoming
from publish import slot,edition,freshness
from produce import COUNT,SECONDS

class Post37(unittest.TestCase):
    def test_gross_rank_includes_unavailable(self):
        rows=[{"id":i,"transfers_in_event":x,"status":"i" if i==2 else "a","transfers_out_event":99999} for i,x in enumerate([3,7,100,8,5,9,1],1)]
        self.assertEqual([p["id"] for p in rank_players(rows)],[3,6,4,2,5])
    def test_verdict(self):
        p={"status":"a","chance":None,"minutes":500,"form":6}
        self.assertEqual(assess(p,[{"fdr":3}])[0],"BUY")
        for q,fx in [(dict(p,status="i"),[{"fdr":2}]),(dict(p,chance=50),[{"fdr":2}]),(dict(p,form=3),[{"fdr":2}]),(p,[]),(p,[{"fdr":5}]),(p,[{"fdr":None}])]:
            self.assertEqual(assess(q,fx)[0],"HOLD")
    def test_next_unlocked(self):
        now=datetime(2026,12,6,12,tzinfo=timezone.utc)
        events=[{"id":14,"deadline_time":(now-timedelta(days=1)).isoformat(),"finished":False},{"id":15,"deadline_time":(now+timedelta(days=1)).isoformat(),"finished":False}]
        self.assertEqual(upcoming({"events":events},now)[1],15)
    def test_wednesday_time(self):
        winter=datetime(2026,12,9,15,tzinfo=timezone.utc);summer=datetime(2027,7,7,14,tzinfo=timezone.utc)
        self.assertEqual(slot(winter).astimezone(timezone.utc).hour,18)
        self.assertEqual(slot(summer).astimezone(timezone.utc).hour,17)
        self.assertEqual(edition(slot(winter)),edition(slot(winter+timedelta(minutes=20))))
        with self.assertRaises(ValueError):slot(winter-timedelta(days=3))
    def test_freshness(self):
        now=datetime(2026,12,9,15,tzinfo=timezone.utc);due=slot(now)
        ep={"source_as_of":now.isoformat(),"deadline":(due+timedelta(days=1)).isoformat()}
        freshness(ep,due,now)
        with self.assertRaises(ValueError):freshness(dict(ep,deadline=due.isoformat()),due,now)
        with self.assertRaises(ValueError):freshness(dict(ep,source_as_of=(now-timedelta(days=1)).isoformat()),due,now)
    def test_runtime(self):
        self.assertLessEqual(COUNT*SECONDS,120)
