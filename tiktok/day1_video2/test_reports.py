import copy,gzip,json,tempfile,unittest
from pathlib import Path
from datetime import datetime,timedelta
from unittest.mock import patch
import archive_reader,build

class OwnedArchiveTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  with gzip.open(Path(__file__).parent/'sources/owned_archive.json.gz','rt') as source: cls.data=json.load(source)
  cls.at=max(datetime.fromisoformat(cls.data[k].replace('Z','+00:00')) for k in ('generated_at','source_snapshot_at'))
  archive_reader.validate(cls.data,now=cls.at)
 def check(self,data):return archive_reader.validate(data,now=self.at)
 def test_all_fixtures_are_complete(self):self.assertEqual(len(self.check(self.data)['timelines']),self.data['period']['fixture_count'])
 def test_missing_goal_blocks(self):
  data=copy.deepcopy(self.data);row=next(r for r in data['timelines'] if r['goals']);row['goals'].pop()
  with self.assertRaises(ValueError):self.check(data)
 def test_missing_gameweek_blocks(self):
  data=copy.deepcopy(self.data);data['live'].pop(str(data['through_gameweek']))
  with self.assertRaises(ValueError):self.check(data)
 def test_duplicate_fixture_blocks(self):
  data=copy.deepcopy(self.data);data['timelines'].append(data['timelines'][0])
  with self.assertRaises(ValueError):self.check(data)
 def test_old_archive_blocks(self):
  with self.assertRaises(ValueError):archive_reader.validate(self.data,now=self.at+timedelta(hours=25))
 def test_build_uses_no_network(self):
  data=self.data;snapshot={'bootstrap':data['bootstrap'],'fixtures':data['fixtures'],'retrieved_at':data['source_snapshot_at']}
  with tempfile.TemporaryDirectory() as directory,patch('requests.get',side_effect=AssertionError('Consumer contacted a provider')),patch('build.datetime') as clock:
   clock.now.return_value=self.at;e=build.build(snapshot,data['model'],data['model_receipt'],directory,owned_archive=data)
  self.assertEqual(len(e['slides']),3);self.assertTrue(all(len(c['cards'])==5 for c in e['slides']));self.assertEqual(e['timeline_count'],len(data['timelines']))
if __name__=='__main__':unittest.main()
