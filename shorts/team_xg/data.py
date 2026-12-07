"""Official FPL fixture xG, attributed to the club played for at the time."""
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from datetime import datetime, timezone
import sys
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

HERE=Path(__file__).resolve().parent
sys.path.append(str(HERE.parents[1]))
sys.path.append(str(HERE.parents[1]/'tiktok/day1_video1'))
from refresh_data import refresh
from shorts.points_against.data import confirmed_gameweeks, fetch_official, sha_obj, timestamp

TITLE="TEAM xG BY POSITION"
POSITIONS=(4,3,2,1)
def cents(value):
    n=Decimal(str(value))*100
    if not n.is_finite() or n<0 or n!=n.to_integral_value():
        raise ValueError("Invalid official xG precision")
    return int(n)

def score(boot,fixtures,live,histories,captured):
    teams={t['id']:t for t in boot['teams']}
    players={p['id']:p for p in boot['elements']}
    if len(teams)!=20:raise ValueError("Expected twenty clubs")
    played={f['id']:f for f in fixtures if f.get('event') and (f.get('finished') or f.get('finished_provisional'))}
    if not played:raise ValueError("No completed fixtures")
    active={f['event'] for f in played.values()}
    if set(live)!=active:raise ValueError("Missing event data")
    rows={i:dict(id=i,name=t['name'],short=t['short_name'],code=t['code'],goals=0,matches=0,parts=[0]*4) for i,t in teams.items()}
    totals=defaultdict(int)
    for f in played.values():
        for club,score_value in ((f['team_h'],f['team_h_score']),(f['team_a'],f['team_a_score'])):
            if type(score_value)!=int:raise ValueError("Missing match score")
            rows[club]['goals']+=score_value;rows[club]['matches']+=1
    expected={}
    for gw,report in live.items():
        for p in report['elements']:
            n=cents(p['stats']['expected_goals'])
            if n:expected[p['id'],gw]=n
    if set(histories)!={pid for pid,gw in expected}:raise ValueError("Missing positive-xG player history")
    seen=set(); sums=defaultdict(int)
    for pid,history in histories.items():
        p=players.get(pid)
        if not p or p['element_type'] not in POSITIONS:raise ValueError("Unknown official player or position")
        for h in history:
            gw=h['round'];fid=h['fixture']
            if gw not in active:continue
            n=cents(h['expected_goals'])
            if (pid,fid) in seen:raise ValueError("Duplicate player fixture")
            seen.add((pid,fid));sums[pid,gw]+=n
            if fid not in played or not n:continue
            f=played[fid]
            if f['event']!=gw:raise ValueError("Wrong gameweek")
            club=f['team_h'] if h['was_home'] else f['team_a']
            opponent=f['team_a'] if h['was_home'] else f['team_h']
            if h['opponent_team']!=opponent:raise ValueError("Wrong historical opponent")
            rows[club]['parts'][POSITIONS.index(p['element_type'])]+=n
            totals[club,pid]+=n
    for key,n in expected.items():
        # In a currently unfinished event, history must cover all observed positive xG
        # before it can be safely attributed to individual completed fixtures.
        if sums[key]!=n:raise ValueError(f"Official event/history xG mismatch {key}: {sums[key]} != {n}")
    if any(n and expected.get(k,0)!=n for k,n in sums.items()):
        raise ValueError("Unexpected historical xG")
    for club,r in rows.items():
        n=sum(r['parts']);r['xg']=n/100;r['delta']=round(r['goals']-r['xg'],2)
        r['shares']=[round(100*v/n,1) if n else 0 for v in r['parts']]
        candidates=[(v,pid) for (c,pid),v in totals.items() if c==club]
        if candidates:
            v,pid=max(candidates,key=lambda x:(x[0],-x[1]))
            r['leader']={'id':pid,'name':players[pid]['web_name'],'xg':v/100,'share':round(100*v/n,1)}
        else:r['leader']=None
    result=sorted(rows.values(),key=lambda r:(-r['xg'],r['name']))
    for rank,r in enumerate(result,1):r['rank']=rank
    if sum(r['matches'] for r in result)!=2*len(played) or sum(sum(r['parts']) for r in result)!=sum(totals.values()):raise ValueError("League reconciliation failed")
    return dict(kind='team_xg',title=TITLE,gameweek=max(active),source_as_of=captured.isoformat(),fixture_count=len(played),
                provisional=any(not f.get('finished') for f in played.values()) or not active.issubset(confirmed_gameweeks(boot,fixtures)),
                rows=result,definition='Official player shot xG by FPL position, in completed fixtures; not chances created.')

def build():
    with requests.Session() as session:
        session.headers.update({'User-Agent':'FPL-VORTEX-SHORTS/1.0'})
        session.mount('https://',HTTPAdapter(max_retries=Retry(total=3,backoff_factor=1,status_forcelist=(429,500,502,503,504),allowed_methods=('GET',))))
        snap=refresh(HERE/'cache/official.json',session)
        boot,fixtures=snap['bootstrap'],snap['fixtures']
        receipts=dict(snap['receipts'])
        confirmed=confirmed_gameweeks(boot,fixtures)
        active=sorted({f['event'] for f in fixtures if f.get('event') and (f.get('finished') or f.get('finished_provisional'))})
        live={gw:fetch_official(session,f'event/{gw}/live/',receipts,historical=gw in confirmed) for gw in active}
        ids=sorted({p['id'] for report in live.values() for p in report['elements'] if cents(p['stats']['expected_goals'])})
        histories={pid:fetch_official(session,f'element-summary/{pid}/',receipts,historical=all(gw in confirmed for gw in active))['history'] for pid in ids}
        ep=score(boot,fixtures,live,histories,timestamp(snap['retrieved_at']))
        ep['source_receipts']=receipts;ep['source_sha256']=sha_obj(ep)
        return ep
