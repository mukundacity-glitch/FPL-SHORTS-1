# GAME_STATE: FPL-verified, FotMob-derived goal timelines with a permanent local event archive.
import html as html_lib
import itertools
import tempfile

FOTMOB_API = "https://www.fotmob.com/api/data"
FOTMOB_LEAGUE_ID = 47
FOTMOB_TEAM_ALIASES = {
    "Manchester City": "Man City", "Manchester United": "Man Utd",
    "Newcastle United": "Newcastle", "Wolverhampton Wanderers": "Wolves",
    "Tottenham Hotspur": "Spurs", "Tottenham": "Spurs",
    "Nottingham Forest": "Nott'm Forest", "Brighton and Hove Albion": "Brighton",
    "Brighton & Hove Albion": "Brighton", "West Ham United": "West Ham",
    "AFC Bournemouth": "Bournemouth", "Leeds United": "Leeds",
    "Sunderland AFC": "Sunderland", "Leicester City": "Leicester",
    "Crystal Palace FC": "Crystal Palace", "Fulham FC": "Fulham",
    "Coventry City": "Coventry", "Ipswich Town": "Ipswich",
    "Manchester Utd": "Man Utd", "Man United": "Man Utd", "Newcastle Utd": "Newcastle",
    "Nott'ham Forest": "Nott'm Forest", "Wolves": "Wolves", "Spurs": "Spurs",
}


def _fotmob_team_normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def _fotmob_name_map(boot: dict) -> dict[str, str]:
    official = teams_table(boot)["name"].tolist()
    name_map = {_fotmob_team_normalize(name): name for name in official}
    for alias, canonical in FOTMOB_TEAM_ALIASES.items():
        if canonical in official:
            name_map[_fotmob_team_normalize(alias)] = canonical
    return name_map


def _fotmob_team_name(raw: Any, mapping: dict[str, str]) -> str:
    if isinstance(raw, dict):
        candidates = [raw.get(key) for key in ("name", "longName", "shortName") if raw.get(key)]
    else:
        candidates = [raw]
    for candidate in candidates:
        name = mapping.get(_fotmob_team_normalize(str(candidate)))
        if name:
            return name
    # Fallback for newly promoted clubs / renamed clubs: unique contains-match, then close match.
    official = sorted(set(mapping.values()))
    normalized = {name: _fotmob_team_normalize(name) for name in official}
    for candidate in candidates:
        key = _fotmob_team_normalize(str(candidate))
        if len(key) < 5:
            continue
        hits = [name for name, norm in normalized.items()
                if len(norm) >= 5 and (norm in key or key in norm)]
        if len(hits) != 1:
            close = difflib.get_close_matches(key, list(normalized.values()), n=2, cutoff=0.88)
            hits = [name for name, norm in normalized.items() if norm in close] if len(close) == 1 else []
        if len(hits) == 1:
            print(f"FotMob team name {candidate!r} matched to {hits[0]!r} automatically.")
            mapping[key] = hits[0]
            return hits[0]
    raise ValueError(f"Unknown FotMob team {raw!r}; revise FOTMOB_TEAM_ALIASES")


def _fotmob_fetch(path: str, params: dict[str, str]) -> dict:
    headers = dict(HEADERS)
    if FOTMOB_KEY:
        headers[FOTMOB_KEY_HEADER] = FOTMOB_KEY
    response = requests.get(FOTMOB_API + path, params=params, headers=headers, timeout=30)
    if response.status_code in (401, 403):
        raise RuntimeError(f"FotMob rejected the request (HTTP {response.status_code}). "
                           "Check Colab Secrets FOTMOB_API_KEY and FOTMOB_KEY_HEADER.")
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError(f"Invalid FotMob JSON for {path}")
    return payload


def _fotmob_utc(value: str) -> dt.datetime:
    if not value:
        raise ValueError("Missing UTC kickoff")
    parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Kickoff must contain a timezone")
    return parsed.astimezone(dt.timezone.utc)


def _finished_fpl_fixtures(boot: dict, gw: int, fixtures: list[dict] | None = None) -> list[dict]:
    fixtures = fixtures if fixtures is not None else fpl_fixtures()
    selected = [fixture for fixture in fixtures if fixture.get("event") is not None
                and fixture.get("kickoff_time") and 1 <= int(fixture["event"]) <= gw]
    if not selected or any(not fixture_has_ended(fixture) for fixture in selected):
        raise ValueError(f"GW1–GW{gw} still contains unfinished fixtures")
    return selected


def _fotmob_day_matches(date: dt.date, day_cache: dict[str, list[dict]]) -> list[dict]:
    key = date.strftime("%Y%m%d")
    if key not in day_cache:
        payload = _fotmob_fetch("/matches", {"date": key})
        result = []
        for league in payload.get("leagues", []):
            if not isinstance(league, dict):
                continue
            if str(league.get("id", league.get("primaryId", ""))) != str(FOTMOB_LEAGUE_ID):
                continue
            result.extend(item for item in league.get("matches", []) if isinstance(item, dict))
        day_cache[key] = result
    return day_cache[key]


