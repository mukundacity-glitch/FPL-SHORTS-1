"""Day 2: official transfer activity and price-target watch, verified Vortex forecasts."""
import hashlib,json,math,os,sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone,timedelta
from pathlib import Path
import requests
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'day1_video1'))
from player_episode import select_basis
from build_episode import fresh,fetch_model
from refresh_data import refresh,API
from player_data import get_json,sample_eo,enrich

def instant(x):
    d=datetime.fromisoformat(x.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('Missing source timezone')
    return d

def price_clock(b,now):
    cfg=b['game_config']; updated=instant(cfg['status']['price_change_last_updated'])
    deadlines=[instant(x) for x in cfg['settings']['price_change_deadlines']]
    if not -timedelta(minutes=2)<=now-updated<=timedelta(minutes=45) or not deadlines or deadlines!=sorted(set(deadlines)) or not timedelta(0)<deadlines[0]-now<=timedelta(hours=26):
        raise ValueError('Official price projection clock unavailable or stale')
    return deadlines[0],updated

def price_target(p,deadline):
    if p.get('price_change_calibrating') is not False or p.get('can_transact') is False:return None
    if p.get('price_change_locked_until') and instant(p['price_change_locked_until'])>deadline:return None
    r=[v for v in (p.get('price_change_projections') or []) if v.get('offset')==0]
    if len(r)!=1:return None
    try:
        v=float(r[0]['projected_percent']);band=r[0]['likelihood']
        if not math.isfinite(v) or type(band)!=int or not -5<=band<=5:return None
        return v,band
    except (KeyError,TypeError,ValueError):return None

def select(official,forecasts,deadline):
    # Preserve literal gross transfer ranking, not net flows or our own invented transfer counts.
    def rank(field):
        rows=[p for p in official if type(p.get(field)) is int and p[field]>0]
        return sorted(rows,key=lambda p:(-p[field],p['id']))[:4]
    buys=rank('transfers_in_event');sells=rank('transfers_out_event')
    if len(buys)!=4 or len(sells)!=4 or set(p['id'] for p in buys)&set(p['id'] for p in sells):
        raise ValueError('Cannot form exact disjoint top-four transfer groups')
    chosen={p['id'] for p in buys+sells}
    holds=[]
    for p in official:
        if p['id'] in chosen or p.get('status')!='a':continue
        v=price_target(p,deadline)
        if v and 50<=abs(v[0])<=70 and p['id'] in forecasts:holds.append((p,v))
    # Prefer target closest to 70%, with stable ID tie break; include both directions if available.
    holds.sort(key=lambda pair:(-abs(pair[1][0]),pair[0]['id']))
    rising=[x for x in holds if x[1][0]>0];falling=[x for x in holds if x[1][0]<0]
    selected=rising[:2]+falling[:2]
    for pair in holds:
        if len(selected)==4:break
        if pair not in selected:selected.append(pair)
    if len(selected)!=4:raise ValueError('Fewer than four verified 50–70% target-watch candidates')
    return [('buy',p,None) for p in buys]+[('sell',p,None) for p in sells]+[('hold',p,v) for p,v in selected]

def forecasts_for(model,b,nxt):
    prior={p['id']:p for p in model['snapshot']['players']}
    official={p['id']:p for p in b['elements']};result={}
    for row in model['predictions']:
        pid=row['playerId'];p=official.get(pid)
        if not p:continue
        old=prior.get(pid,{})
        if old.get('code')!=p['code'] or old.get('teamId')!=p['team']:raise ValueError('Forecast identity changed')
        v=next((v for v in row['gameweeks'] if v['gw']==nxt),None)
        if v and all(isinstance(v.get(k),(int,float)) and math.isfinite(v[k]) for k in ('points','expectedMinutes')):result[pid]=v
    return result

def build(now=None):
    now=now or datetime.now(timezone.utc)
    snap=refresh(ROOT/'data/official-fpl.json');b=snap['bootstrap'];fixtures=snap['fixtures']
    review,upcoming,confirmed=select_basis(b,fixtures,now);gw,nxt=review['id'],upcoming['id']
    with requests.Session() as s:model,receipt=fetch_model(nxt,now,s)
    fresh(model['computedAt'],now);fresh(model['retrievedAt'],now)
    if model['targetGw']!=nxt or model['deadlineAt']!=upcoming['deadline_time']:raise ValueError('Forecast deadline mismatch')
    deadline,updated=price_clock(b,datetime.now(timezone.utc))
    projections=forecasts_for(model,b,nxt)
    groups=select(b['elements'],projections,deadline)
    teams={t['id']:t for t in b['teams']};players={};slides=[]
    for group,p,target in groups:
        pid=p['id'];t=teams[p['team']];v=projections.get(pid)
        # An exact gross-transfer leader may not have a model row (e.g. an
        # injured or departed player). Preserve the official rank and disclose
        # unavailable forecasts. The four price-watch picks still need a model.
        if not v and group=='hold':raise ValueError('Missing forecast for price-watch player')
        v=v or {}
        players[str(pid)]={'name':p['web_name'],'code':p['code'],'team_code':t['code'],'team_id':t['id'],'team':t['name'],'club':t['short_name'],'next_xpts':v.get('points'),'next_xmins':v.get('expectedMinutes')}
        slides.append({'kind':group,'id':pid,'transfers_in':p['transfers_in_event'],'transfers_out':p['transfers_out_event'],'price_target':target[0] if target else None,'price_band':target[1] if target else None,'status':p['status'],'chance':p.get('chance_of_playing_next_round')})
    episode={'schema_version':1,'gameweek':gw,'next_gameweek':nxt,'season_through':gw,'review_confirmed':confirmed,'deadline':upcoming['deadline_time'],'source_snapshot_at':snap['retrieved_at'],'model_computed_at':model['computedAt'],'model_retrieved_at':model['retrievedAt'],'model_receipt':receipt,'price_update_at':deadline.isoformat(),'price_source_updated_at':updated.isoformat(),'players':players,'slides':slides,'bootstrap_names':{'elements':[p for p in b['elements'] if str(p['id']) in players],'teams':b['teams']}}
    def history(key):return key,get_json(f'{API}/element-summary/{key}/')
    with ThreadPoolExecutor(max_workers=6) as pool:histories=dict(pool.map(history,players))
    cohort=sample_eo(gw);enrich(episode,b,fixtures,histories,cohort)
    for row in slides:
        p=players[str(row['id'])];h=histories[str(row['id'])]['history']
        p['round_points']=sum(float(x['total_points']) for x in h if x['round']==gw)
        opponents=p['fixtures'][0]['opponents']
        fixture=' and '.join(o['short_name']+' '+o['venue'] for o in opponents) if opponents else 'a blank'
        xpts=round(p['next_xpts'],1) if p['next_xpts'] is not None else None
        mins=round(p['next_xmins']) if p['next_xmins'] is not None else None
        name=p['name']
        # Transfer demand is not a recommendation on its own. Give a conditional reason.
        if row['kind']=='buy':
            reason='check availability' if row['status']!='a' or row['chance'] not in (None,100) else ('model forecast unavailable' if mins is None else 'strong projected role' if mins>=60 else 'minutes risk')
            speech=(f"{name}. {xpts} xPts, {fixture}. {reason.capitalize()}." if xpts is not None else f"{name}. No model forecast. {fixture}. {reason.capitalize()}.")
            banner=f"{row['transfers_in']:,} transfers IN"
        elif row['kind']=='sell':
            reason='availability risk' if row['status']!='a' or row['chance'] not in (None,100) else ('model forecast unavailable' if mins is None else 'minutes risk' if mins<60 else 'compare replacements before selling')
            speech=(f"{name}. {xpts} xPts, {fixture}. {reason.capitalize()}." if xpts is not None else f"{name}. No model forecast. {fixture}. {reason.capitalize()}.")
            banner=f"{row['transfers_out']:,} transfers OUT"
        else:
            direction='rise' if row['price_target']>0 else 'fall'
            speech=f"{name}. {xpts} xPts, {fixture}. Watch price {direction}."
            banner=f"Price {direction} target {abs(row['price_target']):.1f}%"
        row.update(speech=speech,banner=banner)
    episode['source_receipts']={'bootstrap_sha256':hashlib.sha256(json.dumps(b,sort_keys=True).encode()).hexdigest(),'histories':{k:hashlib.sha256(json.dumps(v,sort_keys=True).encode()).hexdigest() for k,v in histories.items()}}
    return episode
