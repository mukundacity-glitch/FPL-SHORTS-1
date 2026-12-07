"""Adapt original notebook WC-FH report ZIP data, without recalculating forecasts."""
import argparse
import json
import math
import re
import unicodedata
from pathlib import Path
from zipfile import ZipFile
from wc_fh_portrait import validate

CHIPS = {"free_hit": ("Free Hit", "fh_squad_plan"), "wildcard": ("Wildcard", "wc_squad_plan")}

def close(a,b):
    if not math.isclose(float(a),float(b),rel_tol=1e-7,abs_tol=1e-6):
        raise ValueError("Original projection evidence does not reconcile")

def same_player_name(model_name, selection_name):
    """Accept an initial plus surname only after stable player IDs and facts agree."""
    def normalized(value):
        return re.findall(r"[a-z]+",unicodedata.normalize("NFKD",value).encode("ascii","ignore").decode().lower())
    a,b=normalized(model_name),normalized(selection_name)
    if a==b and a:return True
    for full,short in ((a,b),(b,a)):
        if len(full)>=2 and len(short)>=2 and len(short[0])==1 and full[0].startswith(short[0]) and full[1:]==short[1:]:
            return True
    return False

def read_plan(report, chip, expected_gw):
    label, scene_type = CHIPS[chip]
    with ZipFile(report) as archive:
        names = [f"data/selection_{chip}.json",f"analysis/{chip}_auto_scene_manifest.json","source.json"]
        if any(archive.getinfo(n).file_size > 20_000_000 for n in names):
            raise ValueError("Oversize source JSON")
        selection, scenes, source = [json.loads(archive.read(n)) for n in names]
    if not source.get("notebook_sha256") or source.get("mode")!="Final":
        raise ValueError("Original notebook final source required")
    if selection["chip"]!=label or len(scenes)!=4 or any(s["gameweek"]!=expected_gw for s in scenes):
        raise ValueError("Wrong original chip or gameweek")
    matches=[s for s in scenes if s["visual_type"]==scene_type]
    if len(matches)!=1:
        raise ValueError("Original squad scene missing or ambiguous")
    scene=matches[0]
    raw=scene["squad_plan"]; evidence=scene["projection_evidence"]
    if raw["next_gw"]!=expected_gw or raw["data_health"]["valid"] is not True or evidence["gameweek"]!=expected_gw:
        raise ValueError("Original model evidence invalid")
    if not evidence.get("model_version") or not evidence.get("data_hash"):
        raise ValueError("Original projection provenance missing")
    weeks=raw["analysis_gws"]
    if weeks[0]!=expected_gw or weeks!=list(range(expected_gw,expected_gw+len(weeks))):
        raise ValueError("Original horizon mismatch")
    if chip=="free_hit" and len(weeks)!=1:
        raise ValueError("Free Hit horizon mismatch")
    selected={p["id"]:p for p in selection["players"]}
    squad={p["id"]:p for p in raw["squad"]}
    projections={p["player_id"]:p for p in evidence["squad"]}
    if len(selected)!=15 or len(squad)!=15 or len(projections)!=15 or set(selected)!=set(squad) or set(squad)!=set(projections) or set(selection["selected_ids"])!=set(squad):
        raise ValueError("Original selection and projections do not agree")
    players=[]
    for pid,p in squad.items():
        selected_p=selected[pid]; e=projections[pid]
        if (p["position"],p["club"],p["cost_units"])!=(selected_p["position"],selected_p["club"],selected_p["price_tenths"]) or not same_player_name(p["name"],selected_p["name"]):
            raise ValueError("Original player identity mismatch")
        wp={str(expected_gw):p["projected_points"]} if chip=="free_hit" else p["weekly_points"]
        close(wp[str(expected_gw)],e["expected_points"])
        if set(wp)!=set(map(str,weeks)) or any(not math.isfinite(float(v)) or float(v)<0 for v in wp.values()):
            raise ValueError("Incomplete source projection horizon")
        players.append({"id":pid,"name":p["name"],"position":p["position"],"club":p["club"],
                        "club_id":p["team_id"],"photo_code":p["photo_code"],"price_tenths":p["cost_units"],
                        "weekly_points":wp})
    close(sum(p["price_tenths"] for p in players)/10,selection["total_cost_millions"])
    if chip=="free_hit":
        lineups=[{"gameweek":expected_gw,"starting_xi":raw["starting_xi"],"formation":raw["formation"],
                  "captain_id":raw["captain"]["id"],"vice_captain_id":raw["vice_captain"]["id"],
                  "captain_adjusted_xpts":raw["captain_adjusted_xpts"],"xi_xpts":raw["xi_xpts"]}]
    else:
        lineups=raw["gameweek_plans"]
    plan={"chip":label,"selection":selection["selection"],"cost":sum(p["price_tenths"] for p in players),
          "players":players,"weeks":weeks,"lineups":lineups,"model":evidence["model_version"],
          "source_notebook_sha256":source["notebook_sha256"],"source_projection_hash":evidence["data_hash"]}
    byid=validate(plan)
    for x in lineups:
        gw=str(x["gameweek"])
        xi=sum(float(byid[p["id"]]["weekly_points"][gw]) for p in x["starting_xi"])
        close(xi,x["xi_xpts"])
        close(xi+float(byid[x["captain_id"]]["weekly_points"][gw]),x["captain_adjusted_xpts"])
    close(lineups[0]["xi_xpts"],evidence["xi_xpts"])
    close(lineups[0]["captain_adjusted_xpts"],raw["captain_adjusted_xpts"])
    return plan

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("report",type=Path)
    p.add_argument("--chip",choices=CHIPS,required=True)
    p.add_argument("--gameweek",type=int,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    plan=read_plan(a.report,a.chip,a.gameweek)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(plan,indent=2),encoding="utf-8")
