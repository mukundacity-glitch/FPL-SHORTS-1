"""Build Saturday FDR episode using untouched VORTEX team and player forecasts."""
import hashlib
import json
import math
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from statistics import mean
from zipfile import ZipFile
import requests

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'day1_video1'))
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
        if not rows:raise ValueError('Club has no rated fixture in forecast horizon')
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
    scenes=[{'page':0,'speech':f'Plan beyond the deadline. Here is the Vortex fixture difficulty map, gameweeks {first} to {last}. Lower ratings signal easier opponents. Each square includes projected goals and the chance of a clean sheet. These are model estimates.'}]
    for i,t in enumerate(groups[:5]):
        openings=['Leading the eight-week outlook','Next on the shortlist','Third in the rankings','Another favourable run','Rounding out the five']
        scenes.append({'team':t['id'],'speech':f"{openings[i]}, {t['name']}, average difficulty {metric_text('fdr',t['fdr'])}. The model forecasts {metric_text('goals',t['goals'])} total goals and {metric_text('cs',t['cs'])} average clean sheet odds."})
    scenes.append({'page':1,'speech':'The second board completes all twenty clubs. Red identifies the toughest fixtures, not an automatic instruction to sell.'})
    for i,t in enumerate(reversed(groups[-3:])):
        phrase=['The hardest run belongs to','Also facing a difficult stretch is','Third from bottom, watch'][i]
        scenes.append({'team':t['id'],'speech':f"{phrase} {t['name']}. Average difficulty {metric_text('fdr',t['fdr'])}; clean sheet probability averages {metric_text('cs',t['cs'])}."})
    scenes.append({'page':0,'speech':f'Now narrow the focus to gameweek {first}. Here are five immediate targets, ranked independently of the longer run.'})
    for i,t in enumerate(targets):
        rows=t['games'][0]['rows']
        opponents=' and '.join(r['opponent']+(' at home' if r['venue']=='H' else ' away') for r in rows)
        lead=['Start with','Consider','The next opportunity is','For another option, look at','Finally, consider'][i]
        # In doubles, report separate per-fixture values rather than inventing a combined CS probability.
        metrics='; '.join(f"{metric_text('fdr',r['overall_fdr'])} difficulty, {metric_text('goals',r['projected_goals'])} goals, {metric_text('cs',r['cs_probability'])} clean sheet chance" for r in rows)
        scenes.append({'team':t['id'],'next':True,'speech':f"{lead} {t['name']}, against {opponents}. {metrics}."})
        for j,p in enumerate(picks[t['id']]):
            phrase=['First pick','Alternative'][j] if i==0 else ['Player to watch','Second option'][j] if i==1 else ['Top projection','Another route'][j] if i==2 else ['Priority','Complement'][j] if i==3 else ['Lead selection','Also on the radar'][j]
            scenes.append({'team':t['id'],'next':True,'player':p['id'],'speech':f"{phrase}: {p['name']}, {p['next_xpts']:.1f} expected points, {p['next_xmins']:.0f} projected minutes."})
    scenes.append({'page':1,'speech':'Compare these projections with the latest team news before making transfers. Follow FPL Vortex for the next update.'})
    if len({s['speech'] for s in scenes})!=len(scenes):raise ValueError('Repeated narration segment')
    return scenes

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
    targets=[next(t for t in groups if t['id']==tid) for tid in ids]
    with requests.Session() as session:model,receipt=fetch_model(gw,now,session)
    if model['targetGw']!=gw or instant(model['deadlineAt'])!=instant(upcoming['deadline_time']):raise ValueError('Player model target/deadline mismatch')
    picks=select_players(model,b,gw,targets)
    players={str(p['id']):p for rows in picks.values() for p in rows}
    scenes=scripts(groups,targets,picks,weeks)
    return {'weeks':weeks,'gameweek':gw,'deadline':upcoming['deadline_time'],'teams':groups,'players':players,'scenes':scenes,
            'next_targets':ids,'source_sha256':digest,'source_model':payload['selected_model'],'source_as_of':payload['as_of_utc'],
            'player_model_receipt':receipt,'bootstrap_names':{'elements':[p for p in b['elements'] if str(p['id']) in players],'teams':b['teams']}}
