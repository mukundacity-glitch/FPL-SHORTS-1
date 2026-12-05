"""Read-only port of Telegram position-watch editorial ranking.
Source blobs: fpl.py 9de1779e4be6b393f28407af2ff1b9b706142316, autonomous_content.py 572ceae3d6678f3684d21f0301f84245d79125c7, recommendations.py 3301c4633691f58acb0300325c7cffcb1283db0c.
Only data logic, no Telegram publishing or images.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
import requests

FPL_BASE = "https://fantasy.premierleague.com/api"


@dataclass(frozen=True)
class FplSnapshot:
    players: list[dict[str, Any]]
    teams: dict[int, dict[str, Any]]
    events: list[dict[str, Any]]
    fixtures: list[dict[str, Any]]
    fetched_at: datetime
    live: dict[str, Any] | None = None
    total_entries: int | None = None
    chips: tuple[dict[str, Any], ...] = ()
    game_config: dict[str, Any] | None = None

    def gameweek(self) -> int:
        """Next FPL transfer-deadline event, never a live/locked gameweek."""
        return next_upcoming_gw(self)

    def name(self, player: dict[str, Any]) -> str:
        return str(player.get("web_name") or player.get("second_name") or "Unknown")

    def team(self, player: dict[str, Any]) -> str:
        record = self.teams.get(int(player.get("team") or 0), {})
        return str(record.get("short_name") or record.get("name") or "PL")

    def team_code(self, player: dict[str, Any]) -> int | None:
        team = self.teams.get(int(player.get("team") or 0), {})
        code = team.get("code")
        return int(code) if isinstance(code, int) else None

    def photo_code(self, player: dict[str, Any]) -> int | None:
        code = player.get("code")
        return int(code) if isinstance(code, int) and code > 0 else None

    def price(self, player: dict[str, Any]) -> str:
        return f"£{int(player.get('now_cost') or 0) / 10:.1f}m"

    def fixtures_for_gameweek(self, player: dict[str, Any], gw: int | None = None) -> list[tuple[str, str, int | None, int | None]]:
        """Official opponent, venue, FDR and club code, scoped to EXACTLY one event."""
        event_id = gw if gw is not None else self.gameweek()
        club = int(player.get("team") or 0)
        results: list[tuple[str, str, int | None, int | None]] = []
        matches = sorted((f for f in self.fixtures if f.get("event") == event_id
                          and not f.get("finished")
                          and club in (f.get("team_h"), f.get("team_a"))),
                         key=lambda f: (f.get("kickoff_time") or "9999", f.get("id") or 0))
        for fixture in matches:
            home = fixture.get("team_h") == club
            other = self.teams.get(int(fixture.get("team_a" if home else "team_h") or 0), {})
            difficulty = fixture.get("team_h_difficulty" if home else "team_a_difficulty")
            fdr = difficulty if isinstance(difficulty, int) and 1 <= difficulty <= 5 else None
            code = other.get("code")
            results.append((str(other.get("short_name") or "TBD"), "H" if home else "A", fdr,
                            code if isinstance(code, int) else None))
        return results

    def fixtures_for(self, player: dict[str, Any], limit: int = 5) -> list[tuple[str, int]]:
        club = int(player.get("team") or 0)
        future = [f for f in self.fixtures if not f.get("finished") and (f.get("team_h") == club or f.get("team_a") == club)]
        future.sort(key=lambda f: (f.get("kickoff_time") or "9999", int(f.get("id") or 0)))
        results: list[tuple[str, int]] = []
        for fixture in future[:limit]:
            home = fixture.get("team_h") == club
            other = fixture.get("team_a") if home else fixture.get("team_h")
            opp = self.teams.get(int(other or 0), {}).get("short_name", "TBD")
            fdr = fixture.get("team_h_difficulty") if home else fixture.get("team_a_difficulty")
            results.append((f"{opp} ({'H' if home else 'A'})", int(fdr or 0)))
        return results


def _fetch_json(session: requests.Session, suffix: str, timeout: int = 22) -> Any:
    response = session.get(f"{FPL_BASE}/{suffix}", timeout=timeout, headers={"Accept": "application/json", "User-Agent": "FPL-VORTEX-Telegram/1.0"})
    response.raise_for_status()
    return response.json()


def collect_snapshot(session: requests.Session | None = None) -> FplSnapshot:
    client = session or requests.Session()
    bootstrap = _fetch_json(client, "bootstrap-static/")
    fixtures = _fetch_json(client, "fixtures/")
    if not isinstance(bootstrap, dict) or not isinstance(fixtures, list):
        raise ValueError("FPL returned unexpected bootstrap/fixture structure")
    for key in ("elements", "teams", "events"):
        if not isinstance(bootstrap.get(key), list) or not bootstrap[key]:
            raise ValueError(f"FPL data missing required field: {key}")
    players = [p for p in bootstrap["elements"] if isinstance(p, dict) and isinstance(p.get("id"), int)]
    if len(players) < 100:
        raise ValueError("FPL returned too few registered players")
    teams = {int(t["id"]): t for t in bootstrap["teams"] if isinstance(t, dict) and isinstance(t.get("id"), int)}
    if len(teams) != 20:
        raise ValueError("Expected 20 current Premier League clubs")
    events = bootstrap["events"]
    if not events:
        raise ValueError("FPL gameweek list is empty")
    return FplSnapshot(players, teams, events, fixtures, datetime.now(timezone.utc),
                       total_entries=bootstrap.get("total_players"),
                       chips=tuple(bootstrap.get("chips") or ()),
                       game_config=bootstrap.get("game_config"))

def score(player: dict[str, Any]) -> float:
    return (float(player.get("form") or 0) * 1.7 + float(player.get("points_per_game") or 0) + float(player.get("ep_next") or 0) * 0.3 + min(5, int(player.get("minutes") or 0) / 300))

def next_upcoming_gw(snapshot: FplSnapshot) -> int:
    """Select the first future FPL deadline, even while the prior GW is live.

    Fall back only when the FPL API does not expose a usable future deadline.
    """
    future: list[tuple[datetime, int]] = []
    for event in snapshot.events:
        gw, deadline = event.get("id"), event.get("deadline_time")
        if not isinstance(gw, int) or event.get("finished") is True or not isinstance(deadline, str):
            continue
        try:
            dt = datetime.fromisoformat(deadline.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                continue
        except ValueError:
            continue
        if dt > snapshot.fetched_at:
            future.append((dt, gw))
    if future:
        return min(future)[1]
    # Only trust a flag without a supplied deadline as a compatibility fallback.
    # If its deadline exists and has passed, there is no valid future target.
    flagged = next((event for event in snapshot.events if event.get("is_next") and not event.get("finished")), None)
    if flagged and isinstance(flagged.get("id"), int) and not flagged.get("deadline_time"):
        return flagged["id"]
    return 0


def upcoming_deadline(snapshot: FplSnapshot) -> datetime | None:
    gw = snapshot.gameweek()
    event = next((row for row in snapshot.events if row.get("id") == gw), {})
    value = event.get("deadline_time")
    if not isinstance(value, str):
        return None
    try:
        deadline = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return deadline if deadline.tzinfo is not None else None
    except ValueError:
        return None

def completed_rounds(snapshot: FplSnapshot, limit: int = 3) -> list[int]:
    # Do not use a simple arithmetic GW-1 range: postponements may be unresolved.
    finished = []
    for event in snapshot.events:
        gw = event.get("id")
        if not isinstance(gw, int) or event.get("finished") is not True:
            continue
        fixtures = [f for f in snapshot.fixtures if f.get("event") == gw]
        if any(f.get("finished") is not True for f in fixtures):
            continue
        finished.append(gw)
    return sorted(finished, reverse=True)[:limit]


def get_history(player_id: int, session: requests.Session) -> list[dict[str, Any]]:
    """One API request per featured player; transient errors are unavailable, not zero."""
    try:
        payload = _fetch_json(session, f"element-summary/{player_id}/", timeout=12)
        rows = payload.get("history") if isinstance(payload, dict) else None
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    except (requests.RequestException, ValueError, TypeError):
        return []

def retrying_session():
    """HTTP session that retries transient read/connect failures (e.g. ReadTimeout)."""
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=Retry(total=3, connect=3, read=3, backoff_factor=1.5,
                                            status_forcelist=(429, 500, 502, 503, 504),
                                            allowed_methods=frozenset({'GET'})))
    session.mount('https://', adapter)
    session.mount('http://', adapter)
    return session


class Evidence:
    def __init__(self, snapshot, now, session=None):
        self.snapshot, self.now = snapshot, now
        self.session = session or retrying_session()
        self.history = {}
        self.completed = set(completed_rounds(snapshot, 4))

    def recent(self, player):
        pid = player['id']
        if pid not in self.history:
            self.history[pid] = [r for r in get_history(pid, self.session)
                                 if r.get('round') in self.completed][-3:]
        return self.history[pid]

    def qualified(self, limit=16, *, position=None):
        pool = [p for p in self.snapshot.players if p.get('status') == 'a'
                and (position is None or p.get('element_type') == position)
                and int(p.get('minutes') or 0) >= 450
                and self.snapshot.fixtures_for_gameweek(p)]
        result = []
        for p in sorted(pool, key=score, reverse=True)[:45]:
            rows = self.recent(p)
            if len(rows) == 3 and all(int(r.get('minutes') or 0) >= 70 for r in rows):
                result.append(p)
            if len(result) >= limit:
                break
        return result

    def rank(self, p):
        # Observed recent returns + per-90 attacking involvement + official
        # next-fixture difficulty. This is editorial ordering, not xPts.
        rows = self.recent(p)
        minutes = sum(int(r.get('minutes') or 0) for r in rows)
        points = sum(int(r.get('total_points') or 0) for r in rows)
        xgi = sum(float(r.get('expected_goal_involvements') or 0) for r in rows)
        fdr = [r[2] for r in self.snapshot.fixtures_for_gameweek(p) if r[2] in (1,2,3,4,5)]
        return points/max(minutes, 1)*90 + xgi/max(minutes, 1)*90*2 + (3-sum(fdr)/len(fdr) if fdr else -3)
