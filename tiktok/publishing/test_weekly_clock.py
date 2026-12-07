import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import Mock, patch
from weekly_clock import NY, REPORTS, action, candidates
import weekly_runner

def at(day, hour, minute=0):
    return datetime.combine(day,datetime.min.time(),NY).replace(hour=hour,minute=minute)

class WeeklyClockTests(unittest.TestCase):
    def test_wednesday_winter_and_summer_keep_eastern_slots(self):
        for day,offset in [(date(2026,12,9),5),(date(2026,7,8),4)]:
            for name,hour in [("sunday-watch",6),("sunday-post37",13),("sunday-post01",19)]:
                r=next(r for r in REPORTS if r.name==name)
                self.assertEqual(r.due(day)[0].astimezone(timezone.utc).hour,(hour+offset)%24)
                self.assertEqual(action(r,at(day,hour)-timedelta(hours=4),day),"stage")
                self.assertEqual(action(r,at(day,hour)-timedelta(minutes=55),day),"stage")
                self.assertEqual(action(r,at(day,hour),day,staged=True),"resume")
                self.assertEqual(action(r,at(day,hour,16),day,staged=True),"verify")
                self.assertEqual(action(r,at(day,hour,16),day,verified=True),"idle")
    def test_old_weekdays_no_longer_publish(self):
        self.assertEqual([r.weekday for r in REPORTS],[0,0,0,1,1,1,2,2,2,3])
        self.assertEqual([r.hours for r in REPORTS],[(7,9,9),(13,14,14),(18,19,19),(7,9,9),(13,13,13),(18,18,18),(6,6,6),(13,13,13),(19,19,19),(7,7,7)])
        for day in [date(2026,12,4),date(2026,12,5),date(2026,12,6)]:
            self.assertFalse(candidates(at(day,15)))
        for r in REPORTS:
            day=date(2026,12,7)+timedelta(days=r.weekday)
            first,_,last=r.due(day)
            self.assertEqual(action(r,first-timedelta(hours=1),day),"stage")
            self.assertEqual(action(r,last,day,staged=True),"resume")
            self.assertEqual(action(r,last+timedelta(minutes=16),day,staged=True),"verify")
    def test_thursday_xg_dst_and_recovery(self):
        r=next(r for r in REPORTS if r.name=="thursday-team-xg")
        for day,utc_hour in [(date(2026,12,10),12),(date(2026,7,9),11)]:
            self.assertEqual(r.due(day)[0].astimezone(timezone.utc).hour,utc_hour)
            self.assertEqual(r.hours,(7,7,7))
            self.assertIn({"report":r.name,"day":day.isoformat()},candidates(at(day,3)))
            self.assertEqual(action(r,at(day,7),day,staged=True),"resume")
            self.assertEqual(action(r,at(day,7,16),day,staged=True),"verify")
    def test_delayed_runs_can_stage_but_never_backdate(self):
        day=date(2026,12,9)
        r=next(r for r in REPORTS if r.name=="sunday-watch")
        self.assertEqual(action(r,at(day,5,20),day),"stage")
        self.assertEqual(action(r,at(day,5,50),day),"idle")
        self.assertEqual(action(r,at(day,5,50),day,container=True),"resume")
        self.assertEqual(action(r,at(day,11,15),day),"verify")
        self.assertEqual(action(r,at(day,18,30),day),"idle")
    def test_overnight_reconciliation(self):
        day=date(2026,12,9)
        r=next(r for r in REPORTS if r.name=="sunday-post01")
        n=at(day+timedelta(days=1),1)
        self.assertEqual(action(r,n,day),"verify")
        self.assertIn({"report":r.name,"day":day.isoformat()},candidates(n))
    def test_monday_destinations_and_tuesday_preserved(self):
        fri=date(2026,12,7)
        self.assertEqual([r.hours for r in REPORTS if r.weekday==0],[(7,9,9),(13,14,14),(18,19,19)])
        r=next(r for r in REPORTS if r.name=="friday-1")
        self.assertEqual(action(r,at(fri,4),fri),"stage")
        self.assertEqual(action(r,at(fri,7,30),fri,staged=True),"resume")
        sat=next(r for r in REPORTS if r.name=="saturday-fdr")
        self.assertEqual(sat.hours,(18,18,18))
        self.assertEqual(action(sat,at(fri,14),fri),"idle")

class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.r=next(r for r in REPORTS if r.name=="sunday-watch")
        self.day=date(2026,12,9)
        self.p=weekly_runner.prefix(self.r,self.day)
        self.key="a"*64
        self.state=Mock()
        self.receipts={self.p+"-instagram-container":{"edition":self.key,"id":"container"}}
        self.state.read.side_effect=self.receipts.get
        self.buffer=Mock()
        self.ig=Mock()
        self.ig.find.return_value={"id":"ig","permalink":"https://instagram.com/p/test/",
                                       "timestamp":self.r.due(self.day)[-1].isoformat()}
        self.rows={channel:[{"id":platform,"status":"sent","sentAt":"2026-12-09T11:00:00+00:00","dueAt":self.r.due(self.day)[0].isoformat(),"text":"Edition: "+self.key[:24]}]
                   for platform,channel in __import__("native").CHANNELS.items()}
        self.buffer.posts.side_effect=lambda channel,*args:self.rows[channel]
    def test_verify_exact_slot_actual_sent(self):
        self.assertEqual(set(weekly_runner.verify_delivery(self.r,self.day,self.state,self.buffer,self.ig)["posts"]),{"tiktok","facebook","instagram"})
    def test_queued_is_not_sent(self):
        next(iter(self.rows.values()))[0]["status"]="scheduled"
        with self.assertRaisesRegex(ValueError,"not confirmed sent"):
            weekly_runner.verify_delivery(self.r,self.day,self.state,self.buffer,self.ig)
    def test_duplicate_fails(self):
        rows=next(iter(self.rows.values()))
        rows.append(dict(rows[0]))
        with self.assertRaises(ValueError):
            weekly_runner.verify_delivery(self.r,self.day,self.state,self.buffer,self.ig)
    def test_wrong_instagram_window_is_not_confirmed(self):
        due=self.r.due(self.day)[-1]
        for offset in (timedelta(seconds=-1),timedelta(minutes=15,seconds=1),timedelta(days=-7)):
            with self.subTest(offset=offset):
                self.ig.find.return_value["timestamp"]=(due+offset).isoformat()
                with self.assertRaisesRegex(ValueError,"outside the configured window"):
                    weekly_runner.verify_delivery(self.r,self.day,self.state,self.buffer,self.ig)

    def test_instagram_missing_timestamp_is_not_confirmed(self):
        del self.ig.find.return_value["timestamp"]
        with self.assertRaisesRegex(ValueError,"missing or invalid"):
            weekly_runner.verify_delivery(self.r,self.day,self.state,self.buffer,self.ig)

    def test_no_late_submission(self):
        with patch.object(weekly_runner,"guard"),patch.object(weekly_runner,"utcnow",return_value=at(self.day,7)),patch.object(weekly_runner,"run_publisher") as pub:
            with self.assertRaisesRegex(ValueError,"Missed staging cutoff"):
                weekly_runner.stage(self.r,self.day,self.state)
            pub.assert_not_called()
    def test_verified_receipt_skips_repeat(self):
        self.receipts[self.p+"-weekly-verified"]={"posts":{}}
        self.assertEqual(weekly_runner.gate(self.r,self.day,self.state,at(self.day,5)),"idle")

if __name__=="__main__":
    unittest.main()
