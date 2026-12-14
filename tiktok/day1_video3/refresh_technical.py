"""Ingest copied archive rows; fill missing matches only from public, reconciled reports.
No publication; atomic owned cache. No older-round or zero-match substitution.
"""
import csv,gzip,hashlib,json,re,sys
from pathlib import Path
from datetime import datetime,timezone
from io import StringIO
from concurrent.futures import ThreadPoolExecutor
import requests
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'day1_video1'))
from player_episode import select_basis
sys.path.insert(0,str(ROOT.parent/'day1_video2'))
from archive_reader import validate, review_coverage
from build_episode import fresh, github_api_get
CORE='https://raw.githubusercontent.com/olbauday/FPL-Core-Insights/'

def get(url):
    r=requests.get(url,timeout=(10,40));r.raise_for_status();return r

def public_match(url,fixture,teams,identity):
    response=get('https://www.fotmob.com'+url)
    found=re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',response.text,re.S)
    if not found:raise ValueError('Public match data unavailable')
    page=json.loads(found[1])['props']['pageProps'];g=page['general'];h=page['header']
    if not g.get('finished') or int(g['matchRound'])!=fixture['event']:raise ValueError('Public fixture not finished/mismatched round')
    if [x['score'] for x in h['teams']]!=[fixture['team_h_score'],fixture['team_a_score']]:raise ValueError('Public/official score mismatch')
    kickoff=datetime.fromisoformat(g['matchTimeUTCDate'].replace('Z','+00:00'))
    if kickoff!=datetime.fromisoformat(fixture['kickoff_time'].replace('Z','+00:00')):raise ValueError('Public/official kickoff mismatch')
    # Team names are cross-checked by archive match metadata before this function.
    rows=[]
    for player in page['content']['playerStats'].values():
        stats={s['key']:s['stat'].get('value') for group in player['stats'] for s in group['stats'].values()}
        minutes=stats.get('minutes_played',0)
        if not minutes:continue
        code=int(player['optaId']);pid=identity.get(code)
        if pid is None:raise ValueError('Unmapped playing public identity: '+player['name'])
        required=['keeper_sweeper'] if player['isGoalkeeper'] else ['touches_opp_box']
        if any(stats.get(k) is None for k in required):raise ValueError('Missing mandatory technical stat')
        row={'player_id':str(pid),'minutes_played':str(minutes),'sweeper_actions':str(stats.get('keeper_sweeper') or 0),'touches_opposition_box':str(stats.get('touches_opp_box') or 0),'xa':str(stats.get('expected_assists') or 0),'interceptions':str(stats.get('interceptions') or 0)}
        # Total tackles are a distinct metric. Never assign them to tackles_won.
        if stats.get('matchstats.headers.tackles') is not None:row['tackles']=str(stats['matchstats.headers.tackles'])
        if stats.get('won_tackle') is not None:row['tackles_won']=str(stats['won_tackle'])
        rows.append(row)
    if len(rows)<22 or sum(float(r['minutes_played']) for r in rows)!=1980:raise ValueError('Incomplete playing-minute coverage')
    return rows,{'provider':'FotMob public match page','url':response.url,'retrieved_at':datetime.now(timezone.utc).isoformat(),'html_sha256':hashlib.sha256(response.content).hexdigest(),'score_checked':True,'kickoff_checked':True,'identity_codes':[int(p['optaId']) for p in page['content']['playerStats'].values() if p['stats']]}

