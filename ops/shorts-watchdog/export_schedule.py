"""Produce the external watchdog's checked-in snapshot of the existing plan."""
from pathlib import Path
import json
import sys

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parents[1] / "tiktok/publishing"))
from weekly_clock import REPORTS  # noqa: E402

rows = [{
    "name": report.name, "weekday": report.weekday, "hours": report.hours,
    "leadMinutes": int(report.lead.total_seconds() / 60),
    "cutoffMinutes": int(report.cutoff.total_seconds() / 60),
} for report in REPORTS]
rendered = json.dumps(rows, indent=2) + "\n"
target = OUT / "schedule.json"
if "--check" in sys.argv:
    if target.read_text() != rendered:
        raise SystemExit("Watchdog schedule drifted from weekly_clock.REPORTS")
else:
    target.write_text(rendered)
