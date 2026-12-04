import copy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image
import test_build_episode
from player_episode import build,select_basis
from player_data import season_totals,sample_eo,enrich
from player_cards import metrics
from social_copy import create_social_copy
from render import template,frame,ROOT,validate


class PlayerCardTests(unittest.TestCase):
    def setUp(self):
        fixture=test_build_episode.EpisodeTests();fixture.setUp()
        self.fixture=fixture
        for p in fixture.snapshot['bootstrap']['elements']:
            p.update(now_cost=65,selected_by_percent=str(p['id']*10))
        self.episode,self.facts=build(fixture.snapshot,fixture.live,fixture.model,fixture.receipt,fixture.now,'test-run')
        history=[dict(round=1,total_points=2,minutes=90,starts=1),dict(round=20,total_points=7,minutes=90,starts=1),
                 dict(round=21,total_points=999,minutes=999)]
        histories={key:{'history':copy.deepcopy(history)} for key in self.episode['players']}
        cohort={'percent':{key:120 for key in histories},'label':'EO top 50 sample','sample_size':50,
                'rank_range':[1,50],'exact_global':False,'gameweek':20}
        enrich(self.episode,fixture.snapshot['bootstrap'],fixture.snapshot['fixtures'],histories,cohort)

    def test_immediately_previous_round_even_when_unfinished(self):
        f=self.fixture
        f.snapshot['bootstrap']['events'][0].update(finished=False,data_checked=False)
        previous,next_event,confirmed=select_basis(f.snapshot['bootstrap'],f.snapshot['fixtures'],f.now)
        self.assertEqual((previous['id'],next_event['id'],confirmed),(20,21,False))
        f.snapshot['bootstrap']['events'].insert(0,{'id':19,'deadline_time':'2000-01-01T00:00:00Z','finished':True,'data_checked':True})
        self.assertEqual(select_basis(f.snapshot['bootstrap'],f.snapshot['fixtures'],f.now)[0]['id'],20)

    def test_history_excludes_next_gameweek_and_future_data(self):
        for p in self.episode['players'].values():
            self.assertEqual(p['season_stats']['total_points'],9)
            self.assertEqual(p['season_stats']['minutes'],180)
            self.assertEqual(p['season_stats']['through_gameweek'],20)

    def test_position_metrics_are_distinct(self):
        by_position={p['position_id']:p for p in self.episode['players'].values()}
        keeper={k for k,v in metrics(by_position[1],self.episode)}
        defender={k for k,v in metrics(by_position[2],self.episode)}
        midfielder={k for k,v in metrics(by_position[3],self.episode)}
        self.assertIn('Saves',keeper);self.assertIn('xGC',keeper)
        self.assertIn('DefCon',defender);self.assertIn('Clean sheets',defender)
        self.assertIn('xGI',midfielder);self.assertNotIn('Saves',midfielder)
        self.assertEqual(len(metrics(by_position[1],self.episode)),12)

    def test_native_4k_frame_and_locked_branding(self):
        base,original=template('PLAYER INTELLIGENCE',ROOT/'assets/master.png')
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'layout-fixture.png';Image.new('RGBA',(100,100),(80,100,160,255)).save(path)
            media={}
            for key,p in self.episode['players'].items():
                fixtures=copy.deepcopy(p['fixtures'])
                for f in fixtures:
                    for o in f['opponents']:o['crest']=str(path)
                media[key]={'photo':str(path),'crest':str(path),'fixtures':fixtures}
            im=frame(self.episode,self.episode['slides'][0],0,media,base,original,'Large readable data')
            self.assertEqual(im.size,(2160,3840))
            scaled=original.resize(im.size,Image.Resampling.LANCZOS)
            for b in [(0,0,800,340),(1608,0,2160,340),(0,3560,2160,3840)]:
                self.assertEqual(im.crop(b).tobytes(),scaled.crop(b).tobytes())

    def test_sample_eo_uses_captain_and_bench_multipliers(self):
        rows=[{'rank':i,'entry':i} for i in range(1,21)]
        picks=[{'element':i,'multiplier':2 if i==1 else 1 if i<=11 else 0} for i in range(1,16)]
        def get(url):
            return {'league':{'name':'Overall'},'standings':{'results':rows}} if 'standings' in url else {'picks':picks}
        with patch('player_data.get_json',side_effect=get):cohort=sample_eo(20)
        self.assertEqual(cohort['percent']['1'],200)
        self.assertEqual(cohort['percent']['2'],100)
        self.assertEqual(cohort['percent']['15'],0)
        self.assertFalse(cohort['exact_global'])

    def test_published_card_changes_are_part_of_content_identity(self):
        baseline=create_social_copy(self.episode)['content_sha256']
        for field in ('price','ownership','eo'):
            changed=copy.deepcopy(self.episode);key=next(iter(changed['players']))
            changed['players'][key][field]+=1
            self.assertNotEqual(create_social_copy(changed)['content_sha256'],baseline)


if __name__=='__main__':unittest.main()
