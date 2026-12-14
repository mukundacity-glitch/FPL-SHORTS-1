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
        # A delayed scheduler must still report a missed edition once. Never
        # stage historical slots; the write-once alert prevents repeat noise.
        return "idle" if state.read(p+"-weekly-missed") else "missed"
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
        # Reuse the exact selected package. Each publisher reconciles the original
        # due slot and persists exclusive intent before creating a social post.
        # An ambiguous write is never replayed by the publisher.
        for attempt in range(3):
            if utcnow() >= stage_deadline:
                raise DeliveryProofError("Missed staging cutoff; no late scheduling")
            try:
                run_publisher(report, "stage")
                break
            except subprocess.CalledProcessError:
                delay = 30 * (attempt + 1)
                if attempt == 2 or utcnow() + timedelta(seconds=delay+60) >= stage_deadline:
                    raise
                print(f"::warning::Staging incomplete; reconcile same edition before retry {attempt+2}/3")
                time.sleep(delay)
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

class DeliveryProofError(ValueError):
    """Sanitized, locally generated delivery verification failure."""


def platform_link(link, domain):
    from urllib.parse import urlsplit
    try:
        parsed = urlsplit(link) if isinstance(link, str) else None
        host = parsed.hostname if parsed else None
        return bool(parsed and parsed.scheme == "https" and host
                    and (host == domain or host.endswith("." + domain))
                    and not parsed.username and not parsed.password
                    and parsed.path.strip("/"))
    except ValueError:
        return False


def verify_buffer_platform(report, day, state, buffer, platform, due, key):
    from native import CHANNELS, timestamp
    if buffer is None:
        raise DeliveryProofError(f"{platform} client unavailable")
    rows = list(buffer.posts(CHANNELS[platform], due-timedelta(seconds=1),
                             due+timedelta(seconds=1)))
    matching = [r for r in rows if r.get("dueAt") and timestamp(r["dueAt"]) == due]
    receipt = state.read(prefix(report, day) + "-" + platform + "-result")
    if (len(matching) != 1 or matching[0].get("status") != "sent"
            or not matching[0].get("sentAt")
            or "Edition: " + key[:24] not in (matching[0].get("text") or "")
            or (receipt and receipt["id"] != matching[0]["id"])):
        statuses = [r.get("status") for r in matching]
        status = statuses[0] if len(statuses) == 1 and statuses[0] in (
            "scheduled", "sending", "error", "sent", "draft", "buffer") else "missing/ambiguous"
        raise DeliveryProofError(f"{platform} exact slot not confirmed sent ({status})")
    post = matching[0]
    link = post.get("externalLink")
    if post.get("schedulingType") != "automatic" or not platform_link(link, platform + ".com"):
        raise DeliveryProofError(f"{platform} automatic publication link not confirmed")
    try:
        published_at = timestamp(post["sentAt"])
    except (KeyError, TypeError, ValueError, AttributeError):
        raise DeliveryProofError(f"{platform} invalid publication timestamp") from None
    if not due <= published_at <= due + timedelta(minutes=25):
        raise DeliveryProofError(f"{platform} publication outside the configured window")
    return post["id"], link


def verify_instagram_platform(report, day, state, ig, key):
    from native import timestamp
    if ig is None:
        raise DeliveryProofError("Instagram client unavailable")
    found = ig.find(key)
    receipt = state.read(prefix(report, day) + "-instagram-result")
    if (not found or not platform_link(found.get("permalink"), "instagram.com")
            or (receipt and receipt["id"] != found["id"])):
        raise DeliveryProofError("Instagram publication not confirmed")
    try:
        published_at = timestamp(found["timestamp"])
    except (KeyError, TypeError, ValueError, AttributeError):
        raise DeliveryProofError("Instagram timestamp is missing or invalid") from None
    due = report.due(day)[-1]
    if not due <= published_at <= due + timedelta(minutes=15):
        raise DeliveryProofError("Instagram post is outside the configured window")
    return found["id"], found["permalink"], published_at.isoformat()


