"""Position-aware season history and observed effective ownership, with explicit scope."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import requests

API='https://fantasy.premierleague.com/api'
FIELDS=('total_points','minutes','starts','goals_scored','assists','clean_sheets','goals_conceded',
        'saves','penalties_saved','bonus','defensive_contribution','expected_goals','expected_assists',
        'expected_goal_involvements','expected_goals_conceded')


def get_json(url):
    response=requests.get(url,timeout=(10,40));response.raise_for_status();return response.json()


def season_totals(history,through):
    rows=[r for r in history if 1<=r['round']<=through]
    if not rows:raise ValueError('Missing season history through previous gameweek')
    result={field:round(sum(float(r.get(field,0)) for r in rows),2) for field in FIELDS}
    result['appearances']=sum(r.get('minutes',0)>0 for r in rows)
    result['through_gameweek']=through
    return result


def sample_eo(gameweek, league_id=314):
    """Observed multiplier-weighted public picks, never presented as exact global EO."""
    source=f'{API}/leagues-classic/{league_id}/standings/'
    standings=get_json(source)
    if standings['league']['name']!='Overall':raise ValueError('EO source is not the Overall league')
    leaders=standings['standings']['results'][:50]
    def fetch(row):
        try:return row['rank'],get_json(f"{API}/entry/{row['entry']}/event/{gameweek}/picks/")['picks']
        except (requests.RequestException,KeyError,ValueError):return row['rank'],None
    with ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(fetch,leaders))
    valid=[(rank,picks) for rank,picks in results if picks and len(picks)==15]
    if len(valid)<20:raise ValueError('Insufficient public picks for an EO sample')
    weighted={}
    for _,picks in valid:
        for pick in picks:
            pid=str(pick['element']);weighted[pid]=weighted.get(pid,0)+max(0,pick['multiplier'])
    return {'gameweek':gameweek,'source':source,'observed_at':datetime.now(timezone.utc).isoformat(),
            'sample_size':len(valid),'rank_range':[min(r for r,_ in valid),max(r for r,_ in valid)],
            'label':f'EO top {len(leaders)} sample','exact_global':False,
            'percent':{pid:round(100*count/len(valid),1) for pid,count in weighted.items()}}


def enrich(episode,bootstrap,fixtures,histories,cohort):
    players={p['id']:p for p in bootstrap['elements']};teams={t['id']:t for t in bootstrap['teams']}
    next_gw=episode['next_gameweek'];through=episode['gameweek']
    for key,p in episode['players'].items():
        raw=players[int(key)];totals=season_totals(histories[key]['history'],through)
        p.update(position_id=raw['element_type'],position={1:'GK',2:'DEF',3:'MID',4:'FWD'}[raw['element_type']],
                 price=raw['now_cost']/10,ownership=float(raw['selected_by_percent']),
                 eo=cohort['percent'].get(key,0.0),eo_label=cohort['label'],season_stats=totals)
        p['fixtures']=[]
        for gw in range(next_gw,next_gw+5):
            if gw>max(e['id'] for e in bootstrap['events']):break
            matches=[f for f in fixtures if f.get('event')==gw and raw['team'] in (f['team_h'],f['team_a'])]
            opponents=[]
            for f in matches:
                home=f['team_h']==raw['team'];other=teams[f['team_a'] if home else f['team_h']]
                opponents.append({'id':other['id'],'code':other['code'],'short_name':other['short_name'],
                                  'name':other['name'],'venue':'H' if home else 'A',
                                  'difficulty':f.get('team_h_difficulty' if home else 'team_a_difficulty')})
            p['fixtures'].append({'gameweek':gw,'opponents':opponents})
    episode['eo_cohort']={k:v for k,v in cohort.items() if k!='percent'}
