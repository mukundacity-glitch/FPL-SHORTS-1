import datetime as dt
import difflib
import io
import json
import re
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd
import requests
from matplotlib.font_manager import FontProperties
from PIL import Image

FPL_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; fpl-vortex-xg/3.0)"}

import os


def _secret(name, default=""):
    """Read a Colab Secret (key icon, left sidebar) or an environment variable."""
    try:
        from google.colab import userdata
        value = userdata.get(name)
        if value:
            return value
    except Exception:
        pass
    return os.environ.get(name, default)


# Optional. Sent ONLY to FotMob, never to FPL/Understat/badge requests.
FOTMOB_KEY = _secret("FOTMOB_API_KEY")
FOTMOB_KEY_HEADER = _secret("FOTMOB_KEY_HEADER", "x-api-key")
DRIVE_FOLDER = "/content/drive/MyDrive/FPL_xG_Mix"
CHANNEL = "FPL VORTEX"
X_HANDLE = "@FPLVORTEXM"
YOUTUBE_HANDLE = "@FPLVORTEX"
BADGE_URLS = [  # tried in order; letter badge is used if all fail
    "https://resources.premierleague.com/premierleague/badges/70/t{code}.png",
    "https://resources.premierleague.com/premierleague/badges/t{code}.png",
    "https://resources.premierleague.com/premierleague25/badges/70/t{code}.png",
]

# (column, label, colour) - stacking order left to right
CATS_SITUATION = [
    ("regular_play", "Regular Play", "#27AE60"),
    ("free_kicks", "Free Kicks", "#8E68D6"),
    ("penalties", "Penalties", "#E56B7B"),
    ("corners", "Corners", "#3B82F6"),
    ("throw_ins", "Throw-ins", "#45B5AA"),
    ("fast_breaks", "Fast Breaks", "#F28C38"),
    ("other", "Other", "#BDBDBD"),
]
CATS_POSITION = [
    ("forwards", "Forwards", "#27AE60"),
    ("midfielders", "Midfielders", "#3B82F6"),
    ("defenders", "Defenders", "#F28C38"),
    ("goalkeepers", "Goalkeepers", "#8E68D6"),
]

UNDERSTAT_MAP = {
    "OpenPlay": "regular_play",
    "DirectFreekick": "free_kicks",
    "Penalty": "penalties",
    "FromCorner": "corners",
    "SetPiece": "other",
}
ALIASES = {  # Understat name -> FPL name (the rest is fuzzy-matched)
    "Manchester City": "Man City",
    "Manchester United": "Man Utd",
    "Newcastle United": "Newcastle",
    "Wolverhampton Wanderers": "Wolves",
    "Tottenham": "Spurs",
    "Nottingham Forest": "Nott'm Forest",
}

BG, INK, GRID = "#F4EFE4", "#111827", "#D9D2C3"
BRAND_BG, GOOD, BAD = "#0B1B3A", "#1E8E4E", "#C0392B"

FONT_BASE = "https://raw.githubusercontent.com/google/fonts/main/ofl/"
FONT_FILES = {  # Bebas Neue for the title, Poppins for everything else
    "title": "bebasneue/BebasNeue-Regular.ttf",
    "reg": "poppins/Poppins-Regular.ttf",
    "semi": "poppins/Poppins-SemiBold.ttf",
    "bold": "poppins/Poppins-Bold.ttf",
}
FONTS = {}
DEFAULT_LOGO = "https://drive.google.com/file/d/17RWQXfSOrrCpMt9JbXz6z1J94JSaPQ2Z/view?usp=drivesdk"


def load_fonts(font_dir):
    """Download (once) and load the fonts. Falls back to the browser default."""
    FONTS.clear()
    d = Path(font_dir)
    d.mkdir(parents=True, exist_ok=True)
    for key, rel in FONT_FILES.items():
        f = d / Path(rel).name
        if not f.exists():
            try:
                r = requests.get(FONT_BASE + rel, headers=HEADERS, timeout=30)
                r.raise_for_status()
                if r.content[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
                    raise ValueError("not a font file")
                f.write_bytes(r.content)
            except Exception as e:
                print(f"Font {f.name} unavailable ({e}) - using default font.")
                continue
        try:
            FONTS[key] = FontProperties(fname=str(f))
        except Exception:
            pass


def resolve_logo(arg, cache_dir):
    """Local path, or a Google Drive link / file id. Cached after first download."""
    if not arg or str(arg).lower() == "none":
        return None
    if Path(str(arg)).exists():
        return Path(str(arg))
    m = re.search(r"/d/([A-Za-z0-9_-]+)", str(arg)) or re.search(r"id=([A-Za-z0-9_-]+)", str(arg))
    file_id = m.group(1) if m else str(arg)
    cache = Path(cache_dir) / ("brand_logo_" + re.sub(r"[^A-Za-z0-9]", "_", file_id)[-30:] + ".png")
    if cache.exists():
        return cache
    data = None
    try:  # works if the file is shared as "anyone with the link"
        r = requests.get("https://drive.google.com/uc", headers=HEADERS, timeout=30,
                         params={"export": "download", "id": file_id})
        if r.ok and r.headers.get("content-type", "").startswith("image"):
            data = r.content
    except requests.RequestException:
        pass
    if data is None and in_colab():  # private file: use your own Google login
        try:
            from google.colab import auth
            from googleapiclient.discovery import build
            from googleapiclient.http import MediaIoBaseDownload
            auth.authenticate_user()
            svc = build("drive", "v3", cache_discovery=False)
            buf = io.BytesIO()
            dl = MediaIoBaseDownload(buf, svc.files().get_media(fileId=file_id))
            done = False
            while not done:
                _, done = dl.next_chunk()
            data = buf.getvalue()
        except Exception as e:
            print(f"Could not download logo from Drive: {e}")
    if data is None:
        print("Logo not downloaded - using the channel-name text instead.")
        return None
    try:
        Image.open(io.BytesIO(data)).convert("RGBA").save(cache)
        return cache
    except Exception:
        print("Downloaded logo file is not a readable image.")
        return None


X_LIMIT = 280  # Standard X post length target


def x_len(text):
    """Approximate X's weighted length: emoji and symbols count as 2."""
    return sum(2 if ord(c) >= 0x2600 else 1 for c in text)


# ------------------------------------------------------------- environment --
def in_colab():
    try:
        import google.colab  # noqa: F401
        return True
    except ImportError:
        return False


def resolve_out_dir(arg):
    if arg:
        d = Path(arg)
    elif in_colab():
        from google.colab import drive
        if not Path("/content/drive/MyDrive").exists():
            drive.mount("/content/drive")
        d = Path(DRIVE_FOLDER)
    else:
        d = Path(".")
    d.mkdir(parents=True, exist_ok=True)
    return d


# -------------------------------------------------------------------- data --
def get_json(url, extra_headers=None, retries=4):
    """Live request with retries (the old offline archive reader is gone)."""
    last = None
    for attempt in range(retries):
        try:
            headers = dict(HEADERS)
            if extra_headers:
                headers.update(extra_headers)
            response = requests.get(url, headers=headers, timeout=30)
            if response.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"HTTP {response.status_code}")
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as error:
            last = error
            time.sleep(2 ** attempt)
    raise RuntimeError(f"{url} failed after {retries} attempts: {last}")


