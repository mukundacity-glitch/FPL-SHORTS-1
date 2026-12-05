import unittest
from datetime import datetime,timezone
from wc_fh_cutover import plan_cutover, KEYS
from legacy_schedule import marker
from wc_fh_episodes import KEYS as RENDER_KEYS

class Cutover(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,3,10,tzinfo=timezone.utc)
        self.cutoff=datetime(2026,12,5,7,tzinfo=timezone.utc)
    def plan(self,history):
        return plan_cutover("2026-27",14,self.cutoff,self.now,history)
    def test_all_eight_replacement_categories(self):
        self.assertEqual(("selection",)+KEYS[1:],RENDER_KEYS)
    def test_sent_history_never_requeues(self):
        h=[dict(id=str(i),text=marker("2026-27",14,k),status="sent") for i,k in enumerate(KEYS)]
        r=self.plan(h)
        self.assertEqual(len(r["existing"]),8)
        self.assertFalse(r["selection_pending"])
        self.assertEqual(r["new"],[])
    def test_exact_markers_distinguish_selection_and_episodes(self):
        p=self.plan([dict(id="one",text="Title "+marker("2026-27",14,"value"),status="sent")])
        self.assertTrue(p["selection_pending"])
        self.assertNotIn("value",[x["key"] for x in p["new"]])
        self.assertEqual(len(p["new"]),6)
    def test_duplicate_and_error_fail_closed(self):
        p=dict(id="one",text=marker("2026-27",14,"value"),status="scheduled",dueAt="2026-12-03T14:00:00Z")
        with self.assertRaisesRegex(ValueError,"Duplicate"):self.plan([p,p])
        with self.assertRaisesRegex(ValueError,"attention"):self.plan([dict(p,status="error")])
    def test_slots_match_legacy(self):
        self.assertEqual([datetime.fromisoformat(x["due"]).hour for x in self.plan([])["new"]],[14,17,20,23,14,17,20])
