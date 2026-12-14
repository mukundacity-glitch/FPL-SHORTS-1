"""Offline consumer: no provider imports, requests or fallback to old rounds."""
import gzip,hashlib,json
from pathlib import Path
from datetime import datetime,timezone,timedelta


def review_coverage(fixtures, through, snapshot_at):
    """Only completed fixtures; only the review round may have unplayed games."""
    snapshot = datetime.fromisoformat(snapshot_at.replace('Z', '+00:00')) if isinstance(snapshot_at, str) else snapshot_at
    if snapshot.utcoffset() is None:
        raise ValueError('Naive archive snapshot timestamp')
    completed, pending = [], []
    review = [f for f in fixtures if f.get('event') == through]
    if not review:
        raise ValueError('No official review fixtures')
    for f in fixtures:
        if not f.get('event') or not 1 <= f['event'] <= through:
            continue
        if ((f.get('finished') or f.get('finished_provisional'))
                and f.get('team_h_score') is not None and f.get('team_a_score') is not None):
            completed.append(f)
            continue
        if f['event'] != through:
            raise ValueError('Unfinished historical fixture; no older substitution')
        kickoff = f.get('kickoff_time')
        if (not kickoff or datetime.fromisoformat(kickoff.replace('Z', '+00:00')) <= snapshot
                or f.get('started') or f.get('team_h_score') is not None or f.get('team_a_score') is not None):
            raise ValueError('Review fixture underway or status ambiguous; retry after score lock')
        pending.append(f['id'])
    if not any(f['event'] == through for f in completed):
        raise ValueError('No completed review fixture')
    return completed, sorted(pending)


def review_period(period, fixtures, through, snapshot_at):
    completed, pending = review_coverage(fixtures, through, snapshot_at)
    if period['gameweek'] not in (through, through-1):
        raise ValueError('Historical reporting period has a gap')
    if not pending and period['gameweek'] != through:
        raise ValueError('Whole round coverage mismatch')
    return {**period, 'gameweek': through, 'range': f'GW1–GW{through}',
            'fixtures': completed, 'fixture_count': len(completed),
            'pending_fixture_ids': pending,
            'provisional': bool(pending or period.get('provisional')),
            'status': 'Provisional FPL data' if pending or period.get('provisional') else 'FPL data checked',
            'cutoff_utc': max(f['kickoff_time'] for f in completed)}


def validate(data,now=None,max_hours=24):
    now=now or datetime.now(timezone.utc)
    if data.get('schema_version')!=1:raise ValueError('Unsupported archive schema')
    for field in ('generated_at','source_snapshot_at'):
        try:
            at=datetime.fromisoformat(data[field].replace('Z','+00:00'))
            if at.utcoffset() is None:raise ValueError()
        except (KeyError,TypeError,AttributeError,ValueError) as error:
            raise ValueError(f'archive.{field}: invalid timestamp') from error
        if not timedelta(0)<=now-at<=timedelta(hours=max_hours):raise ValueError(f'archive.{field} is stale or future-dated: {at.isoformat()}')
    through=data['through_gameweek']
    if data['next_gameweek']!=through+1:raise ValueError('Previous/next gameweek mismatch')
    upcoming=[e for e in data['bootstrap']['events'] if datetime.fromisoformat(e['deadline_time'].replace('Z','+00:00'))>now]
    if not upcoming or min(upcoming,key=lambda e:e['deadline_time'])['id']!=data['next_gameweek']:raise ValueError('Archive no longer targets the next deadline')
    completed,pending=review_coverage(data['fixtures'],through,data['source_snapshot_at'])
    if pending != data.get('period',{}).get('pending_fixture_ids',[]):raise ValueError('Archive pending fixture metadata mismatch')
    if pending and (data.get('review_confirmed') or not data.get('period',{}).get('provisional')):raise ValueError('Partial archive must be provisional')
    fixtures={f['id']:f for f in completed}
    records={r['fixture_id']:r for r in data['timelines']}
    if len(records)!=len(data['timelines']) or set(records)!=set(fixtures):raise ValueError('Missing/duplicate season fixture timelines')
    if set(data['live'])!={str(gw) for gw in range(1,through+1)}:raise ValueError('Missing prior gameweek history')
    for fid,f in fixtures.items():
        r=records[fid]
        if not(f.get('finished') or f.get('finished_provisional')):raise ValueError('Unfinished fixture in completed range')
        if [f['team_h_score'],f['team_a_score']]!=r['score'] or (f['team_h'],f['team_a'],f['kickoff_time'])!=(r['home'],r['away'],r['kickoff']):raise ValueError('Fixture identity/score changed')
        goals=r['goals'];score=[0,0];previous=0
        for goal in goals:
            minute=goal['minute'];side=goal['side']
            if not isinstance(minute,(int,float)) or not previous<=minute<=90 or side not in ('h','a'):raise ValueError('Invalid goal chronology')
            score[0 if side=='h' else 1]+=1;previous=minute
        if score!=r['score']:raise ValueError('Missing or extra goals')
    if len(data['game_state'])!=len(data['bootstrap']['teams']):raise ValueError('Missing team report rows')
    for row in data['game_state']:
        if abs(sum(row[s] for s in ('winning','drawing','losing'))-100)>1e-6:raise ValueError('Invalid time shares')
    return data

def load(path,now=None,expected_sha=None):
    payload=Path(path).read_bytes()
    if expected_sha and hashlib.sha256(payload).hexdigest()!=expected_sha:raise ValueError('Archive checksum mismatch')
    return validate(json.loads(gzip.decompress(payload)),now)
