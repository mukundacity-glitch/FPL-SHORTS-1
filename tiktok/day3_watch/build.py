"""Sunday next-deadline position watch using the original Telegram shortlist."""
import hashlib,json,math
from datetime import datetime,timezone
from original_rank import collect_snapshot,retrying_session,Evidence,upcoming_deadline

def number(value):
    n=float(value)
    if not math.isfinite(n):raise ValueError("Non-finite official metric")
    return n

def select(snapshot,e):
    # Original autonomous_content.build defender-watch / form-minutes-targets;
    # striker subset of _goalkeeper_striker_watch (no goalkeeper cards).
    defenders=sorted(e.qualified(24,position=2),key=e.rank,reverse=True)[:4]
    midfielders=[p for p in sorted(e.qualified(24),key=e.rank,reverse=True) if p['element_type']==3][:4]
    strikers=sorted(e.qualified(24,position=4),key=e.rank,reverse=True)[:3]
    if not defenders or not midfielders or len(strikers)!=3:raise ValueError("Original position shortlist incomplete")
    return [('DEFENDER WATCH',defenders),('MIDFIELDER WATCH',midfielders),('STRIKER WATCH',strikers)]

def build(snapshot=None,evidence=None):
    session=retrying_session()
    s=snapshot or collect_snapshot(session)
    e=evidence or Evidence(s,s.fetched_at,session)
    deadline=upcoming_deadline(s)
    if not deadline or deadline<=s.fetched_at:raise ValueError("No confirmed next deadline")
    result={'gameweek':s.gameweek(),'deadline':deadline.isoformat(),'source_as_of':s.fetched_at.isoformat(),
            'source_model':'Original Telegram-Bot Evidence.rank (editorial score, not xPTS)',
            'source_blobs':['9de1779e4be6b393f28407af2ff1b9b706142316','572ceae3d6678f3684d21f0301f84245d79125c7','3301c4633691f58acb0300325c7cffcb1283db0c'],
            'players':{},'scenes':[],'bootstrap_names':{'elements':s.players,'teams':list(s.teams.values())}}
    for group,players in select(s,e):
        for rank,p in enumerate(players,1):
            rows=e.recent(p)
            fx=s.fixtures_for_gameweek(p,s.gameweek())
            if not fx or any(f[2] not in range(1,6) or not f[3] for f in fx):raise ValueError("Unverified next fixture")
            def total(k):return sum(number(row[k]) for row in rows)
            pos=p['element_type']; pid=str(p['id'])
            if pid in result['players']:raise ValueError("Duplicate player")
            stats={'Last 3 points':int(total('total_points')),'Last 3 minutes':int(total('minutes')),
                   'Last 3 goals':int(total('goals_scored')),'Last 3 assists':int(total('assists')),
                   'Last 3 xGI':round(total('expected_goal_involvements'),2)}
            if pos==2:
                stats.update({'Last 3 clean sheets':int(total('clean_sheets')),'Last 3 DefCon actions':int(total('defensive_contribution'))})
            name=s.name(p); team=s.team(p); form=number(p['form'])
            result['players'][pid]={'id':p['id'],'name':name,'team':team,'code':s.photo_code(p),'team_code':s.team_code(p),
               'position':pos,'price':number(p['now_cost'])/10,'ownership':number(p['selected_by_percent']),'form':form,
               'score':e.rank(p),'stats':stats,'recent':rows,'fixtures':[{'gw':s.gameweek(),'opponents':[{'name':opp,'venue':side,'fdr':fdr,'code':code} for opp,side,fdr,code in fx]}]}
            if not s.photo_code(p) or not s.team_code(p):raise ValueError("Missing official player identity")
            opponents=' and '.join(f"{opp}, {'home' if side=='H' else 'away'}" for opp,side,_,_ in fx)
            detail=f"{stats['Last 3 clean sheets']} clean sheets" if pos==2 else f"{stats['Last 3 goals']} goals and {stats['Last 3 assists']} assists"
            speech=f"{name}. Form {form:g}. Last three: {stats['Last 3 points']} points, {stats['Last 3 minutes']} minutes, {detail}. Next, {opponents}."
            result['scenes'].append({'group':group,'rank':rank,'id':pid,'speech':speech})
    result['source_sha256']=hashlib.sha256(json.dumps(result,sort_keys=True).encode()).hexdigest()
    return result
