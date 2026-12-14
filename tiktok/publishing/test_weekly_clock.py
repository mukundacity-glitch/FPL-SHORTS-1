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
        self.assertEqual([r.weekday for r in REPORTS[:9]],[0,0,0,1,1,1,2,2,2])
        self.assertEqual([r.hours for r in REPORTS[:9]],[(7,9,9),(13,14,14),(18,19,19),(7,9,9),(13,13,13),(18,18,18),(6,6,6),(13,13,13),(19,19,19)])
        for day in [date(2026,12,5),date(2026,12,6)]:
            self.assertFalse(candidates(at(day,15)))
        for r in REPORTS:
            day=date(2026,12,7)+timedelta(days=r.weekday)
            first,_,last=r.due(day)
            self.assertEqual(action(r,first-timedelta(hours=1),day),"stage")
            self.assertEqual(action(r,last,day,staged=True),"resume")
            self.assertEqual(action(r,last+timedelta(minutes=16),day,staged=True),"verify")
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

    def test_native_later_destinations_after_tiktok_cutoff(self):
        report = next(r for r in REPORTS if r.name == "tuesday-transfer")
        day = date(2026,12,8)
        for h,m in [(6,31),(7,30),(8,15)]:
            self.assertEqual(action(report,at(day,h,m),day),"stage")
        self.assertEqual(action(report,at(day,8,16),day),"idle")
        self.assertEqual(tuple(d.hour for d in report.due(day)),(7,9,9))

    def test_aged_reconciliation_cannot_stage(self):
        report=REPORTS[0]; day=date(2026,12,7)
        self.assertEqual(action(report,at(day+timedelta(days=7),6,7),day),"verify")
        self.assertEqual(action(report,at(day+timedelta(days=8),6,7),day),"idle")

    def test_extended_lead_fits_runner_timeout(self):
        for report in REPORTS:
            with self.subTest(report=report.name):
                gap=timedelta(hours=report.hours[-1]-report.hours[0])
                self.assertLessEqual(report.lead+gap+timedelta(minutes=25),timedelta(minutes=340))
                self.assertGreaterEqual(report.lead,timedelta(hours=3,minutes=15))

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
        self.rows={channel:[{"id":platform,"status":"sent","sentAt":"2026-12-09T11:00:00+00:00","dueAt":self.r.due(self.day)[0].isoformat(),"text":"Edition: "+self.key[:24],"schedulingType":"automatic",
                            "externalLink":"https://"+platform+".com/post/test"}]
                   for platform,channel in __import__("native").CHANNELS.items()}
        self.buffer.posts.side_effect=lambda channel,*args:self.rows[channel]
    def test_verify_exact_slot_actual_sent(self):
        self.assertEqual(set(weekly_runner.verify_delivery(self.r,self.day,self.state,self.buffer,self.ig)["posts"]),{"tiktok","facebook","instagram"})
    def test_notification_or_missing_platform_link_not_confirmed(self):
        row=next(iter(self.rows.values()))[0]
        original=dict(row)
        for change in ({"schedulingType":"notification"},{"externalLink":None},{"externalLink":"https://tiktok.com.invalid/video/1"},{"externalLink":"https://buffer.com/post/1"}):
            with self.subTest(change=change):
                row.clear(); row.update(original,**change)
                with self.assertRaisesRegex(ValueError,"automatic publication link not confirmed"):
                    weekly_runner.verify_delivery(self.r,self.day,self.state,self.buffer,self.ig)
        row.clear(); row.update(original)
        self.assertEqual(set(weekly_runner.verify_delivery(self.r,self.day,self.state,self.buffer,self.ig)["platform_links"]),{"tiktok","facebook","instagram"})

    def test_buffer_timestamp_outside_window_not_confirmed(self):
        row=next(iter(self.rows.values()))[0]
        row["sentAt"]=(self.r.due(self.day)[0]+timedelta(minutes=26)).isoformat()
        with self.assertRaisesRegex(ValueError,"publication outside the configured window"):
            weekly_runner.verify_delivery(self.r,self.day,self.state,self.buffer,self.ig)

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

    def test_stage_retry_reconciles_same_edition_without_moving_slot(self):
        import subprocess
        failure = subprocess.CalledProcessError(1, ["publisher"])
        with patch.object(weekly_runner,"guard"), \
             patch.object(weekly_runner,"utcnow",return_value=at(self.day,4)), \
             patch.object(weekly_runner,"run_publisher",side_effect=[failure,None]) as pub, \
             patch.object(weekly_runner.time,"sleep") as sleep:
            weekly_runner.stage(self.r,self.day,self.state)
        self.assertEqual(pub.call_count,2)
        self.assertEqual(pub.call_args_list[0],pub.call_args_list[1])
        sleep.assert_called_once_with(30)
        self.state.write.assert_called_once()

    def test_stage_retry_cannot_cross_cutoff(self):
        import subprocess
        failure = subprocess.CalledProcessError(1, ["publisher"])
        with patch.object(weekly_runner,"guard"), \
             patch.object(weekly_runner,"utcnow",return_value=at(self.day,5,49)), \
             patch.object(weekly_runner,"run_publisher",side_effect=failure) as pub, \
             patch.object(weekly_runner.time,"sleep") as sleep:
            with self.assertRaises(subprocess.CalledProcessError):
                weekly_runner.stage(self.r,self.day,self.state)
        pub.assert_called_once()
        sleep.assert_not_called()
        self.state.write.assert_not_called()

    def test_no_late_submission(self):
        with patch.object(weekly_runner,"guard"),patch.object(weekly_runner,"utcnow",return_value=at(self.day,7)),patch.object(weekly_runner,"run_publisher") as pub:
            with self.assertRaisesRegex(ValueError,"Missed staging cutoff"):
                weekly_runner.stage(self.r,self.day,self.state)
            pub.assert_not_called()
    def test_no_receipt_is_explicit_missed_slot(self):
        self.receipts.clear()
        self.assertEqual(weekly_runner.gate(self.r,self.day,self.state,at(self.day,7)), "missed")

    def test_aged_unstaged_slots_do_not_repeat_the_missing_alert(self):
        from datetime import timedelta
        self.receipts.clear()
        next_day = self.day + timedelta(days=2)
        self.assertEqual(weekly_runner.gate(self.r,self.day,self.state,at(next_day,6)), "missed")
        self.receipts[self.p+"-weekly-missed"]={"status":"missed"}
        self.assertEqual(weekly_runner.gate(self.r,self.day,self.state,at(next_day,6)), "idle")
        self.receipts[self.p+"-tiktok-intent"]={"edition":self.key}
        self.assertEqual(weekly_runner.gate(self.r,self.day,self.state,at(next_day,6)), "verify")

    def test_intent_is_only_reconciliation_evidence(self):
        self.receipts.clear()
        self.receipts[self.p+"-tiktok-intent"]={"edition":self.key}
        self.assertEqual(weekly_runner.gate(self.r,self.day,self.state,at(self.day,7)), "verify")
        self.assertEqual(weekly_runner.edition_key(self.state,self.p),self.key)
        self.receipts[self.p+"-facebook-intent"]={"edition":"different"}
        with self.assertRaisesRegex(ValueError,"No unique edition"):
            weekly_runner.edition_key(self.state,self.p)

    def test_prepared_container_does_not_depend_on_second_cron_tick(self):
        from contextlib import ExitStack
        import native
        instant=at(self.day,4,0)
        self.ig.find.return_value=None
        self.ig.status.return_value="FINISHED"
        with ExitStack() as stack:
            stack.enter_context(patch.object(weekly_runner,"guard"))
            stack.enter_context(patch.object(weekly_runner,"utcnow",side_effect=lambda: instant))
            wait=stack.enter_context(patch.object(weekly_runner,"wait_until"))
            publish=stack.enter_context(patch.object(weekly_runner,"run_publisher"))
            stack.enter_context(patch.object(native,"Instagram",return_value=self.ig))
            stack.enter_context(patch.object(native,"Buffer",return_value=self.buffer))
            stack.enter_context(patch.object(weekly_runner,"verify_delivery",return_value={"posts":{"instagram":"ig"}}))
            weekly_runner.finish(self.r,self.day,self.state,"stage")
        publish.assert_called_once_with(self.r,"instagram")
        self.assertEqual(wait.call_args_list[0].args,(self.r.due(self.day)[-1],))
        self.state.write.assert_called_once()

    def test_finish_without_intent_fails_immediately(self):
        self.receipts.clear()
        with patch.object(weekly_runner,"guard"), patch.object(weekly_runner,"wait_until") as wait:
            with self.assertRaisesRegex(ValueError,"No staging intent or receipt"):
                weekly_runner.finish(self.r,self.day,self.state,"stage")
        wait.assert_not_called()

    def test_missing_container_does_not_skip_other_destinations(self):
        import native
        self.receipts.clear()
        self.receipts[self.p+"-tiktok-intent"] = {"edition": self.key}
        self.ig.find.return_value = None
        with patch.object(weekly_runner,"guard"), \
             patch.object(weekly_runner,"utcnow",return_value=at(self.day,7)), \
             patch.object(weekly_runner,"wait_until"), \
             patch.object(native,"Instagram",return_value=self.ig), \
             patch.object(native,"Buffer",return_value=self.buffer):
            with self.assertRaisesRegex(ValueError,"Instagram publication not confirmed"):
                weekly_runner.finish(self.r,self.day,self.state,"verify")
        self.assertEqual(self.buffer.posts.call_count, 2)
        self.state.write.assert_not_called()

    def test_tiktok_failure_does_not_hide_facebook_or_instagram(self):
        self.rows[__import__("native").CHANNELS["tiktok"]][0]["status"] = "error"
        self.rows[__import__("native").CHANNELS["facebook"]][0]["status"] = "scheduled"
        with self.assertRaisesRegex(ValueError,"tiktok.*error.*facebook.*scheduled"):
            weekly_runner.verify_delivery(self.r,self.day,self.state,self.buffer,self.ig)
        self.assertEqual(self.buffer.posts.call_count,2)
        self.ig.find.assert_called_once_with(self.key)
        self.state.write.assert_not_called()

    def test_provider_failure_is_isolated_and_sanitized(self):
        def query(channel,*args):
            if channel == __import__("native").CHANNELS["tiktok"]:
                raise RuntimeError("private provider details")
            return self.rows[channel]
        self.buffer.posts.side_effect = query
        with self.assertRaisesRegex(ValueError,"tiktok verification unavailable") as ctx:
            weekly_runner.verify_delivery(self.r,self.day,self.state,self.buffer,self.ig)
        self.assertNotIn("private provider details",str(ctx.exception))
        self.assertEqual(self.buffer.posts.call_count,2)
        self.ig.find.assert_called_once_with(self.key)

    def test_verified_receipt_skips_repeat(self):
        self.receipts[self.p+"-weekly-verified"]={"posts":{}}
        self.assertEqual(weekly_runner.gate(self.r,self.day,self.state,at(self.day,5)),"idle")

