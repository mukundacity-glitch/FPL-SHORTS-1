import copy,gzip,hashlib,json,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
import build,copied_math
ROOT=Path(__file__).resolve().parent
class ReportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owned=json.load(gzip.open(ROOT/'sources/owned_archive.json.gz','rt'))
        cls.tech=json.load(gzip.open(ROOT/'sources/technical_archive.json.gz','rt'))
    def setUp(self):
        # Archived regression evidence is tested at its original capture clock.
        # Live production still uses the real UTC clock and freshness limits.
        stamps=[self.owned['source_snapshot_at'],self.tech['generated_at'],
                self.owned['model']['computedAt'],self.owned['model']['retrievedAt']]
        captured=max(datetime.fromisoformat(s.replace('Z','+00:00')) for s in stamps)
        clock=patch.object(build,'datetime',wraps=datetime)
        mock_clock=clock.start();mock_clock.now.return_value=captured
        self.addCleanup(clock.stop)
    def test_vendor_exact(self):
        for name,digest in copied_math.manifest['files'].items():self.assertEqual(hashlib.sha256((ROOT/'vendor'/name).read_bytes()).hexdigest(),digest)
    def test_source_math_axis_leaders_and_combined_order(self):
        snap=type('Snapshot',(),{'name':lambda _,p:p['name'],'photo_code':lambda _,p:p['id'],'teams':{1:{'name':'Club'}}})()
        people=[({'id':i,'name':n,'team':1,'element_type':3},{'minutes':900,'a':a,'b':b}) for i,n,a,b in [(1,'Axis X',90,10),(2,'Axis Y',10,90),(3,'Balanced',70,70),(4,'Low',20,20),(5,'Other',30,40)]]
        rows,featured=copied_math.profile_rows(people,snap,('A',('a',)),('B',('b',)),(3,),450,False)
        self.assertEqual([r['name'] for r in featured],['Axis X','Axis Y','Balanced','Other','Low'])
    def test_round_coverage_failure(self):
        t=copy.deepcopy(self.tech);t['fixture_count']-=1
        with self.assertRaisesRegex(ValueError,'coverage'):build.build(self.owned,t)
    def test_current_round_never_older_substitute(self):
        t=copy.deepcopy(self.tech);t['through']-=1
        with self.assertRaisesRegex(ValueError,'round mismatch'):build.build(self.owned,t)
    def test_missing_won_is_not_total_or_zero(self):
        e=build.build(self.owned,self.tech)
        if any('tackles_won' not in r for rows in self.tech['batches'].values() for r in rows if float(r.get('minutes_played') or 0)>0):
            self.assertFalse(e['publish_ready']);self.assertEqual(len(e['slides']),3)
    def test_first_three_reports_and_identity(self):
        e=build.build(self.owned,self.tech);self.assertEqual(e['gameweek']+1,e['next_gameweek'])
        self.assertEqual(e['fixture_count'],sum(bool(f.get('event') and f['event']<=e['gameweek']) for f in self.owned['fixtures']))
        for chapter in e['slides'][:3]:
            self.assertEqual(len(chapter['featured']),5)
            for row in chapter['featured']:self.assertEqual(e['players'][str(row['player_id'])]['code'],row['photo'])
if __name__=='__main__':unittest.main()
