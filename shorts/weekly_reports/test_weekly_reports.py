import json
import os
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch
import pandas as pd
from PIL import Image
import analytics as a
from catalog import REPORTS
from data import validate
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
