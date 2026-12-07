"""Production source discovery and read-only cutover assessment.

No post mutation. Match the legacy next-gameweek and kickoff cutoff contract.
"""
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import requests
from native import Buffer, CHANNELS, timestamp
from run import verify_connections
from wc_fh_report import read_plan
from wc_fh_episodes import source_scenes
from wc_fh_cutover import plan_cutover

UTC=timezone.utc
FPL="https://fantasy.premierleague.com/api/"
SOURCE="https://api.github.com/repos/mukundacity-glitch/FPL-VORTEX-YOUTUBE-POST/"

def event(now):
    r=requests.get(FPL+"bootstrap-static/",timeout=25);r.raise_for_status()
    candidates=[(timestamp(e["deadline_time"]),int(e["id"])) for e in r.json()["events"] if timestamp(e["deadline_time"])>now]
    if not candidates:return None
    deadline,gw=min(candidates)
    r=requests.get(FPL+"fixtures/",params={"event":gw},timeout=25);r.raise_for_status()
    kicks=[(timestamp(f["kickoff_time"]),f.get("provisional_start_time") is True)
           for f in r.json() if f["event"]==gw and f.get("kickoff_time")]
    if not kicks or min(kicks)[1]:return None
    kickoff=min(kicks)[0]
    year=deadline.year if deadline.month>=7 else deadline.year-1
    return dict(gw=gw,season=f"{year}-{(year+1)%100:02}",deadline=deadline,kickoff=kickoff,
                cutoff=min(deadline,kickoff-timedelta(hours=8)))

def github(path,token):
    if not path or path.startswith(("http","/")):raise ValueError("Invalid source path")
    r=requests.get(SOURCE+path,headers={"Authorization":"Bearer "+token,
        "Accept":"application/vnd.github+json"},timeout=(15,60),allow_redirects=False)
    return r

def validate_report(path,target,now):
    for chip in ("free_hit","wildcard"):
        read_plan(path,chip,target["gw"])
    fh=source_scenes(path,"free_hit",target["gw"])["fixture_heatmap"]["matchday_case"]
    wc=source_scenes(path,"wildcard",target["gw"])["wc_captaincy_final"]["captaincy_plan"]
    if timestamp(fh["deadline"])!=target["deadline"]:raise ValueError("Source deadline mismatch")
    for value in (fh["updated_at"],wc["source_snapshot_at"]):
        ts=timestamp(value)
        if ts>now or ts>target["cutoff"] or target["cutoff"]-ts>timedelta(days=14):
            raise ValueError("Source snapshot outside verified gameweek window")
    if fh.get("season") and fh["season"]!=target["season"]:raise ValueError("Wrong season")

def discover_report(folder,target,now,token):
    r=github("actions/workflows/wc-fh.yml/runs?status=success&branch=main&per_page=20",token)
    r.raise_for_status()
    for run in r.json()["workflow_runs"]:
        age=target["cutoff"]-timestamp(run["created_at"])
        if not timedelta(0)<=age<=timedelta(days=14):continue
        a=github(f"actions/runs/{int(run['id'])}/artifacts?per_page=40",token);a.raise_for_status()
        name=f"wc-fh-reports-{run['run_number']}"
        assets=[x for x in a.json()["artifacts"] if x["name"]==name and not x["expired"]]
        if len(assets)!=1:continue
        aid=int(assets[0]["id"])
        if not 0<assets[0]["size_in_bytes"]<=20_000_000:
            print(f"Skipping oversized report candidate from run {run['id']}; searching for verified matching report.")
            continue
        d=github(f"actions/artifacts/{aid}/zip",token)
        if d.status_code not in (302,303):raise RuntimeError("Original report download not authorized")
        url=d.headers["Location"]
        from urllib.parse import urlsplit
        if urlsplit(url).scheme!="https":raise RuntimeError("Unexpected artifact download")
        # No GitHub authorization sent to signed asset host.
        with requests.get(url,timeout=(15,60),stream=True,allow_redirects=False) as response:
            response.raise_for_status()
            path=Path(folder)/"report.zip"
            total=0
            with path.open("wb") as output:
                for chunk in response.iter_content(65536):
                    total+=len(chunk)
                    if total>20_000_000:break
                    output.write(chunk)
        if total>20_000_000:
            path.unlink(missing_ok=True)
            continue
        try:validate_report(path,target,now)
        except (ValueError,KeyError) as exc:
            print(f"Rejected source candidate {run['id']}: {type(exc).__name__}: {exc}")
            continue
        return path,run["id"]
    return None

def assess():
    verify_connections()
    now=datetime.now(UTC)
    target=event(now)
    if not target:
        print("No confirmed upcoming round. Nothing submitted.")
        return
    b=Buffer(os.environ.get("BUFFER_API_KEY"))
    history=list(b.posts(CHANNELS["tiktok"]))
    if now>=target["cutoff"]-timedelta(minutes=10):
        print("Legacy cutoff reached. Nothing submitted.")
        return
    proposed=plan_cutover(target["season"],target["gw"],target["cutoff"],now,history)
    with TemporaryDirectory() as folder:
        report=discover_report(folder,target,now,os.environ["GH_TOKEN"])
        print(json.dumps({"gameweek":target["gw"],"cutoff":target["cutoff"].isoformat(),
            "source_verified":report is not None,"source_run":report[1] if report else None,
            "proposals":proposed,"mode":"read-only"},indent=2))
        if not report and (proposed["selection_pending"] or proposed["new"]):
            raise ValueError("No matching verified original notebook report; live cutover blocked")
if __name__=="__main__":assess()
