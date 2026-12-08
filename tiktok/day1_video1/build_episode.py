"""Build Day 1's review and next-deadline outlook from fresh, identified sources."""
import argparse
import gzip
import hashlib
import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests
from forecast_validation import validate_model
from refresh_data import refresh, API, ROOT

MODEL_REPO = 'mukudahal/FPLVORTEX'


def fresh(value, now, hours=24):
    captured = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if not timedelta(0) <= now - captured <= timedelta(hours=hours):
        raise ValueError('Source is stale or future-dated')


def select_gameweeks(bootstrap, fixtures, now):
    events = bootstrap['events']
    completed = [e for e in events if e.get('finished') and e.get('data_checked')
                 and any(f.get('event') == e['id'] for f in fixtures)
                 and all(f.get('finished') for f in fixtures if f.get('event') == e['id'])]
    upcoming = [e for e in events if datetime.fromisoformat(e['deadline_time'].replace('Z', '+00:00')) > now]
    if not completed or not upcoming:
        raise ValueError('No confirmed review and upcoming deadline pair available')
    return max(completed, key=lambda e: e['id']), min(upcoming, key=lambda e: e['deadline_time'])


def github_api_get(session, url, **kwargs):
    # Send the runner token only to GitHub's API, never official FPL or raw assets.
    from urllib.parse import urlsplit
    target=urlsplit(url)
    if target.scheme!="https" or target.netloc!="api.github.com":
        raise ValueError("Invalid GitHub API host")
    token=os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    headers={"Accept":"application/vnd.github+json"}
    if token:headers["Authorization"]="Bearer "+token
    return session.get(url,headers=headers,allow_redirects=False,**kwargs)


def fetch_model(gameweek, now, session, *, deadline=None, season=None):
    api = f'https://api.github.com/repos/{MODEL_REPO}'
    response = github_api_get(session,f'{api}/commits/main', timeout=(10, 45))
    response.raise_for_status()
    commit = response.json()['sha']
    response = github_api_get(session,f'{api}/git/trees/{commit}', params={'recursive': '1'}, timeout=(10, 45))
    response.raise_for_status()
    tree = response.json()
    if tree.get('truncated'):
        raise ValueError('Incomplete model source inventory')
    candidates = [p['path'] for p in tree['tree']
                  if p['path'].startswith('data/forecast-archive/')
                  and f'/gw{gameweek}/' in p['path']
                  and p['path'].endswith('.json.gz') and not p['path'].endswith('.outcome.json.gz')]
    if not candidates:
        raise ValueError(f'No Vortex forecast published for next Gameweek {gameweek}')
    rejected = []
    for path in sorted(candidates, reverse=True)[:12]:
        url = f'https://raw.githubusercontent.com/{MODEL_REPO}/{commit}/{path}'
        response = session.get(url, timeout=(10, 45))
        response.raise_for_status()
        model = json.loads(gzip.decompress(response.content))
        try:
            validate_model(model, now, gameweek, deadline, season)
        except ValueError as error:
            rejected.append(str(error))
            continue
        return model, {'repository': MODEL_REPO, 'commit': commit, 'path': path, 'url': url,
                       'sha256': hashlib.sha256(response.content).hexdigest()}
    raise ValueError('No matching fresh Vortex forecast: ' + '; '.join(dict.fromkeys(rejected)))