def refresh(owned_path,out):
    now=datetime.now(timezone.utc);owned=validate(json.load(gzip.open(owned_path,'rt')),now);fresh(owned['source_snapshot_at'],now)
    b=owned['bootstrap'];fixtures=owned['fixtures'];review,nxt,confirmed=select_basis(b,fixtures,now);gw=review['id']
    games,pending=review_coverage(fixtures,gw,owned['source_snapshot_at'])
    with requests.Session() as session:
        response=github_api_get(session,'https://api.github.com/repos/olbauday/FPL-Core-Insights/commits/main',timeout=(10,40))
        response.raise_for_status()
        meta=response.json()
    commit=meta['sha'];year=int(nxt['deadline_time'][:4])
    if int(nxt['deadline_time'][5:7])<7:year-=1
    root=f'{CORE}{commit}/data/{year}-{year+1}/'
    def csv_get(path):return list(csv.DictReader(StringIO(get(root+requests.utils.quote(path,safe='/')).text)))
    identity=csv_get('players.csv');ids={int(p['player_code']):int(p['player_id']) for p in identity if p.get('player_code')}
    official={p['code']:p for p in b['elements']};teams={t['id']:t for t in b['teams']}
    batches={};receipts=[]
    def one(gw):return gw,csv_get(f'By Tournament/Premier League/GW{gw}/playermatchstats.csv'),csv_get(f'By Tournament/Premier League/GW{gw}/matches.csv')
    with ThreadPoolExecutor(max_workers=6) as pool:
        values=list(pool.map(one,range(1,gw+1)))
    for week,rows,matches in values:
        completed=[f for f in games if f['event']==week]
        if pending and week==gw:
            pending_fixtures=[f for f in fixtures if f['id'] in pending]
            def match_identity(m,f):
                return teams[f['team_h']]['code']==int(float(m['home_team'])) and teams[f['team_a']]['code']==int(float(m['away_team']))
            omitted={m['match_id'] for m in matches if any(match_identity(m,f) for f in pending_fixtures)}
            if any(r['match_id'] in omitted and float(r.get('minutes_played') or 0)>0 for r in rows):raise ValueError('Pending match already contains technical data; refresh official snapshot')
            matches=[m for m in matches if m['match_id'] not in omitted]
            rows=[r for r in rows if r['match_id'] not in omitted]
            if any(sum(match_identity(m,f) for f in completed)!=1 for m in matches):raise ValueError('Unexpected technical match identity')
            if len(matches)!=len(completed) or len({m['match_id'] for m in matches})!=len(completed):raise ValueError('Incomplete completed match metadata')
            if any(r['match_id'] not in {m['match_id'] for m in matches} for r in rows):raise ValueError('Unverified technical player match')
        present={r['match_id'] for r in rows if float(r.get('minutes_played') or 0)>0}
        for match in matches:
            if match['match_id'] in present:continue
            candidates=[f for f in completed if teams[f['team_h']]['code']==int(float(match['home_team'])) and teams[f['team_a']]['code']==int(float(match['away_team']))]
            if len(candidates)!=1:raise ValueError('Missing archive match has ambiguous identity')
            f=candidates[0]
            extra,receipt=public_match(match['match_url'],f,teams,ids)
            for r in extra:r['match_id']=match['match_id']
            rows.extend(extra);receipt.update(fixture_id=f['id'],match_id=match['match_id']);receipts.append(receipt)
        covered={r['match_id'] for r in rows if float(r.get('minutes_played') or 0)>0}
        if len(covered)!=len(completed):raise ValueError('Incomplete round technical coverage')
        batches[str(week)]=rows
    result={'generated_at':now.isoformat(),'core_commit':commit,'through':gw,'next_gameweek':nxt['id'],'deadline':nxt['deadline_time'],'fixture_count':len(games),'pending_fixture_ids':pending,'identity':identity,'batches':batches,'fallback_receipts':receipts,'scope':'Premier League only; current FPL identities; archive blank values retain original source zero convention'}
    out=Path(out);out.parent.mkdir(parents=True,exist_ok=True);temp=out.with_suffix('.tmp')
    with gzip.open(temp,'wt',encoding='utf-8') as file:json.dump(result,file,separators=(',',':'))
    temp.replace(out);print(f'Technical archive verified: GW1–{gw}, {len(games)} fixtures, {len(receipts)} public fallbacks',flush=True)
    return result
if __name__=='__main__':refresh(ROOT/'sources/owned_archive.json.gz',ROOT/'sources/technical_archive.json.gz')
