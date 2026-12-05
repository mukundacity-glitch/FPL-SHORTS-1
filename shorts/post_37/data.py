"""Post 37: independent official FPL gross transfer-in shortlist, next unlocked GW."""
import hashlib
import json
import math
from datetime import datetime, timezone
import requests

API = "https://fantasy.premierleague.com/api"
COUNT = 5
POSITION = {1:"GK",2:"DEF",3:"MID",4:"FWD"}

def stamp(value):
    d = datetime.fromisoformat(value.replace("Z","+00:00"))
    if d.tzinfo is None: raise ValueError("Missing source timezone")
    return d

def numeric(value, lower=0):
    n=float(value)
    if not math.isfinite(n) or n<lower: raise ValueError("Invalid official statistic")
    return n

def fetch(path, session):
    r=session.get(f"{API}/{path}", timeout=(10,40), headers={"Accept":"application/json","User-Agent":"FPL-VORTEX-Shorts/37"})
    r.raise_for_status()
    return r.json()

def upcoming(bootstrap, now):
    events=[(stamp(e["deadline_time"]),e["id"]) for e in bootstrap["events"]
            if e.get("deadline_time") and not e.get("finished") and stamp(e["deadline_time"])>now]
    if not events: raise ValueError("No verified upcoming deadline")
    return min(events)

def rank_players(elements):
    # Gross transfers IN this event, not net transfers or all-season transfers.
    valid=[p for p in elements if numeric(p["transfers_in_event"])>0]
    return sorted(valid,key=lambda p:(-numeric(p["transfers_in_event"]),p["id"]))[:COUNT]

def assess(p,fixtures):
    """Transparent one-GW editorial verdict, not a forecast or invented xPTS."""
    if p["status"]!="a" or (p["chance"] is not None and p["chance"]<75):
        return "HOLD","Availability risk: avoid a new transfer."
    if not fixtures: return "HOLD","No confirmed next-round fixture."
    if p["minutes"]<180: return "HOLD","Limited season minutes."
    if any(f["fdr"] is None for f in fixtures): return "HOLD","Fixture difficulty unconfirmed."
    if p["form"]<4: return "HOLD","Recent form below four points."
    if min(f["fdr"] for f in fixtures)>3: return "HOLD","Difficult next-round fixture."
    return "BUY","Available, strong form and playable fixture."

def build(bootstrap=None,fixtures=None,now=None):
    session=requests.Session()
    bootstrap=bootstrap if bootstrap is not None else fetch("bootstrap-static/",session)
    fixtures=fixtures if fixtures is not None else fetch("fixtures/",session)
    now=now or datetime.now(timezone.utc)
    deadline,gw=upcoming(bootstrap,now)
    teams={t["id"]:t for t in bootstrap["teams"]}
    if len(teams)!=20:raise ValueError("Incomplete club data")
    ranked=rank_players(bootstrap["elements"])
    if len(ranked)!=COUNT:raise ValueError("Incomplete most-bought shortlist")
    result={"post":37,"series_total":51,"gameweek":gw,"deadline":deadline.isoformat(),
            "source_as_of":now.isoformat(),"source":API,
            "ranking":"Official gross transfers_in_event, descending; ID tie break",
            "scope":"Next unlocked deadline only; form is official FPL form; xG/xA and points are season totals including any live provisional updates.",
            "players":[]}
    for idx,raw in enumerate(ranked,1):
        t=teams[raw["team"]]
        p={"id":raw["id"],"rank":idx,"name":raw["web_name"],"team":t["short_name"],
           "code":int(raw["code"]),"team_code":int(t["code"]),"position":POSITION[raw["element_type"]],
           "price":numeric(raw["now_cost"])/10,"ownership":numeric(raw["selected_by_percent"]),
           "form":numeric(raw["form"]),"xg":numeric(raw["expected_goals"]),
           "xa":numeric(raw["expected_assists"]),"points":int(numeric(raw["total_points"],-100)),
           "minutes":int(numeric(raw["minutes"])),"transfers":int(numeric(raw["transfers_in_event"])),
           "status":raw["status"],"chance":None if raw.get("chance_of_playing_next_round") is None else numeric(raw["chance_of_playing_next_round"])}
        if not p["name"] or p["code"]<=0 or p["team_code"]<=0 or p["ownership"]>100:raise ValueError("Unverified identity")
        fx=[]
        for f in sorted(fixtures,key=lambda f:(f.get("kickoff_time") or "",f["id"])):
            if f.get("event")!=gw or raw["team"] not in (f["team_h"],f["team_a"]) or f.get("finished"):continue
            home=f["team_h"]==raw["team"]
            opp=teams[f["team_a"] if home else f["team_h"]]
            rating=f.get("team_h_difficulty" if home else "team_a_difficulty")
            fx.append({"id":f["id"],"opponent":opp["short_name"],"name":opp["name"],"code":opp["code"],
                       "venue":"H" if home else "A","fdr":rating if type(rating)==int and 1<=rating<=5 else None})
        p["fixtures"]=fx
        p["verdict"],p["reason"]=assess(p,fx)
        result["players"].append(p)
    result["source_sha256"]=hashlib.sha256(json.dumps(result,sort_keys=True).encode()).hexdigest()
    return result