def fpl_bootstrap():
    return _RUN_BOOT if globals().get("_RUN_BOOT") is not None else get_json(FPL_URL)


def fpl_fixtures() -> list[dict]:
    fixtures = _RUN_FIXTURES if globals().get("_RUN_FIXTURES") is not None else get_json("https://fantasy.premierleague.com/api/fixtures/")
    if not isinstance(fixtures, list):
        raise ValueError("FPL fixtures did not return a list")
    if len({fixture["id"] for fixture in fixtures}) != len(fixtures):
        raise ValueError("FPL fixtures contain duplicate match IDs")
    return fixtures


def fixture_has_ended(fixture: dict) -> bool:
    if not (fixture.get("finished") or fixture.get("finished_provisional")):
        return False
    if fixture.get("team_h_score") is None or fixture.get("team_a_score") is None:
        return False
    kickoff = fixture.get("kickoff_time")
    if not kickoff:
        return False
    kickoff_time = dt.datetime.fromisoformat(kickoff.replace("Z", "+00:00"))
    return kickoff_time <= dt.datetime.now(dt.timezone.utc)


def reporting_period(boot: dict, fixtures: list[dict]) -> dict:
    event_lookup = {int(event["id"]): event for event in boot["events"]}
    included = []
    latest = 0
    for event_id in sorted(event_lookup):
        games = [fixture for fixture in fixtures
                 if fixture.get("event") == event_id and fixture.get("kickoff_time")]  # no kickoff = postponed/TBC
        event = event_lookup[event_id]
        if not games:
            if event.get("finished") and event.get("data_checked"):
                latest = event_id
                continue
            break
        if not all(fixture_has_ended(fixture) for fixture in games):
            break
        included.extend(games)
        latest = event_id
    provisional = any(
        not event_lookup[int(fixture["event"])].get("data_checked")
        or not fixture.get("finished") for fixture in included
    )
    year = season_start_year(boot)
    return {
        "gameweek": latest,
        "range": f"GW1–GW{latest}" if latest else "No completed gameweek",
        "season": f"{year}–{str(year + 1)[2:]}",
        "fixtures": included,
        "fixture_count": len(included),
        "provisional": provisional,
        "status": "Provisional FPL data" if provisional else "FPL data checked",
        "cutoff_utc": max((fixture["kickoff_time"] for fixture in included), default=None),
        "retrieved_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "unassigned_fixtures": sum(fixture.get("event") is None for fixture in fixtures),
    }


def period_metadata(period: dict) -> dict:
    return {key: value for key, value in period.items() if key != "fixtures"}


def _validate_event_statistics(payload: dict, games: list[dict], fields: tuple[str, ...]) -> dict[int, dict]:
    records = payload.get("elements")
    if not isinstance(records, list) or not records:
        raise ValueError("FPL gameweek statistics are missing")
    records_by_id = {int(record["id"]): record for record in records}
    if len(records_by_id) != len(records):
        raise ValueError("Duplicate FPL player statistics")
    appearances = set()
    fixture_ids = {int(fixture["id"]) for fixture in games}
    for record in records:
        stats = record.get("stats", {})
        for field in fields:
            value = stats.get(field)
            if value is None or not np.isfinite(float(value)) or float(value) < 0:
                raise ValueError(f"Missing/invalid {field} for player {record['id']}")
        for explanation in record.get("explain", []):
            if int(explanation["fixture"]) not in fixture_ids:
                raise ValueError("FPL live data includes a fixture outside its gameweek")
            if any(item.get("identifier") == "minutes" and float(item.get("value", 0)) > 0
                   for item in explanation.get("stats", [])):
                appearances.add(int(explanation["fixture"]))
    if appearances != fixture_ids:
        raise ValueError("Player statistics have not arrived for every completed fixture")
    for field in ("goals_scored", "defensive_contribution"):
        if field not in fields:
            continue
        expected = {}
        for fixture in games:
            fixture_stats = fixture.get("stats", [])
            matching = [item for item in fixture_stats if item.get("identifier") == field]
            if not matching:
                total_goals = int(fixture["team_h_score"]) + int(fixture["team_a_score"])
                if field == "goals_scored":
                    own = sum(float(entry["value"]) for item in fixture_stats
                              if item.get("identifier") == "own_goals"
                              for entry in item.get("h", []) + item.get("a", []))
                    if total_goals == 0 or own == total_goals:  # 0-0, or every goal was an own goal
                        continue
                raise ValueError(f"Fixture {fixture['id']} has no {field} validation data")
            for item in matching:
                for entry in item.get("h", []) + item.get("a", []):
                    player_id = int(entry["element"])
                    expected[player_id] = expected.get(player_id, 0) + float(entry["value"])
        for player_id in set(records_by_id) | set(expected):
            record = records_by_id.get(player_id)
            actual = float(record["stats"][field]) if record else 0.0
            if actual != expected.get(player_id, 0.0):
                raise ValueError(f"Fixture/live {field} mismatch for player {player_id}")
    if "goals_scored" in fields:
        goals = sum(float(record["stats"]["goals_scored"]) for record in records)
        own_goals = sum(float(record["stats"].get("own_goals", 0)) for record in records)
        official_goals = sum(fixture["team_h_score"] + fixture["team_a_score"] for fixture in games)
        if goals + own_goals != official_goals:
            raise ValueError("FPL live goal totals have not caught up with final scores")
    if "expected_goals" in fields and sum(float(record["stats"]["expected_goals"]) for record in records) <= 0:
        raise ValueError("Completed fixtures have no published xG data")
    return records_by_id


def cumulative_player_bootstrap(boot: dict, period: dict, fields: tuple[str, ...], cache_dir: Path) -> dict:
    if not period["gameweek"]:
        raise ValueError("No complete gameweek available")
    event_ids = sorted({int(fixture["event"]) for fixture in period["fixtures"]})
    cache_dir.mkdir(parents=True, exist_ok=True)

    checked_events = {int(event["id"]) for event in boot["events"] if event.get("data_checked")}

    def fetch_event(event_id: int) -> tuple[int, dict]:
        games = [fixture for fixture in period["fixtures"] if fixture["event"] == event_id]
        cache_file = cache_dir / f"{season_start_year(boot)}_GW{event_id}.v2.json"
        if event_id in checked_events and cache_file.exists():
            try:  # only FPL-checked (final) gameweeks are ever read back from disk
                wrapper = json.loads(cache_file.read_text(encoding="utf-8"))
                if wrapper.get("data_checked") is True:
                    _validate_event_statistics(wrapper["payload"], games, fields)
                    return event_id, wrapper["payload"]
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass  # unreadable/invalid cache: fetch fresh below
        payload = get_json(f"https://fantasy.premierleague.com/api/event/{event_id}/live/")
        _validate_event_statistics(payload, games, fields)
        if event_id in checked_events:
            try:
                temporary = cache_file.with_suffix(".tmp")
                temporary.write_text(json.dumps({"data_checked": True, "payload": payload}), encoding="utf-8")
                temporary.replace(cache_file)
            except OSError:
                pass
        return event_id, payload

    totals = {int(player["id"]): {field: 0.0 for field in fields} for player in boot["elements"]}
    with ThreadPoolExecutor(max_workers=4) as executor:
        for event_id, payload in executor.map(fetch_event, event_ids):
            for record in payload["elements"]:
                player_totals = totals.get(int(record["id"]))
                if player_totals is None:
                    if any(float(record["stats"][field]) > 0 for field in fields):
                        raise ValueError(f"Historical player {record['id']} missing from bootstrap")
                    continue
                for field in fields:
                    player_totals[field] += float(record["stats"][field])
    limited_boot = dict(boot)
    limited_boot["elements"] = [dict(player, **totals[int(player["id"])]) for player in boot["elements"]]
    limited_boot["report_period"] = period_metadata(period)
    return limited_boot


