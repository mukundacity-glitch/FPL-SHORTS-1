"""Fresh, fail-closed three-report episode; no fixed players or gameweeks."""
import argparse,hashlib,json,re,sys
from pathlib import Path
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
import requests
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'day1_video1'))
from refresh_data import refresh
from build_episode import fetch_model,fresh
from player_episode import select_basis
from player_data import get_json,sample_eo,enrich
import notebook_core as core

ESPN='https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard'
ALIASES={'Leeds United':'Leeds','AFC Bournemouth':'Bournemouth','Brighton & Hove Albion':'Brighton','Manchester City':'Man City','Manchester United':'Man Utd','Newcastle United':'Newcastle','Tottenham Hotspur':'Spurs','Nottingham Forest':"Nott'm Forest"}
def name(value):return ALIASES.get(value,value)

def states(snapshot,cache):
    fixtures=[f for f in snapshot['fixtures'] if f.get('event') and f['event']<=snapshot['period']['gameweek']]
    dates=sorted({f['kickoff_time'][:10].replace('-','') for f in fixtures});cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
    def day(d):
        path=cache/f'espn-{d}.json'
        if path.exists():return json.loads(path.read_text())
        response=requests.get(ESPN,params={'dates':d},timeout=(10,40));response.raise_for_status()
        value=response.json();path.write_text(json.dumps(value));return value
    with ThreadPoolExecutor(max_workers=6) as pool:feeds=list(pool.map(day,dates))
    names={t['id']:t['name'] for t in snapshot['bootstrap']['teams']};events={};receipts=[]
    for feed in feeds:
        for event in feed.get('events',[]):
            for match in event['competitions']:
                sides={p['homeAway']:p for p in match['competitors']}
                key=(name(sides['home']['team']['displayName']),name(sides['away']['team']['displayName']))
                if key in events:raise ValueError('Duplicate ESPN match identity')
                events[key]=(event,match,sides)
    result={t:{'winning':0.,'drawing':0.,'losing':0.,'matches':0} for t in names.values()}
    for fixture in fixtures:
        home,away=names[fixture['team_h']],names[fixture['team_a']]
        event,match,sides=events[(home,away)]
        expected=(fixture['team_h_score'],fixture['team_a_score'])
        if not match['status']['type'].get('completed') or tuple(int(sides[s]['score']) for s in ('home','away'))!=expected:raise ValueError('Unverified final score')
        stamp=lambda v:datetime.fromisoformat(v.replace('Z','+00:00'))
        if abs((stamp(event['date'])-stamp(fixture['kickoff_time'])).total_seconds())>3600:raise ValueError('Kickoff mismatch')
        goals=[]
        for detail in match.get('details',[]):
            if not detail.get('scoringPlay') or detail.get('shootout'):continue
            if detail.get('scoreValue')!=1:raise ValueError('Unsupported scoring event')
            clock=detail['clock']['displayValue'];m=re.fullmatch(r"(\d+)'(?:\+(\d+)')?",clock)
            if not m:raise ValueError('Unverified scoring clock')
            minute=int(m.group(1))
            if not 0<=minute<=90 or (m.group(2) and minute not in (45,90)):raise ValueError('Unsupported stoppage clock')
            team=str(detail['team']['id']);h=str(sides['home']['id']);a=str(sides['away']['id'])
            if team not in (h,a):raise ValueError('Unresolved scoring side')
            # ESPN's scoring-play team identifies the credited side, including own goals.
            goals.append({'minute':minute,'side':'h' if team==h else 'a','own_goal':bool(detail.get('ownGoal')),'source_time':clock})
        minutes=core._timeline_from_verified_goals(goals,expected)
        for state,v in minutes.items():result[home][state]+=v
        for state in ('winning','drawing','losing'):result[away][state]+=minutes[{'winning':'losing','losing':'winning','drawing':'drawing'}[state]]
        result[home]['matches']+=1;result[away]['matches']+=1
        receipts.append({'fixture_id':fixture['id'],'event_id':event['id'],'provider':'ESPN','url':f'{ESPN}?dates={fixture["kickoff_time"][:10].replace("-", "")}','score':expected,'goals':goals})
    for team,row in result.items():
        duration=row['matches']*90
        if not duration or abs(sum(row[s] for s in ('winning','drawing','losing'))-duration)>1e-7:raise ValueError('Incomplete regulation minutes')
        for state in ('winning','drawing','losing'):row[state]=100*row[state]/duration
    if len(receipts)!=snapshot['period']['fixture_count']:raise ValueError('Incomplete season timelines')
    return result,receipts

