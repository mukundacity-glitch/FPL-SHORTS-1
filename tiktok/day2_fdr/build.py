"""Build Saturday FDR episode using untouched VORTEX team and player forecasts."""
import hashlib
import gzip
import json
import math
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from statistics import mean
from zipfile import ZipFile
import requests

ROOT=Path(__file__).resolve().parent
sys.path.insert(1,str(ROOT.parent/'day1_video1'))
from build_episode import fetch_model, fresh
from refresh_data import refresh
from source_style import ordered_teams, metric_text

def instant(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('Naive timestamp')
    return d

def read_forecasts(path, now):
    with ZipFile(path) as z:
        manifest=json.loads(z.read('manifest.json'))
        raw=z.read('forecasts.json')
    if hashlib.sha256(raw).hexdigest()!=manifest['sha256']['forecasts.json']:
        raise ValueError('Original FDR artifact checksum mismatch')
    payload=json.loads(raw)
    if payload['season']!=manifest['season'] or payload['model_version']!=manifest['model_version']:
        raise ValueError('Original model manifest mismatch')
    if payload.get('stale') or payload.get('execution_mode')!='live':
        raise ValueError('Not a fresh live original FDR model')
    fresh(payload['as_of_utc'],now)
    fresh(payload['generated_at_utc'],now)
    if len(payload['teams'])!=20 or len({t['id'] for t in payload['teams']})!=20:
        raise ValueError('Expected exact 20-club source')
    return payload,hashlib.sha256(raw).hexdigest()

def ranked(payload,weeks):
    groups=[]
    ids={t['id'] for t in payload['teams']}
    source=[r for r in payload['rows'] if r['gameweek'] in weeks]
    keys=set()
    for r in source:
        if (r['fixture_id'],r['team_id']) in keys:raise ValueError('Duplicate source fixture perspective')
        keys.add((r['fixture_id'],r['team_id']))
        if r['team_id'] not in ids or r['opponent_id'] not in ids or r['team_id']==r['opponent_id'] or r['venue'] not in ('H','A'):
            raise ValueError('Invalid club identity')
        for k,lo,hi in [('overall_fdr',1,5),('projected_goals',0,100),('cs_probability',0,1)]:
            if not isinstance(r[k],(int,float)) or not math.isfinite(r[k]) or not lo<=r[k]<=hi:raise ValueError('Invalid source metric '+k)
    for team in ordered_teams(payload,weeks,'rolling','overall'):
        rows=[r for r in source if r['team_id']==team['id']]
        if not rows:
            if len(weeks)==1:continue
            raise ValueError('Club has no rated fixture in forecast horizon')
        games=[]
        for w in weeks:
            cells=sorted([r for r in rows if r['gameweek']==w],key=lambda r:r.get('kickoff') or '')
            if len(cells)>2:raise ValueError('More than two fixtures cannot fit; refuse truncation')
            cal=next((c for c in payload.get('calendar',[]) if c['team_id']==team['id'] and c['gameweek']==w),{})
            games.append({'gw':w,'rows':cells,'empty':'TBC' if cal.get('unassigned_fixture_ids') else 'BLANK'})
        groups.append({'id':team['id'],'name':team['name'],'short':team['short_name'],'code':team['code'],
                       'fdr':mean(r['overall_fdr'] for r in rows),
                       'goals':sum(r['projected_goals'] for r in rows),
                       'avg_goals':mean(r['projected_goals'] for r in rows),
                       'cs':mean(r['cs_probability'] for r in rows),'games':games})
    return groups

def select_players(model,official,gw,targets):
    prior={p['id']:p for p in model['snapshot']['players']}
    byid={p['id']:p for p in official['elements']}
    candidates={t['id']:[] for t in targets}
    for r in model['predictions']:
        p=byid.get(r['playerId'])
        if not p or p['team'] not in candidates or p.get('status')!='a' or p.get('chance_of_playing_next_round') not in (None,100):continue
        old=prior.get(p['id'],{})
        if old.get('teamId')!=p['team'] or old.get('code')!=p['code']:raise ValueError('Player identity changed')
        v=next((v for v in r['gameweeks'] if v['gw']==gw),None)
        if not v or not all(isinstance(v.get(k),(float,int)) and math.isfinite(v[k]) for k in ('points','expectedMinutes')) or v['expectedMinutes']<60:continue
        t=next(t for t in targets if t['id']==p['team'])
        candidates[p['team']].append({'id':p['id'],'name':p['web_name'],'code':p['code'],'team_code':t['code'],'team_id':t['id'],'team':t['name'],'price':p['now_cost']/10,
           'position':{1:'GK',2:'DEF',3:'MID',4:'FWD'}[p['element_type']],'next_xpts':v['points'],'next_xmins':v['expectedMinutes'],'ownership':float(p['selected_by_percent'])})
    picks={}
    for t in targets:
        c=sorted(candidates[t['id']],key=lambda p:(-p['next_xpts'],p['id']))
        if len(c)<2 or c[0]['id']==c[1]['id']:raise ValueError('Fewer than two verified available players for '+t['name'])
        picks[t['id']]=c[:2]
    return picks

def scripts(groups,targets,picks,weeks):
    first,last=weeks[0],weeks[-1]
    scenes=[{'page':0,'speech':f'Vortex fixture difficulty, gameweeks {first} to {last}. Lower is easier. Each cell shows the opponent, rating, projected goals and clean sheet chance.'}]
    for i,t in enumerate(groups[:5]):
        openings=['Leading the eight-week outlook','Next on the shortlist','Third in the rankings','Another favourable run','Rounding out the five']
        scenes.append({'team':t['id'],'speech':f"{openings[i]}, {t['name']}, average difficulty {metric_text('fdr',t['fdr'])}. {metric_text('goals',t['goals'])} total goals, {metric_text('cs',t['cs'])} average clean sheet chance."})
    scenes.append({'page':1,'speech':'The bottom ten complete the map. Red signals tougher fixtures.'})
    for i,t in enumerate(reversed(groups[-3:])):
        phrase=['The hardest run belongs to','Also facing a difficult stretch is','Third from bottom, watch'][i]
        scenes.append({'team':t['id'],'speech':f"{phrase} {t['name']}. Average difficulty {metric_text('fdr',t['fdr'])}; clean sheet probability averages {metric_text('cs',t['cs'])}."})
    scenes.append({'page':0,'speech':f'For gameweek {first} alone, five teams stand out.'})
    for i,t in enumerate(targets):
        rows=t['games'][0]['rows']
        names={g['short']:g['name'] for g in groups}
        opponents=' and '.join(names[r['opponent']]+(' at home' if r['venue']=='H' else ' away') for r in rows)
        lead=['Start with','Consider','The next opportunity is','For another option, look at','Finally, consider'][i]
        # In doubles, report separate per-fixture values rather than inventing a combined CS probability.
        metrics='; '.join(f"{metric_text('fdr',r['overall_fdr'])} difficulty, {metric_text('goals',r['projected_goals'])} goals, {metric_text('cs',r['cs_probability'])} clean sheet chance" for r in rows)
        scenes.append({'team':t['id'],'next':True,'speech':f"{lead} {t['name']}, against {opponents}. {metrics}."})
        for j,p in enumerate(picks[t['id']]):
            phrase=['First pick','Alternative'][j] if i==0 else ['Player to watch','Second option'][j] if i==1 else ['Top projection','Another route'][j] if i==2 else ['Priority','Complement'][j] if i==3 else ['Lead selection','Also on the radar'][j]
            scenes.append({'team':t['id'],'next':True,'player':p['id'],'speech':f"{phrase}: {p['name']}, {p['next_xpts']:.1f} expected points, {p['next_xmins']:.0f} projected minutes."})
    scenes.append({'page':1,'speech':'Projections are not guarantees. Check team news before transferring. Follow FPL Vortex.'})
    if len({s['speech'] for s in scenes})!=len(scenes):raise ValueError('Repeated narration segment')
    return scenes

def fetch_horizon(gw, upcoming, snap, now, session):
    """Use the original multi-GW archive, even during a gameweek turnover.
    No point/minute forecast is regenerated or inferred from another round.
    """
    try:
        return fetch_model(gw,now,session)
    except ValueError:
        # An archive for the immediately preceding GW also contains up to ten
        # explicitly forecast gameweeks. The exact future-round row is required.
        repo='mukudahal/FPLVORTEX'
        api=f'https://api.github.com/repos/{repo}'
        r=session.get(api+'/commits/main',timeout=(10,45));r.raise_for_status()
        commit=r.json()['sha']
        r=session.get(api+'/git/trees/'+commit,params={'recursive':'1'},timeout=(10,45));r.raise_for_status()
        tree=r.json()
        if tree.get('truncated'):raise ValueError('Incomplete forecast tree')
        files=[p['path'] for p in tree['tree'] if p['path'].startswith('data/forecast-archive/') and f'/gw{gw-1}/' in p['path'] and p['path'].endswith('.json.gz') and not p['path'].endswith('.outcome.json.gz')]
        for path in sorted(files,reverse=True):
            url=f'https://raw.githubusercontent.com/{repo}/{commit}/{path}'
            r=session.get(url,timeout=(10,45));r.raise_for_status()
            m=json.loads(gzip.decompress(r.content))
            try:
                fresh(m['computedAt'],now);fresh(m['retrievedAt'],now)
                if m['source']!='prospective-only' or m['targetGw']!=gw-1:continue
                event=next(e for e in m['snapshot']['gameweeks'] if e['id']==gw)
                if instant(event['deadlineTime'])!=instant(upcoming['deadline_time']):continue
                before={(x['id'],x['teamH'],x['teamA']) for x in m['snapshot']['fixtures'] if x['event']==gw}
                current={(x['id'],x['team_h'],x['team_a']) for x in snap['fixtures'] if x['event']==gw}
                if not current or before!=current:continue
                if not any(any(v['gw']==gw for v in row['gameweeks']) for row in m['predictions']):continue
            except (ValueError,KeyError,StopIteration):
                continue
            return m,dict(repository=repo,commit=commit,path=path,url=url,sha256=hashlib.sha256(r.content).hexdigest(),archive_target_gw=m['targetGw'],forecast_for_gw=gw,forecast_deadline=upcoming['deadline_time'])
        raise ValueError(f'No fresh original forecast covering GW{gw}; skip publication')

def build(report,now=None):
    now=now or datetime.now(timezone.utc)
    payload,digest=read_forecasts(report,now)
    snap=refresh(ROOT/'data/official-fpl.json')
    b=snap['bootstrap']
    if {t['id']:t['code'] for t in b['teams']}!={t['id']:t['code'] for t in payload['teams']}:
        raise ValueError('Team identities differ from official snapshot')
    upcoming=min((e for e in b['events'] if instant(e['deadline_time'])>now),key=lambda e:instant(e['deadline_time']))
    gw=upcoming['id'];weeks=list(range(gw,gw+8))
    if any(w not in payload['gameweeks'] for w in weeks):raise ValueError('Complete eight-week horizon unavailable')
    # Reconcile every source fixture with the official current schedule, including venue.
    official={(f['id'],f['team_h']):(f['event'],f['team_a'],'H',f.get('kickoff_time')) for f in snap['fixtures']}
    official.update({(f['id'],f['team_a']):(f['event'],f['team_h'],'A',f.get('kickoff_time')) for f in snap['fixtures']})
    actual={ (r['fixture_id'],r['team_id']):(r['gameweek'],r['opponent_id'],r['venue'],r.get('kickoff')) for r in payload['rows'] if r['gameweek'] in weeks}
    expected={k:v for k,v in official.items() if v[0] in weeks}
    if actual!=expected:raise ValueError('Source fixtures no longer match official schedule')
    groups=ranked(payload,weeks)
    next_groups=ranked(payload,[gw])
    ids=[x['id'] for x in next_groups[:5]]
    if len(ids)!=5:raise ValueError('Five upcoming clubs required')
    targets=[next(t for t in groups if t['id']==tid) for tid in ids]
    with requests.Session() as session:model,receipt=fetch_horizon(gw,upcoming,snap,now,session)
    if model['targetGw']==gw and instant(model['deadlineAt'])!=instant(upcoming['deadline_time']):raise ValueError('Player model target/deadline mismatch')
    picks=select_players(model,b,gw,targets)
    players={str(p['id']):p for rows in picks.values() for p in rows}
    scenes=scripts(groups,targets,picks,weeks)
    return {'weeks':weeks,'gameweek':gw,'deadline':upcoming['deadline_time'],'teams':groups,'players':players,'scenes':scenes,
            'next_targets':ids,'source_sha256':digest,'source_model':payload['selected_model'],'source_as_of':payload['as_of_utc'],
            'player_model_receipt':receipt,'source_snapshot_at':snap['retrieved_at'],'model_computed_at':model['computedAt'],'model_retrieved_at':model['retrievedAt'],'bootstrap_names':{'elements':[p for p in b['elements'] if str(p['id']) in players],'teams':b['teams']}}
