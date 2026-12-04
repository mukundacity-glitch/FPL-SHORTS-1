"""Source-contract tests use invented fixtures; no production player/GW is pinned."""
import unittest
from datetime import datetime, timezone, timedelta

from build_episode import build, select_gameweeks
from render import validate


class EpisodeTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime.now(timezone.utc)
        stamp=self.now.isoformat()
        deadline=(self.now+timedelta(days=2)).isoformat()
        teams=[{'id':1,'code':100,'name':'Test Club A','short_name':'AAA'},
               {'id':2,'code':200,'name':'Test Club B','short_name':'BBB'}]
        players=[]
        for i,position in enumerate([3,3,2,1,4],1):
            players.append({'id':i,'code':1000+i,'team':1,'web_name':f'Player {i}',
                            'first_name':'Test','second_name':f'Person {i}',
                            'element_type':position,'status':'a','chance_of_playing_next_round':100})
        events=[{'id':20,'deadline_time':(self.now-timedelta(days=7)).isoformat(),'finished':True,'data_checked':True},
                {'id':21,'deadline_time':deadline,'finished':False,'data_checked':False}]
        self.snapshot={'retrieved_at':stamp,'bootstrap':{'elements':players,'teams':teams,'events':events},
                       'fixtures':[{'id':80,'event':20,'finished':True,'team_h':1,'team_a':2},
                                   {'id':81,'event':21,'finished':False,'team_h':1,'team_a':2}]}
        stats={'minutes':90,'total_points':10,'goals_scored':1,'assists':0,'bonus':3,
               'clean_sheets':1,'saves':5,'expected_goal_involvements':'0.80'}
        self.live={'elements':[{'id':p['id'],'stats':dict(stats,total_points=20-p['id'])} for p in players]}
        self.model={'computedAt':stamp,'retrievedAt':stamp,'targetGw':21,'deadlineAt':deadline,
                    'modelVersion':'test-model','calibration':'unverified','season':'test-season',
                    'snapshot':{'players':[{'id':p['id'],'teamId':p['team'],'code':p['code']} for p in players]},
                    'predictions':[{'playerId':p['id'],'gameweeks':[{'gw':21,'points':10-p['id'],
                                    'expectedMinutes':80}]} for p in players]}
        self.receipt={'commit':'test-commit'}

    def episode(self):
        return build(self.snapshot,self.live,self.model,self.receipt,self.now,'test-run')

    def test_dynamic_source_fields_and_duration(self):
        episode,evidence=self.episode()
        validate(episode,evidence)
        self.assertEqual((episode['gameweek'],episode['next_gameweek']),(20,21))
        self.assertEqual(sum(s['seconds'] for s in episode['slides']),90)
        self.assertEqual(episode['slides'][1]['cards'][0]['metric'],'19')
        self.assertFalse(episode['publish_enabled'])

    def test_changed_returns_change_selected_player(self):
        self.live['elements'][1]['stats']['total_points']=50
        episode,_=self.episode()
        self.assertEqual(episode['slides'][1]['cards'][0]['id'],2)
        self.assertEqual(episode['slides'][1]['cards'][0]['metric'],'50')

    def test_rollover_selects_new_completed_gameweek_and_deadline(self):
        b=self.snapshot['bootstrap'];f=self.snapshot['fixtures']
        b['events'][1].update(finished=True,data_checked=True,deadline_time=(self.now-timedelta(days=1)).isoformat())
        f[1]['finished']=True
        b['events'].append({'id':22,'deadline_time':(self.now+timedelta(days=4)).isoformat(),
                            'finished':False,'data_checked':False})
        review,next_event=select_gameweeks(b,f,self.now)
        self.assertEqual((review['id'],next_event['id']),(21,22))

    def test_unfinished_review_does_not_roll_forward(self):
        self.snapshot['bootstrap']['events'][0]['data_checked']=False
        with self.assertRaises(ValueError):self.episode()

    def test_stale_forecast_rejected(self):
        self.model['computedAt']=(self.now-timedelta(hours=25)).isoformat()
        with self.assertRaises(ValueError):self.episode()

    def test_wrong_forecast_gameweek_rejected(self):
        self.model['targetGw']=99
        with self.assertRaises(ValueError):self.episode()

    def test_injury_status_excludes_forecast_leader(self):
        self.snapshot['bootstrap']['elements'][0]['status']='i'
        episode,_=self.episode()
        self.assertEqual(episode['slides'][5]['cards'][0]['id'],2)

    def test_mismatched_forecast_club_rejected(self):
        self.model['snapshot']['players'][0]['teamId']=2
        with self.assertRaises(ValueError):self.episode()


if __name__=='__main__':unittest.main()