def _save_report_metadata(path: Path, period: dict, figures: dict) -> None:
    metadata = dict(period_metadata(period), **figures)
    path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _fit_x_caption(candidates: list[str]) -> str:
    for candidate in candidates:
        if x_len(candidate) <= X_LIMIT:
            return candidate
    raise ValueError("The data-driven caption exceeds X's 280-character limit")


def season_start_year(boot):
    return int(boot["events"][0]["deadline_time"][:4])


def teams_table(boot):
    return pd.DataFrame(boot["teams"])[["id", "code", "name", "short_name"]]


def mix_fpl_position(boot):
    """Team xG by position, plus xG total, goals and top contributor."""
    el = pd.DataFrame(boot["elements"])
    el["xg"] = pd.to_numeric(el["expected_goals"], errors="coerce").fillna(0.0)
    el["goals"] = pd.to_numeric(el["goals_scored"], errors="coerce").fillna(0.0)
    piv = el.pivot_table(index="team", columns="element_type", values="xg",
                         aggfunc="sum", fill_value=0.0)
    for t in (1, 2, 3, 4):
        if t not in piv.columns:
            piv[t] = 0.0
    piv = piv.rename(columns={1: "goalkeepers", 2: "defenders",
                              3: "midfielders", 4: "forwards"})
    agg = el.groupby("team").agg(xg_total=("xg", "sum"), goals=("goals", "sum"))
    top = (el.sort_values("xg", ascending=False).groupby("team").head(1)
           .set_index("team"))
    piv = piv.join(agg)
    piv["top_player"] = top["web_name"]
    piv["top_share"] = (top["xg"] / piv["xg_total"].replace(0, np.nan) * 100).fillna(0)
    teams = teams_table(boot).set_index("id")
    piv.insert(0, "team", teams.loc[piv.index, "name"].values)
    return piv.reset_index(drop=True), CATS_POSITION


def _match_fpl_name(name, fpl_names):
    if name in ALIASES and ALIASES[name] in fpl_names:
        return ALIASES[name]
    if name in fpl_names:
        return name
    m = difflib.get_close_matches(name, fpl_names, n=1, cutoff=0.6)
    return m[0] if m else None


def mix_understat(boot):
    season = season_start_year(boot)
    xhr = {"X-Requested-With": "XMLHttpRequest"}
    league = get_json(f"https://understat.com/getLeagueData/EPL/{season}", xhr)
    names = [t["title"] for t in league["teams"].values()]
    fpl_names = teams_table(boot)["name"].tolist()
    rows, unmatched = [], []
    for n in names:
        fpl_name = _match_fpl_name(n, fpl_names)
        if fpl_name is None:
            unmatched.append(n)
            continue
        data = get_json(
            f"https://understat.com/getTeamData/{n.replace(' ', '_')}/{season}", xhr)
        sit = data["statistics"]["situation"]
        row = {"team": fpl_name}
        for k, col in UNDERSTAT_MAP.items():
            row[col] = float(sit.get(k, {}).get("xG", 0) or 0)
        rows.append(row)
    if unmatched:
        raise RuntimeError(f"Could not match Understat teams to FPL names: "
                           f"{unmatched}. Add them to ALIASES.")
    return pd.DataFrame(rows), CATS_SITUATION


def prepare(df, cats, sort="xg"):
    df = df.copy()
    cols_all = [c[0] for c in cats]
    for c in cols_all:
        if c not in df.columns:
            df[c] = 0.0
    extra = [c for c in df.columns if c not in cols_all + ["team"]]
    df[cols_all] = df[cols_all].fillna(0).astype(float)
    cats = [c for c in cats if df[c[0]].sum() > 0]
    if not cats:
        raise ValueError("All xG categories are zero; nothing to chart yet.")
    cols = [c[0] for c in cats]
    total = df[cols].sum(axis=1)
    shares = df[cols].div(total.replace(0, np.nan), axis=0).fillna(0) * 100
    shares.insert(0, "team", df["team"].values)
    for c in extra:
        shares[c] = df[c].values
    has_extra = {"xg_total", "goals"}.issubset(shares.columns)
    if has_extra:
        shares["diff"] = shares["goals"] - shares["xg_total"]
    key = cols[0]
    if has_extra and sort == "xg":
        key = "xg_total"
    elif has_extra and sort == "diff":
        key = "diff"
    shares = shares.sort_values(key, ascending=False).reset_index(drop=True)
    return shares, cats


# ------------------------------------------------------------------ badges --
def fetch_logo(code, cache_dir):
    """Use only club-code-matched official crests. Reject corrupt cache entries."""
    cache = Path(cache_dir); cache.mkdir(parents=True, exist_ok=True)
    f = cache / f"t{code}.png"
    def decode(data):
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            if image.width < 10 or image.height < 10:
                raise ValueError('Invalid crest dimensions')
            return np.asarray(image.convert('RGBA')).copy()
    if f.exists():
        try: return decode(f.read_bytes())
        except (OSError, ValueError): f.unlink(missing_ok=True)
    for url in BADGE_URLS:
        try:
            response = requests.get(url.format(code=code), headers=HEADERS, timeout=(5, 12))
            response.raise_for_status()
            pixels = decode(response.content)
            # Atomic cache replacement; no invalid files left behind.
            tmp = f.with_suffix('.pending.png'); Image.fromarray(pixels).save(tmp, 'PNG'); tmp.replace(f)
            return pixels
        except (requests.RequestException, OSError, ValueError):
            continue
    print(f'Club crest unavailable: official code {code}; no substituted logo.')
    return None


def load_logos(boot, cache_dir):
    teams = list(teams_table(boot).itertuples(index=False))
    with ThreadPoolExecutor(max_workers=6) as pool:
        logos = list(pool.map(lambda row: fetch_logo(row.code, cache_dir), teams))
    result = {row.name: crest for row, crest in zip(teams, logos)}
    missing = [name for name, crest in result.items() if crest is None]
    if missing: print('Missing official club crests: ' + ', '.join(missing))
    return result


# ------------------------------------------------------------ headshots / UI --
PLAYER_PHOTO_URLS = (
    "https://resources.premierleague.com/premierleague25/photos/players/110x140/{code}.png",
    "https://resources.premierleague.com/premierleague/photos/players/110x140/p{code}.png",
)


