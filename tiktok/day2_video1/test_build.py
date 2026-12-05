import unittest
from datetime import datetime,timezone,timedelta
from build import select,price_target,price_clock

class TransferTests(unittest.TestCase):
    def rows(self):
        return [dict(id=i,transfers_in_event=100-i if i<=4 else 1,transfers_out_event=100-i if 5<=i<=8 else 1,status='a',price_change_calibrating=False,can_transact=True,price_change_projections=[dict(offset=0,projected_percent=(60 if i%2 else -65),likelihood=2)]) for i in range(1,17)]
    def test_exact_gross_rankings_and_unique_hold(self):
        rows=self.rows();result=select(rows,{p['id']:{} for p in rows},datetime.now(timezone.utc))
        self.assertEqual([p['id'] for k,p,v in result if k=='buy'],[1,2,3,4])
        self.assertEqual([p['id'] for k,p,v in result if k=='sell'],[5,6,7,8])
        self.assertEqual(len({p['id'] for k,p,v in result}),12)
        self.assertTrue(all(50<=abs(v[0])<=70 for k,p,v in result if k=='hold'))
    def test_no_missing_price_fabrication(self):
        rows=self.rows()
        for p in rows:p['price_change_calibrating']=True
        with self.assertRaisesRegex(ValueError,'Fewer than four'):select(rows,{p['id']:{} for p in rows},datetime.now(timezone.utc))
    def test_price_clock_rejects_stale(self):
        now=datetime.now(timezone.utc)
        data={'game_config':{'status':{'price_change_last_updated':(now-timedelta(hours=2)).isoformat()},'settings':{'price_change_deadlines':[(now+timedelta(hours=2)).isoformat()]}}}
        with self.assertRaises(ValueError):price_clock(data,now)

if __name__=='__main__':unittest.main()