def _fotmob_find_match(fixture: dict, home: str, away: str,
                       expected: tuple[int, int], names: dict[str, str],
                       day_cache: dict[str, list[dict]]) -> str:
    kickoff = _fotmob_utc(fixture["kickoff_time"])
    possible: dict[str, dict] = {}
    for shift in (-1, 0, 1):
        for match in _fotmob_day_matches((kickoff + dt.timedelta(days=shift)).date(), day_cache):
            if not match.get("id"):
                continue
            try:
                if (_fotmob_team_name(match.get("home", {}), names),
                        _fotmob_team_name(match.get("away", {}), names)) != (home, away):
                    continue
                if (int(match["home"]["score"]), int(match["away"]["score"])) != expected:
                    continue
                if not match.get("status", {}).get("finished"):
                    continue
                possible[str(match["id"])] = match
            except (ValueError, TypeError, KeyError):
                continue
    if len(possible) != 1:
        raise ValueError(f"FotMob fixture lookup matched {len(possible)} entries for {home} vs {away}")
    return next(iter(possible))


def _fotmob_goal_minute(event: dict) -> float:
    raw = event.get("timeStr", event.get("time"))
    if raw is None:
        raw = event.get("time")
    if isinstance(raw, str):
        stripped = raw.strip().replace("’", "'").replace("′", "'").rstrip("'")
        found = re.fullmatch(r"(\d+)(?:\s*\+\s*(\d+))?", stripped)
        if not found:
            raise ValueError(f"Unknown FotMob goal time format: {raw!r}")
        # Added-time goals belong to their half's regulation boundary.
        minute = float(int(found.group(1)))
    elif isinstance(raw, (int, float)):
        minute = float(raw)
    else:
        raise ValueError(f"Unknown FotMob goal minute: {raw!r}")
    if not np.isfinite(minute) or minute < 0:
        raise ValueError("Negative or invalid goal minute")
    return min(90.0, minute)


def _fotmob_parse_verified_goals(details: dict, expected: tuple[int, int]) -> list[dict]:
    """Accepts FotMob scores given either BEFORE or AFTER each goal; own goals are
    attributed from the score progression, never from the scorer's club."""
    container = details.get("content", {}).get("matchFacts", {}).get("events", {})
    events = container.get("events", []) if isinstance(container, dict) else []
    if not isinstance(events, list):
        raise ValueError("FotMob goals are not an event list")
    goals = [e for e in events if isinstance(e, dict)
             and str(e.get("type", "")).lower() in ("goal", "owngoal", "own goal")
             and e.get("isPenaltyShootoutEvent") is not True]
    if len(goals) != sum(expected):
        raise ValueError(f"FotMob has {len(goals)} events, but FPL score needs {sum(expected)} goals")
    if not goals:
        return []
    if any(e.get("homeScore") is None or e.get("awayScore") is None for e in goals):
        raise ValueError("FotMob does not provide scores for all goals")
    goals = sorted(goals, key=lambda e: int(e["homeScore"]) + int(e["awayScore"]))
    scores = [(int(e["homeScore"]), int(e["awayScore"])) for e in goals]
    sums = [a + b for a, b in scores]
    if sums == list(range(0, len(goals))):
        following_states = scores[1:] + [expected]      # scores are BEFORE each goal
        before = True
    elif sums == list(range(1, len(goals) + 1)):
        following_states = scores                        # scores are AFTER each goal
        before = False
    else:
        raise ValueError("FotMob goal score sequence is neither before- nor after-goal")
    verified, current = [], (0, 0)
    for index, (goal, following) in enumerate(zip(goals, following_states)):
        if before and scores[index] != current:
            raise ValueError(f"FotMob inconsistent goal score sequence at event {index}")
        delta = (following[0] - current[0], following[1] - current[1])
        if delta not in ((1, 0), (0, 1)):
            raise ValueError(f"Invalid FotMob score transition: {current} -> {following}")
        verified.append({"minute": _fotmob_goal_minute(goal), "side": "h" if delta == (1, 0) else "a",
                         "own_goal": bool(goal.get("ownGoal")),
                         "event_id": str(goal.get("eventId", "")),
                         "source_time": str(goal.get("timeStr", goal.get("time", "")))})
        current = following
    if current != expected:
        raise ValueError("FotMob goals do not reconcile to official FPL score")
    if any(verified[i]["minute"] > verified[i + 1]["minute"] for i in range(len(verified) - 1)):
        raise ValueError("FotMob chronological goal minutes contradict score progression")
    return verified


def _timeline_from_verified_goals(goals: list[dict], expected: tuple[int, int]) -> dict[str, float]:
    if (sum(goal["side"] == "h" for goal in goals),
            sum(goal["side"] == "a" for goal in goals)) != expected:
        raise ValueError("Archived goal totals do not match FPL score")
    totals = {"winning": 0.0, "drawing": 0.0, "losing": 0.0}
    home_score = away_score = 0
    previous = 0.0
    for goal in goals:
        minute = float(goal["minute"])
        if not np.isfinite(minute) or not previous <= minute <= 90:
            raise ValueError("Archived goals are not chronological within regulation")
        state = "winning" if home_score > away_score else "losing" if home_score < away_score else "drawing"
        totals[state] += minute - previous
        if goal["side"] == "h":
            home_score += 1
        elif goal["side"] == "a":
            away_score += 1
        else:
            raise ValueError("Invalid archived scoring side")
        previous = minute
    state = "winning" if home_score > away_score else "losing" if home_score < away_score else "drawing"
    totals[state] += 90.0 - previous
    if abs(sum(totals.values()) - 90.0) > 1e-7:
        raise ValueError("Goal states did not total 90 minutes")
    return totals


