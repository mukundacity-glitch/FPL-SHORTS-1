"""Tuesday 13:00 isolated points-against publishing route."""
import argparse,hashlib,json,os,subprocess,sys
from datetime import datetime,timedelta,timezone
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"tiktok/publishing"))
from native import Buffer,Instagram,NY,CHANNELS,MUSIC,digest,timestamp
from run import State,check_rights,verify_connections

def clock():return datetime.now(timezone.utc)

def slot(now):
    local=now.astimezone(NY)
    if local.weekday()!=1:raise ValueError("Points against is Tuesday only")
    return local.replace(hour=13,minute=0,second=0,microsecond=0)

def edition(due):
    return hashlib.sha256(f"FPL-VORTEX-POINTS-AGAINST-{due.date()}".encode()).hexdigest()

def freshness(ep,due,now):
    captured=timestamp(ep["source_as_of"])
    if captured>now or not timedelta(0)<=due-captured<=timedelta(hours=8):
        raise ValueError("Stale or future source")

def package(root,due,now):
    ep=json.loads((root/"episode.json").read_text())
    audit=json.loads((root/"audit.json").read_text())
    video=root/"FPL_VORTEX_Points_Against.mp4"
    freshness(ep,due,now)
    from data import sha_obj
    if ep["kind"]!="points_against" or len(ep["rows"])!=20:raise ValueError("Wrong or incomplete club report")
    if audit["source_sha256"]!=ep["source_sha256"] or audit["video_sha256"]!=digest(video) or audit["music_sha256"]!=MUSIC:
        raise ValueError("Media or source integrity failure")
    if sha_obj({k:v for k,v in ep.items() if k!="source_sha256"})!=ep["source_sha256"]:raise ValueError("Source checksum mismatch")
    rows=ep["rows"]
    if rows!=sorted(rows,key=lambda t:(-t["points"],t["name"])) or len({t["id"] for t in rows})!=20:
        raise ValueError("Invalid complete season ranking")
    if ep["top"]!=[r["id"] for r in rows[:5]] or ep["bottom"]!=[r["id"] for r in reversed(rows[-5:])]:
        raise ValueError("Wrong top/bottom five")
    if [s["id"] for s in audit["timeline"] if s["id"] is not None]!=ep["top"]+ep["bottom"]:
        raise ValueError("Missing club spotlight")
    if any(not s["speech"] or s["audio_seconds"]>s["end"]-s["start"] for s in audit["timeline"]):
        raise ValueError("Incomplete measured narration")
    if audit["frames"]!=3540 or not 117.9<=audit["seconds"]<=120:raise ValueError("Wrong duration audit")
    probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(video)]))
    v=next(s for s in probe["streams"] if s["codec_type"]=="video")
    if (v["width"],v["height"],v["codec_name"],v["r_frame_rate"])!=(1080,1920,"h264","30/1") or not 0<float(probe["format"]["duration"])<=120 or not any(s["codec_type"]=="audio" for s in probe["streams"]):
        raise ValueError("Video fails vertical two-minute contract")
    return ep,video

def caption(ep,key):
    rows={t["id"]:t for t in ep["rows"]}
    high=", ".join(f"{rows[i]['name']} {rows[i]['points']}" for i in ep["top"])
    low=", ".join(f"{rows[i]['name']} {rows[i]['points']}" for i in ep["bottom"])
    return (f"FPL VORTEX | Elite FPL Points Against This Season 🎯 | GW1–{ep['gameweek']}."
            f" Most allowed: {high}. Fewest allowed: {low}."
            " Official actual opposition fantasy points in completed fixtures, without captaincy or chip multipliers."
            " Goals conceded, opposition clean sheets, goal/assist points and bonus points explain the profile."
            +(" Includes provisional official results." if ep["provisional"] else "")
            +" Historical returns are not guarantees. AI-assisted video.\nEdition: "+key[:24]
            +"\n#FPL #FPLVortex #FantasyPremierLeague #FPLTips #FDR")