def top_three_by_team(boot, metric="expected_goals"):
    """Preserves player identity from FPL bootstrap rather than matching on names."""
    elements = pd.DataFrame(boot["elements"]).copy()
    if metric not in elements.columns:
        raise ValueError(f"FPL bootstrap has no {metric!r} column")
    elements["metric"] = pd.to_numeric(elements[metric], errors="coerce").fillna(0.0)
    elements = elements[elements["element_type"].isin((2, 3, 4))].copy()
    elements = elements.sort_values(["metric", "id"], ascending=[False, True])
    by_id = teams_table(boot).set_index("id")["name"].to_dict()
    role_names = {1: "goalkeepers", 2: "defenders", 3: "midfielders", 4: "forwards"}
    result = {}
    for team_id, group in elements.groupby("team", sort=False):
        result[by_id[int(team_id)]] = [
            {"id": int(rec.id), "name": str(rec.web_name), "price": getattr(rec, "now_cost", None), "own": getattr(rec, "selected_by_percent", None), "value": float(rec.metric),
             "code": str(getattr(rec, "code", "")),
             "photo": str(getattr(rec, "photo", "")),
             "role": role_names[int(rec.element_type)]}
            for rec in group.head(3).itertuples(index=False)
        ]
    return result


def fetch_player_photo(player, cache_dir):
    image_code = re.sub(r"\.(?:png|jpg|jpeg)$", "", player.get("photo", ""), flags=re.I)
    if not image_code.isdigit():
        image_code = str(player.get("code", ""))
    if not image_code.isdigit():
        return None
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    cached = cache_dir / f"player_{image_code}.png"
    if cached.exists():
        try:
            return np.asarray(Image.open(cached).convert("RGBA"))
        except (OSError, ValueError):
            cached.unlink(missing_ok=True)
    for pattern in PLAYER_PHOTO_URLS:
        try:
            response = requests.get(pattern.format(code=image_code), headers=HEADERS, timeout=9)
            response.raise_for_status()
            if not response.headers.get("content-type", "").lower().startswith("image/"):
                continue
            with Image.open(io.BytesIO(response.content)) as image:
                rgba = image.convert("RGBA")
                rgba.save(cached)
                return np.asarray(rgba)
        except (OSError, ValueError, requests.RequestException):
            continue
    return None


def load_player_photos(top_players, cache_dir, workers=10):
    players = {str(p.get("photo") or p.get("code")): p
               for team in top_players.values() for p in team}
    photographs = {}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(fetch_player_photo, p, cache_dir): key
                   for key, p in players.items()}
        for future in as_completed(futures):
            key = futures[future]
            try:
                photographs[key] = future.result()
            except Exception as exc:
                print(f"Portrait unavailable for {key}: {exc}")
                photographs[key] = None
    loaded = sum(picture is not None for picture in photographs.values())
    print(f"Player portraits cached/loaded: {loaded}/{len(players)}; missing ones use initials.")
    return photographs


def crop_headshot(array):
    if array is None:
        return None
    h, w = array.shape[:2]
    x0 = int(w * 0.16)
    x1 = int(w * 0.84)
    y0 = int(h * 0.02)
    y1 = int(h * 0.58)
    if x1 <= x0 or y1 <= y0:
        return array
    return array[y0:y1, x0:x1]


def parse(argv=None):
    import argparse
    p = argparse.ArgumentParser(description="FPL VORTEX xG mix chart")
    p.add_argument("--source", choices=["fpl", "understat", "csv"], default="fpl")
    p.add_argument("--csv")
    p.add_argument("--csv-source", default="Opta")
    p.add_argument("--sort", choices=["xg", "share", "diff"], default="xg",
                   help="xg = total xG, share = first category share, diff = G-xG")
    p.add_argument("--channel", default=CHANNEL)
    p.add_argument("--logo", default=DEFAULT_LOGO,
                   help="Drive link / file id / local path, or 'none'")
    p.add_argument("--out-dir", default=None, help="folder (default: Drive in Colab)")
    p.add_argument("--no-logos", action="store_true")
    p.add_argument("--no-photos", action="store_true", help="skip player photo downloads")
    args, _ = p.parse_known_args(argv)  # ignores Colab's hidden -f argument
    return args


# ============================ HTML REPORT ENGINE (1 page per report) ============================
import base64
import math
import shutil
import subprocess
import sys
from html import escape as html_escape
from typing import Any
from PIL.PngImagePlugin import PngInfo
from playwright.sync_api import sync_playwright
from IPython.display import Image as IPImage, display


