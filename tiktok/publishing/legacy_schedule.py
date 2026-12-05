"""Legacy TikTok schedule contract copied read-only from Telegram-Bot.
No network, no posts, no changes to existing queue.
Source blob: 1e87b9d389f9f6c20b7261e0ab37e2f6ca990fc0. Original hour-by-hour trigger: 17 * * * *.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
ET = ZoneInfo("America/New_York")
UTC = timezone.utc
CUTOFF = timedelta(hours=8)
EPISODES = [
  {
    "key": "value",
    "title": "Value Board: Best Team Selection for Gameweek {gw}",
    "chip": "free_hit"
  },
  {
    "key": "captain",
    "title": "Vortex Captain for Gameweek {gw}",
    "chip": "free_hit"
  },
  {
    "key": "briefing",
    "title": "Matchday Briefing for Gameweek {gw}",
    "chip": "free_hit"
  },
  {
    "key": "wildcard",
    "title": "Wildcard Decision for Gameweek {gw}",
    "chip": "wildcard"
  },
  {
    "key": "fixtures",
    "title": "Fixture Watch for Gameweek {gw}",
    "chip": "wildcard"
  },
  {
    "key": "squad",
    "title": "Squad Build for Gameweek {gw}",
    "chip": "wildcard"
  },
  {
    "key": "plan",
    "title": "Captaincy Plan from Gameweek {gw}",
    "chip": "wildcard"
  }
]
TRIGGER = "17 * * * *"

def marker(season, gw, key=""):
    return f"#FPLVortex{season.replace('-', '')}GW{gw}{key}"

def due_times(cutoff, count, now, after=None):
    # Use New York daytime slots first. Compress the cadence for short midweek windows.
    earliest=max(now+timedelta(minutes=30),cutoff-timedelta(hours=48),after or now)
    local=earliest.astimezone(ET)
    days=[local.date()+timedelta(days=i) for i in range(3)]
    conventional=[datetime.combine(day,datetime.min.time(),ET).replace(hour=h).astimezone(UTC)
                  for day in days for h in (9,12,15,18)]
    slots=[slot for slot in conventional if earliest<=slot<=cutoff-timedelta(minutes=10)]
    if len(slots)>=count:
        return slots[:count]
    start=earliest
    step=min(timedelta(hours=2),(cutoff-timedelta(minutes=10)-start)/max(1,count-1))
    if start>cutoff-timedelta(minutes=10) or step<timedelta(minutes=5):
        return []
    return [(start+i*step).replace(second=0,microsecond=0) for i in range(count)]
