import unittest
from datetime import datetime, timezone
from legacy_schedule import due_times, EPISODES, marker, TRIGGER

class LegacyScheduleTest(unittest.TestCase):
    def test_episode_order_and_identity(self):
        self.assertEqual([x["key"] for x in EPISODES],["value","captain","briefing","wildcard","fixtures","squad","plan"])
        self.assertEqual(marker("2026-27",14,"squad"),"#FPLVortex202627GW14squad")
        self.assertEqual(marker("2026-27",14),"#FPLVortex202627GW14")
        self.assertEqual(TRIGGER,"17 * * * *")
    def test_existing_eastern_slot_times(self):
        cutoff=datetime(2026,12,5,7,tzinfo=timezone.utc)
        now=datetime(2026,12,3,10,tzinfo=timezone.utc)
        self.assertEqual([x.hour for x in due_times(cutoff,7,now)],[14,17,20,23,14,17,20])
    def test_no_late_slot(self):
        cutoff=datetime(2026,12,5,7,tzinfo=timezone.utc)
        self.assertEqual(due_times(cutoff,1,cutoff),[])
