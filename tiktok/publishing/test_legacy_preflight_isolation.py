"""Exercise the real stage loops with no network, uploads, or production credentials."""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[2]
ADAPTERS=("shorts/points_against/publish.py","tiktok/day2_fdr/publish_fdr.py",
          "tiktok/day3_watch/publish_watch.py","shorts/post_37/publish.py",
          "shorts/post_01/publish.py","shorts/weekly_reports/publish.py")

class PreflightIsolation(unittest.TestCase):
    def test_fault_is_scoped_to_affected_destination(self):
        now=datetime(2026,12,8,12,tzinfo=timezone.utc); due=now+timedelta(hours=1)
        key="a"*64
        for path in ADAPTERS:
            spec=importlib.util.spec_from_file_location("tested_adapter",ROOT/path)
            app=importlib.util.module_from_spec(spec)
            if path=="shorts/weekly_reports/publish.py":
                with patch("sys.path",[str((ROOT/path).parent)]+__import__("sys").path):
                    spec.loader.exec_module(app)
            else: spec.loader.exec_module(app)
            for down in ("tiktok","instagram"):
                with self.subTest(path=path,down=down), ExitStack() as s:
                    def fake(*,only):
                        if only==down: raise RuntimeError("simulated unavailable channel")
                    pre=s.enter_context(patch.object(app,"verify_connections",side_effect=fake))
                    buf=Mock(); ig=Mock()
                    buf.existing.return_value={"id":"already","dueAt":due.isoformat(),"status":"scheduled","text":"Edition: "+key[:24]}
                    ig.find.return_value={"id":"existing"}
                    if down=="instagram": ig.verify.side_effect=RuntimeError("simulated token error")
                    for name, value in (("live_guard",None),("guard",None),("clock",now),("slot",due),("due_for",due),
                        ("edition",key),("identity",key),("State",Mock()),("Buffer",buf),("Instagram",ig),
                        ("caption","caption"),("description","caption"),("package",({},Path("checked.mp4"))),
                        ("selection",("thursday-team-xg",()))):
                        if hasattr(app,name): s.enter_context(patch.object(app,name,return_value=value))
                    with self.assertRaisesRegex(RuntimeError,down): app.stage(Path("offline"))
                    self.assertEqual([call.kwargs["only"] for call in pre.call_args_list],["tiktok","facebook"])
                    self.assertEqual([call.args[0] for call in buf.existing.call_args_list],
                                     ["facebook"] if down=="tiktok" else ["tiktok","facebook"])
                    ig.verify.assert_called_once()
                    buf.schedule.assert_not_called()
                    ig.prepare.assert_not_called()
