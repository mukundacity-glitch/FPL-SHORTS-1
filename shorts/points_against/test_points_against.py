import copy
import unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image
from data import score,confirmed_gameweeks,fetch_official
from unittest.mock import Mock
from produce import scenes,allocate,board,TOTAL
from publish import slot,freshness,edition

NOW=datetime(2026,12,8,14,tzinfo=timezone.utc)

def sample():
    teams=[{'id':i,'name':f'Club {i:02}','short_name':f'C{i:02}','code':i} for i in range(1,21)]
    fixtures=[];players=[]
    for fid,h in enumerate(range(1,21,2),1):
        a=h+1;home=[];away=[]
        for club,roster in ((h,home),(a,away)):
            for j in range(11):
                pid=100*club+j;roster.append({'element':pid,'value':5})
                points=club
                players.append({'id':pid,'stats':{'total_points':points},
                    'explain':[{'fixture':fid,'stats':[{'identifier':'minutes','value':90,'points':2},
                      {'identifier':'goals_scored','value':0,'points':points-2}]}]})
        fixtures.append({'id':fid,'event':1,'team_h':h,'team_a':a,'team_h_score':2,'team_a_score':0,
                         'finished':True,'stats':[{'identifier':'bps','h':home,'a':away}]})
    b={'teams':teams,'events':[{'id':1,'data_checked':True}], '_fixtures_all':fixtures}
    return b,fixtures,{1:{'elements':players}}

class Tests(unittest.TestCase):
    def test_cache_policy_only_accepts_confirmed_history(self):
        b,f,_=sample()
        b['events'][0]['finished']=True
        self.assertEqual(confirmed_gameweeks(b,f),{1})
        b['events'][0]['data_checked']=False
        self.assertEqual(confirmed_gameweeks(b,f),set())
        b['events'][0]['data_checked']=True
        f[0]['finished']=False
        self.assertEqual(confirmed_gameweeks(b,f),set())

    def test_historical_cache_and_mutable_retry(self):
        def response(age):
            r=Mock();r.headers={'Age':str(age)};r.content=b'{"elements":[]}'
            r.json.return_value={'elements':[]}
            return r
        session=Mock();session.get.return_value=response(86400)
        receipts={}
        self.assertEqual(fetch_official(session,'event/1/live/',receipts,historical=True,sleep=Mock()),{'elements':[]})
        self.assertEqual(receipts['event/1/live/']['cache_policy'],'confirmed_history')
        self.assertEqual(session.get.call_count,1)
        session.reset_mock();session.get.side_effect=[response(7200),response(20)]
        fetch_official(session,'event/14/live/',receipts,sleep=Mock())
        self.assertEqual(session.get.call_count,2)
        self.assertIn('no-cache',session.get.call_args.kwargs['headers']['Cache-Control'])
        self.assertEqual(receipts['event/14/live/']['cache_age_seconds'],20)
        session.get.side_effect=[response(7200)]*3
        with self.assertRaisesRegex(ValueError,'still stale after retries'):
            fetch_official(session,'event/14/live/',receipts,sleep=Mock())

    def test_exact_points_against_and_historical_team(self):
        b,f,l=sample();ep=score(b,f,l,NOW)
        by={r['id']:r for r in ep['rows']}
        self.assertEqual(by[1]['points'],22);self.assertEqual(by[2]['points'],11)
        self.assertEqual(by[2]['goals_against'],2);self.assertEqual(by[2]['opp_clean_sheets'],1)
        self.assertEqual(sum(r['points'] for r in ep['rows']),2310)
        self.assertEqual(ep['top'],[19,20,17,18,15]);self.assertEqual(ep['bottom'],[2,1,4,3,6])
        self.assertEqual(ep['fixture_count'],10)
    def test_unresolved_player_requires_official_history(self):
        b,f,l=sample();f[0]['stats'][0]['h'].pop()
        with self.assertRaisesRegex(ValueError,'Unresolved fixture opponent'):score(b,f,l,NOW)
        ep=score(b,f,l,NOW,resolve=lambda pid,fid:(2,1))
        self.assertEqual(next(r for r in ep['rows'] if r['id']==2)['points'],11)
    def test_duplicate_and_incomplete_reports_rejected(self):
        b,f,l=sample()
        with self.assertRaisesRegex(ValueError,'Missing played'):score(b,f,{},NOW)
        bad=copy.deepcopy(l);bad[1]['elements'][0]['explain']*=2
        with self.assertRaisesRegex(ValueError,'Duplicate'):score(b,f,bad,NOW)
        bad=copy.deepcopy(l);bad[1]['elements'][0]['stats']['total_points']+=1
        with self.assertRaisesRegex(ValueError,'do not reconcile'):score(b,f,bad,NOW)
    def test_schedule_dst_and_freshness(self):
        due=slot(NOW)
        self.assertEqual(due.hour,13);self.assertEqual(due.astimezone(timezone.utc).hour,18)
        self.assertEqual(slot(datetime(2027,7,6,14,tzinfo=timezone.utc)).astimezone(timezone.utc).hour,17)
        with self.assertRaises(ValueError):slot(NOW+timedelta(days=1))
        freshness({'source_as_of':NOW.isoformat()},due,NOW)
        with self.assertRaises(ValueError):freshness({'source_as_of':(NOW-timedelta(days=1)).isoformat()},due,NOW)
        self.assertEqual(edition(due),edition(slot(NOW+timedelta(minutes=5))))
    def test_ten_clubs_layout_and_exact_118s_budget(self):
        b,f,l=sample();ep=score(b,f,l,NOW);chapters=scenes(ep)
        self.assertEqual([s['id'] for s in chapters if s['id'] is not None],ep['top']+ep['bottom'])
        self.assertEqual(sum(allocate([7]*12)),TOTAL)
        with self.assertRaises(ValueError):allocate([15]*12)
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'fixture.png';Image.new('RGBA',(100,100),'#5CE4FF').save(p)
            media={str(i):{'path':p} for i in ep['top']+ep['bottom']}
            bg=Image.new('RGB',(1080,1920),'#051126')
            # A multi-word name and four-digit total must leave room for
            # each other and the side controls on a narrow portrait player.
            featured=next(row for row in ep['rows'] if row['id']==ep['top'][0])
            featured.update(name='Brighton & Hove Albion',points=1234)
            for scene in chapters:
                image=board(ep,scene,bg,bg,media,1)
                self.assertEqual(image.size,(1080,1920))
                for box in ((905,183,1080,1780),(0,1660,1080,1780)):
                    self.assertEqual(image.crop(box).tobytes(),bg.crop(box).tobytes())
                for index,tid in enumerate(ep[scene['group']]):
                    marker_y=446+118*index+52
                    marker_visible=image.getpixel((86,marker_y))==(243,248,255)
                    self.assertEqual(marker_visible,scene['id']==tid)

if __name__=='__main__':unittest.main()
