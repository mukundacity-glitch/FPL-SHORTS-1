"""Coordinate existing publishers without modifying renderers, due times or model data."""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from weekly_clock import NY, REPORTS, action, candidates

ROOT = Path(__file__).resolve().parents[2]

def utcnow():
    return datetime.now(timezone.utc)

def guard():
    from run import check_rights, check_live_trigger
    check_live_trigger()
    check_rights()

def emit(name, value):
    with open(os.environ["GITHUB_OUTPUT"],"a") as f:
        print(f"{name}={value}",file=f)

def prefix(report, day):
    return f"{day}-{report.prefix}"

def gate(report, day, state, now):
    p = prefix(report,day)
    mode = action(report,now,day,
                  staged=bool(state.read(p+"-weekly-staged")),
                  container=bool(state.read(p+"-instagram-container")),
                  verified=bool(state.read(p+"-weekly-verified")))
    if mode == "verify" and not edition_evidence(state,p):
        # The older read-only sweep exists for unresolved receipts only. Do
        # not report the same never-started historical slot every morning.
        if now > report.due(day)[-1] + timedelta(hours=12):
            return "idle"
        return "missed"
    return mode

def run_publisher(report, command):
    args = [sys.executable, str(ROOT/report.publisher), command]
    if report.slot:
        args += ["--slot",str(report.slot)]
        if command == "stage":
            args += ["--root",str(ROOT/report.folder/"output")]
    subprocess.run(args,cwd=ROOT,check=True)

def stage(report, day, state):
    guard()
    first,_,last = report.due(day)
    stage_deadline = (last if report.slot else first) - timedelta(minutes=10)
    if utcnow().astimezone(NY).date() != day or utcnow() >= stage_deadline:
        raise ValueError("Missed staging cutoff; no late scheduling")
    p=prefix(report,day)
    if not state.read(p+"-weekly-staged"):
        run_publisher(report,"stage")
        state.write(p+"-weekly-staged",{"due":[d.isoformat() for d in report.due(day)],"at":utcnow().isoformat()})

def wait_until(when):
    while True:
        remaining=(when-utcnow()).total_seconds()
        if remaining <= 0:
            return
        time.sleep(min(remaining,30))

def edition_evidence(state,p):
    # Intents can identify an edition for read-only reconciliation, never prove delivery.
    keys = set()
    for suffix in ("-instagram-container","-tiktok-result","-facebook-result",
                   "-instagram-result","-tiktok-intent","-facebook-intent",
                   "-instagram-prepare-intent","-instagram-publish-intent","-instagram-intent"):
        receipt=state.read(p+suffix)
        if receipt and receipt.get("edition"):
            keys.add(receipt["edition"])
    return keys

def edition_key(state,p):
    keys=edition_evidence(state,p)
    if len(keys)!=1:
        raise ValueError("No unique edition evidence; reconcile before retry")
    return next(iter(keys))

def verify_delivery(report, day, state, buffer, ig):
    """Validate exact due times, matching edition, sentAt and public Instagram media."""
    p=prefix(report,day)
    key=edition_key(state,p)
    from native import CHANNELS, timestamp
    marker="Edition: "+key[:24]
    receipts={}
    links={}
    for platform,due in zip(("tiktok","facebook"),report.due(day)[:2]):
        rows=list(buffer.posts(CHANNELS[platform],due-timedelta(seconds=1),due+timedelta(seconds=1)))
        matching=[r for r in rows if r.get("dueAt") and timestamp(r["dueAt"])==due]
        receipt=state.read(p+"-"+platform+"-result")
        if (len(matching)!=1 or matching[0].get("status")!="sent"
                or not matching[0].get("sentAt")
                or marker not in (matching[0].get("text") or "")
                or (receipt and receipt["id"]!=matching[0]["id"])):
            raise ValueError(f"{report.name}: {platform} exact slot not confirmed sent")
        post=matching[0]
        from urllib.parse import urlsplit
        link=post.get("externalLink")
        parsed=urlsplit(link) if isinstance(link,str) else None
        host=parsed.hostname if parsed else None
        domain={"tiktok":"tiktok.com","facebook":"facebook.com"}[platform]
        if (post.get("schedulingType")!="automatic" or not parsed or parsed.scheme!="https"
                or not host or not (host==domain or host.endswith("."+domain))
                or parsed.username or parsed.password or not parsed.path.strip("/")):
            raise ValueError(f"{report.name}: {platform} automatic publication link not confirmed")
        try:
            published_at=timestamp(post["sentAt"])
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ValueError(f"{report.name}: {platform} invalid publication timestamp") from None
        if not due <= published_at <= due+timedelta(minutes=25):
            raise ValueError(f"{report.name}: {platform} publication outside the configured window")
        receipts[platform]=post["id"]
        links[platform]=link
    found=ig.find(key)
    receipt=state.read(p+"-instagram-result")
    if not found or not found.get("permalink") or (receipt and receipt["id"]!=found["id"]):
        raise ValueError(f"{report.name}: Instagram publication not confirmed")
    try:
        published_at=timestamp(found["timestamp"])
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError(f"{report.name}: Instagram timestamp is missing or invalid") from None
    instagram_due=report.due(day)[-1]
    if not instagram_due <= published_at <= instagram_due + timedelta(minutes=15):
        raise ValueError(f"{report.name}: Instagram post is outside the configured window")
    receipts["instagram"]=found["id"]
    links["instagram"]=found["permalink"]
    return {"edition":key,"posts":receipts,"platform_links":links,"instagram_published_at":published_at.isoformat(),
            "confirmed_at":utcnow().isoformat()}