def build(snapshot, live, model, receipt, now, run_id):
    fresh(snapshot['retrieved_at'], now)
    b = snapshot['bootstrap']
    review, upcoming = select_gameweeks(b, snapshot['fixtures'], now)
    fresh(model['computedAt'], now)
    fresh(model['retrievedAt'], now)
    if model['targetGw'] != upcoming['id'] or model['deadlineAt'] != upcoming['deadline_time']:
        raise ValueError('Forecast target or deadline does not match the next official gameweek')
    official = {p['id']: p for p in b['elements']}
    clubs = {t['id']: t for t in b['teams']}
    model_players = {p['id']: p for p in model['snapshot']['players']}
    ranked = sorted([x for x in live['elements'] if x['id'] in official and x['stats']['minutes'] > 0],
                    key=lambda x: (-x['stats']['total_points'], -x['stats']['minutes'], x['id']))
    if not ranked:
        raise ValueError('No confirmed player returns')
    star = ranked[0]
    midfield = next(x for x in ranked if official[x['id']]['element_type'] == 3 and x['id'] != star['id'])
    defender = next(x for x in ranked if official[x['id']]['element_type'] == 2)
    keeper = next(x for x in ranked if official[x['id']]['element_type'] == 1)
    forecasts = []
    for row in model['predictions']:
        pid = row['playerId']
        player = official.get(pid)
        if not player or player['status'] != 'a' or player.get('chance_of_playing_next_round') not in (None, 100):
            continue
        old = model_players.get(pid)
        if old is None or old['teamId'] != player['team'] or old['code'] != player['code']:
            raise ValueError('Forecast player club does not match fresh official data')
        for projection in row['gameweeks']:
            if projection['gw'] == upcoming['id'] and projection.get('points') is not None and projection.get('expectedMinutes', 0) >= 60:
                forecasts.append((pid, projection))
    forecasts.sort(key=lambda x: (-x[1]['points'], x[0]))
    if len(forecasts) < 2:
        raise ValueError('Not enough eligible forecasts')
    first, second = forecasts[:2]
    selected = {x['id'] for x in (star, midfield, defender, keeper)} | {first[0], second[0]}
    players = {}
    for pid in selected:
        p = official[pid]
        team = clubs[p['team']]
        players[str(pid)] = {'name': p['web_name'], 'code': p['code'], 'team_code': team['code'],
                             'team_id': team['id'], 'team': team['name'], 'club': team['short_name'],
                             'first_name': p['first_name'], 'second_name': p['second_name']}

    def name(pid):
        return players[str(pid)]['name']

    def counted(value, word):
        return f'{value} {word}' + ('' if value == 1 else 's')

    facts = []
    def scene(seconds, title, profile, cards, caption, speech, fact):
        facts.append(fact)
        return dict(seconds=seconds, title=title, profile=profile, cards=cards,
                    caption=caption, speech=speech, evidence=[json.dumps(fact, sort_keys=True)])

    def card(row, label):
        return {'id': row['id'], 'metric': str(row['stats']['total_points']), 'label': label,
                'stats': [['Goals', row['stats']['goals_scored']], ['Assists', row['stats']['assists']],
                          ['Bonus', row['stats']['bonus']]]}

    gw, nxt = review['id'], upcoming['id']
    sn, mn, dn, kn = [name(x['id']) for x in (star, midfield, defender, keeper)]
    st, ms, ds, ks = [x['stats'] for x in (star, midfield, defender, keeper)]
    outlook = []
    for pid, projection in (first, second):
        p = official[pid]
        fixtures = [f for f in snapshot['fixtures'] if f.get('event') == nxt and p['team'] in (f['team_h'], f['team_a'])]
        if not fixtures:
            raise ValueError('Forecast player has no upcoming fixture')
        opponents = ' / '.join(clubs[f['team_a'] if f['team_h'] == p['team'] else f['team_h']]['short_name'] +
                               (' (H)' if f['team_h'] == p['team'] else ' (A)') for f in fixtures)
        outlook.append({'id': pid, 'metric': f"{projection['points']:.2f}",
                        'label': f'GW{nxt} MODEL xPTS | {opponents}'})
    leader, runner = name(first[0]), name(second[0])
    projection = first[1]
    slides = [
        scene(9, 'THE HAUL IS A SIGNAL', 'intro', [card(star, f'GW{gw} TOP RETURN')],
              'Big score. Better decision?',
              f'The biggest score is not always your next transfer. Gameweek {gw} in focus, then the model view for Gameweek {nxt}.',
              {'review_gameweek': gw, 'next_gameweek': nxt, 'review_confirmed': True}),
        scene(12, 'LOOK UNDER THE HAUL', 'fixed', [card(star, f'GW{gw} CONFIRMED POINTS')],
              f"{sn}: {st['goals_scored']} goals | {st['assists']} assists",
              f"{sn} led with {st['total_points']} points: {counted(st['goals_scored'],'goal')} and {counted(st['assists'],'assist')}. Expected goal involvement was {float(st['expected_goal_involvements']):g}. Investigate the return before chasing it.",
              {'player': star['id'], 'gameweek': gw, 'stats': st}),
        scene(11, 'THE MIDFIELD FOLLOW-UP', 'fixed', [card(midfield, f"{ms['minutes']} MINUTES PLAYED")],
              f"{mn}: {ms['total_points']} points | {ms['minutes']} minutes",
              f"{mn} returned {ms['total_points']} points from {ms['minutes']} minutes, including {counted(ms['goals_scored'],'goal')}. Check the next fixture and starting role before calling it repeatable.",
              {'player': midfield['id'], 'gameweek': gw, 'stats': ms}),
        scene(11, 'DEFENCE WITH UPSIDE', 'fixed', [card(defender, f'GW{gw} DEFENDER RETURN')],
              f"{dn}: {ds['total_points']} points | {ds['clean_sheets']} clean sheet",
              f"{dn} delivered {ds['total_points']} points, with {counted(ds['goals_scored'],'goal')} and {counted(ds['clean_sheets'],'clean sheet')}. Attacking returns lift the ceiling, but the next defensive fixture still matters.",
              {'player': defender['id'], 'gameweek': gw, 'stats': ds}),
        scene(11, 'BETWEEN THE POSTS', 'fixed', [card(keeper, f"{ks['saves']} SAVES | {ks['clean_sheets']} CLEAN SHEETS")],
              f"{kn}: {ks['total_points']} points | {ks['saves']} saves",
              f"{kn} collected {ks['total_points']} points and made {ks['saves']} saves. Goalkeeper returns can swing on a single match. Judge the longer run before buying last week's points.",
              {'player': keeper['id'], 'gameweek': gw, 'stats': ks}),
        scene(13, 'NEXT DEADLINE: MODEL VIEW', 'intro', outlook,
              f'GW{nxt}: Vortex forecast | not guaranteed',
              f"Now Gameweek {nxt}. {leader} leads eligible players at {first[1]['points']:g} expected points. {runner} follows at {second[1]['points']:g}. Vortex forecasts are estimates, not guaranteed returns.",
              {'next_gameweek': nxt, 'eligible_leaders': [first, second], 'model': model['modelVersion'],
               'calibration': model['calibration']}),
        scene(14, 'MINUTES BEFORE THE MOVE', 'fixed',
              [{'id': first[0], 'metric': f"{projection['expectedMinutes']:.1f}", 'label': f'PROJECTED MINUTES | GW{nxt}',
                'stats': [['Projected minutes', projection['expectedMinutes']]]}],
              'Check role. Check news. Then act.',
              f"{leader} is projected for {projection['expectedMinutes']:g} minutes. The model uses appearance history, so watch team news. A weaker starting role can erase that forecast edge.",
              {'player': first[0], 'gameweek': nxt, 'projection': projection}),
        scene(9, 'MAKE THE NEXT MOVE COUNT', 'fixed', [outlook[0]],
              'Role + minutes + fixture. Then decide.',
              'Use the haul as a signal. Check minutes, fixtures and availability. Follow F P L Vortex for the next briefing.',
              {'deadline': upcoming['deadline_time'], 'next_gameweek': nxt}),
    ]
    episode = {'schema_version': 1, 'source_project': MODEL_REPO, 'source_type': 'confirmed review and prospective Vortex outlook',
               'source_snapshot_at': snapshot['retrieved_at'], 'source_commit': receipt['commit'],
               'source_run_id': run_id, 'archived': False, 'publish_enabled': False,
               'gameweek': gw, 'next_gameweek': nxt, 'season': model['season'],
               'heading': 'GAMEWEEK REVIEW', 'players': players, 'slides': slides, 'visual_style': 'studio-v2',
               'model_receipt': receipt, 'model_calibration': model['calibration'], 'model_computed_at': model['computedAt'],
               'data_label': f'GW{gw} CONFIRMED | GW{nxt} OUTLOOK',
               'bootstrap_names': {'elements': [official[pid] for pid in selected], 'teams': b['teams']}}
    return episode, '\n'.join(json.dumps(f, sort_keys=True) for f in facts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / 'data/episode')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    snapshot = refresh(ROOT / 'data/official-fpl.json')
    review, upcoming = select_gameweeks(snapshot['bootstrap'], snapshot['fixtures'], now)
    with requests.Session() as session:
        response = session.get(f"{API}/event/{review['id']}/live/", timeout=(10, 45))
        response.raise_for_status()
        live = response.json()
        model, receipt = fetch_model(upcoming['id'], now, session)
    run_id = os.environ.get('GITHUB_RUN_ID') or f'local:{now.isoformat()}'
    episode, evidence = build(snapshot, live, model, receipt, datetime.now(timezone.utc), run_id)
    episode['review_receipt'] = {'url': f"{API}/event/{review['id']}/live/",
                                 'sha256': hashlib.sha256(json.dumps(live, sort_keys=True).encode()).hexdigest()}
    from render import validate
    validate(episode, evidence)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, content in [('episode.json', episode), ('official.json', snapshot), ('live.json', live), ('model.json', model)]:
        (args.out / name).write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding='utf-8')
    (args.out / 'source.txt').write_text(evidence, encoding='utf-8')
    print(f"Day 1 episode built: confirmed GW{review['id']}, next GW{upcoming['id']}; no fixed player or gameweek IDs")


if __name__ == '__main__':
    main()
