import unittest
from datetime import datetime,timedelta,timezone
from original_fixture_guide import build as original_build,FplSnapshot
from data import build
from publish import slot,edition,freshness
from produce import COUNT,SECONDS

class FixtureGuideTests(unittest.TestCase):
    def source(self):
        now=datetime(2026,12,6,20,tzinfo=timezone.utc)
        clubs={i:{"id":i,"code":100+i,"name":f"Club {i}","short_name":f"C{i}"} for i in range(1,21)}
        events=[{"id":g,"deadline_time":(now+timedelta(days=g-14)).isoformat(),"finished":False} for g in range(15,21)]
        fixtures=[]
        for g in range(15,21):
            for i in range(1,21,2):
                fixtures.append({"id":100*g+i,"event":g,"team_h":i,"team_a":i+1,"finished":False,
                                 "kickoff_time":(now+timedelta(days=g-14,hours=2)).isoformat(),
                                 "team_h_difficulty":1+(i-1)//4,"team_a_difficulty":1+i//4})
        players=[]
        for i in range(1,21):
            for n,form in [(0,3),(1,7)]:
                players.append({"id":i*10+n,"code":i*100+n,"team":i,"status":"a","web_name":f"P{i}-{n}",
                                "minutes":500,"element_type":3,"form":str(form),"total_points":60,
                                "now_cost":60,"selected_by_percent":"4.5","expected_goals":"2.1","expected_assists":"3.2"})
        return FplSnapshot(players,clubs,events,fixtures,now)
    def test_original_ranks_and_cards(self):
        s=self.source();o=original_build(s);ep=build(s)
        self.assertEqual(len(o.cards),6)
        self.assertEqual([p["club"] for p in ep["players"]],[c.headline for c in o.cards])
        self.assertEqual([p["verdict"] for p in ep["players"]],["TARGET"]*3+["CAUTION"]*3)
        self.assertEqual([p["club"] for p in ep["players"]],["Club 1","Club 2","Club 3","Club 20","Club 19","Club 18"])
        self.assertTrue(all(p["form"]==7 and len(p["fixtures"])==6 for p in ep["players"]))
        self.assertEqual(ep["gameweek"],15)
    def test_wednesday_dst(self):
        for now,hour in [(datetime(2026,12,9,21,tzinfo=timezone.utc),0),(datetime(2027,7,7,20,tzinfo=timezone.utc),23)]:
            due=slot(now)
            self.assertEqual(due.hour,19)
            self.assertEqual(due.astimezone(timezone.utc).hour,hour)
            self.assertEqual(edition(due),edition(slot(now+timedelta(minutes=10))))
        with self.assertRaises(ValueError):slot(datetime(2026,12,6,21,tzinfo=timezone.utc))
    def test_freshness(self):
        now=datetime(2026,12,9,21,tzinfo=timezone.utc);due=slot(now)
        ep={"source_as_of":now.isoformat(),"deadline":(due+timedelta(days=1)).isoformat()}
        freshness(ep,due,now)
        with self.assertRaises(ValueError):freshness(dict(ep,deadline=due.isoformat()),due,now)
    def test_duration(self):
        self.assertEqual(COUNT*SECONDS,114)
        self.assertLessEqual(COUNT*SECONDS,120)