class ReadRetryTests(unittest.TestCase):
    def test_read_retry_does_not_replay_mutation(self):
        from native import read_retry
        from requests import Timeout
        request=Mock(side_effect=[Timeout(),Mock(status_code=200)])
        with patch("time.sleep"):
            self.assertEqual(read_retry(request,True).status_code,200)
        self.assertEqual(request.call_count,2)
        request=Mock(side_effect=Timeout())
        with self.assertRaises(Timeout):read_retry(request,False)
        request.assert_called_once()

class TriggerTests(unittest.TestCase):
    def test_live_trigger_contract(self):
        import json, os, tempfile
        from trigger_guard import check_live_trigger, REPO
        with tempfile.NamedTemporaryFile(mode="w+", encoding="utf-8") as event:
            def check(name,payload,allowed):
                event.seek(0);event.truncate();json.dump(payload,event);event.flush()
                with patch.dict(os.environ,{"GITHUB_REPOSITORY":REPO,"GITHUB_REF":"refs/heads/main",
                     "GITHUB_EVENT_NAME":name,"GITHUB_EVENT_PATH":event.name}):
                    if allowed:
                        check_live_trigger()
                    else:
                        with self.assertRaises(ValueError):check_live_trigger()
            check("schedule",{},True)
            check("pull_request",{},False)
            check("workflow_dispatch",{"inputs":{"live":"false"}},False)
            check("workflow_dispatch",{"inputs":{"live":"true"}},True)
            upstream={"name":"Refresh official FPL data","event":"schedule","conclusion":"success",
                      "head_branch":"main","head_repository":{"full_name":REPO}}
            check("workflow_run",{"workflow_run":upstream},True)
            heartbeat=dict(upstream,name="Shorts scheduler heartbeat")
            check("workflow_run",{"workflow_run":heartbeat},True)
            producer=dict(upstream,name="Produce FPL three-report post")
            check("workflow_run",{"workflow_run":producer},True)
            check("workflow_run",{"workflow_run":dict(producer,conclusion="failure")},True)
            check("workflow_run",{"workflow_run":dict(producer,conclusion="cancelled")},False)
            check("workflow_run",{"workflow_run":dict(producer,conclusion="failure",head_repository={"full_name":"other/repo"})},False)
            check("workflow_run",{"workflow_run":dict(producer,event="push")},False)
            check("workflow_run",{"workflow_run":dict(heartbeat,event="workflow_dispatch")},False)
            check("workflow_run",{"workflow_run":dict(heartbeat,conclusion="failure")},False)
            check("workflow_run",{"workflow_run":dict(heartbeat,head_branch="other")},False)
            check("workflow_run",{"workflow_run":dict(heartbeat,head_repository={"full_name":"other/repo"})},False)
            check("workflow_run",{"workflow_run":dict(upstream,name="Unapproved workflow")},False)
            for field,value in (("event","pull_request"),("conclusion","failure"),("head_branch","other")):
                check("workflow_run",{"workflow_run":dict(upstream,**{field:value})},False)