GOAL_SOURCES = ("FotMob", "ESPN", "Understat", "FBref", "Website")
ESPN_API = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1"
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0 Safari/537.36")


def _goal_source_order() -> list[str]:
    """Default order: FotMob, ESPN, Understat, FBref, Website. Override with Colab Secret GOAL_SOURCE_ORDER."""
    wanted = [item.strip() for item in _secret("GOAL_SOURCE_ORDER", "").split(",") if item.strip()]
    order = [source for item in wanted for source in GOAL_SOURCES if source.lower() == item.lower()]
    return list(dict.fromkeys(order + list(GOAL_SOURCES)))


def _minute_from_text(raw: Any) -> float:
    text = str(raw).strip().replace("’", "'").replace("′", "'")
    found = re.search(r"(\d+)(?:\s*'?\s*\+\s*(\d+))?", text)
    if not found:
        raise ValueError(f"Unknown goal time format: {raw!r}")
    return float(min(int(found.group(1)), 90))  # stoppage time folds into the half/regulation boundary


def _resolve_goal_sides(items: list[dict], expected: tuple[int, int]) -> list[dict]:
    """items: [{'minute', 'side': 'h'|'a'|None, 'own': bool}]. Own-goal sides are not trusted from the
    source: they are chosen so the totals equal the official FPL score (must be unambiguous)."""
    if len(items) != sum(expected):
        raise ValueError(f"source lists {len(items)} goals, FPL score needs {sum(expected)}")
    fixed = [g for g in items if not g["own"]]
    own = [g for g in items if g["own"]]
    if len(own) > 4:
        raise ValueError("too many own goals to attribute")
    if any(g["side"] not in ("h", "a") for g in fixed):
        raise ValueError("a goal has no team side")
    base_h = sum(g["side"] == "h" for g in fixed)
    base_a = sum(g["side"] == "a" for g in fixed)
    solutions = [combo for combo in itertools.product("ha", repeat=len(own))
                 if (base_h + combo.count("h"), base_a + combo.count("a")) == expected]
    if not solutions:
        raise ValueError("goal sides do not reconcile to the FPL score")
    if len(solutions) > 1:
        guess = tuple(g.get("side") for g in own)
        if guess not in solutions:
            raise ValueError("own-goal attribution is ambiguous")
        solutions = [guess]
    chosen = dict(zip(map(id, own), solutions[0]))
    return [{"minute": float(g["minute"]), "side": chosen[id(g)] if g["own"] else g["side"],
             "own_goal": bool(g["own"])} for g in sorted(items, key=lambda goal: goal["minute"])]


# ------------------------------------------------------------------ 1 · ESPN
def _espn_get(path: str, params: dict[str, str]) -> dict:
    response = requests.get(ESPN_API + path, params=params, headers=HEADERS, timeout=30)
    if response.status_code in (403, 429, 500, 502, 503, 504):
        raise RuntimeError(f"ESPN HTTP {response.status_code}")
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Invalid ESPN JSON")
    return payload


def _espn_events_for_day(date: dt.date, ctx: dict) -> list[dict]:
    key = f"espn:{date:%Y%m%d}"
    if key not in ctx:
        payload = _espn_get("/scoreboard", {"dates": f"{date:%Y%m%d}", "limit": "100"})
        ctx[key] = [event for event in payload.get("events", []) if isinstance(event, dict)]
    return ctx[key]


def _espn_sides(event: dict):
    competition = (event.get("competitions") or [{}])[0]
    sides = {str(c.get("homeAway")): c for c in competition.get("competitors", []) if isinstance(c, dict)}
    if set(sides) != {"home", "away"}:
        raise ValueError("ESPN event has no home/away competitors")
    return competition, sides["home"], sides["away"]


def _espn_team(competitor: dict, names: dict[str, str]) -> str:
    team = competitor.get("team") or {}
    return _fotmob_team_name({"name": team.get("displayName") or team.get("name"),
                              "longName": team.get("name"), "shortName": team.get("shortDisplayName")}, names)


def _espn_goal_items(plays: list, home_id: str, away_id: str) -> list[dict]:
    plays = [play for play in plays if isinstance(play, dict)]
    flagged = any("scoringPlay" in play for play in plays)
    items = []
    for play in plays:
        if play.get("shootout"):
            continue
        kind = str((play.get("type") or {}).get("text", "")).lower()
        if flagged:
            is_goal = bool(play.get("scoringPlay"))
        else:
            is_goal = (kind.startswith("goal") or kind in ("own goal", "penalty - scored")) and "disallow" not in kind
        if not is_goal:
            continue
        clock = play.get("clock")
        raw = clock.get("displayValue") if isinstance(clock, dict) else clock
        if raw in (None, ""):
            raise ValueError("ESPN goal without a clock time")
        team_id = str((play.get("team") or {}).get("id", ""))
        items.append({"minute": _minute_from_text(raw),
                      "side": "h" if team_id == home_id else "a" if team_id == away_id else None,
                      "own": bool(play.get("ownGoal")) or "own goal" in kind})
    return items