def verify_delivery(report, day, state, buffer, ig):
    """Inspect every destination independently; only all three proofs certify delivery."""
    key = edition_key(state, prefix(report, day))
    receipts, links, errors = {}, {}, []
    for platform, due in zip(("tiktok", "facebook"), report.due(day)[:2]):
        try:
            receipts[platform], links[platform] = verify_buffer_platform(
                report, day, state, buffer, platform, due, key)
        except DeliveryProofError as exc:
            errors.append(str(exc))
        except Exception as exc:
            # Provider/transport exceptions can contain response bodies or credentials.
            errors.append(f"{platform} verification unavailable ({type(exc).__name__})")
    instagram_at = None
    try:
        receipts["instagram"], links["instagram"], instagram_at = verify_instagram_platform(
            report, day, state, ig, key)
    except DeliveryProofError as exc:
        errors.append(str(exc))
    except Exception as exc:
        errors.append(f"instagram verification unavailable ({type(exc).__name__})")
    statuses = {p: ("confirmed" if p in receipts else "unconfirmed")
                for p in ("tiktok", "facebook", "instagram")}
    print("Platform publication proof:", json.dumps(statuses, sort_keys=True))
    if errors:
        raise DeliveryProofError(f"{report.name}: " + "; ".join(errors))
    return {"edition": key, "posts": receipts, "platform_links": links,
            "instagram_published_at": instagram_at, "confirmed_at": utcnow().isoformat()}


def finish(report,day,state,mode):
    guard()
    from native import Buffer, Instagram
    # A failing Buffer channel must not prevent a prepared Meta container publishing.
    p=prefix(report,day)
    if state.read(p+"-weekly-verified"):
        print("Edition already confirmed; no additional posts")
        return
    if not edition_evidence(state,p):
        raise DeliveryProofError("No staging intent or receipt; retry production before cutoff")
    due=report.due(day)[-1]
    record=state.read(p+"-instagram-container")
    ig = None
    b = None
    try:
        ig = Instagram(os.environ.get("META_PAGE_ACCESS_TOKEN"))
    except Exception as exc:
        print("Instagram client unavailable:", type(exc).__name__)
    try:
        b = Buffer(os.environ.get("BUFFER_API_KEY"))
    except Exception as exc:
        print("Buffer client unavailable:", type(exc).__name__)
    try:
        if mode in ("stage", "resume") and utcnow() <= due + timedelta(minutes=15):
            if ig is None:
                raise DeliveryProofError("Instagram client unavailable")
            if record:
                print("Prepared Instagram container retained; wait for original publication time")
                wait_until(due)
                while (not ig.find(record["edition"]) and ig.status(record["id"]) == "IN_PROGRESS"
                       and utcnow() < due + timedelta(minutes=10)):
                    time.sleep(20)
                if not ig.find(record["edition"]):
                    if utcnow() > due + timedelta(minutes=15):
                        raise DeliveryProofError("Missed Instagram window; no late submission")
                    run_publisher(report, "instagram")
            elif not ig.find(edition_key(state, p)):
                raise DeliveryProofError("No prepared Instagram container")
    except Exception as exc:
        # Never replay an uncertain mutation. Buffer proofs still need checking.
        print("Instagram release not confirmed:", str(exc) if isinstance(exc, DeliveryProofError)
              else type(exc).__name__)
    wait_until(due+timedelta(minutes=15))
    end=due+timedelta(minutes=25)
    while True:
        try:
            receipt=verify_delivery(report,day,state,b,ig)
        except (RuntimeError,ValueError):
            if utcnow()>=end:
                reason = str(sys.exc_info()[1]) if isinstance(sys.exc_info()[1], DeliveryProofError) else "Delivery verification unavailable"
                print("::error::" + reason)
                if os.environ.get("GITHUB_STEP_SUMMARY"):
                    with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as summary:
                        print("### Platform delivery failure\n"+reason,file=summary)
                raise
            time.sleep(30)
            continue
        if not state.read(p+"-weekly-verified"):
            state.write(p+"-weekly-verified",receipt)
        print("Confirmed actual publications:",json.dumps(receipt["posts"],sort_keys=True))
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as summary:
                print("### Confirmed platform publications",file=summary)
                for platform,link in receipt.get("platform_links",{}).items():
                    print(f"- {platform}: {link}",file=summary)
        return

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=("plan","gate","stage","finish","missed"))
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
    elif args.command=="missed":
        p=prefix(report,args.day)
        if edition_evidence(state,p) or utcnow() < report.due(args.day)[-1]:
            raise DeliveryProofError("Edition requires reconciliation, not a missed-slot receipt")
        if not state.read(p+"-weekly-missed"):
            state.write(p+"-weekly-missed",{"status":"missed","due":[d.isoformat() for d in report.due(args.day)],"at":utcnow().isoformat()})
    else:
        finish(report,args.day,state,args.mode)

if __name__=="__main__":
    main()
