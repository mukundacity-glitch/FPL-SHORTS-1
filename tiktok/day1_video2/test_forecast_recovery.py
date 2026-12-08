import gzip, json, unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch
import build
from build_episode import fetch_model
from forecast_validation import validate_model

class ForecastTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026,12,8,12,tzinfo=timezone.utc)
        self.deadline = (self.now+timedelta(days=1)).isoformat()
        self.model = dict(targetGw=15,deadlineAt=self.deadline,season='2026/27',
                          retrievedAt=self.now.isoformat(),computedAt=self.now.isoformat())
        self.data = dict(bootstrap={'events':[{'id':15,'deadline_time':self.deadline}]},
                         next_gameweek=15,model=self.model,model_receipt={'repository':'canonical'})
    def test_field_specific_rejections(self):
        for key, value in [('targetGw',14),('deadlineAt',self.now.isoformat()),('season','2025/26'),
                           ('computedAt',(self.now-timedelta(hours=25)).isoformat()),
                           ('retrievedAt',(self.now+timedelta(seconds=1)).isoformat()),
                           ('computedAt','2026-12-08T09:00:00')]:
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,key):
                validate_model({**self.model,key:value},self.now,15,self.deadline,'2026/27')
    def test_fresh_embedded_stays_offline(self):
        with patch('build.fetch_model', side_effect=AssertionError):
            self.assertEqual(build.current_forecast(self.data,self.now),(self.model,self.data['model_receipt']))
    def test_stale_reacquires_same_gameweek_and_deadline(self):
        with patch('build.fetch_model',return_value=(self.model,{'sha256':'example'})) as fetch:
            result=build.current_forecast({**self.data,'model':{**self.model,'retrievedAt':None}},self.now)
            self.assertEqual(result[1],{'sha256':'example'})
            self.assertEqual(fetch.call_args.args[:2],(15,self.now))
            self.assertEqual(fetch.call_args.kwargs,dict(deadline=self.deadline,season='2026/27'))
    def test_fresh_source_unavailable_blocks(self):
        with patch('build.fetch_model',side_effect=ValueError('No matching fresh Vortex forecast')):
            with self.assertRaisesRegex(ValueError,'No matching fresh'):
                build.current_forecast({**self.data,'model':{}},self.now)
    def test_invalid_newest_file_does_not_hide_valid_forecast(self):
        session=Mock()
        prefix='data/forecast-archive/2026-27/gw15/'
        commit=Mock();commit.json.return_value={'sha':'123'}
        tree=Mock();tree.json.return_value={'tree':[{'path':prefix+n+'.json.gz'} for n in ('a','b')]}
        invalid=Mock(content=gzip.compress(json.dumps({**self.model,'deadlineAt':self.now.isoformat()}).encode()))
        valid=Mock(content=gzip.compress(json.dumps(self.model).encode()))
        session.get.side_effect=[commit,tree,invalid,valid]
        model,receipt=fetch_model(15,self.now,session,deadline=self.deadline,season='2026/27')
        self.assertEqual(model,self.model)
        self.assertEqual(receipt['path'],prefix+'a.json.gz')
