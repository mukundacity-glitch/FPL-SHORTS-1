"""Offline consumer: no provider imports, requests or fallback to old rounds."""
import gzip,hashlib,json
from pathlib import Path
from datetime import datetime,timezone,timedelta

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
    fixtures={f['id']:f for f in data['fixtures'] if f.get('event') and 1<=f['event']<=through}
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
