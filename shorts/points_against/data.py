"""Official fixture-level FPL points against, not league points or predicted xPTS."""
import hashlib
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

HERE=Path(__file__).resolve().parent
sys.path.append(str(HERE.parents[1]/'tiktok/day1_video1'))
from refresh_data import API, refresh

TITLE="ELITE FPL POINTS AGAINST THIS SEASON"

def timestamp(value):
    return datetime.fromisoformat(value.replace('Z','+00:00'))

def sha_obj(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def score(bootstrap, fixtures, live, captured_at, resolve=None):
    """Attribute each official player's per-fixture points to their opponent.

    Official fixture BPS lists give the actual historic home/away roster.
    For any unresolved nonzero scorer, verify fixture opponent from official
    element-summary history. Never use current club to infer historical club.
    """
    teams={int(t['id']):t for t in bootstrap['teams']}
    if len(teams)!=20:raise ValueError('Expected twenty current clubs')
    fixtures={f['id']:f for f in fixtures if f.get('event') and
              (f.get('finished') or f.get('finished_provisional'))}
    if not fixtures:raise ValueError('No completed fixtures')
    active=sorted({f['event'] for f in fixtures.values()})
    if set(live)!=set(active):raise ValueError('Missing played gameweek point reports')
    stats={tid:dict(id=tid,name=t['name'],short=t['short_name'],code=t['code'],
                    points=0,matches=0,goals_against=0,goals_for=0,opp_clean_sheets=0,
                    clean_sheets=0,bonus_points=0,goal_assist_points=0,clean_sheet_points=0)
           for tid,t in teams.items()}
    rosters={}; sums=defaultdict(int); counts=defaultdict(int)
    for fid,f in fixtures.items():
        h,a=f['team_h'],f['team_a']
        if h not in teams or a not in teams or h==a:raise ValueError('Unknown fixture teams')
        hs,as_=f['team_h_score'],f['team_a_score']
        if not isinstance(hs,int) or not isinstance(as_,int):raise ValueError('Missing completed score')
        for club,scored,allowed in ((h,hs,as_),(a,as_,hs)):
            row=stats[club];row['matches']+=1;row['goals_for']+=scored;row['goals_against']+=allowed
            row['opp_clean_sheets']+=int(scored==0);row['clean_sheets']+=int(allowed==0)
        side=defaultdict(set)
        for group in f.get('stats',[]):
            for venue,opponent in (('h',a),('a',h)):
                for player in group.get(venue,[]):
                    side[player['element']].add(opponent)
        if any(len(x)!=1 for x in side.values()):raise ValueError('Conflicting official fixture roster')
        rosters[fid]={pid:next(iter(opp)) for pid,opp in side.items()}
    seen=set()
    for gw in active:
        report=live[gw]
        for player in report['elements']:
            pid=player['id']
            explain=player.get('explain')
            if explain is None:raise ValueError('Missing official point explanation')
            for e in explain:
                fid=e['fixture']
                if fid not in fixtures:continue  # unplayed/in-progress excluded
                f=fixtures[fid]
                if f['event']!=gw or (pid,fid) in seen:raise ValueError('Duplicate or mismatched player-fixture')
                seen.add((pid,fid))
                components=e['stats']
                if any(type(x.get('points'))!=int for x in components):raise ValueError('Noninteger official points')
                points=sum(x['points'] for x in components)
                minutes=sum(x.get('value',0) for x in components if x['identifier']=='minutes')
                if not minutes and not points:continue
                opponent=rosters[fid].get(pid)
                if opponent is None:
                    if resolve is None:raise ValueError(f'Unresolved fixture opponent: {pid}/{fid}')
                    opponent,history_points=resolve(pid,fid)
                    if history_points!=points:raise ValueError('Official player history/point explanation mismatch')
                if opponent not in (f['team_h'],f['team_a']):raise ValueError('Wrong historical opponent')
                row=stats[opponent];row['points']+=points
                row['bonus_points']+=sum(x['points'] for x in components if x['identifier']=='bonus')
                row['goal_assist_points']+=sum(x['points'] for x in components if x['identifier'] in ('goals_scored','assists'))
                row['clean_sheet_points']+=sum(x['points'] for x in components if x['identifier']=='clean_sheets')
                sums[fid]+=points;counts[fid]+=1
        # Fully finished GW totals must reconcile with every official player total.
        all_gw_finished=all(f.get('finished') or f.get('finished_provisional') for f in bootstrap.get('_fixtures_all',[]) if f.get('event')==gw)
        if all_gw_finished:
            for p in report['elements']:
                if any(e['fixture'] not in fixtures for e in p.get('explain',[])):continue
                if sum(x['points'] for e in p.get('explain',[]) for x in e['stats'])!=p['stats']['total_points']:
                    raise ValueError(f'Official event points do not reconcile for GW{gw} player {p["id"]}')
    if set(counts)!=set(fixtures) or any(n<22 for n in counts.values()):
        raise ValueError('Incomplete completed-fixture player points coverage')
    rows=sorted(stats.values(),key=lambda t:(-t['points'],t['name']))
    if sum(t['matches'] for t in rows)!=2*len(fixtures) or sum(t['points'] for t in rows)!=sum(sums.values()):
        raise ValueError('League points/fixture reconciliation failed')
    for rank,t in enumerate(rows,1):
        if not t['matches']:raise ValueError('Club has no completed matches')
        t['rank']=rank;t['per_match']=round(t['points']/t['matches'],2)
    # Include both totals and supporting actual evidence, not a causal claim.
    low=list(reversed(rows[-5:]))
    ep={'schema_version':1,'kind':'points_against','title':TITLE,'gameweek':max(active),
        'source_as_of':captured_at.isoformat(),'fixture_count':len(fixtures),
        'provisional':any(not f.get('finished') for f in fixtures.values()) or any(not e.get('data_checked') for e in bootstrap['events'] if e['id'] in active),
        'rows':rows,'top':[t['id'] for t in rows[:5]],'bottom':[t['id'] for t in low],
        'definition':'Sum of actual FPL player points earned by each club’s opposition in completed league fixtures; no captaincy or chip multipliers.',
        'source':'Official FPL bootstrap-static, fixtures and event/live; fixture roster and official history when necessary',
        'league_per_match':round(sum(t['points'] for t in rows)/(2*len(fixtures)),2)}
    return ep

def confirmed_gameweeks(bootstrap, fixtures):
    """Only officially checked events with all their fixtures finished are historical."""
    groups=defaultdict(list)
    for fixture in fixtures:
        if fixture.get('event'):groups[fixture['event']].append(fixture)
    return {e['id'] for e in bootstrap['events'] if e.get('finished') and e.get('data_checked')
            and groups[e['id']] and all(f.get('finished') for f in groups[e['id']])}

def fetch_official(session, endpoint, receipts, historical=False, max_age=3600, sleep=time.sleep):
    """Confirmed season results are stable; mutable results must pass cache checks."""
    url=API+'/'+endpoint
    for attempt in range(3):
        kwargs={'timeout':(10,45)}
        if not historical and attempt:
            kwargs['headers']={'Cache-Control':'no-cache, max-age=0','Pragma':'no-cache'}
            kwargs['params']={'_v':str(time.time_ns())}
        response=session.get(url,**kwargs);response.raise_for_status()
        age=float(response.headers.get('Age','0'))
        if historical or 0<=age<=max_age:
            payload=response.json()
            receipts[endpoint]={'url':url,'sha256':hashlib.sha256(response.content).hexdigest(),
                                'cache_age_seconds':age,'cache_policy':'confirmed_history' if historical else 'mutable',
                                'server_date':response.headers.get('Date')}
            return payload
        if attempt<2:sleep(2**attempt)
    raise ValueError(f'Official mutable source still stale after retries: {endpoint} (Age {age:.0f}s)')

def build(session=None):
    owns=session is None
    if owns:
        session=requests.Session()
        session.headers.update({'User-Agent':'FPL-VORTEX-SHORTS/1.0'})
        session.mount('https://',HTTPAdapter(max_retries=Retry(total=3,backoff_factor=1,status_forcelist=(429,500,502,503,504),allowed_methods=('GET',))))
    try:
        snap=refresh(HERE/'cache/official.json',session)
        boot=snap['bootstrap'];fixtures=snap['fixtures'];boot['_fixtures_all']=fixtures
        captured=timestamp(snap['retrieved_at'])
        active=sorted({f['event'] for f in fixtures if f.get('event') and (f.get('finished') or f.get('finished_provisional'))})
        receipts=dict(snap['receipts']);live={};histories={}
        confirmed=confirmed_gameweeks(boot,fixtures)
        fixture_events={f['id']:f['event'] for f in fixtures}
        for gw in active:
            live[gw]=fetch_official(session,f'event/{gw}/live/',receipts,historical=gw in confirmed)
        def resolve(pid,fid):
            historical=fixture_events[fid] in confirmed
            key=(pid,historical)
            if key not in histories:
                histories[key]=fetch_official(session,f'element-summary/{pid}/',receipts,historical=historical)['history']
            rows=[x for x in histories[key] if x['fixture']==fid]
            if len(rows)!=1:raise ValueError('Official historical opponent unavailable')
            return rows[0]['opponent_team'],rows[0]['total_points']
        ep=score(boot,fixtures,live,captured,resolve)
        ep['source_receipts']=receipts
        ep['source_sha256']=sha_obj(ep)
        print('Official FPL points against:',[(t['name'],t['points']) for t in ep['rows']])
        return ep
    finally:
        if owns:session.close()
