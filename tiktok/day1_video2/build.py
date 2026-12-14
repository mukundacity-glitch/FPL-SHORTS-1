"""Fresh, fail-closed three-report episode; no fixed players or gameweeks."""
import argparse,hashlib,json,re,sys
from pathlib import Path
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
import requests
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'day1_video1'))
from build_episode import fetch_model, fresh
from forecast_validation import validate_model
from player_episode import select_basis
from player_data import enrich
import notebook_core as core

from archive_reader import load as load_archive, review_period

def cumulative_from_archive(bootstrap,period,data):
    fields=('minutes','expected_goals','goals_scored','defensive_contribution')
    totals={p['id']:{field:0. for field in fields} for p in bootstrap['elements']}
    for gw in range(1,period['gameweek']+1):
        payload=data['live'][str(gw)];games=[f for f in period['fixtures'] if f['event']==gw]
        core._validate_event_statistics(payload,games,fields)
        for record in payload['elements']:
            if record['id'] in totals:
                for field in fields:totals[record['id']][field]+=float(record['stats'][field])
    return {**bootstrap,'elements':[{**p,**totals[p['id']]} for p in bootstrap['elements']]}


def build(snapshot,model,receipt,cache,owned_archive=None):
    if owned_archive is None:raise ValueError("Verified owned archive required; no live provider fallback")
    now=datetime.now(timezone.utc);b=snapshot['bootstrap'];fixtures=snapshot['fixtures']
    review,upcoming,confirmed=select_basis(b,fixtures,now);period=core.reporting_period(b,fixtures)
    if review['id']!=upcoming['id']-1:raise ValueError('Previous gameweek mismatch')
    period=review_period(period,fixtures,review['id'],snapshot['retrieved_at'])
    confirmed=confirmed and not period['provisional']
    validate_model(model,now,upcoming['id'],upcoming['deadline_time'])
    snapshot['period']=period
    limited=cumulative_from_archive(b,period,owned_archive)
    totals={p['id']:p for p in limited['elements']};official={p['id']:p for p in b['elements']};teams={t['id']:t for t in b['teams']}
    history={p['id']:p for p in model['snapshot']['players']};forecasts={}
    for row in model['predictions']:
        pid=row['playerId']
        if pid not in official:continue
        if history.get(pid,{}).get('code')!=official[pid]['code'] or history[pid]['teamId']!=official[pid]['team']:raise ValueError('Forecast identity changed')
        v=next((v for v in row['gameweeks'] if v['gw']==upcoming['id']),None)
        if v:forecasts[pid]=v
    def ranked(field):return sorted([p for p in totals.values() if p['element_type']!=1 and float(p['minutes'])>0],key=lambda p:(-float(p[field]),p['id']))[:5]
    dc=ranked('defensive_contribution');xg=ranked('expected_goals');state={row['team']:row for row in owned_archive['game_state']};events=owned_archive['timelines']
    eligible=[p for p in official.values() if p['status']=='a' and p.get('chance_of_playing_next_round') in (None,100) and (forecasts.get(p['id'],{}).get('expectedMinutes') or 0)>=60]
    ahead=[]
    for team,values in sorted(state.items(),key=lambda x:(-x[1]['winning'],x[0])):
        candidates=[p for p in eligible if teams[p['team']]['name']==team and forecasts[p['id']].get('points') is not None]
        if not candidates:continue
        ahead.append(max(candidates,key=lambda p:(forecasts[p['id']]['points'],-p['id'])))
        if len(ahead)==5:break
    if len(ahead)!=5:raise ValueError('Fewer than five eligible game-state watch players')
    chapters=[];players={}
    for kind,title,rows in [('defcon','THE DEFCON REPORT',dc),('xg',"WHO CREATES THE CHANCES?",xg),('state','GAME STATE • THE GW OUTLOOK',ahead)]:
        cards=[]
        for p in rows:
            pid=p['id'];p=official[pid];t=teams[p['team']];projection=forecasts.get(pid,{})
            players[str(pid)]={'name':p['web_name'],'first_name':p['first_name'],'second_name':p['second_name'],'code':p['code'],'team_code':t['code'],'team_id':t['id'],'team':t['name'],'club':t['short_name'],'next_xpts':projection.get('points'),'next_xmins':projection.get('expectedMinutes')}
            if kind=='defcon':
                metric=float(totals[pid]['defensive_contribution']);label='DEFCON ACTIONS';speech=f"{p['web_name']}, {metric:g} defensive actions."
            elif kind=='xg':
                metric=float(totals[pid]['expected_goals']);label='SEASON xG';speech=f"{p['web_name']}, {metric:.1f} expected goals."
            else:
                metric=state[t['name']]['winning'];label='TEAM TIME AHEAD %';speech=f"{p['web_name']}, club ahead {metric:.0f} percent. Team context."
            cards.append({'id':pid,'metric':round(metric,2),'label':label,'speech':speech})
        chapters.append({'kind':kind,'title':title,'cards':cards})
    episode={'schema_version':1,'gameweek':review['id'],'next_gameweek':upcoming['id'],'season_through':review['id'],'review_confirmed':confirmed,'players':players,'slides':chapters,'output_size':[2160,3840],'max_seconds':70,'source_snapshot_at':snapshot['retrieved_at'],'model_computed_at':model['computedAt'],'model_retrieved_at':model['retrievedAt'],'model_receipt':receipt,'period':period,'timeline_count':len(events),'notes':['DefCon actions are not awarded FPL points.','xG and actions credited to current clubs, using current player positions.','Time ahead: verified regulation 90-minute intervals, stoppage excluded; not win probability.','Game-state watch: highest eligible Vortex xPTS player from each leading club. Forecasts are not guarantees.']}
    histories={pid:{'history':[]} for pid in players}
    for gameweek,payload in owned_archive['live'].items():
        for record in payload['elements']:
            pid=str(record['id'])
            if pid in histories:histories[pid]['history'].append({**record['stats'],'round':int(gameweek)})
    enrich(episode,b,fixtures,histories,owned_archive['eo'])
    for pid,p in players.items():p['round_points']=sum(float(h['total_points']) for h in histories[pid]['history'] if h['round']==review['id'])
    # Independent history sums must reconcile with the notebook's live-event sums.
    for pid,p in players.items():
        for field in ('minutes','expected_goals','defensive_contribution'):
            if abs(p['season_stats'][field]-float(totals[int(pid)][field]))>.011:raise ValueError(f'History/live discrepancy: {pid} {field}')
    episode['timeline_receipts']=events
    episode['owned_archive_generated_at']=owned_archive['generated_at']
    episode['archive_source']='MY-FPL-DATA/independent_data/archive/latest.json.gz'
    episode['ingestion_provider_counts']={p:sum(r['provenance']['provider']==p for r in events) for p in {r['provenance']['provider'] for r in events}}
    return episode