def _goals_espn(fixture, home, away, expected, names, ctx):
    kickoff = _fotmob_utc(fixture["kickoff_time"])
    found = {}
    for shift in (-1, 0, 1):
        for event in _espn_events_for_day((kickoff + dt.timedelta(days=shift)).date(), ctx):
            try:
                competition, home_c, away_c = _espn_sides(event)
                if (_espn_team(home_c, names), _espn_team(away_c, names)) != (home, away):
                    continue
                if (int(home_c["score"]), int(away_c["score"])) != expected:
                    continue
                status = ((event.get("status") or competition.get("status") or {}).get("type")) or {}
                if not (status.get("completed") or status.get("state") == "post"):
                    continue
                if abs((_fotmob_utc(event["date"]) - kickoff).total_seconds()) > 18 * 3600:
                    continue
                found[str(event["id"])] = (competition, home_c, away_c)
            except (ValueError, TypeError, KeyError):
                continue
    if len(found) != 1:
        raise ValueError(f"ESPN lookup matched {len(found)} events for {home} vs {away}")
    event_id, (competition, home_c, away_c) = next(iter(found.items()))
    home_id, away_id = str(home_c["team"]["id"]), str(away_c["team"]["id"])
    items = _espn_goal_items(competition.get("details") or [], home_id, away_id)
    if len(items) != sum(expected):  # scoreboard details missing/incomplete: use the match summary
        summary = _espn_get("/summary", {"event": event_id})
        items = _espn_goal_items(summary.get("keyEvents") or [], home_id, away_id)
    return _resolve_goal_sides(items, expected)


# ------------------------------------------------------------------ 2 · Understat
def _understat_name(title: str, names: dict[str, str]) -> str:
    official = set(names.values())
    alias = ALIASES.get(title)
    return alias if alias in official else _fotmob_team_name(title, names)


def _goals_understat(fixture, home, away, expected, names, ctx):
    kickoff = _fotmob_utc(fixture["kickoff_time"])
    season = kickoff.year if kickoff.month >= 7 else kickoff.year - 1
    xhr = {"X-Requested-With": "XMLHttpRequest"}
    key = f"understat:league:{season}"
    if key not in ctx:
        ctx[key] = get_json(f"https://understat.com/getLeagueData/EPL/{season}", xhr, retries=2)
    found = {}
    for match in ctx[key].get("dates") or []:
        try:
            if not match.get("isResult"):
                continue
            if (_understat_name(match["h"]["title"], names), _understat_name(match["a"]["title"], names)) != (home, away):
                continue
            if (int(match["goals"]["h"]), int(match["goals"]["a"])) != expected:
                continue
            found[str(match["id"])] = match
        except (ValueError, TypeError, KeyError):
            continue
    if len(found) != 1:
        raise ValueError(f"Understat lookup matched {len(found)} entries for {home} vs {away}")
    data = get_json(f"https://understat.com/getMatchData/{next(iter(found))}", xhr, retries=2)
    shots = data.get("shots") or {}
    items = []
    for side in ("h", "a"):
        for shot in shots.get(side) or []:
            result = str(shot.get("result", ""))
            if result == "Goal":
                items.append({"minute": _minute_from_text(shot["minute"]), "side": side, "own": False})
            elif result == "OwnGoal":
                items.append({"minute": _minute_from_text(shot["minute"]),
                              "side": "a" if side == "h" else "h", "own": True})
    return _resolve_goal_sides(items, expected)


# ------------------------------------------------------------------ 3 · FotMob
def _goals_fotmob(fixture, home, away, expected, names, ctx):
    match_id = _fotmob_find_match(fixture, home, away, expected, names, ctx)
    details = _fotmob_fetch("/matchDetails", {"matchId": str(match_id)})
    general = details.get("general", {})
    header = details.get("header", {})
    if str(general.get("matchId")) != str(match_id) or int(general.get("leagueId", 0)) != FOTMOB_LEAGUE_ID:
        raise ValueError("FotMob match identity/league mismatch")
    if not general.get("finished") or not header.get("status", {}).get("finished"):
        raise ValueError("FotMob match is not confirmed finished")
    if (_fotmob_team_name(general.get("homeTeam", {}), names),
            _fotmob_team_name(general.get("awayTeam", {}), names)) != (home, away):
        raise ValueError("FotMob teams differ from FPL fixture")
    if abs((_fotmob_utc(general["matchTimeUTCDate"]) - _fotmob_utc(fixture["kickoff_time"])).total_seconds()) > 18 * 3600:
        raise ValueError("FotMob kickoff timestamp mismatch")
    header_teams = header.get("teams", [])
    if len(header_teams) != 2 or tuple(int(x["score"]) for x in header_teams) != expected:
        raise ValueError("FotMob final score differs from FPL")
    return _fotmob_parse_verified_goals(details, expected)


