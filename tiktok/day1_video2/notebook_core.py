"""Math-only extraction of the user-owned Colab; see source_manifest.json."""
import argparse
import datetime as dt
import difflib
import io
import json
import random
import re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np
import pandas as pd
import requests
import matplotlib.pyplot as plt
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Rectangle, FancyBboxPatch, Polygon
from PIL import Image
HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; fpl-vortex-xg/3.0)'}
CATS_POSITION = [('forwards', 'Forwards', '#27AE60'), ('midfielders', 'Midfielders', '#3B82F6'), ('defenders', 'Defenders', '#F28C38'), ('goalkeepers', 'Goalkeepers', '#8E68D6')]

def get_json(url, extra_headers=None):
    h = dict(HEADERS)
    if extra_headers:
        h.update(extra_headers)
    r = requests.get(url, headers=h, timeout=30)
    r.raise_for_status()
    return r.json()

def fixture_has_ended(fixture: dict) -> bool:
    if not (fixture.get('finished') or fixture.get('finished_provisional')):
        return False
    if fixture.get('team_h_score') is None or fixture.get('team_a_score') is None:
        return False
    kickoff = fixture.get('kickoff_time')
    if not kickoff:
        return False
    kickoff_time = dt.datetime.fromisoformat(kickoff.replace('Z', '+00:00'))
    return kickoff_time <= dt.datetime.now(dt.timezone.utc)

def reporting_period(boot: dict, fixtures: list[dict]) -> dict:
    event_lookup = {int(event['id']): event for event in boot['events']}
    included = []
    latest = 0
    for event_id in sorted(event_lookup):
        games = [fixture for fixture in fixtures if fixture.get('event') == event_id]
        event = event_lookup[event_id]
        if not games:
            if event.get('finished') and event.get('data_checked'):
                latest = event_id
                continue
            break
        if not all((fixture_has_ended(fixture) for fixture in games)):
            break
        included.extend(games)
        latest = event_id
    provisional = any((not event_lookup[int(fixture['event'])].get('data_checked') or not fixture.get('finished') for fixture in included))
    year = season_start_year(boot)
    return {'gameweek': latest, 'range': f'GW1–GW{latest}' if latest else 'No completed gameweek', 'season': f'{year}–{str(year + 1)[2:]}', 'fixtures': included, 'fixture_count': len(included), 'provisional': provisional, 'status': 'Provisional FPL data' if provisional else 'FPL data checked', 'cutoff_utc': max((fixture['kickoff_time'] for fixture in included), default=None), 'retrieved_utc': dt.datetime.now(dt.timezone.utc).isoformat(), 'unassigned_fixtures': sum((fixture.get('event') is None for fixture in fixtures))}

def period_metadata(period: dict) -> dict:
    return {key: value for key, value in period.items() if key != 'fixtures'}

def _validate_event_statistics(payload: dict, games: list[dict], fields: tuple[str, ...]) -> dict[int, dict]:
    records = payload.get('elements')
    if not isinstance(records, list) or not records:
        raise ValueError('FPL gameweek statistics are missing')
    records_by_id = {int(record['id']): record for record in records}
    if len(records_by_id) != len(records):
        raise ValueError('Duplicate FPL player statistics')
    appearances = set()
    fixture_ids = {int(fixture['id']) for fixture in games}
    for record in records:
        stats = record.get('stats', {})
        for field in fields:
            value = stats.get(field)
            if value is None or not np.isfinite(float(value)) or float(value) < 0:
                raise ValueError(f"Missing/invalid {field} for player {record['id']}")
        for explanation in record.get('explain', []):
            if int(explanation['fixture']) not in fixture_ids:
                raise ValueError('FPL live data includes a fixture outside its gameweek')
            if any((item.get('identifier') == 'minutes' and float(item.get('value', 0)) > 0 for item in explanation.get('stats', []))):
                appearances.add(int(explanation['fixture']))
    if appearances != fixture_ids:
        raise ValueError('Player statistics have not arrived for every completed fixture')
    for field in ('goals_scored', 'defensive_contribution'):
        if field not in fields:
            continue
        expected = {}
        for fixture in games:
            fixture_stats = fixture.get('stats', [])
            matching = [item for item in fixture_stats if item.get('identifier') == field]
            if not matching:
                if field == 'goals_scored' and sum((fixture['team_h_score'], fixture['team_a_score'])) == 0:
                    continue
                raise ValueError(f"Fixture {fixture['id']} has no {field} validation data")
            for item in matching:
                for entry in item.get('h', []) + item.get('a', []):
                    player_id = int(entry['element'])
                    expected[player_id] = expected.get(player_id, 0) + float(entry['value'])
        for player_id in set(records_by_id) | set(expected):
            record = records_by_id.get(player_id)
            actual = float(record['stats'][field]) if record else 0.0
            if actual != expected.get(player_id, 0.0):
                raise ValueError(f'Fixture/live {field} mismatch for player {player_id}')
    if 'goals_scored' in fields:
        goals = sum((float(record['stats']['goals_scored']) for record in records))
        own_goals = sum((float(record['stats'].get('own_goals', 0)) for record in records))
        official_goals = sum((fixture['team_h_score'] + fixture['team_a_score'] for fixture in games))
        if goals + own_goals != official_goals:
            raise ValueError('FPL live goal totals have not caught up with final scores')
    if 'expected_goals' in fields and sum((float(record['stats']['expected_goals']) for record in records)) <= 0:
        raise ValueError('Completed fixtures have no published xG data')
    return records_by_id