def current_forecast(data, now):
    event = next(e for e in data['bootstrap']['events'] if e['id']==data['next_gameweek'])
    # A Premier League season starts in the second half of a calendar year.
    deadline = datetime.fromisoformat(event['deadline_time'].replace('Z','+00:00'))
    start = deadline.year if deadline.month >= 7 else deadline.year-1
    season = f'{start}/{(start+1)%100:02d}'
    try:
        validate_model(data.get('model') or {}, now, event['id'], event['deadline_time'], season)
        return data['model'], data['model_receipt']
    except ValueError as error:
        print(f'Embedded model rejected: {error}. Reacquiring from original Vortex forecast archive.', flush=True)
    with requests.Session() as session:
        return fetch_model(event['id'], now, session, deadline=event['deadline_time'], season=season)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=ROOT/'output');parser.add_argument('--archive',type=Path,default=ROOT/'sources/owned_archive.json.gz');args=parser.parse_args();args.out.mkdir(parents=True,exist_ok=True)
    data=load_archive(args.archive)
    snapshot={'bootstrap':data['bootstrap'],'fixtures':data['fixtures'],'retrieved_at':data['source_snapshot_at']}
    model,receipt=current_forecast(data,datetime.now(timezone.utc))
    episode=build(snapshot,model,receipt,ROOT/'data',owned_archive=data)
    episode['owned_archive_sha256']=hashlib.sha256(args.archive.read_bytes()).hexdigest()
    (args.out/'episode.json').write_text(json.dumps(episode,ensure_ascii=False,indent=2))
    print(f"Verified owned GW1–{episode['gameweek']}; {episode['timeline_count']} timelines; 3 slides × 5 players; forecast provenance recorded")
if __name__=='__main__':main()