# ------------------------------------------------------------------ 4 · FBref (best effort; often Cloudflare-blocked)
def _fbref_get(url: str, ctx: dict) -> str:
    wait = 6.5 - (time.time() - ctx.get("fbref_last", 0.0))  # FBref's published rate limit is strict
    if wait > 0:
        time.sleep(wait)
    response = requests.get(url, headers={**HEADERS, "User-Agent": BROWSER_UA, "Accept-Language": "en-GB,en;q=0.9"},
                            timeout=30)
    ctx["fbref_last"] = time.time()
    if response.status_code != 200:
        raise RuntimeError(f"FBref HTTP {response.status_code} (often blocked by Cloudflare)")
    return response.text


def _fbref_report_link(schedule_html: str, home, away, expected, names) -> str:
    found = set()
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", schedule_html, flags=re.S):
        cells = {m.group(1): m.group(2) for m in
                 re.finditer(r'<t[dh][^>]*data-stat="([a-z_]+)"[^>]*>(.*?)</t[dh]>', row, flags=re.S)}
        if "home_team" not in cells or "away_team" not in cells or "score" not in cells:
            continue
        plain = lambda cell: html_lib.unescape(re.sub(r"<[^>]+>", "", cell)).strip()
        score = re.search(r"(\d+)\s*[–-]\s*(\d+)", plain(cells["score"]))
        link = re.search(r'href="(/en/matches/[^"]+)"', cells.get("match_report", "") + cells["score"])
        if not score or not link:
            continue
        try:
            if (_fotmob_team_name(plain(cells["home_team"]), names),
                    _fotmob_team_name(plain(cells["away_team"]), names)) != (home, away):
                continue
        except ValueError:
            continue
        if (int(score.group(1)), int(score.group(2))) == expected:
            found.add(link.group(1))
    if len(found) != 1:
        raise ValueError(f"FBref schedule matched {len(found)} reports for {home} vs {away}")
    return "https://fbref.com" + next(iter(found))


def _fbref_goal_items(report_html: str) -> list[dict]:
    parts = re.split(r'<div class="event (a|b)">', report_html)
    items = []
    for index in range(1, len(parts) - 1, 2):
        side, chunk = parts[index], parts[index + 1][:700]
        icon = re.search(r'event_icon\s+(goal|own_goal|penalty_goal)(?![\w-])', chunk)
        if not icon:
            continue
        text = html_lib.unescape(re.sub(r"<[^>]+>", " ", chunk))
        minute = re.search(r"(\d+(?:\s*\+\s*\d+)?)\s*['’′]", text)
        if not minute:
            raise ValueError("FBref goal without a minute")
        items.append({"minute": _minute_from_text(minute.group(1)), "side": "h" if side == "a" else "a",
                      "own": icon.group(1) == "own_goal"})
    return items


def _goals_fbref(fixture, home, away, expected, names, ctx):
    if "fbref:schedule" not in ctx:
        ctx["fbref:schedule"] = _fbref_get(
            "https://fbref.com/en/comps/9/schedule/Premier-League-Scores-and-Fixtures", ctx)
    url = _fbref_report_link(ctx["fbref:schedule"], home, away, expected, names)
    return _resolve_goal_sides(_fbref_goal_items(_fbref_get(url, ctx)), expected)


# ------------------------------------------------------------------ 5 · live website (real browser)
def _browser_html(url: str, timeout_ms: int = 45000) -> str:
    def run() -> str:
        with sync_playwright() as playwright:
            options: dict[str, Any] = {"headless": True}
            executable = shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome")
            if executable:
                options["executable_path"] = executable
            browser = playwright.chromium.launch(**options)
            try:
                page = browser.new_context(user_agent=BROWSER_UA, locale="en-GB").new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                page.wait_for_timeout(2500)
                return page.content()
            finally:
                browser.close()
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(run).result()


def _next_data(page_html: str) -> dict:
    found = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page_html, flags=re.S)
    if not found:
        raise ValueError("page has no embedded match data")
    return json.loads(found.group(1))


def _walk_dicts(node: Any):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk_dicts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk_dicts(value)


def _goals_website(fixture, home, away, expected, names, ctx):
    """Opens FotMob's public website in a real browser (no API key) and reads the page's embedded data."""
    if "web:league" not in ctx:
        ctx["web:league"] = _next_data(_browser_html("https://www.fotmob.com/leagues/47/fixtures/premier-league"))
    found = {}
    for item in _walk_dicts(ctx["web:league"]):
        if not (isinstance(item.get("home"), dict) and isinstance(item.get("away"), dict)
                and isinstance(item.get("status"), dict) and item.get("pageUrl")):
            continue
        try:
            if (_fotmob_team_name(item["home"], names), _fotmob_team_name(item["away"], names)) != (home, away):
                continue
            score = re.search(r"(\d+)\s*-\s*(\d+)", str(item["status"].get("scoreStr", "")))
            if not score or (int(score.group(1)), int(score.group(2))) != expected:
                continue
            found[str(item["pageUrl"]).split("#")[0]] = item
        except (ValueError, TypeError, KeyError):
            continue
    if len(found) != 1:
        raise ValueError(f"FotMob website lists {len(found)} matching fixtures for {home} vs {away}")
    page = _next_data(_browser_html("https://www.fotmob.com" + next(iter(found))))
    facts = next((d["matchFacts"] for d in _walk_dicts(page) if isinstance(d.get("matchFacts"), dict)), None)
    if facts is None:
        raise ValueError("FotMob match page has no match facts")
    return _fotmob_parse_verified_goals({"content": {"matchFacts": facts}}, expected)


