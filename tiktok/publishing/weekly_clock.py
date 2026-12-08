"""Weekly scheduling policy. Local deadlines are stable across delayed cron and DST."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from shorts.weekly_reports.catalog import REPORTS as NEW_REPORTS, ACTIVE

NY = ZoneInfo("America/New_York")

@dataclass(frozen=True)
class Report:
    name: str
    weekday: int
    hours: tuple
    prefix: str
    folder: str
    publisher: str
    slot: int = 0

    def due(self, date):
        return tuple(datetime.combine(date, datetime.min.time(), NY).replace(hour=h) for h in self.hours)

    @property
    def lead(self):
        # Keep the entire stage-to-verification job inside its 350-minute limit.
        # Morning native slots have two hours between TikTok and Instagram.
        platform_gap = timedelta(hours=self.hours[-1]-self.hours[0])
        return min(timedelta(hours=5), timedelta(hours=5, minutes=15)-platform_gap)

    @property
    def cutoff(self):
        return timedelta(minutes=45 if self.slot else 25)

REPORTS = (
    Report("friday-1",0,(7,9,9),"slot1","tiktok/day1_video1","tiktok/publishing/run.py",1),
    Report("friday-2",0,(13,14,14),"slot2","tiktok/day1_video2","tiktok/publishing/run.py",2),
    Report("friday-3",0,(18,19,19),"slot3","tiktok/day1_video3","tiktok/publishing/run.py",3),
    Report("tuesday-transfer",1,(7,9,9),"slot4","tiktok/day2_video1","tiktok/publishing/run.py",4),
    Report("tuesday-points-against",1,(13,13,13),"points-against","shorts/points_against","shorts/points_against/publish.py"),
    Report("saturday-fdr",1,(18,18,18),"fdr","tiktok/day2_fdr","tiktok/day2_fdr/publish_fdr.py"),
    Report("sunday-watch",2,(6,6,6),"sunday-watch","tiktok/day3_watch","tiktok/day3_watch/publish_watch.py"),
    Report("sunday-post37",2,(13,13,13),"post37","shorts/post_37","shorts/post_37/publish.py"),
    Report("sunday-post01",2,(19,19,19),"post01","shorts/post_01","shorts/post_01/publish.py"),
) + tuple(Report(key, NEW_REPORTS[key][0], (NEW_REPORTS[key][1],)*3, key,
                 "shorts/weekly_reports", "shorts/weekly_reports/publish.py") for key in ACTIVE)

def action(report, now, day=None, staged=False, container=False, verified=False):
    """Never move a social due time. Recalculate at actual execution, not cron time."""
    local = now.astimezone(NY)
    day = day or local.date()
    if verified or day.weekday() != report.weekday:
        return "idle"
    first, _, last = report.due(day)
    # One inexpensive morning sweep per working day revisits unresolved editions.
    # After its intended date, an edition can only be verified, never submitted.
    if day < local.date() <= day+timedelta(days=7) and local.hour == 6 and local.minute < 15:
        return "verify"
    if local < first-report.lead or local > last+timedelta(hours=12):
        return "idle"
    if local >= last+timedelta(minutes=15):
        return "verify"
    if local.date() != day:
        return "idle"
    if staged:
        return "resume"
    if report.slot and any(local <= due-report.cutoff for due in report.due(day)):
        return "stage"
    if container and local >= first-report.cutoff:
        return "resume"
    if local <= first-report.cutoff:
        return "stage"
    if local >= last:
        return "verify"
    return "idle"

def candidates(now):
    local = now.astimezone(NY)
    return [
        {"report":r.name,"day":day.isoformat()}
        for delta in range(8 if local.hour==6 and local.minute<15 else 2)
        for day in [local.date()-timedelta(days=delta)]
        for r in REPORTS
        if action(r,now,day) != "idle" or action(r,now,day,staged=True) != "idle"
    ]