def cumulative_player_bootstrap(boot: dict, period: dict, fields: tuple[str, ...], cache_dir: Path) -> dict:
    if not period['gameweek']:
        raise ValueError('No complete gameweek available')
    event_ids = sorted({int(fixture['event']) for fixture in period['fixtures']})
    cache_dir.mkdir(parents=True, exist_ok=True)

    def fetch_event(event_id: int) -> tuple[int, dict]:
        url = f'https://fantasy.premierleague.com/api/event/{event_id}/live/'
        payload = get_json(url)
        games = [fixture for fixture in period['fixtures'] if fixture['event'] == event_id]
        _validate_event_statistics(payload, games, fields)
        return (event_id, payload)
    totals = {int(player['id']): {field: 0.0 for field in fields} for player in boot['elements']}
    with ThreadPoolExecutor(max_workers=4) as executor:
        for event_id, payload in executor.map(fetch_event, event_ids):
            for record in payload['elements']:
                player_totals = totals.get(int(record['id']))
                if player_totals is None:
                    if any((float(record['stats'][field]) > 0 for field in fields)):
                        raise ValueError(f"Historical player {record['id']} missing from bootstrap")
                    continue
                for field in fields:
                    player_totals[field] += float(record['stats'][field])
            (cache_dir / f'{season_start_year(boot)}_GW{event_id}.json').write_text(json.dumps(payload), encoding='utf-8')
    limited_boot = dict(boot)
    limited_boot['elements'] = [dict(player, **totals[int(player['id'])]) for player in boot['elements']]
    limited_boot['report_period'] = period_metadata(period)
    return limited_boot

def season_start_year(boot):
    return int(boot['events'][0]['deadline_time'][:4])

def teams_table(boot):
    return pd.DataFrame(boot['teams'])[['id', 'code', 'name', 'short_name']]

def mix_fpl_position(boot):
    """Team xG by position, plus xG total, goals and top contributor."""
    el = pd.DataFrame(boot['elements'])
    el['xg'] = pd.to_numeric(el['expected_goals'], errors='coerce').fillna(0.0)
    el['goals'] = pd.to_numeric(el['goals_scored'], errors='coerce').fillna(0.0)
    piv = el.pivot_table(index='team', columns='element_type', values='xg', aggfunc='sum', fill_value=0.0)
    for t in (1, 2, 3, 4):
        if t not in piv.columns:
            piv[t] = 0.0
    piv = piv.rename(columns={1: 'goalkeepers', 2: 'defenders', 3: 'midfielders', 4: 'forwards'})
    agg = el.groupby('team').agg(xg_total=('xg', 'sum'), goals=('goals', 'sum'))
    top = el.sort_values('xg', ascending=False).groupby('team').head(1).set_index('team')
    piv = piv.join(agg)
    piv['top_player'] = top['web_name']
    piv['top_share'] = (top['xg'] / piv['xg_total'].replace(0, np.nan) * 100).fillna(0)
    teams = teams_table(boot).set_index('id')
    piv.insert(0, 'team', teams.loc[piv.index, 'name'].values)
    return (piv.reset_index(drop=True), CATS_POSITION)