def guard():
    if (os.environ.get("GITHUB_REPOSITORY"),os.environ.get("GITHUB_REF"),os.environ.get("GITHUB_EVENT_NAME"))!=("mukundacity-glitch/FPL-SHORTS-1","refs/heads/main","schedule"):
        raise ValueError("Scheduled main workflow only")
    check_rights()

def stage(root):
    guard()
    now=clock();due=slot(now)
    if not timedelta(minutes=10)<due-now<=timedelta(hours=5):raise ValueError("Outside staging window")
    ep,video=package(root,due,now)
    verify_connections()
    state=State();key=edition(due);prefix=f"{due.date()}-points-against"
    b=Buffer(os.environ["BUFFER_API_KEY"]);ig=Instagram(os.environ["META_PAGE_ACCESS_TOKEN"])
    copy=caption(ep,key);marker="Edition: "+key[:24]
    asset=None;errors=[]
    def uploaded():
        nonlocal asset
        if asset is None:asset=b.upload(video)
        return asset
    for platform in CHANNELS:
        try:
            existing=b.existing(platform,due,key)
            if existing:
                if marker not in (existing.get("text") or "") or existing["status"] not in ("scheduled","sending","sent","buffer"):
                    raise ValueError("Occupied slot; existing post preserved")
                print(platform,"existing edition",existing["id"]);continue
            if clock()>=due-timedelta(minutes=3):raise ValueError("Missed submission window")
            intent=prefix+"-"+platform+"-intent"
            if state.read(intent):raise ValueError("Unresolved create intent")
            a=uploaded();state.write(intent,{"edition":key,"asset":a["id"],"due":due.isoformat()})
            post=b.schedule(platform,due,key,copy,a)
            verified=b.existing(platform,due,key)
            if not verified or verified["id"]!=post["id"] or marker not in (verified.get("text") or "") or verified["status"] not in ("scheduled","sending","sent","buffer"):
                raise ValueError("Buffer acceptance not reconciled")
            state.write(prefix+"-"+platform+"-result",{"edition":key,"id":post["id"],"status":verified["status"]})
            print(platform,"scheduled",post["id"])
        except Exception as exc:errors.append(platform+": "+type(exc).__name__)
    try:
        if not ig.find(key) and not state.read(prefix+"-instagram-container"):
            intent=prefix+"-instagram-prepare-intent"
            if state.read(intent):raise ValueError("Unresolved Instagram prepare intent")
            a=uploaded();state.write(intent,{"edition":key,"asset":a["id"]})
            container=ig.prepare(a["source"],copy)
            state.write(prefix+"-instagram-container",{"id":container,"edition":key,"episode":{k:ep[k] for k in ("source_as_of","gameweek")}})
            print("Instagram container prepared")
    except Exception as exc:errors.append("instagram: "+type(exc).__name__)
    if errors:raise RuntimeError("; ".join(errors))

def instagram():
    guard()
    now=clock();due=slot(now)
    if not due<=now<=due+timedelta(minutes=15):raise ValueError("Outside Instagram window")
    state=State();key=edition(due);prefix=f"{due.date()}-points-against"
    record=state.read(prefix+"-instagram-container")
    if not record or record["edition"]!=key:raise ValueError("No verified Instagram container")
    freshness(record["episode"],now,now)
    ig=Instagram(os.environ["META_PAGE_ACCESS_TOKEN"]);ig.verify()
    if ig.find(key):return
    intent=prefix+"-instagram-publish-intent"
    if state.read(intent):raise ValueError("Unresolved Instagram publication")
    if ig.status(record["id"])!="FINISHED":raise ValueError("Container not ready")
    state.write(intent,{"edition":key,"container":record["id"]})
    post=ig.publish(record["id"],key)
    state.write(prefix+"-instagram-result",{"edition":key,"id":post["id"]})

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("command",choices=("stage","instagram"));p.add_argument("--root",type=Path,default=HERE/"output");a=p.parse_args()
    if a.command=="stage":stage(a.root)
    else:instagram()