_GOAL_PROVIDERS = {"ESPN": _goals_espn, "Understat": _goals_understat, "FotMob": _goals_fotmob,
                   "FBref": _goals_fbref, "Website": _goals_website}


def _verified_fotmob_fixture(fixture: dict, home: str, away: str, expected: tuple[int, int],
                             names: dict[str, str], day_cache: dict,
                             archive: Path) -> dict[str, float]:
    """Name kept for compatibility: tries every goal-minute source in order. Whatever source answers,
    the goals must reproduce the official FPL score before they are used or stored."""
    archive.mkdir(parents=True, exist_ok=True)
    used = day_cache.setdefault("used", set())
    fixture_id = str(fixture["id"])
    cache_path = archive / f"fpl_{fixture_id}.json"
    override_path = archive.parent / "manual_goal_overrides.json"
    if override_path.exists():  # {"<fpl fixture id>": [{"minute": 23, "side": "h"}, ...]}
        try:
            manual = json.loads(override_path.read_text(encoding="utf-8")).get(fixture_id)
        except (OSError, ValueError, AttributeError):
            manual = None
        if manual is not None:
            goals = [{"minute": float(item["minute"]), "side": str(item["side"])} for item in manual]
            minutes = _timeline_from_verified_goals(goals, expected)  # still must equal the FPL score
            used.add("Manual")
            return minutes
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if (cached.get("fixture_id") == fixture_id and cached.get("home") == home and cached.get("away") == away
                    and tuple(cached.get("score", [])) == expected and cached.get("kickoff") == fixture.get("kickoff_time")
                    and cached.get("provider") in GOAL_SOURCES and cached.get("schema_version") == 2):
                minutes = _timeline_from_verified_goals(cached["goals"], expected)
                used.add(str(cached["provider"]))
                return minutes
        except (ValueError, OSError, KeyError, TypeError):
            pass
    down = day_cache.setdefault("down", set())
    hard = day_cache.setdefault("hard_failures", {})
    errors = []
    for name in _goal_source_order():
        if name in down:
            continue
        try:
            goals = _GOAL_PROVIDERS[name](fixture, home, away, expected, names, day_cache)
            minutes = _timeline_from_verified_goals(goals, expected)
        except (requests.RequestException, RuntimeError) as error:  # source unreachable / blocked / needs a key
            hard[name] = hard.get(name, 0) + 1
            if hard[name] >= 3:
                down.add(name)
                print(f"GAME STATE: {name} unavailable ({error}); skipping it for the rest of this run.")
            errors.append(f"{name}: {error}")
            continue
        except (ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
            errors.append(f"{name}: {error}")
            continue
        hard[name] = 0
        stored = {"schema_version": 2, "time_basis": "regulation_90", "provider": name,
                  "fixture_id": fixture_id, "kickoff": fixture.get("kickoff_time"),
                  "home": home, "away": away, "score": list(expected), "goals": goals}
        temp = cache_path.with_suffix(".tmp")
        temp.write_text(json.dumps(stored, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(cache_path)
        used.add(name)
        return minutes
    raise ValueError("no source could verify this match -> " + " | ".join(errors)[:400])


def load_game_state_data(boot, gw, cache_dir, fixtures=None):
    """Live FPL fixtures + goal minutes from ESPN -> Understat -> FotMob -> FBref -> live website.
    Every match is verified against the official FPL score and stored permanently."""
    requested = _finished_fpl_fixtures(boot, gw, fixtures)
    names = _fotmob_name_map(boot)
    team_names = teams_table(boot).set_index("id")["name"].to_dict()
    archive = Path(cache_dir) / "verified_fotmob_events"
    day_cache: dict = {}
    totals = {n: {"winning": 0.0, "drawing": 0.0, "losing": 0.0, "matches": 0} for n in team_names.values()}
    newly_fetched = 0
    failures = []
    for fixture in sorted(requested, key=lambda item: item["kickoff_time"]):
        home, away = team_names[fixture["team_h"]], team_names[fixture["team_a"]]
        expected = (int(fixture["team_h_score"]), int(fixture["team_a_score"]))
        was_cached = (archive / f"fpl_{fixture['id']}.json").exists()
        try:
            minutes = _verified_fotmob_fixture(fixture, home, away, expected, names, day_cache, archive)
        except (ValueError, KeyError, TypeError, RuntimeError, requests.RequestException) as error:
            failures.append(f"fixture {fixture['id']} ({home} {expected[0]}-{expected[1]} {away}): {error}")
            continue
        if not was_cached:
            newly_fetched += 1
            time.sleep(0.5)
        totals[home]["winning"] += minutes["winning"]
        totals[home]["drawing"] += minutes["drawing"]
        totals[home]["losing"] += minutes["losing"]
        totals[away]["winning"] += minutes["losing"]
        totals[away]["drawing"] += minutes["drawing"]
        totals[away]["losing"] += minutes["winning"]
        totals[home]["matches"] += 1
        totals[away]["matches"] += 1
    if failures:
        shown = "; ".join(failures[:5]) + (f"; ... and {len(failures) - 5} more" if len(failures) > 5 else "")
        raise ValueError(
            f"{len(failures)} fixture(s) could not be verified: {shown}. To fix one by hand, add it to "
            f"{Path(cache_dir) / 'manual_goal_overrides.json'} as "
            '{"<fixture id>": [{"minute": 23, "side": "h"}, {"minute": 71, "side": "a"}]} '
            "(h = home goal, a = away goal; the goal counts must equal the FPL score).")
    rows = []
    for team, value in totals.items():
        if value["matches"] == 0:
            raise ValueError(f"{team} has no completed matches in GW1-GW{gw}")
        total_minutes = 90.0 * value["matches"]
        row = {"team": team, "matches": value["matches"]}
        for key in ("winning", "drawing", "losing"):
            row[key] = value[key] / total_minutes * 100.0
        if abs(row["winning"] + row["drawing"] + row["losing"] - 100.0) > 1e-6:
            raise ValueError(f"Game-state shares for {team} do not total 100%")
        rows.append(row)
    output = pd.DataFrame(rows).sort_values(
        ["winning", "drawing", "losing"], ascending=[False, False, True]).reset_index(drop=True)
    output.attrs["verified_fixture_count"] = len(requested)
    output.attrs["matches_by_team"] = {r["team"]: r["matches"] for r in rows}
    output.attrs["providers"] = sorted(day_cache.get("used") or {"unknown"})
    print(f"GAME STATE: {len(requested)} fixtures verified ({newly_fetched} newly fetched, "
          f"{len(requested) - newly_fetched} from permanent cache). Sources used: {', '.join(output.attrs['providers'])}.")
    return output


def draw_game_state_chart(df, title, subtitle, footer, out, logos=None, short=None,
                          channel=CHANNEL, brand_logo=None, note=None, layout="1"):
    logos, short = logos or {}, short or {}
    colours = {"losing": "#E67B87", "drawing": "#F2B366", "winning": "#49B675"}
    rows = []
    for _, record in df.iterrows():
        team = str(record["team"])
        badge = _html_image(logos.get(team), "team-badge", team, short.get(team, team[:3]))
        cells = [f'<td><div class="team">{badge}<span class="team-name" data-text>{_html_text(team)}</span></div></td>']
        for key in ("losing", "drawing", "winning"):
            value = float(record[key])
            if not math.isfinite(value) or not 0 <= value <= 100:
                raise ValueError(f"Invalid {key} percentage for {team}")
            cells.append(f'<td><div class="state-cell"><div class="state-track"><div class="state-bar" '
                         f'style="width:{value:.6f}%;background:{colours[key]}"></div></div>'
                         f'<span class="state-value" data-text>{value:.0f}%</span></div></td>')
        rows.append('<tr>' + "".join(cells) + '</tr>')
    headers = ['TEAM', 'LOSING', 'DRAWING', 'WINNING']
    table = ('<table class="game-state"><colgroup><col style="width:25%"><col style="width:25%">'
             '<col style="width:25%"><col style="width:25%"></colgroup><thead><tr>'
             + "".join(f'<th scope="col" data-text>{heading}</th>' for heading in headers)
             + '</tr></thead><tbody>' + "".join(rows) + '</tbody></table>')
    blocks = [(f"MOST TIME {key.upper()}", colours[key],
               [f"{getattr(row, 'team')}: {getattr(row, key):.0f}%" for row in df.nlargest(3, key).itertuples()])
              for key in ('winning', 'drawing', 'losing')]
    document = _html_document(title, subtitle, table, blocks, footer, note, channel, brand_logo)
    _export_html_png(document, out, subtitle)


def _game_state_post(df, gw, channel, label, season=None, provisional=False):
    top_win = df.nlargest(1, "winning").iloc[0]
    top_draw = df.nlargest(1, "drawing").iloc[0]
    top_lose = df.nlargest(1, "losing").iloc[0]
    when = f"GW{gw}" + (" (provisional)" if provisional else "")
    hooks = ("Who controls games? \U0001F440", "Who's really in command? \U0001F3AF", "Results vs reality \U0001F914")
    hook = hooks[gw % len(hooks)]
    body = (f"{top_win['team']} have led for {top_win['winning']:.0f}% of their match time, "
            f"{top_draw['team']} have been level for {top_draw['drawing']:.0f}%, "
            f"and {top_lose['team']} have trailed for {top_lose['losing']:.0f}%.")
    tags = "#FPL #FantasyPremierLeague #PremierLeague #FPLStats"
    return _fit_x_caption([
        f"\u26BD Game state after {when}: {body} {hook}\n\n{tags}",
        f"\u26BD Game state after {when}: {body}\n\n{tags}",
        f"\u26BD Game state after {when}: {top_win['team']} led {top_win['winning']:.0f}% of the time, "
        f"{top_lose['team']} trailed {top_lose['losing']:.0f}%.\n\n#FPL #PremierLeague #FPLStats",
    ])

def game_state_main(argv=None):
    args = parse(argv)
    root_dir = resolve_out_dir(args.out_dir)
    out_dir = root_dir / "GAME_STATE"
    asset_dir = root_dir / "_assets"
    out_dir.mkdir(parents=True, exist_ok=True)
    boot = fpl_bootstrap()
    period = reporting_period(boot, fpl_fixtures())
    gw = period["gameweek"]
    if gw == 0:
        print("No finished gameweek; GAME_STATE not generated.")
        return None
    try:
        df = load_game_state_data(boot, gw, asset_dir / "gamestate_match_cache", period["fixtures"])
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, requests.RequestException) as error:
        print(f"GAME STATE not regenerated: {error}")
        print("Prior images are archives only; no current output is returned. Re-run once FPL/FotMob data is available.")
        (out_dir / "status.json").write_text(json.dumps({"current": False,
            "requested_range": period["range"], "error": str(error)}, indent=2), encoding="utf-8")
        return None
    team_info = teams_table(boot)
    short = dict(zip(team_info["name"], team_info["short_name"]))
    logos = {} if args.no_logos else load_logos(boot, asset_dir / "badges")
    load_fonts(asset_dir / "fonts")
    logo = resolve_logo(args.logo, asset_dir)
    season = period["season"]
    title = "PREMIER LEAGUE GAME STATE"
    subtitle = f"Time losing / drawing / winning | {season} | {period['range']}"
    if period["provisional"]:
        subtitle += " | Provisional FPL scores"
    footer = (f"{args.channel} | FPL API + {' / '.join(df.attrs['providers'])} verified | "
              f"{period['range']} | {dt.date.today():%d.%m.%Y}")
    note = f"All {len(period['fixtures'])} timelines verified. Regulation minutes only (90-minute cap; stoppage excluded)."
    with tempfile.TemporaryDirectory(prefix="gamestate_", dir=str(root_dir)) as temp:
        temp_dir = Path(temp)
        outputs = _output_paths(temp_dir)
        texts = _text_paths(temp_dir)
        draw_game_state_chart(df, title, subtitle, footer, str(outputs["1"]),
                              logos, short, args.channel, logo, note, layout="1")
        _save_text(texts["1"], _game_state_post(
            df, gw, args.channel, "All 20 teams", period["season"], period["provisional"]))
        _save_report_metadata(temp_dir / "1.metadata.json", period, {
            "report": "GAME_STATE", "team_count": len(df),
            "verified_fixture_count": df.attrs["verified_fixture_count"],
            "matches_by_team": df.attrs["matches_by_team"],
            "goal_providers": df.attrs["providers"],
            "time_basis": "regulation_90", "percentages_sum_to_100": True,
        })
        for generated in temp_dir.iterdir():
            generated.replace(out_dir / generated.name)
    for old_name in ("1A.png", "1B.png", "1A.txt", "1B.txt"):
        (out_dir / old_name).unlink(missing_ok=True)
    (out_dir / "status.json").write_text(json.dumps({"current": True, "gameweek": gw, "verified_fixture_count": df.attrs["verified_fixture_count"]}, indent=2), encoding="utf-8")
    print(f"GAME STATE: full 20-team page updated through GW{gw}.")
    if in_colab():
        display(IPImage(str(out_dir / "1.png")))
    return _output_paths(out_dir)

def diagnose_game_state():
    """Read-only checklist: probes EVERY goal-minute source on the latest match, then all fixtures."""
    boot = fpl_bootstrap()
    period = reporting_period(boot, fpl_fixtures())
    gw = period["gameweek"]
    print(f"1. FPL OK: completed through GW{gw}, {period['fixture_count']} fixtures")
    if gw == 0:
        return
    names = _fotmob_name_map(boot)
    team_names = teams_table(boot).set_index("id")["name"].to_dict()
    sample = max(period["fixtures"], key=lambda item: item["kickoff_time"])
    home, away = team_names[sample["team_h"]], team_names[sample["team_a"]]
    expected = (int(sample["team_h_score"]), int(sample["team_a_score"]))
    print(f"2. FotMob key loaded: {bool(FOTMOB_KEY)} | source order: {' > '.join(_goal_source_order())}")
    print(f"3. Probing each source with {home} {expected[0]}-{expected[1]} {away} ...")
    context: dict = {}
    for name in _goal_source_order():
        try:
            goals = _GOAL_PROVIDERS[name](sample, home, away, expected, names, context)
            _timeline_from_verified_goals(goals, expected)
            print(f"   {name}: OK - goal minutes {[int(goal['minute']) for goal in goals]}")
        except Exception as error:
            print(f"   {name}: FAILED - {error}")
    print("4. Verifying every fixture (first working source per match) ...")
    try:
        frame = load_game_state_data(boot, gw, resolve_out_dir(None) / "_assets" / "gamestate_match_cache",
                                     period["fixtures"])
        print(f"   OK: {len(frame)} teams ready. Run run_all(force=True) to draw the PNG.")
    except Exception as error:
        print(f"   FAILED: {error}")