import base64
import math
import shutil
import subprocess
import sys
from html import escape as html_escape
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from PIL.PngImagePlugin import PngInfo

def defcon_team_data(boot):
    players = pd.DataFrame(boot['elements']).copy()
    if 'element_type' not in players or 'minutes' not in players:
        raise ValueError('Required FPL player fields are missing')
    outfield = players[players['element_type'].isin((2, 3, 4))].copy()
    explicit = pd.to_numeric(outfield.get('defensive_contribution', pd.Series(dtype=float)), errors='coerce')
    if len(explicit) == len(outfield) and explicit.notna().any():
        outfield['defcon_actions'] = explicit.fillna(0)
        provenance = 'FPL defensive_contribution season actions'
    else:
        needed = {'clearances_blocks_interceptions', 'tackles', 'recoveries'}
        if not needed.issubset(outfield.columns):
            raise ValueError('No FPL DEFCON action data in bootstrap. Check API fields before publishing.')
        cbi = pd.to_numeric(outfield['clearances_blocks_interceptions'], errors='coerce').fillna(0)
        tackles = pd.to_numeric(outfield['tackles'], errors='coerce').fillna(0)
        recoveries = pd.to_numeric(outfield['recoveries'], errors='coerce').fillna(0)
        outfield['defcon_actions'] = cbi + tackles + np.where(outfield['element_type'].isin([3, 4]), recoveries, 0)
        provenance = 'FPL CBI + tackles (+ recoveries for MID/FWD)'
    outfield['mins'] = pd.to_numeric(outfield['minutes'], errors='coerce').fillna(0)
    position_names = {2: 'defenders', 3: 'midfielders', 4: 'forwards'}
    outfield['category'] = outfield['element_type'].map(position_names)
    totals = outfield.pivot_table(index='team', columns='category', values='defcon_actions', aggfunc='sum', fill_value=0)
    for position in position_names.values():
        if position not in totals:
            totals[position] = 0.0
    totals = totals[list(position_names.values())].copy()
    totals['actions'] = totals.sum(axis=1)
    totals['minutes'] = outfield.groupby('team')['mins'].sum()
    totals['actions90'] = (totals['actions'] * 90 / totals['minutes'].replace(0, np.nan)).fillna(0)
    names = teams_table(boot).set_index('id')['name']
    totals.insert(0, 'team', names.reindex(totals.index).values)
    team_players = {}
    sorted_players = outfield.sort_values(['defcon_actions', 'id'], ascending=[False, True])
    for team_id, group in sorted_players.groupby('team', sort=False):
        team_players[names.loc[team_id]] = [{'name': str(rec.web_name), 'value': float(rec.defcon_actions), 'code': str(getattr(rec, 'code', '')), 'photo': str(getattr(rec, 'photo', '')), 'role': position_names[int(rec.element_type)]} for rec in group.head(3).itertuples(index=False)]
    columns = [('defenders', 'DEF', '#27AE60'), ('midfielders', 'MID', '#3B82F6'), ('forwards', 'FWD', '#F28C38')]
    return (totals.reset_index(drop=True), columns, team_players, provenance)
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

def _timeline_from_verified_goals(goals: list[dict], expected: tuple[int, int]) -> dict[str, float]:
    if (sum((goal['side'] == 'h' for goal in goals)), sum((goal['side'] == 'a' for goal in goals))) != expected:
        raise ValueError('Archived goal totals do not match FPL score')
    totals = {'winning': 0.0, 'drawing': 0.0, 'losing': 0.0}
    home_score = away_score = 0
    previous = 0.0
    for goal in goals:
        minute = float(goal['minute'])
        if not np.isfinite(minute) or not previous <= minute <= 90:
            raise ValueError('Archived goals are not chronological within regulation')
        state = 'winning' if home_score > away_score else 'losing' if home_score < away_score else 'drawing'
        totals[state] += minute - previous
        if goal['side'] == 'h':
            home_score += 1
        elif goal['side'] == 'a':
            away_score += 1
        else:
            raise ValueError('Invalid archived scoring side')
        previous = minute
    state = 'winning' if home_score > away_score else 'losing' if home_score < away_score else 'drawing'
    totals[state] += 90.0 - previous
    if abs(sum(totals.values()) - 90.0) > 1e-07:
        raise ValueError('Goal states did not total 90 minutes')
    return totals