def finish(report,day,state,mode):
    guard()
    from native import Buffer, Instagram
    # A failing Buffer channel must not prevent a prepared Meta container publishing.
    p=prefix(report,day)
    if state.read(p+"-weekly-verified"):
        print("Edition already confirmed; no additional posts")
        return
    due=report.due(day)[-1]
    record=state.read(p+"-instagram-container")
    if mode in ("stage","resume") and utcnow() < due-timedelta(minutes=15):
        if not record:
            raise ValueError("No prepared Instagram container; cannot report staging success")
        # A successful staging run must not depend on a second cron tick.
        # The planner's bounded lead and the 350-minute job limit cover this wait.
        print("Prepared Instagram container retained; wait for original publication time")
    ig=Instagram(os.environ.get("META_PAGE_ACCESS_TOKEN"))
    if mode in ("stage","resume") and utcnow()<=due+timedelta(minutes=15):
        if record:
            wait_until(due)
            while (not ig.find(record["edition"]) and ig.status(record["id"])=="IN_PROGRESS"
                   and utcnow()<due+timedelta(minutes=10)):
                time.sleep(20)
            if not ig.find(record["edition"]):
                if utcnow()>due+timedelta(minutes=15):
                    raise ValueError("Missed Instagram window; no late submission")
                run_publisher(report,"instagram")
        else:
            # Existing post is allowed, but missing container cannot be invented.
            if not ig.find(edition_key(state,p)):
                raise ValueError("No prepared Instagram container")
    b=Buffer(os.environ.get("BUFFER_API_KEY"))
    wait_until(due+timedelta(minutes=15))
    end=due+timedelta(minutes=25)
    while True:
        try:
            receipt=verify_delivery(report,day,state,b,ig)
        except (RuntimeError,ValueError):
            if utcnow()>=end:
                raise
            time.sleep(30)
            continue
        if not state.read(p+"-weekly-verified"):
            state.write(p+"-weekly-verified",receipt)
        print("Confirmed actual publications:",json.dumps(receipt["posts"],sort_keys=True))
        return

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=("plan","gate","stage","finish"))
    parser.add_argument("--report",choices=[r.name for r in REPORTS])
    parser.add_argument("--day",type=date.fromisoformat)
    parser.add_argument("--mode",choices=("stage","resume","verify"))
    args=parser.parse_args()
    if args.command=="plan":
        from trigger_guard import check_live_trigger
        check_live_trigger()
        items=candidates(utcnow())
        emit("matrix",json.dumps({"include":items},separators=(",",":")))
        emit("has_work",str(bool(items)).lower())
        print("Candidate reports:",json.dumps(items))
        return
    guard()
    from run import State
    state=State()
    report=next(r for r in REPORTS if r.name==args.report)
    if args.day is None or args.day.weekday()!=report.weekday:
        raise ValueError("Invalid report date")
    if args.command=="gate":
        mode=gate(report,args.day,state,utcnow())
        emit("mode",mode)
        emit("folder",report.folder)
        emit("slot",str(report.slot))
        print(f"{report.name} {args.day}: {mode}")
    elif args.command=="stage":
        stage(report,args.day,state)
    else:
        finish(report,args.day,state,args.mode)

if __name__=="__main__":
    main()
