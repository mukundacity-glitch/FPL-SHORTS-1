import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import build

class TimelineTests(unittest.TestCase):
    def snapshot(self):
        return {'period':{'gameweek':1,'fixture_count':1},'bootstrap':{'teams':[{'id':1,'name':'Arsenal'},{'id':2,'name':'Chelsea'}]},'fixtures':[{'id':1,'event':1,'team_h':1,'team_a':2,'team_h_score':1,'team_a_score':0,'kickoff_time':'2026-08-22T15:00:00Z'}]}
    def feed(self,score=1,goals=True):
        return {'events':[{'id':'a','date':'2026-08-22T15:00Z','competitions':[{'status':{'type':{'completed':True}},'competitors':[{'id':'1','homeAway':'home','score':str(score),'team':{'displayName':'Arsenal'}},{'id':'2','homeAway':'away','score':'0','team':{'displayName':'Chelsea'}}],'details':[{'scoringPlay':True,'scoreValue':1,'clock':{'displayValue':"45'+2'"},'team':{'id':'1'}}] if goals else []}]}]}
    def run_feed(self,feed):
        with tempfile.TemporaryDirectory() as d:
            Path(d,'espn-20260822.json').write_text(json.dumps(feed));return build.states(self.snapshot(),d)
    def test_stoppage_excluded_and_opposite_sides(self):
        rows,receipts=self.run_feed(self.feed());self.assertEqual(len(receipts),1);self.assertEqual(rows['Arsenal']['winning'],50);self.assertEqual(rows['Chelsea']['losing'],50)
    def test_score_mismatch_blocks(self):
        with self.assertRaises(ValueError):self.run_feed(self.feed(score=2))
    def test_missing_goal_blocks(self):
        with self.assertRaises(ValueError):self.run_feed(self.feed(goals=False))
    def test_missing_fixture_blocks(self):
        with self.assertRaises(KeyError):self.run_feed({'events':[]})
    def test_stale_previous_chart_is_never_read(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d,'1.png').write_bytes(b'old GW12 chart')
            with patch('build.requests.get',side_effect=RuntimeError('401 Unauthorized')):
                with self.assertRaises(RuntimeError):build.states(self.snapshot(),d)
    def test_nonchronological_goal_blocks(self):
        with self.assertRaises(ValueError):build.core._timeline_from_verified_goals([{'minute':70,'side':'h'},{'minute':20,'side':'a'}],(1,1))
if __name__=='__main__':unittest.main()
