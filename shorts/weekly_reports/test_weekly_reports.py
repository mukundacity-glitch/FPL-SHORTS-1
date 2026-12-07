import json
import os
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch, Mock
import pandas as pd
from PIL import Image
import analytics as a
from catalog import REPORTS
from data import validate, partial_round
from publish import edition, freshness, matches, slot
from produce import chapters

class Contract(unittest.TestCase):
    def test_real_renderer_outputs_the_manifest_the_adapter_validates(self):
        # This deliberately invokes production drawing AND manifest serialization.
        # Hand-writing a passing manifest masked the previous club_crests KeyError.
        teams=[f'Club {i}' for i in range(20)]
        rows=pd.DataFrame([{'team':n,'xg_total':2.,'goals':2,'diff':0.,'forwards':100.} for n in teams])
        crest=Image.new('RGB',(20,20),'green');logos={t:crest for t in teams}
        with tempfile.TemporaryDirectory() as tmp:
            page=Path(tmp)/'1.png'
            a._draw_ranked_chart(rows,[('forwards','Forwards','#27AE60')],'Team xG','Unit fixture','Source fixture',
                                 str(page),logos=logos,short={n:f'C{i}' for i,n in enumerate(teams)})
            layout=json.loads(page.with_suffix('.layout.json').read_text())
            meta=dict(report='xG',gameweek=1,fixture_count=10,team_count=20,total_xg=40,total_goals=40,source_cutoff_verified=True)
            validate('thursday-team-xg',meta,layout)
            self.assertNotIn('club_crests',layout)
            self.assertEqual(layout['rows']['club_crests'],20)
            self.assertEqual(len(chapters({'report':'thursday-team-xg','meta':meta,'rows':layout['rows']})),22)
            layout['rows']['club_crests']=19
            with self.assertRaisesRegex(ValueError,'badges'):validate('thursday-team-xg',meta,layout)
    def test_catalog_is_owner_plan_not_arbitrary_new_slots(self):
        self.assertEqual([(key,*spec[:2]) for key,spec in REPORTS.items()],[
            ('thursday-team-xg',3,7),('thursday-defcon',3,13),
            ('thursday-game-state',3,19),('friday-chips',4,7),('friday-opponent-exploit',4,13)])

    def test_defensive_contribution_is_not_a_points_total(self):
        boot={'teams':[{'id':1,'name':'Club','short_name':'CLB','code':1}],
              'elements':[dict(id=2,team=1,element_type=2,minutes=90,defensive_contribution=12,web_name='A'),
                          dict(id=3,team=1,element_type=3,minutes=45,defensive_contribution=3,web_name='B')]}
        total,_,players,_=a.defcon_team_data(boot)
        self.assertEqual(total.iloc[0].actions,15)
        self.assertEqual(total.iloc[0].actions90,10)
        self.assertEqual(players['Club'][0]['name'],'A')

    def test_scoreline_must_match_the_timeline_not_just_percentages(self):
        goals=[{'side':'a','minute':17},{'side':'h','minute':46}]
        self.assertEqual(a._timeline_from_verified_goals(goals,(1,1)),{'losing':29,'drawing':61,'winning':0})
        with self.assertRaisesRegex(ValueError,'score'):a._timeline_from_verified_goals(goals,(2,0))
        with self.assertRaisesRegex(ValueError,'chronological'):a._timeline_from_verified_goals(goals[::-1],(1,1))
        with tempfile.TemporaryDirectory() as tmp, patch.object(a,'_goal_source_order',side_effect=AssertionError):
            ctx={};result=a._verified_fotmob_fixture({'id':1},'A','B',(0,0),{},ctx,Path(tmp))
            self.assertEqual(result['drawing'],90)
            self.assertIn('FPL 0-0 final',ctx['used'])

    def test_cached_goal_timeline_cannot_survive_score_or_identity_change(self):
        fixture={'id':44,'kickoff_time':'2025-05-01T12:00:00Z'}
        api=Mock(return_value=[{'side':'h','minute':30}])
        with tempfile.TemporaryDirectory() as tmp,patch.object(a,'_GOAL_PROVIDERS',{'ESPN':api}),patch.object(a,'_goal_source_order',return_value=['ESPN']):
            path=Path(tmp)
            def verified(home,score):
                return a._verified_fotmob_fixture(fixture,home,'B',score,{}, {},path)
            self.assertEqual(verified('A',(1,0))['winning'],60);self.assertEqual(api.call_count,1)
            self.assertEqual(verified('A',(1,0))['winning'],60);self.assertEqual(api.call_count,1)
            verified('C',(1,0));self.assertEqual(api.call_count,2)
            api.return_value=[{'side':'a','minute':50}]
            self.assertEqual(verified('C',(0,1))['losing'],40);self.assertEqual(api.call_count,3)

    def test_only_locked_partly_played_rounds_trigger_narration(self):
        now=datetime(2026,12,7,tzinfo=timezone.utc)
        events=[{'id':15,'deadline_time':'2026-12-06T10:00:00Z'},{'id':16,'deadline_time':'2026-12-09T10:00:00Z'}]
        blank=dict(event=15,kickoff_time='2026-12-07T12:00:00Z',finished=False)
        final=dict(event=15,kickoff_time='2026-12-06T12:00:00Z',finished=True,team_h_score=2,team_a_score=1)
        self.assertEqual(partial_round(14,events,[final,blank],now),15)
        self.assertIsNone(partial_round(14,events,[blank],now))
        self.assertIsNone(partial_round(14,events,[final,dict(blank,event=16)],now))
        self.assertIsNone(partial_round(14,events,[final,dict(blank,kickoff_time=None)],now))

    def test_chip_script_uses_current_official_team_identity(self):
        meta={'gameweek':14,'cards':{k:{'pick':None} for k in a.CHIPS},
              'targets':[{'gw':16,'club':'Bournemouth','opponent':'COV','total':16.7}]}
        ep={'report':'friday-chips','meta':meta,'rows':4,'club_names':{'COV':'Coventry'}}
        from tts_narration import prepare_tts
        script=[s for _,s in chapters(ep)]; self.assertTrue(any('Coventry' in s for s in script))
        self.assertTrue(all(prepare_tts(s)['validation_passed'] for s in script))

    def test_exploit_ratings_use_separate_position_and_venue_samples(self):
        from collections import Counter, defaultdict
        counts=Counter({(1,'H'):3,(2,'H'):3,(1,'A'):3,(2,'A'):3})
        conceded=defaultdict(float,{(1,'H',3):4,(2,'H',3):1,(2,'A',3):2,(1,'A',3):0.5})
        rating=a.matchup_percentiles(counts,conceded,[1,2])
        self.assertEqual((rating[1,'H',3],rating[2,'H',3]),(100,0))
        self.assertEqual((rating[1,'A',3],rating[2,'A',3]),(0,100))
        self.assertEqual((rating[1,'H',2],rating[2,'H',2]),(50,50))

    def test_all_five_slots_both_seasons_and_keys(self):
        for month,thursday in ((12,10),(7,9)):
            keys=[]
            for key,(day,hr,_,_) in REPORTS.items():
                now=datetime(2026,month,thursday+day-3,11,tzinfo=timezone.utc)
                with patch.dict(os.environ,REPORT=key):
                    due=slot(now);self.assertEqual(due.hour,hr)
                    self.assertEqual(due.astimezone(timezone.utc).hour,(hr+(5 if month==12 else 4))%24)
                    keys.append(edition(due))
            self.assertEqual(len(set(keys)),5)
    def test_duplicate_must_match_actual_due_time_edition_and_state(self):
        due=datetime.now(timezone.utc);row=dict(dueAt=due.isoformat(),text='Edition: abc',status='scheduled')
        self.assertTrue(matches(row,due,'Edition: abc'))
        self.assertFalse(matches(row,due+timedelta(hours=1),'Edition: abc'))
        self.assertFalse(matches(row,due,'Edition: def'))
        self.assertFalse(matches(dict(row,status='error'),due,'Edition: abc'))
        with self.assertRaises(ValueError):freshness({'source_as_of':(due-timedelta(hours=9)).isoformat()},due,due)
