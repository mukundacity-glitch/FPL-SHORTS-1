"""Four technical reports from an independently saved, verified archive.
Source calculation functions remain byte-identical to Telegram-Bot.
"""
import gzip,hashlib,json,re,sys
from datetime import datetime,timezone
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
import csv
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'day1_video1'))
from player_episode import select_basis
sys.path.insert(0,str(ROOT.parent/'day1_video2'))
from archive_reader import validate, review_coverage
from build_episode import fresh
from player_data import enrich
import copied_math as math

def serialize(rows):
    fields=sorted(set().union(*(r.keys() for r in rows)));out=StringIO();w=csv.DictWriter(out,fields);w.writeheader();w.writerows(rows);return out.getvalue()
class LocalSession:
    def __init__(self,data):self.data=data
    def get(self,url,**kwargs):
        if url.endswith('/players.csv'):rows=self.data['identity']
        else:
            match=re.search(r'/GW(\d+)/playermatchstats.csv$',url)
            if not match:raise ValueError('Unexpected source request')
            rows=self.data['batches'][match[1]]
        return SimpleNamespace(text=serialize(rows),raise_for_status=lambda:None)
class Snapshot:
    def __init__(self,owned,season,next_gw):
        self.players=owned['bootstrap']['elements'];self.teams={t['id']:t for t in owned['bootstrap']['teams']};self.fixtures=owned['fixtures'];self.events=owned['bootstrap']['events'];self.season=season;self.next_gw=next_gw
    def name(self,p):return p['web_name']
    def photo_code(self,p):return p['code']
    def team_code(self,p):return self.teams[p['team']]['code']
    def gameweek(self):return self.next_gw

