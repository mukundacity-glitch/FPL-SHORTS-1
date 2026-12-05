"""Post 1/51: structured source data and original six-club ranking."""
import hashlib,json,math
from original_fixture_guide import build as original_build,collect_snapshot,upcoming_deadline,number

COUNT=6
def required(value):
    v=number(value)
    if v is None or not math.isfinite(v):raise ValueError("Missing verified player metric")
    return v

def build(snapshot=None):
    s=snapshot or collect_snapshot()
    source=original_build(s)
    deadline=upcoming_deadline(s)
    if not deadline or deadline<=s.fetched_at:raise ValueError("No confirmed future deadline")
    teams={t["code"]:t for t in s.teams.values()}
    players=[]
    for i,c in enumerate(source.cards,1):
        club=teams[c.team_code]
        matches=[p for p in s.players if p.get("team")==club["id"] and p.get("code")==c.photo_code and s.name(p)==c.subtitle]
        if len(matches)!=1:raise ValueError("Original selected player identity unavailable")
        p=matches[0]
        fx=[]
        for opponent,venue,fdr,code in c.fixtures:
            gw,opp=opponent.split(" ",1)
            fx.append({"gw":int(gw),"opponent":opp,"venue":venue,"fdr":fdr,"code":code})
        played=[f["fdr"] for f in fx if f["fdr"]]
        avg=sum(played)/len(played)
        if f"{avg:.2f} avg FDR"!=c.fields[0]:raise ValueError("Original FDR reconciliation failed")
        players.append({"id":p["id"],"rank":i if i<=3 else i-3,"name":c.subtitle,"team":club["short_name"],"club":c.headline,
                        "code":c.photo_code,"team_code":c.team_code,"form":required(p["form"]),
                        "points":int(required(p["total_points"])),"price":required(p["now_cost"])/10,
                        "ownership":required(p["selected_by_percent"]),"xg":required(p["expected_goals"]),
                        "xa":required(p["expected_assists"]),"position":{2:"DEF",3:"MID",4:"FWD"}[p["element_type"]],
                        "fixtures":fx,"fdr":avg,"matches":c.metrics["matches"],"home":c.metrics["home"],"verdict":c.verdict,
                        "reason":("Easier six-GW run; scout the in-form player." if c.verdict=="TARGET" else "Tougher six-GW run; assess before transferring.")})
    if len(players)!=COUNT or len({p["team_code"] for p in players})!=COUNT:raise ValueError("Incomplete original six-club guide")
    ep={"post":1,"series_total":51,"gameweek":source.gameweek,"deadline":deadline.isoformat(),"source_as_of":source.fetched_at,
        "source":"Telegram-Bot/vortex/fixture_guide.py","source_blob":"364e86d272964e0947a39681e5f775b94f6654c5",
        "scope":source.kicker,"original_caption":source.caption,"original_verdict":source.verdict,"players":players}
    ep["source_sha256"]=hashlib.sha256(json.dumps(ep,sort_keys=True).encode()).hexdigest()
    return ep
