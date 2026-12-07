import unittest
from datetime import datetime,timezone
from data import score,cents
from produce import scenes,allocate,TOTAL
from publish import slot,edition
class Tests(unittest.TestCase):
    def test_transfer_and_partial_fixture(self):
        boot={'teams':[dict(id=i,name=str(i),short_name=str(i),code=i) for i in range(1,21)],
              'elements':[dict(id=10,element_type=4,web_name='Player',team=3)],
              'events':[dict(id=1,finished=True,data_checked=True),dict(id=2,finished=False,data_checked=False)]}
        fixtures=[dict(id=100,event=1,team_h=1,team_a=2,team_h_score=2,team_a_score=0,finished=True),
                  dict(id=200,event=2,team_h=3,team_a=4,team_h_score=1,team_a_score=0,finished_provisional=True),
                  dict(id=201,event=2,team_h=3,team_a=5,finished=False)]
        live={1:{'elements':[dict(id=10,stats={'expected_goals':'0.40'})]},2:{'elements':[dict(id=10,stats={'expected_goals':'0.70'})]}}
        history={10:[dict(round=1,fixture=100,expected_goals='0.40',was_home=True,opponent_team=2),
                     dict(round=2,fixture=200,expected_goals='0.50',was_home=True,opponent_team=4),
                     dict(round=2,fixture=201,expected_goals='0.20',was_home=True,opponent_team=5)]}
        ep=score(boot,fixtures,live,history,datetime.now(timezone.utc))
        r={x['id']:x for x in ep['rows']}
        self.assertEqual(r[1]['xg'],.4);self.assertEqual(r[3]['xg'],.5)
        self.assertEqual(r[1]['shares'],[100,0,0,0]);self.assertEqual(r[3]['leader']['name'],'Player')
        self.assertTrue(ep['provisional']);self.assertEqual(len(ep['rows']),20)
        self.assertEqual([s['id'] for s in scenes(ep)],[None]+[r['id'] for r in ep['rows']]+[None])
        self.assertEqual([s['group'] for s in scenes(ep)],[0]+[i//5 for i in range(20)]+[4])
        self.assertEqual(sum(allocate([5]*22)),TOTAL)
        with self.assertRaises(ValueError):allocate([10]*22)
        history[10][1]['expected_goals']='0.40'
        with self.assertRaisesRegex(ValueError,'mismatch'):score(boot,fixtures,live,history,datetime.now(timezone.utc))
    def test_thursday_slot(self):
        for month,day,hour in [(12,10,12),(7,9,11)]:
            due=slot(datetime(2026,month,day,9,tzinfo=timezone.utc))
            self.assertEqual(due.astimezone(timezone.utc).hour,hour)
            self.assertEqual(edition(due),edition(due))
        with self.assertRaises(ValueError):slot(datetime(2026,12,9,12,tzinfo=timezone.utc))
    def test_precision(self):
        self.assertEqual(cents('1.23'),123)
        with self.assertRaises(ValueError):cents('0.001')
if __name__=='__main__':unittest.main()
