"""Current previous-round/season evidence and position-aware next-GW cards."""
import json
import os
import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path
import requests
from build_episode import fresh,fetch_model,MODEL_REPO
from refresh_data import ROOT,API,refresh
from player_data import get_json,sample_eo,enrich


def select_basis(bootstrap,fixtures,now):
    future=[e for e in bootstrap['events'] if datetime.fromisoformat(e['deadline_time'].replace('Z','+00:00'))>now]
    if not future:raise ValueError('No upcoming deadline')
    upcoming=min(future,key=lambda e:e['deadline_time'])
    previous=[e for e in bootstrap['events'] if e['id']<upcoming['id']]
    if not previous:raise ValueError('No preceding gameweek to review')
    review=max(previous,key=lambda e:e['id'])
    games=[f for f in fixtures if f.get('event')==review['id']]
    confirmed=bool(review.get('finished') and review.get('data_checked') and games and all(f.get('finished') for f in games))
    return review,upcoming,confirmed


def build(snapshot,live,model,receipt,now,run_id):
    fresh(snapshot['retrieved_at'],now);fresh(model['computedAt'],now);fresh(model['retrievedAt'],now)
    b=snapshot['bootstrap'];review,upcoming,confirmed=select_basis(b,snapshot['fixtures'],now)
    gw,nxt=review['id'],upcoming['id']
    if model['targetGw']!=nxt or model['deadlineAt']!=upcoming['deadline_time']:raise ValueError('Forecast deadline mismatch')
    official={p['id']:p for p in b['elements']};teams={t['id']:t for t in b['teams']}
    prior={p['id']:p for p in model['snapshot']['players']};forecasts={}
    for row in model['predictions']:
        pid=row['playerId'];p=official.get(pid)
        if not p:continue
        if prior.get(pid,{}).get('code')!=p['code'] or prior[pid]['teamId']!=p['team']:raise ValueError('Forecast identity changed')
        forecast=next((v for v in row['gameweeks'] if v['gw']==nxt),None)
        if forecast:forecasts[pid]=forecast
    eligible=[pid for pid,v in forecasts.items() if v.get('points') is not None and (v.get('expectedMinutes') or 0)>=60
              and official[pid]['status']=='a' and official[pid].get('chance_of_playing_next_round') in (None,100)]
    eligible.sort(key=lambda pid:(-forecasts[pid]['points'],pid))
    picks={position:next(pid for pid in eligible if official[pid]['element_type']==position) for position in (1,2,3,4)}
    rows={r['id']:r['stats'] for r in live['elements'] if r['id'] in official}
    played=[pid for pid,s in rows.items() if s['minutes']>0]
    leader=max(played,key=lambda pid:(rows[pid]['total_points'],rows[pid]['minutes'],-pid)) if played else eligible[0]
    exposure=max(eligible,key=lambda pid:float(official[pid]['selected_by_percent']))
    featured=[leader,leader,picks[3],picks[2],picks[1],picks[4],exposure,eligible[0]]
    selected=set(featured);players={}
    for pid in selected:
        p=official[pid];t=teams[p['team']];projection=forecasts.get(pid,{})
        players[str(pid)]={'name':p['web_name'],'code':p['code'],'team_code':t['code'],'team_id':t['id'],
                          'team':t['name'],'club':t['short_name'],'first_name':p['first_name'],'second_name':p['second_name'],
                          'next_xpts':projection.get('points'),'next_xmins':projection.get('expectedMinutes'),
                          'round_stats':rows.get(pid,{}),'round_points':rows.get(pid,{}).get('total_points')}
    name=lambda pid:players[str(pid)]['name']
    state='CONFIRMED' if confirmed else 'PROVISIONAL'
    scope=f'GW1–{gw} SEASON | GW{gw} {state}'
    intro=(f'Gameweek {gw} is '+('complete.' if confirmed else 'still provisional.')+
           f' Use season evidence through Gameweek {gw}, then check the Gameweek {nxt} outlook.')
    round_speech=(f"{name(leader)} has {rows[leader]['total_points']} points in Gameweek {gw}. "
                  f"{'That return is confirmed.' if confirmed else 'The round is not final yet.'} "
                  'Compare the season record, price and fixtures before chasing the haul.') if played else (
                  f'No played minutes are recorded for Gameweek {gw} yet. These cards use the available season evidence, with no older round substituted.')
    mid,defender,keeper,forward=(picks[p] for p in (3,2,1,4))
    titles=['THE NEXT MOVE STARTS HERE',f'GW{gw}: THE RETURN IN CONTEXT','MIDFIELD: PRICE & UPSIDE',
            'DEFENCE: MORE THAN CLEAN SHEETS','GOALKEEPER: SAVES & SECURITY','FORWARD: GOALS & INVOLVEMENT',
            'OWNERSHIP IS NOT EFFECTIVE OWNERSHIP','YOUR DEADLINE CHECKLIST']
    speeches=[intro,round_speech,
        f"{name(mid)} leads eligible midfielders at {forecasts[mid]['points']:g} expected points. Check price, minutes and fixtures. Forecasts are not guarantees.",
        f"{name(defender)} projects at {forecasts[defender]['points']:g} expected points. Check goals, clean sheets and defensive contribution. Fixtures help judge the value.",
        f"{name(keeper)}: {forecasts[keeper]['points']:g} expected points. Compare saves, clean sheets and expected goals conceded. Check the starting role.",
        f"{name(forward)} tops eligible forwards at {forecasts[forward]['points']:g} expected points. Compare season goals with expected goals and assists. Those numbers describe the chances behind the returns.",
        f"{name(exposure)} has high ownership. Effective ownership includes captain and bench multipliers. The card uses an observed top fifty sample, not a global estimate.",
        'Check minutes, fixtures and availability. Follow F P L Vortex for the next player briefing.']
    captions=[f'GW{gw} evidence → GW{nxt} decisions',f'GW{gw} is {state.lower()}. Keep the context.',
              'Price. Minutes. Fixtures. Then the move.','Attack + defence + DefCon.','Saves. Clean sheets. Starting security.',
              'Goals versus the chances behind them.','Owned % and sampled EO measure different things.','Check the role before you chase the points.']
    seconds=[8,12,12,12,12,13,13,8];facts=[];slides=[]
    for i,pid in enumerate(featured):
        fact={'player_id':pid,'round':gw,'round_status':state,'round_stats':rows.get(pid),
              'forecast_gameweek':nxt,'forecast':forecasts.get(pid),'forecast_source':receipt}
        facts.append(fact)
        slides.append({'seconds':seconds[i],'title':titles[i],'profile':'intro' if i in (0,5) else 'fixed',
                       'cards':[{'id':pid,'metric':str(rows.get(pid,{}).get('total_points','N/A')),
                                 'label':f'GW{gw} {state}'}],
                       'caption':captions[i],'speech':speeches[i],'evidence':[json.dumps(fact,sort_keys=True)]})
    top_round=sorted(played,key=lambda pid:(-rows[pid]['total_points'],pid))[:4]
    return {'schema_version':1,'source_project':MODEL_REPO,'source_type':'previous gameweek and season-to-date player intelligence',
            'source_snapshot_at':snapshot['retrieved_at'],'source_commit':receipt['commit'],'source_run_id':run_id,
            'archived':False,'publish_enabled':False,'gameweek':gw,'next_gameweek':nxt,'season':model['season'],
            'review_confirmed':confirmed,'season_through':gw,'heading':'PLAYER INTELLIGENCE',
            'players':players,'slides':slides,'visual_style':'player-cards-4k','data_label':scope,
            'model_receipt':receipt,'model_computed_at':model['computedAt'],'model_retrieved_at':model['retrievedAt'],
            'model_calibration':model['calibration'],'output_size':[2160,3840],
            'social_summary':{'review_returns':[{'name':official[pid]['web_name'],'points':rows[pid]['total_points']} for pid in top_round],
                              'forecast_watch':[{'name':official[pid]['web_name'],'points':forecasts[pid]['points']} for pid in (mid,defender,keeper,forward)]},
            'bootstrap_names':{'elements':[official[pid] for pid in selected],'teams':b['teams']}},facts