def build(owned,technical,defence=None):
    now=datetime.now(timezone.utc);validate(owned,now);fresh(owned['source_snapshot_at'],now);fresh(technical['generated_at'],now)
    review,nxt,confirmed=select_basis(owned['bootstrap'],owned['fixtures'],now);through=review['id']
    if technical['through']!=through or technical['next_gameweek']!=nxt['id'] or technical['deadline']!=nxt['deadline_time']:raise ValueError('Technical/official round mismatch')
    expected,pending=review_coverage(owned['fixtures'],through,owned['source_snapshot_at'])
    if technical.get('pending_fixture_ids',[])!=pending or technical['fixture_count']!=len(expected):raise ValueError('Incomplete review fixture coverage')
    confirmed=confirmed and not pending
    season=f"{int(nxt['deadline_time'][:4])-(int(nxt['deadline_time'][5:7])<7)}";snap=Snapshot(owned,season,nxt['id']);session=LocalSession(technical)
    chapters=[]
    for day,kind in [(3,'sweeper'),(4,'box')]:
        plan=math.build_weekly_analysis(SimpleNamespace(series_gw=through,series_day=day,task='technical_reports',edition=now.date().isoformat()),snap,now,session)
        rows=plan.extra['rows'];chapters.append({'kind':kind,'title':plan.title,'rows':rows,'featured':rows[:5],'unit':plan.extra['unit'],'minimum_minutes':220,'note':plan.extra['note']})
    metrics=('touches_opposition_box','xa','tackles_won','interceptions')
    # A missing tackles-won value must not turn into an invented zero.
    identity={int(p['player_id']):int(p['player_code']) for p in technical['identity'] if p.get('player_id') and p.get('player_code')}
    mid_codes={p['code'] for p in snap.players if p['element_type']==3}
    defence_missing=any(float(r.get('minutes_played') or 0)>0 and identity.get(int(r['player_id'])) in mid_codes and r.get('tackles_won') in (None,'') for batch in technical['batches'].values() for r in batch)
    players,_=math.player_totals(snap,through,session,int(season),('touches_opposition_box','xa'))
    rows,featured=math.profile_rows(players,snap,('Box touches',('touches_opposition_box',)),('Expected assists',('xa',)),(),350,False)
    chapters.append({'kind':'box_xa','title':'BOX TOUCHES vs xA','rows':rows,'featured':featured,'axes':['Box touches /90','Expected assists /90'],'minimum_minutes':350,'note':'Axis leaders, then combined normalized profile; not an xA ranking.'})
    if defence is not None:
        if len(defence['matches'])!=len(expected):raise ValueError('Incomplete total-tackle archive')
        data={'identity':technical['identity'],'batches':{str(g):[] for g in range(1,through+1)}}
        fixtures={f['id']:f for f in expected};seen=set()
        for m in defence['matches']:
            f=fixtures.get(m['fixture_id'])
            if f is None or f['event']!=m['gw'] or m['fixture_id'] in seen:raise ValueError('Duplicate/unexpected tackle match')
            seen.add(m['fixture_id'])
            data['batches'][str(m['gw'])].extend([{**r,'match_id':m['match_id']} for r in m['rows']])
        players,_=math.player_totals(snap,through,LocalSession(data),int(season),('xa','tackles','interceptions'))
        rows,featured=math.profile_rows(players,snap,('Expected assists',('xa',)),('Tackles + interceptions',('tackles','interceptions')),(3,),450,False)
        chapters.append({'kind':'midfield','title':'CREATION + DEFENSIVE WORK','rows':rows,'featured':featured,'axes':['Expected assists /90','Tackles + interceptions /90'],'minimum_minutes':450,'note':'Total tackles, not tackles won. Not FPL DefCon points.'})
    elif not defence_missing:
        players,_=math.player_totals(snap,through,session,int(season),('xa','tackles_won','interceptions'))
        rows,featured=math.profile_rows(players,snap,('Expected assists',('xa',)),('Tackles won + interceptions',('tackles_won','interceptions')),(3,),450,False)
        chapters.append({'kind':'midfield','title':'CREATION + DEFENSIVE WORK','rows':rows,'featured':featured,'axes':['Expected assists /90','Tackles won + interceptions /90'],'minimum_minutes':450,'note':'Tackles won + interceptions, not FPL DefCon points.'})
    code_to_player={p['code']:p for p in snap.players};players={}
    for chapter in chapters:
        for row in chapter['featured']:
            p=code_to_player[int(row['photo'])];t=snap.teams[p['team']];pid=str(p['id']);row['player_id']=p['id']
            players[pid]={'name':p['web_name'],'first_name':p['first_name'],'second_name':p['second_name'],'code':p['code'],'team_code':t['code'],'team':t['name'],'club':t['short_name'],'price':p['now_cost']/10,'ownership':float(p['selected_by_percent'])}
    # Attach the same verified official season, sampled EO and Vortex forecasts as the earlier posts.
    model=owned['model'];fresh(model['computedAt'],now);fresh(model['retrievedAt'],now)
    if model['targetGw']!=nxt['id'] or model['deadlineAt']!=nxt['deadline_time']:raise ValueError('Forecast target mismatch')
    model_identity={p['id']:p for p in model['snapshot']['players']}
    forecasts={r['playerId']:next((v for v in r['gameweeks'] if v['gw']==nxt['id']),{}) for r in model['predictions']}
    histories={pid:{'history':[]} for pid in players}
    for week,payload in owned['live'].items():
        if int(week)>through:continue
        for r in payload['elements']:
            pid=str(r['id'])
            if pid in histories:histories[pid]['history'].append({**r['stats'],'round':int(week)})
    for pid,p in players.items():
        f=forecasts.get(int(pid),{});identity=model_identity.get(int(pid),{})
        if identity.get('code')!=p['code']:raise ValueError('Forecast player identity mismatch')
        p.update(next_xpts=f.get('points'),next_xmins=f.get('expectedMinutes'))
    shell={'players':players,'gameweek':through,'next_gameweek':nxt['id'],'season_through':through}
    enrich(shell,owned['bootstrap'],owned['fixtures'],histories,owned['eo'])
    status='final' if confirmed else 'provisional' 
    for i,c in enumerate(chapters):
        names=', '.join(r['name'] for r in c['featured']);a=c['featured'][0]
        if c['kind']=='sweeper':speech=f"Spot the changing roles. This is Gameweek one to {through}; results remain {status}. {a['name']} leads sweeper actions with {a['value']:.0f}. The first five are {names}. Compare totals and per ninety. Sweeper actions do not earn direct fantasy points."
        elif c['kind']=='box':speech=f"Who keeps arriving in the danger area? {a['name']} leads with {a['value']:.0f} opposition box touches, {a['rate']:.2f} per ninety. The first five are {names}. Minimum: two hundred and twenty minutes. Touches measure involvement, not chance quality. Check the starting role."
        elif c['kind']=='box_xa':speech=f"Find players combining box involvement with creativity. The five profiles are {names}. {a['name']} records {a['rates'][0]:.2f} box touches and {a['rates'][1]:.2f} expected assists per ninety. Both axis leaders feature first, followed by combined profiles."
        else:speech=f"Compare midfield creation and defensive work. The five profiles are {names}. {a['name']} has {a['rates'][0]:.2f} expected assists and {a['rates'][1]:.2f} defensive actions per ninety. These are {c['axes'][1].replace(' /90','').lower()}, not defensive contribution points. Check roles and fixtures before Gameweek {nxt['id']}. Save the shortlist."
        c['speech']=speech;c['seconds']=22.5
    episode={'schema_version':1,'kind':'technical_reports','gameweek':through,'next_gameweek':nxt['id'],'review_confirmed':confirmed,'deadline':nxt['deadline_time'],'source_snapshot_at':owned['source_snapshot_at'],'model_computed_at':model['computedAt'],'model_retrieved_at':model['retrievedAt'],'technical_generated_at':technical['generated_at'],'core_commit':technical['core_commit'],'source_commit':math.manifest['commit'],'fixture_count':len(expected),'players':players,'slides':chapters,'output_size':[2160,3840],'fps':30,'seconds':90,'publish_ready':len(chapters)==4,'blocker':None if len(chapters)==4 else 'Missing tackles-won for final match; total-tackle alternative needs owner decision','technical_receipts':technical['fallback_receipts']}
    return episode

def main():
    owned=json.load(gzip.open(ROOT/'sources/owned_archive.json.gz','rt'));technical=json.load(gzip.open(ROOT/'sources/technical_archive.json.gz','rt'))
    decision=json.loads((ROOT/'sources/editorial_config.json').read_text()) if (ROOT/'sources/editorial_config.json').exists() else {}
    defence=json.load(gzip.open(ROOT/'sources/total_tackles_archive.json.gz','rt')) if decision.get('defence_metric')=='total_tackles' else None
    episode=build(owned,technical,defence);out=ROOT/'output';out.mkdir(exist_ok=True)
    (out/'episode.json').write_text(json.dumps(episode,ensure_ascii=False,indent=2))
    print(json.dumps({'ready':episode['publish_ready'],'blocker':episode['blocker'],'reports':[{ 'title':c['title'],'featured':[r['name'] for r in c['featured']],'words':len(c['speech'].split())} for c in episode['slides']]},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
