import unittest
from build import ranked,select_players,scripts
from source_style import metric_band,metric_text
from produce import allocate, page_for, TOTAL, BOARD_END, W
from datetime import datetime,timezone

def fixture():
    teams=[dict(id=i,code=i,name=f'Club {i:02}',short_name=f'C{i:02}') for i in range(1,21)]
    rows=[]
    for gw in range(15,23):
        for i in range(1,21,2):
            for t,o,v in ((i,i+1,'H'),(i+1,i,'A')):
                rows.append(dict(fixture_id=gw*100+i,team_id=t,opponent_id=o,team=f'Club {t:02}',opponent=f'C{o:02}',venue=v,
                   gameweek=gw,overall_fdr=1+(t-1)/5,projected_goals=1.5,cs_probability=.4,kickoff='2026-12-12T15:00:00Z'))
    return dict(teams=teams,rows=rows)

class TestFdr(unittest.TestCase):
    def test_original_bands_and_rounding(self):
        self.assertEqual(metric_band('fdr',2.65),'green')
        self.assertEqual(metric_band('goals',1.05),'grey')
        self.assertEqual(metric_text('cs',.405),'40%')
        self.assertEqual(metric_band('cs',.41),'green')
    def test_twenty_clubs_eight_weeks_and_top_bottom(self):
        g=ranked(fixture(),list(range(15,23)))
        self.assertEqual(len(g),20)
        self.assertEqual([t['id'] for t in g[:5]],list(range(1,6)))
        self.assertEqual([t['id'] for t in g[-3:]],[18,19,20])
        self.assertEqual(g[0]['goals'],12)
        self.assertEqual(page_for({'teams':g},{'team':20}),1)
        self.assertLess(BOARD_END,W)
    def test_blank_week_not_ranked_as_easy(self):
        p=fixture();p['rows']=[r for r in p['rows'] if not(r['gameweek']==15 and r['team_id'] in (1,2))]
        g=ranked(p,[15]);self.assertEqual(len(g),18)
        self.assertNotIn(1,[t['id'] for t in g])
    def test_timeline_exact_three_minutes(self):
        frames=allocate([4.1]*26)
        self.assertEqual(sum(frames),TOTAL)
        self.assertTrue(all(f>=4.7*30-1 for f in frames))
        with self.assertRaises(ValueError):allocate([181])
    def test_invalid_source_not_silently_repaired(self):
        p=fixture();p['rows'][0]['cs_probability']=1.1
        with self.assertRaises(ValueError):ranked(p,list(range(15,23)))

if __name__=='__main__':unittest.main()