if __name__=="__main__":
    unittest.main()

class NativeRecoveryTests(unittest.TestCase):
    def test_missed_tiktok_and_pending_facebook_never_resubmit_and_instagram_still_prepares(self):
        import run
        from contextlib import ExitStack
        day=date(2026,12,8); instant=at(day,7,30); key='a'*64
        ep={k:1 for k in ('gameweek','next_gameweek','source_snapshot_at','model_computed_at',
                           'model_retrieved_at','price_source_updated_at','price_update_at')}
        state=Mock()
        state.read.side_effect=lambda name: {'edition':key} if name.endswith('facebook-intent') else None
        buf=Mock(); buf.existing.return_value=None; buf.upload.return_value={'id':'asset','source':'url'}
        ig=Mock(); ig.find.return_value=None
        from pathlib import Path
        with ExitStack() as stack:
            for name,val in [('now',instant),('State',state),('Buffer',buf),('Instagram',ig),
                             ('check_rights',None),('verify_connections',None),
                             ('delivery_copy',Path('verified')),('digest','x'),('caption','caption'),
                             ('load_package',(Path('verified'),ep,{},key))]:
                stack.enter_context(patch.object(run,name,return_value=val))
            with self.assertRaisesRegex(RuntimeError,'facebook'):
                run.stage(4,Path('.'))
        buf.schedule.assert_not_called()
        self.assertEqual([c.args[0] for c in buf.existing.call_args_list],['facebook'])
        ig.prepare.assert_called_once()