def clear_report_folder(out_dir: Path | str) -> None:
    report_dir = Path(out_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    # Keep the last full-page report until its replacement is generated.
    for old_name in ("1A.png", "1B.png", "1A.txt", "1B.txt"):
        old_path = report_dir / old_name
        if old_path.is_file() and not old_path.is_symlink():
            old_path.unlink()


def _output_paths(out_dir):
    return {"1": Path(out_dir) / "1.png"}


def _text_paths(out_dir):
    return {"1": Path(out_dir) / "1.txt"}


def _xg_post_for_section(segment, gw, channel, label, season=None, provisional=False):
    lead = segment.nlargest(1, "xg_total").iloc[0]
    over = segment.nlargest(1, "diff").iloc[0]
    under = segment.nsmallest(1, "diff").iloc[0]
    when = f"GW{gw}" + (" (provisional)" if provisional else "")
    hooks = ("Who regresses next? \U0001F440", "Luck or finishing? \U0001F914", "Spot the FPL edge \U0001F3AF")
    hook = hooks[gw % len(hooks)]
    top = f"{lead['team']} top the table with {lead['xg_total']:.1f} xG."
    scored = f"{over['team']} have scored {over['goals']:.0f} from {over['xg_total']:.1f} xG ({over['diff']:+.1f})"
    if under["diff"] < 0:
        short = f"while {under['team']} are {abs(under['diff']):.1f} goals short of theirs."
    else:
        short = f"while {under['team']} have only {under['diff']:+.1f} on xG."
    tags = "#FPL #FantasyPremierLeague #xG #PremierLeague"
    return _fit_x_caption([
        f"\U0001F4CA xG check after {when}: {top} {scored}, {short} {hook}\n\n{tags}",
        f"\U0001F4CA xG after {when}: {top} {scored}, {short}\n\n{tags}",
        f"\U0001F4CA xG after {when}: {top} {scored}.\n\n#FPL #xG #PremierLeague",
        f"\U0001F4CA xG after {when}: {top}\n\n#FPL #xG #PremierLeague",
    ])

def _defcon_post_for_section(segment, gw, channel, label, season=None, top_players=None, provisional=False):
    lead = segment.nlargest(1, "actions").iloc[0]
    rate = segment.nlargest(1, "actions90").iloc[0]
    ranked_players = sorted(
        (dict(player, team=team) for team, players in (top_players or {}).items() for player in players),
        key=lambda player: (-float(player["value"]), str(player["name"])),
    )
    when = f"GW{gw}" + (" (provisional)" if provisional else "")
    hooks = ("Who's worth a DEF/MID punt? \U0001F3AF", "Cheap points hiding here \U0001F440", "Know your DEFCON picks \U0001F4A1")
    hook = hooks[gw % len(hooks)]
    team_line = (f"{lead['team']} lead on defensive actions ({lead['actions']:.0f}), "
                 f"{rate['team']} lead per 90 ({rate['actions90']:.1f}).")
    player_line = (f"Top player: {ranked_players[0]['name']} with {ranked_players[0]['value']:.0f} actions."
                   if ranked_players else "")
    tags = "#FPL #DEFCON #FantasyPremierLeague #PremierLeague"
    return _fit_x_caption([
        f"\U0001F6E1 DEFCON after {when}: {team_line} {player_line} {hook}\n\n{tags}",
        f"\U0001F6E1 DEFCON after {when}: {team_line} {player_line}\n\n{tags}",
        f"\U0001F6E1 DEFCON after {when}: {team_line}\n\n{tags}",
        f"\U0001F6E1 DEFCON after {when}: {lead['team']} lead on defensive actions ({lead['actions']:.0f}).\n\n#FPL #DEFCON",
    ]).replace("  ", " ")

def _save_text(path, text):
    path = Path(path)
    path.write_text(text, encoding="utf-8")
    return path


HTML_DESIGN_WIDTH = 1440
PNG_EXPORT_WIDTH = 3840

REPORT_CSS = r'''
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; background: #F4EFE4; color: #111827; }
body { font-family: Poppins, Arial, sans-serif; font-size: 26px; }
.report { width: 100%; max-width: 1440px; margin: 0 auto; padding: 28px 32px 30px; }
.brand { display: flex; align-items: center; gap: 26px; margin-bottom: 20px; }
.brand-logo { display: block; width: min(320px, 36vw); height: auto; object-fit: contain; }
.brand-name { font-size: clamp(32px, 2.64vw, 38px); font-weight: 700; color: #0B1B3A; }
.brand-fallback { font-size: 68px; color: #1E8E4E; line-height: 1; }
h1 { margin: 0 0 12px; font-family: BebasNeue, Impact, sans-serif;
     font-size: clamp(48px, 4.167vw, 60px); line-height: 1.08; font-weight: 400;
     text-align: center; overflow-wrap: anywhere; }
.subtitle { margin: 0 auto 24px; font-size: clamp(28px, 2.222vw, 32px);
            line-height: 1.25; text-align: center; color: #374151; }
table { width: 100%; border-collapse: collapse; table-layout: fixed; }
th, td { padding: 6px 4px; vertical-align: middle; border-bottom: 1px solid #D9D2C3;
         word-wrap: break-word; overflow-wrap: anywhere; }
th { padding-top: 12px; padding-bottom: 12px; font-size: 26px; font-weight: 700;
     line-height: 1.2; text-align: center; border-bottom-width: 2px; }
td { font-size: 26px; line-height: 1.2; }
tr:nth-child(odd) td { background: #EDE8DE; }
.rank { text-align: center; font-size: 22px; }
.team { display: flex; align-items: center; gap: 10px; min-width: 0; }
.team-badge { width: 42px; height: 46px; flex: 0 0 42px; object-fit: contain; }
.team-fallback { width: 42px; flex: 0 0 42px; font-size: 20px; font-weight: 700; text-align: center; }
.team-name { min-width: 0; font-size: 26px; line-height: 1.2; }
.metric { text-align: center; font-variant-numeric: tabular-nums; }
.metric-positive { color: #1E8E4E; font-weight: 700; }
.metric-negative { color: #C0392B; font-weight: 700; }
.mix-track { display: flex; width: 100%; height: 24px; }
.mix-segment { display: block; flex: 0 0 auto; }
.mix-labels { display: grid; grid-template-columns: repeat(var(--category-count), minmax(0, 1fr));
              gap: 4px; margin-top: 4px; text-align: center; }
.mix-pct { font-size: 20px; font-weight: 700; line-height: 1.2; }
.contributors { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.player { display: flex; align-items: center; gap: 6px; min-width: 0; }
.player-photo { display: block; flex: 0 0 36px; width: 36px; height: 50px; object-fit: contain; }
.player-fallback { flex: 0 0 36px; width: 36px; font-size: 20px; text-align: center; color: #536074; }
.player-copy { min-width: 0; flex: 1; }
.player-name { font-size: 20px; font-weight: 700; line-height: 1.16; word-wrap: break-word;
               overflow-wrap: anywhere; }
.player-value { margin-top: 4px; font-size: 22px; font-weight: 700; line-height: 1.18;
                overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.legend { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 12px 24px;
          padding: 18px 4px 8px; font-size: 22px; }
.legend-item { display: inline-flex; align-items: center; gap: 10px; }
.swatch { width: 20px; height: 12px; flex: 0 0 20px; }
.summaries { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
             gap: 24px; margin-top: 18px; text-align: center; }
.summary h2 { margin: 0 0 9px; font-size: 24px; line-height: 1.35; font-weight: 700; }
.summary ul { list-style: none; margin: 0; padding: 0; }
.summary li { margin: 4px 0; font-size: 22px; line-height: 1.4; overflow-wrap: anywhere; }
footer { margin-top: 24px; text-align: center; }
.note { margin: 0 0 12px; font-size: 20px; line-height: 1.4; color: #5E6670; }
.source { margin: 0 0 12px; font-size: 20px; line-height: 1.35; font-weight: 600; color: #536074; }
.social { display: flex; justify-content: center; flex-wrap: wrap; gap: 14px 64px; font-size: 22px; font-weight: 700; }
.social-item { display: inline-flex; align-items: center; gap: 12px; }
.social-icon { width: 28px; height: 28px; flex: 0 0 28px; }
.game-state th, .game-state td { padding: 7px 10px; }
.game-state .team-name { font-size: 26px; }
.state-cell { display: grid; grid-template-columns: minmax(0, 1fr) 62px; align-items: center; gap: 12px; }
.state-track { width: 100%; min-width: 0; height: 24px; }
.state-bar { height: 100%; }
.state-value { font-size: 26px; font-weight: 700; text-align: left; font-variant-numeric: tabular-nums; }
[data-text] { word-wrap: break-word; overflow-wrap: anywhere; }
@media (max-width: 1100px) {
  .report { padding: 20px; }
  .contributors { gap: 6px; }
  .player { flex-direction: column; gap: 4px; text-align: center; }
  .player-photo, .player-fallback { flex-basis: auto; }
  .team { flex-wrap: wrap; }
  th { font-size: 24px; }
  .state-cell { grid-template-columns: minmax(0, 1fr); gap: 5px; }
  .summaries { gap: 14px; }
}
@media (max-width: 650px) {
  .brand { flex-wrap: wrap; justify-content: center; gap: 12px; }
  .brand-logo { width: min(320px, 76vw); }
  .contributors { grid-template-columns: minmax(0, 1fr); gap: 12px; }
  .summaries { grid-template-columns: minmax(0, 1fr); }
  .team-badge { width: 28px; height: 34px; flex-basis: 28px; }
  .legend { justify-content: center; }
}
'''


def _html_image_uri(image) -> str | None:
    if image is None:
        return None
    buffer = io.BytesIO()
    if isinstance(image, (str, Path)):
        path = Path(image)
        if not path.is_file():
            return None
        with Image.open(path) as opened:
            opened.convert("RGBA").save(buffer, format="PNG")
    else:
        Image.fromarray(np.asarray(image).astype(np.uint8)).convert("RGBA").save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _html_fonts() -> str:
    css = []
    for key, family, weight in (("title", "BebasNeue", 400), ("reg", "Poppins", 400),
                                ("semi", "Poppins", 600), ("bold", "Poppins", 700)):
        properties = FONTS.get(key)
        path = Path(properties.get_file()) if properties and properties.get_file() else None
        if path and path.is_file():
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            css.append(f"@font-face{{font-family:'{family}';font-weight:{weight};"
                       f"src:url(data:font/ttf;base64,{encoded}) format('truetype');font-display:block;}}")
    return "\n".join(css)


def _html_text(value) -> str:
    return html_escape(str(value), quote=True)


def _html_image(image, class_name: str, label: str, fallback: str = "") -> str:
    uri = _html_image_uri(image)
    if uri:
        return f'<img class="{class_name}" src="{uri}" alt="{_html_text(label)}">'
    return f'<span class="{class_name.replace("photo", "fallback").replace("badge", "fallback")}">{_html_text(fallback)}</span>'


def _html_summaries(blocks: list[tuple]) -> str:
    sections = []
    for heading, colour, lines in blocks:
        items = "".join(f'<li data-text>{_html_text(line)}</li>' for line in lines)
        sections.append(f'<section class="summary"><h2 data-text style="color:{colour}">'
                        f'{_html_text(heading)}</h2><ul>{items}</ul></section>')
    return '<div class="summaries">' + "".join(sections) + '</div>'


def _html_document(title: str, subtitle: str, table: str, blocks: list[tuple], footer: str,
                   note: str | None, channel: str, brand_logo, legend: str = "") -> str:
    logo = _html_image(brand_logo, "brand-logo", channel, "◆") if brand_logo else '<span class="brand-fallback">◆</span>'
    x_icon = '<svg class="social-icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="#111827" d="M18.9 2H22l-6.8 7.8L23.2 22h-6.3l-4.9-6.5L6.3 22H3.2l7.3-8.4L.8 2h6.5l4.4 5.8L18.9 2zm-1.1 18h1.7L6.4 3.9H4.6L17.8 20z"/></svg>'
    yt_icon = '<svg class="social-icon" viewBox="0 0 28 22" aria-hidden="true"><rect width="28" height="22" rx="4" fill="#ED1D24"/><path d="M11 6L20 11L11 16z" fill="white"/></svg>'
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{_html_text(title)}</title><style>{_html_fonts()}\n{REPORT_CSS}</style></head><body>'
            f'<main class="report"><div class="brand">{logo}<span class="brand-name" data-text>{_html_text(channel)}</span></div>'
            f'<h1 data-text>{_html_text(title.upper())}</h1><p class="subtitle" data-text>{_html_text(subtitle)}</p>'
            f'{table}{legend}{_html_summaries(blocks)}<footer>'
            f'<p class="note" data-text>{_html_text(note or "")}</p><p class="source" data-text>{_html_text(footer)}</p>'
            f'<div class="social"><span class="social-item">{x_icon}<span data-text>{_html_text(X_HANDLE)}</span></span>'
            f'<span class="social-item">{yt_icon}<span data-text>{_html_text(YOUTUBE_HANDLE)}</span></span></div>'
            '</footer></main></body></html>')


