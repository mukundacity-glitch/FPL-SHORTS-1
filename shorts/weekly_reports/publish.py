"""Stage a single verified edition via Buffer and native Meta, never to YouTube."""
import argparse,hashlib,json,os,subprocess,sys
from datetime import datetime,timedelta,timezone
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"tiktok/publishing"))
from native import Buffer,Instagram,NY,CHANNELS,MUSIC,digest,timestamp
from run import State,check_rights,verify_connections

def clock():return datetime.now(timezone.utc)

from catalog import REPORTS


def selection():
    name=os.environ.get("REPORT")
    if name not in REPORTS: raise ValueError("Expected one approved report name")
    return name,REPORTS[name]

def slot(now):
    name,(weekday,hour,_,_)=selection(); local=now.astimezone(NY)
    if local.weekday()!=weekday: raise ValueError("Outside report weekday")
    return local.replace(hour=hour,minute=0,second=0,microsecond=0)

def edition(due):
    name,_=selection()
    return hashlib.sha256(f"FPL-VORTEX-{name}-{due.date()}".encode()).hexdigest()

def freshness(ep,due,now):
    captured=timestamp(ep["source_as_of"])
    if captured>now or not timedelta(0)<=due-captured<=timedelta(hours=8):
        raise ValueError("Stale or future source")

def package(root,due,now,*,offline_qa=False):
    from data import seal, validate
    from produce import chapters, media_check
    ep=json.loads((root/"episode.json").read_text())
    name,(_,_,kind,_)=selection()
    if ep["report"]!=name:raise ValueError("Wrong edition")
    freshness(ep,due,now)
    base=root/"tables"/kind
    layout=json.loads((base/"1.layout.json").read_text())
    meta=json.loads((base/"1.metadata.json").read_text())
    validate(name,meta,layout)
    if (ep["meta"]!=meta or ep["rows"]!=layout["rows"] or ep["image_sha256"]!=digest(base/"1.png")
            or ep["layout_sha256"]!=digest(base/"1.layout.json") or seal({k:v for k,v in ep.items() if k!="source_sha256"})!=ep["source_sha256"]):
        raise ValueError("Source or artwork integrity failure")
    audit=json.loads((root/"audit.json").read_text());video=root/"report.mp4"
    if (audit["source_sha256"]!=ep["source_sha256"] or audit["video_sha256"]!=digest(video) or audit["music_sha256"]!=MUSIC
            or audit["report"]!=name or abs(media_check(video)-audit["seconds"])>0.05):
        raise ValueError("Media integrity failure")
    if audit.get("narration_mode")!=("offline-qa" if offline_qa else "production-ryan"):
        raise ValueError("Not a production Ryan package" if not offline_qa else "Offline QA fixture required")
    expected=chapters(ep); actual=audit["timeline"]
    if len(expected)!=len(actual) or any(s[1]!=t["speech"] or not 0<t["speech_seconds"]<=t["frames"]/30 or
            (tuple(t["focus"]) if t["focus"] else None)!=s[0] for s,t in zip(expected,actual)):
        raise ValueError("Incomplete narrated report")
    return ep,video

def caption(ep,key):
    return ep["caption"]+"\nAI-assisted analysis. Edition: "+key[:24]

def matches(post,due,marker):
    return (post and post.get("dueAt") and timestamp(post["dueAt"])==due and marker in (post.get("text") or "")
            and post.get("status") in ("scheduled","sending","sent","buffer"))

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
    state=State();key=edition(due);prefix=f"{due.date()}-{selection()[0]}"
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
                if not matches(existing,due,marker):
                    raise ValueError("Occupied slot; existing post preserved")
                print(platform,"existing edition",existing["id"]);continue
            if clock()>=due-timedelta(minutes=3):raise ValueError("Missed submission window")
            intent=prefix+"-"+platform+"-intent"
            if state.read(intent):raise ValueError("Unresolved create intent")
            a=uploaded();state.write(intent,{"edition":key,"asset":a["id"],"due":due.isoformat()})
            post=b.schedule(platform,due,key,copy,a)
            verified=b.existing(platform,due,key)
            if not matches(verified,due,marker) or verified["id"]!=post["id"]:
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
            state.write(prefix+"-instagram-container",{"id":container,"edition":key,"episode":{"source_as_of":ep["source_as_of"]}})
            print("Instagram container prepared")
    except Exception as exc:errors.append("instagram: "+type(exc).__name__)
    if errors:raise RuntimeError("; ".join(errors))

def instagram():
    guard()
    now=clock();due=slot(now)
    if not due<=now<=due+timedelta(minutes=15):raise ValueError("Outside Instagram window")
    state=State();key=edition(due);prefix=f"{due.date()}-{selection()[0]}"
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