def build(snapshot,model,receipt,cache):
    now=datetime.now(timezone.utc);b=snapshot['bootstrap'];fixtures=snapshot['fixtures']
    review,upcoming,confirmed=select_basis(b,fixtures,now);period=core.reporting_period(b,fixtures)
    if period['gameweek']!=review['id'] or review['id']!=upcoming['id']-1:raise ValueError('Previous whole gameweek is incomplete: no older substitute')
    if model['targetGw']!=upcoming['id'] or model['deadlineAt']!=upcoming['deadline_time']:raise ValueError('Forecast target mismatch')
    fresh(model['computedAt'],now);fresh(model['retrievedAt'],now)
    snapshot['period']=period
    limited=core.cumulative_player_bootstrap(b,period,('minutes','expected_goals','goals_scored','defensive_contribution'),Path(cache)/'events')
    totals={p['id']:p for p in limited['elements']};official={p['id']:p for p in b['elements']};teams={t['id']:t for t in b['teams']}
    history={p['id']:p for p in model['snapshot']['players']};forecasts={}
    for row in model['predictions']:
        pid=row['playerId']
        if pid not in official:continue
        if history.get(pid,{}).get('code')!=official[pid]['code'] or history[pid]['teamId']!=official[pid]['team']:raise ValueError('Forecast identity changed')
        v=next((v for v in row['gameweeks'] if v['gw']==upcoming['id']),None)
        if v:forecasts[pid]=v
    def ranked(field):return sorted([p for p in totals.values() if p['element_type']!=1 and float(p['minutes'])>0],key=lambda p:(-float(p[field]),p['id']))[:5]
    dc=ranked('defensive_contribution');xg=ranked('expected_goals');state,events=states(snapshot,Path(cache)/'timelines')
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
    episode={'schema_version':1,'gameweek':review['id'],'next_gameweek':upcoming['id'],'season_through':review['id'],'review_confirmed':confirmed,'players':players,'slides':chapters,'output_size':[2160,3840],'max_seconds':70,'source_snapshot_at':now.isoformat(),'model_computed_at':model['computedAt'],'model_retrieved_at':model['retrievedAt'],'model_receipt':receipt,'period':period,'timeline_count':len(events),'notes':['DefCon actions are not awarded FPL points.','xG and actions credited to current clubs, using current player positions.','Time ahead: verified regulation 90-minute intervals, stoppage excluded; not win probability.','Game-state watch: highest eligible Vortex xPTS player from each leading club. Forecasts are not guarantees.']}
    histories={}
    def fetch(pid):return pid,get_json(f'https://fantasy.premierleague.com/api/element-summary/{pid}/')
    with ThreadPoolExecutor(max_workers=6) as pool:
        for pid,h in pool.map(fetch,players):histories[pid]=h
    enrich(episode,b,fixtures,histories,sample_eo(review['id']))
    for pid,p in players.items():p['round_points']=sum(float(h['total_points']) for h in histories[pid]['history'] if h['round']==review['id'])
    # Independent history sums must reconcile with the notebook's live-event sums.
    for pid,p in players.items():
        for field in ('minutes','expected_goals','defensive_contribution'):
            if abs(p['season_stats'][field]-float(totals[int(pid)][field]))>.011:raise ValueError(f'History/live discrepancy: {pid} {field}')
    episode['timeline_receipts']=events
    return episode

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=ROOT/'output');args=parser.parse_args();args.out.mkdir(parents=True,exist_ok=True)
    snapshot=refresh(ROOT/'data/official.json');now=datetime.now(timezone.utc);_,upcoming,_=select_basis(snapshot['bootstrap'],snapshot['fixtures'],now)
    with requests.Session() as session:model,receipt=fetch_model(upcoming['id'],now,session)
    episode=build(snapshot,model,receipt,ROOT/'data');(args.out/'episode.json').write_text(json.dumps(episode,ensure_ascii=False,indent=2))
    print(f"Verified GW1–{episode['gameweek']}; {episode['timeline_count']} timelines; 3 slides × 5 players")
if __name__=='__main__':main()