def _export_html_png(document: str, out: str, subtitle: str) -> None:
    output = Path(out)
    output.parent.mkdir(parents=True, exist_ok=True)
    html_path = output.with_suffix(".html")
    html_path.write_text(document, encoding="utf-8")

    def render() -> dict:
        with sync_playwright() as playwright:
            launch_options: dict[str, Any] = {"headless": True}
            executable = shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome")
            if executable:
                launch_options["executable_path"] = executable
            try:
                browser = playwright.chromium.launch(**launch_options)
            except Exception as error:
                if not any(message in str(error) for message in ("Executable doesn't exist", "Host system is missing dependencies", "error while loading shared libraries")):
                    raise RuntimeError(f"Chromium could not start: {error}") from error
                command = [sys.executable, "-m", "playwright", "install", "--with-deps", "chromium", "--only-shell"]
                subprocess.run(command, check=True)
                browser = playwright.chromium.launch(**launch_options)
            try:
                context = browser.new_context(viewport={"width": HTML_DESIGN_WIDTH, "height": 1000},
                                              device_scale_factor=PNG_EXPORT_WIDTH / HTML_DESIGN_WIDTH)
                page = context.new_page()
                page.set_content(document, wait_until="load")
                page.evaluate("""async () => {
                    await document.fonts.ready;
                    await Promise.all(Array.from(document.images).map(image => image.decode()));
                }""")
                audit = page.evaluate("""() => {
                    const report = document.querySelector('.report');
                    const canvas = report.getBoundingClientRect();
                    const boxes = [];
                    const issues = [];
                    for (const element of document.querySelectorAll('[data-text]')) {
                        const range = document.createRange();
                        range.selectNodeContents(element);
                        const text = element.textContent.trim();
                        const parent = element.closest('td,th,.summary,footer,.brand') || report;
                        const allowed = parent.getBoundingClientRect();
                        for (const rect of range.getClientRects()) {
                            if (!text || rect.width === 0 || rect.height === 0) continue;
                            if (rect.left < canvas.left - 1 || rect.right > canvas.right + 1 ||
                                rect.top < canvas.top - 1 || rect.bottom > canvas.bottom + 1 ||
                                rect.left < allowed.left - 1 || rect.right > allowed.right + 1 ||
                                rect.top < allowed.top - 1 || rect.bottom > allowed.bottom + 1) {
                                issues.push('Out of bounds: ' + text);
                            }
                            boxes.push({text, left:rect.left, right:rect.right, top:rect.top, bottom:rect.bottom, element});
                        }
                    }
                    for (let first = 0; first < boxes.length; first++) {
                        for (let second = first + 1; second < boxes.length; second++) {
                            const a = boxes[first], b = boxes[second];
                            if (a.element === b.element) continue;
                            const overlapWidth = Math.min(a.right,b.right)-Math.max(a.left,b.left);
                            const overlapHeight = Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
                            if (overlapWidth > 1 && overlapHeight > 1) issues.push('Text overlap: '+a.text+' / '+b.text);
                        }
                    }
                    for (const image of document.querySelectorAll('img')) {
                        const rect = image.getBoundingClientRect();
                        if (rect.left < canvas.left - 1 || rect.right > canvas.right + 1 ||
                            rect.top < canvas.top - 1 || rect.bottom > canvas.bottom + 1) issues.push('Image outside canvas: '+image.alt);
                        for (const box of boxes) {
                            if (Math.min(rect.right,box.right)-Math.max(rect.left,box.left) > 1 &&
                                Math.min(rect.bottom,box.bottom)-Math.max(rect.top,box.top) > 1) issues.push('Image/text overlap: '+image.alt+' / '+box.text);
                        }
                    }
                    if (document.documentElement.scrollWidth > window.innerWidth + 1) issues.push('Horizontal overflow');
                    return {width:canvas.width,height:canvas.height,rows:document.querySelectorAll('tbody tr').length,
                            issues:[...new Set(issues)],
                            fonts:Object.fromEntries(['h1','.subtitle','th','.team-name','.player-name','.note','.source']
                                .map(selector=>[selector,document.querySelector(selector)?getComputedStyle(document.querySelector(selector)).fontSize:null]))};
                }""")
                if audit["issues"]:
                    raise ValueError("PNG layout validation failed: " + "; ".join(audit["issues"][:8]))
                if audit["height"] * PNG_EXPORT_WIDTH / HTML_DESIGN_WIDTH > 30000:
                    raise ValueError("The report is too tall for one PNG; inspect unusually long input text")
                png_bytes = page.screenshot(full_page=True, type="png", animations="disabled")
            finally:
                browser.close()
        metadata = PngInfo()
        metadata.add_text("Description", subtitle)
        with Image.open(io.BytesIO(png_bytes)) as image:
            if image.width != PNG_EXPORT_WIDTH:
                raise ValueError(f"Unexpected PNG width {image.width}; expected {PNG_EXPORT_WIDTH}")
            temporary = output.with_suffix(".pending.png")
            image.save(temporary, format="PNG", pnginfo=metadata)
        temporary.replace(output)
        return audit

    # Colab runs an asyncio loop; the browser's synchronous API uses its own worker.
    with ThreadPoolExecutor(max_workers=1) as executor:
        audit = executor.submit(render).result()
    output.with_suffix(".layout.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(f"Saved {output}: {audit['rows']} rows; layout bounds and overlap checks passed.")



def _draw_ranked_chart(shares, cats, title, subtitle, footer, out, logos=None, short=None,
                       channel=CHANNEL, brand_logo=None, note=None, top_players=None, photos=None,
                       mode="xg", layout="1", rank_offset=0):
    logos, short = logos or {}, short or {}
    top_players, photos = top_players or {}, photos or {}
    is_xg = mode == "xg" and {"xg_total", "goals", "diff"}.issubset(shares.columns)
    is_defcon = mode == "defcon"
    role_colours = {str(category): colour for category, _, colour in cats}
    widths = [3, 19, 16, 6, 7, 7, 42] if is_xg else [3, 19, 18, 10, 6, 44] if is_defcon else [3, 20, 32, 45]
    headers = ["#", "TEAM", "MIX (%)"]
    headers += ["xG", "GOALS", "G−xG"] if is_xg else ["ACTIONS", "/90"] if is_defcon else []
    headers += ["TOP 3 xG CONTRIBUTORS" if is_xg else "TOP 3 DEFCON CONTRIBUTORS" if is_defcon else "TOP 3 CONTRIBUTORS"]
    rows = []
    for index, (_, record) in enumerate(shares.iterrows()):
        team = str(record["team"])
        badge = _html_image(logos.get(team), "team-badge", team, short.get(team, team[:3]))
        cells = [f'<td class="rank"><span data-text>{rank_offset + index + 1}</span></td>',
                 f'<td><div class="team">{badge}<span class="team-name" data-text>{_html_text(team)}</span></div></td>']
        segments, percentages = [], []
        for category, label, colour in cats:
            percentage = float(record[category])
            if not math.isfinite(percentage) or not -0.01 <= percentage <= 100.01:
                raise ValueError(f"Invalid positional percentage for {team}")
            segments.append(f'<span class="mix-segment" style="width:{max(0,percentage):.6f}%;background:{colour}"></span>')
            percentages.append(f'<span class="mix-pct" data-text title="{_html_text(label)}" style="color:{colour}">{percentage:.0f}%</span>')
        cells.append(f'<td><div class="mix-track">{"".join(segments)}</div>'
                     f'<div class="mix-labels" style="--category-count:{len(cats)}">{"".join(percentages)}</div></td>')
        if is_xg:
            difference_class = "metric-positive" if record["diff"] >= 0 else "metric-negative"
            cells += [f'<td class="metric"><span data-text>{record["xg_total"]:.1f}</span></td>',
                      f'<td class="metric"><span data-text>{int(round(record["goals"]))}</span></td>',
                      f'<td class="metric {difference_class}"><span data-text>{record["diff"]:+.1f}</span></td>']
        elif is_defcon:
            cells += [f'<td class="metric"><span data-text>{int(round(record["actions"]))}</span></td>',
                      f'<td class="metric"><span data-text>{record["actions90"]:.1f}</span></td>']
        contributors = []
        for player in top_players.get(team, [])[:3]:
            name = str(player.get("name") or "Unknown")
            image_key = str(player.get("photo") or player.get("code"))
            initials = "".join(part[0] for part in name.split() if part)[:2]
            picture = _html_image(crop_headshot(photos.get(image_key)), "player-photo", name, initials)
            value = float(player.get("value", 0))
            value_text = f"{value:.1f} xG" if is_xg else f"{value:.0f} actions"
            colour = role_colours.get(str(player.get("role", "")), "#42526A")
            contributors.append(f'<div class="player">{picture}<div class="player-copy">'
                                f'<div class="player-name" data-text>{_html_text(name)}</div>'
                                f'<div class="player-value" data-text style="color:{colour}">{value_text}</div></div></div>')
        cells.append('<td><div class="contributors">' + "".join(contributors) + '</div></td>')
        rows.append('<tr>' + "".join(cells) + '</tr>')
    column_group = '<colgroup>' + "".join(f'<col style="width:{width}%">' for width in widths) + '</colgroup>'
    table = ('<table>' + column_group + '<thead><tr>' + "".join(f'<th scope="col" data-text>{_html_text(header)}</th>' for header in headers)
             + '</tr></thead><tbody>' + "".join(rows) + '</tbody></table>')
    blocks = []
    if is_xg:
        blocks = [
            ("RELIANT ON ONE PLAYER", GOOD, [f"{row.team}: {row.top_player} ({row.top_share:.0f}%)" for row in shares.nlargest(3, "top_share").itertuples()]),
            ("BEATING xG", GOOD, [f"{row.team}: {row.diff:+.1f} G−xG" for row in shares.nlargest(3, "diff").itertuples()]),
            ("BELOW xG", BAD, [f"{row.team}: {row.diff:+.1f} G−xG" for row in shares.nsmallest(3, "diff").itertuples()]),
        ]
    elif is_defcon:
        players = sorted([dict(player, team=team) for team, values in top_players.items() for player in values],
                         key=lambda player: player["value"], reverse=True)[:3]
        blocks = [
            ("MOST DEFCON ACTIONS", GOOD, [f"{row.team}: {int(row.actions)}" for row in shares.nlargest(3, "actions").itertuples()]),
            ("ACTIONS PER 90", "#3B82F6", [f"{row.team}: {row.actions90:.1f}" for row in shares.nlargest(3, "actions90").itertuples()]),
            ("TOP PLAYERS", "#8E68D6", [f"{player['name']} ({player['team']}): {int(player['value'])}" for player in players]),
        ]
    legend = '<div class="legend">' + "".join(
        f'<span class="legend-item"><span class="swatch" style="background:{colour}"></span><span data-text>{_html_text(label)}</span></span>'
        for _, label, colour in cats) + '</div>'
    document = _html_document(title, subtitle, table, blocks, footer, note, channel, brand_logo, legend)
    _export_html_png(document, out, subtitle)


def generate_xg_bundle(args):
    root_dir = resolve_out_dir(args.out_dir)
    out_dir = root_dir / "xG"
    asset_dir = root_dir / "_assets"
    clear_report_folder(out_dir)

    boot = fpl_bootstrap()
    period = reporting_period(boot, fpl_fixtures())
    gw = period["gameweek"]
    if gw == 0:
        print("No finished gameweek yet - nothing to chart.")
        return None

    period_boot = boot
    if args.source == "fpl":
        period_boot = cumulative_player_bootstrap(
            boot, period, ("minutes", "expected_goals", "goals_scored"), asset_dir / "fpl_event_data")
        df, cats = mix_fpl_position(period_boot)
        team_names_by_id = teams_table(boot).set_index("id")["name"].to_dict()
        official_goals = {name: 0 for name in team_names_by_id.values()}
        for fixture in period["fixtures"]:
            official_goals[team_names_by_id[int(fixture["team_h"])]] += int(fixture["team_h_score"])
            official_goals[team_names_by_id[int(fixture["team_a"])]] += int(fixture["team_a_score"])
        df["goals"] = df["team"].map(official_goals).astype(float)  # official, incl. own goals
        title, what, src = ("Who Creates Each Team's xG", "Cumulative team xG share by player position", "FPL API")
    elif args.source == "understat":
        df, cats = mix_understat(boot)
        title, what, src = ("How Teams Create xG", "Cumulative share of total xG by situation", "Understat")
    else:
        if not args.csv:
            raise SystemExit("--source csv needs --csv FILE")
        df, cats = pd.read_csv(args.csv), CATS_SITUATION
        title, what, src = ("How Teams Create xG", "Cumulative share of total xG by situation", args.csv_source)

    shares, cats = prepare(df, cats, args.sort)
    if len(shares) != len(boot["teams"]) or shares["team"].nunique() != len(boot["teams"]):
        raise ValueError("xG must contain every Premier League club exactly once")

    team_info = teams_table(boot)
    short = dict(zip(team_info["name"], team_info["short_name"]))
    logos = {} if args.no_logos else load_logos(boot, asset_dir / "badges")
    players = top_three_by_team(period_boot, "expected_goals")
    photos = {}  # Player portraits intentionally disabled
    load_fonts(asset_dir / "fonts")
    brand_logo = resolve_logo(args.logo, asset_dir)

    display_range = period["range"] if args.source == "fpl" else "Source season totals; cutoff unverified"
    subtitle_base = f"{what} | Premier League {period['season']} | {display_range}"
    if args.source == "fpl" and period["provisional"]:
        subtitle_base += " | Provisional"
    footer = f"{args.channel} | {src} | {display_range} | {dt.date.today():%d.%m.%Y}"
    note = ("Expected goals measure chance quality. xG is credited to each player's current club; "
            "goals are official team goals." if args.source == "fpl"
            else "Expected goals measure chance quality.")

    outputs = _output_paths(out_dir)
    texts = _text_paths(out_dir)

    _draw_ranked_chart(shares, cats, title, subtitle_base, footer, str(outputs['1']), logos, short,
                       args.channel, brand_logo, note, players, photos, mode="xg", layout="1", rank_offset=0)
    if args.source == "fpl":
        caption = _xg_post_for_section(shares, gw, args.channel, "All 20 teams", period["season"], period["provisional"])
    else:
        caption = _fit_x_caption([
            f"{args.channel} | Premier League xG {period['season']}\n"
            f"{src} season totals; the source's gameweek cutoff is unverified.\n"
            "Expected goals describe chance quality for Fantasy Premier League.\n#FPL #ExpectedGoals #PremierLeague"
        ])
    _save_text(texts['1'], caption)
    _save_report_metadata(out_dir / "1.metadata.json", period, {
        "report": "xG", "team_count": len(shares), "source": src,
        "source_cutoff_verified": args.source == "fpl",
        "total_xg": float(shares["xg_total"].sum()) if "xg_total" in shares else None,
        "total_goals": float(shares["goals"].sum()) if "goals" in shares else None,
    })
    clear_report_folder(out_dir)
    print(f"xG: {display_range}, {period['fixture_count']} FPL fixtures; {period['status']}.")
    if in_colab():
        display(IPImage(str(outputs['1'])))
    return outputs


def main(argv=None):
    return generate_xg_bundle(parse(argv))


# ----------------------------------------------------------- automation --
def needs_refresh(root_dir, period):
    """True if any report is missing, from an older GW, or was built on provisional
    data that FPL has since confirmed."""
    for folder in ("xG", "DEFCON", "GAME_STATE"):
        meta_path = Path(root_dir) / folder / "1.metadata.json"
        if not meta_path.exists():
            return True
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return True
        if (meta.get("gameweek") != period["gameweek"] or meta.get("provisional") != period["provisional"]
                or meta.get("fixture_count") != period["fixture_count"]):
            return True
    return False


_LAST_ALERT = {"text": None}


def notify(message):
    """Optional Telegram alert. Colab Secrets: TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID."""
    token, chat = _secret("TELEGRAM_BOT_TOKEN"), _secret("TELEGRAM_CHAT_ID")
    if not (token and chat) or message == _LAST_ALERT["text"]:
        return
    _LAST_ALERT["text"] = message
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": message[:3500]}, timeout=20)
    except requests.RequestException as error:
        print(f"Alert not sent: {error}")


def _write_run_status(root, payload):
    try:
        (Path(root) / "run_status.json").write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError as error:
        print(f"Could not write run_status.json: {error}")


def run_all(force=False):
    try:
        boot = fpl_bootstrap()
        period = reporting_period(boot, fpl_fixtures())
    except Exception as error:  # FPL down/updating: leave every existing output untouched
        print(f"FPL data unavailable, nothing changed: {error}")
        return None
    root = resolve_out_dir(None)
    if period["gameweek"] == 0:
        print("No completed gameweek yet.")
        return None
    if not force and not needs_refresh(root, period):
        print(f"Already current through {period['range']} ({period['status']}). Nothing to do.")
        return None
    print(f"Refreshing: {period['range']} | {period['status']} | {period['fixture_count']} fixtures")
    results = {}
    for name, function in (("xG", main), ("DEFCON", defcon_main), ("GAME_STATE", game_state_main)):
        try:
            results[name] = function()
        except Exception as error:  # one failing report must not block the others
            print(f"{name} FAILED: {error}")
            results[name] = None
    failed = [name for name, value in results.items() if value is None]
    reasons = {}
    if "GAME_STATE" in failed:
        try:
            state = json.loads((root / "GAME_STATE" / "status.json").read_text(encoding="utf-8"))
            reasons["GAME_STATE"] = str(state.get("error") or "see the GAME STATE message above")
        except (OSError, ValueError):
            reasons["GAME_STATE"] = "see the GAME STATE message above"
    print("All reports updated." if not failed else f"Not updated: {', '.join(failed)}")
    for name, reason in reasons.items():
        print(f"WHY {name} HAS NO NEW PNG: {reason}")
    _write_run_status(root, {
        "checked_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "range": period["range"], "status": period["status"],
        "updated": [n for n, v in results.items() if v is not None], "failed": failed,
        "reasons": reasons,
    })
    if failed:
        notify(f"FPL VORTEX: {period['range']} NOT updated: {', '.join(failed)}. "
               + " ".join(f"{k}: {v}" for k, v in reasons.items())[:600])
    else:
        notify(f"FPL VORTEX: {period['range']} updated ({period['status']}).")
    return results


def watch(interval_minutes=60, max_hours=11):
    """Optional: keep this Colab session checking for new data. Colab can still disconnect idle sessions."""
    deadline = time.time() + max_hours * 3600
    while True:
        try:
            run_all()
        except Exception as error:
            print(f"Check failed: {error}")
        if time.time() + interval_minutes * 60 > deadline:
            break
        time.sleep(interval_minutes * 60)
    print("Watch finished.")