def main():
    now=datetime.now(timezone.utc);snapshot=refresh(ROOT/'data/official-fpl.json')
    review,upcoming,_=select_basis(snapshot['bootstrap'],snapshot['fixtures'],now)
    live=get_json(f"{API}/event/{review['id']}/live/")
    with requests.Session() as session:model,receipt=fetch_model(upcoming['id'],now,session)
    episode,facts=build(snapshot,live,model,receipt,datetime.now(timezone.utc),os.environ.get('GITHUB_RUN_ID') or f'local:{now.isoformat()}')
    def history(key):return key,get_json(f'{API}/element-summary/{key}/')
    with ThreadPoolExecutor(max_workers=6) as pool:histories=dict(pool.map(history,episode['players']))
    cohort=sample_eo(review['id'])
    enrich(episode,snapshot['bootstrap'],snapshot['fixtures'],histories,cohort)
    for key,p in episode['players'].items():
        facts.append({'player':key,'season_stats':p['season_stats'],'price':p['price'],'ownership':p['ownership'],
                      'effective_ownership':p['eo'],'eo_scope':episode['eo_cohort'],'fixtures':p['fixtures']})
    episode['history_receipts']={key:{'url':f'{API}/element-summary/{key}/',
                                      'sha256':hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()} for key,value in histories.items()}
    episode['review_receipt']={'url':f"{API}/event/{review['id']}/live/",'sha256':hashlib.sha256(json.dumps(live,sort_keys=True).encode()).hexdigest()}
    directory=ROOT/'data/episode';directory.mkdir(parents=True,exist_ok=True)
    evidence='\n'.join(json.dumps(f,sort_keys=True) for f in facts)
    from render import validate
    validate(episode,evidence)
    for name,data in [('episode.json',episode),('official.json',snapshot),('live.json',live),('model.json',model),('histories.json',histories),('eo.json',cohort)]:
        (directory/name).write_text(json.dumps(data,ensure_ascii=False,indent=2))
    (directory/'source.txt').write_text(evidence)
    print(f"Built native 4K player episode: season GW1–{review['id']}, preceding GW{review['id']} {'confirmed' if episode['review_confirmed'] else 'provisional'}, next GW{upcoming['id']}")


if __name__=='__main__':main()
