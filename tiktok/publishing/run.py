"""GitHub runner entrypoint. Remote intent receipts survive runner loss."""
import argparse
import base64
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from native import Buffer, Instagram, NY, CHANNELS, caption, delivery_copy, digest, load_package, require_fresh, require_transfer_fresh, slot_time
from trigger_guard import check_live_trigger
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

def now():
    return datetime.now(timezone.utc)

class State:
    """Write-once, per-operation receipts via GitHub contents API, no secrets in state."""
    def __init__(self):
        self.s = requests.Session()
        self.s.mount("https://", HTTPAdapter(max_retries=Retry(total=3, backoff_factor=1, status_forcelist=(429,500,502,503,504), allowed_methods=frozenset({"GET"}), respect_retry_after_header=False, raise_on_status=False)))
        self.s.headers.update({"Authorization":"Bearer "+os.environ["GH_TOKEN"],"Accept":"application/vnd.github+json"})
        self.base = "https://api.github.com/repos/"+os.environ["GITHUB_REPOSITORY"]+"/contents/tiktok/publishing/ledger/"
    def read(self, name):
        r = self.s.get(self.base+name+".json", params={"ref":"publishing-state"}, timeout=30)
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise RuntimeError("Cannot read persistent publishing ledger")
        return json.loads(base64.b64decode(r.json()["content"]))
    def write(self, name, value):
        body = {"branch":"publishing-state","message":"Record publishing receipt "+name,
                "content":base64.b64encode(json.dumps(value,sort_keys=True).encode()).decode()}
        r = self.s.put(self.base+name+".json", json=body, timeout=45)
        if r.status_code != 201:
            raise RuntimeError("Cannot create exclusive publishing receipt; abort mutation")

def check_rights():
    if os.environ.get("MEDIA_RIGHTS_VERIFIED") != "true":
        raise ValueError("Cross-platform media rights not recorded; live posting blocked")

def stage(slot, root):
    check_rights()
    instant=now()
    day=instant.astimezone(NY).date()
    due={p:slot_time(day,p,slot) for p in ("tiktok","facebook","instagram")}
    video,episode,social,key=load_package(root,slot,max(due.values()),instant)
    buffer=Buffer(os.environ.get("BUFFER_API_KEY"))
    ig=Instagram(os.environ.get("META_PAGE_ACCESS_TOKEN"))
    ig.verify()
    state=State()
    prefix=f"{day}-slot{slot}"
    safe_episode={k:episode[k] for k in ("gameweek","next_gameweek","source_snapshot_at","model_computed_at","model_retrieved_at")}
    if episode.get("deadline"):
        safe_episode["deadline"]=episode["deadline"]
    if slot == 4:
        safe_episode.update({k:episode[k] for k in ("price_source_updated_at","price_update_at")})
    asset=None
    errors=[]
    def get_asset():
        nonlocal asset
        if asset is None:
            delivery=delivery_copy(video,video.parent / 'social_delivery.mp4')
            asset=buffer.upload(delivery)
            print('Validated delivery SHA256',digest(delivery))
        return asset
    for platform in CHANNELS:
        try:
            existing=buffer.existing(platform,due[platform],key)
            if existing:
                if "Edition: "+key[:24] not in (existing.get("text") or ""):
                    raise ValueError("Occupied slot with different or legacy content; preserve and reconcile")
                if existing["status"] not in ("sent","scheduled","buffer","sending"):
                    raise ValueError("Existing post needs reconciliation")
                print(platform, "existing slot or edition preserved", existing["id"])
                continue
            if now() >= due[platform]:
                raise ValueError("Missed slot; no late post")
            intent=prefix+"-"+platform+"-intent"
            if state.read(intent):
                raise ValueError("Prior create intent unresolved; no duplicate submission")
            a=get_asset()
            state.write(intent,{"edition":key,"due":due[platform].isoformat(),"asset_id":a["id"]})
            p=buffer.schedule(platform,due[platform],key,caption(social,platform,slot,key),a)
            state.write(prefix+"-"+platform+"-result",{"id":p["id"],"edition":key,"status":p["status"]})
            print(platform,"accepted by Buffer",p["id"],p["status"])
        except Exception as exc:
            # No raw HTTP bodies or secrets in logs.
            errors.append(platform+": "+type(exc).__name__)
    try:
        if now() >= due["instagram"]:
            raise ValueError("Instagram preparation missed")
        if not state.read(prefix+"-instagram-container") and not ig.find(key):
            a=get_asset()
            container=ig.prepare(a["source"],caption(social,"instagram",slot,key))
            state.write(prefix+"-instagram-container",{"id":container,"edition":key,"episode":safe_episode})
        print("Instagram preparation recorded or already published")
    except Exception as exc:
        errors.append("instagram: "+type(exc).__name__)
    if errors:
        raise RuntimeError("; ".join(errors))

def publish_instagram(slot):
    check_rights()
    instant=now()
    day=instant.astimezone(NY).date()
    due=slot_time(day,"instagram",slot)
    if not due <= instant <= due+timedelta(minutes=15):
        raise ValueError("Instagram outside its configured publication window")
    prefix=f"{day}-slot{slot}"
    state=State()
    receipt=state.read(prefix+"-instagram-container")
    if not receipt:
        raise ValueError("No prepared Instagram container")
    require_fresh(receipt["episode"],instant,instant)
    if slot == 4:
        require_transfer_fresh(receipt["episode"],instant,instant)
    ig=Instagram(os.environ.get("META_PAGE_ACCESS_TOKEN"))
    ig.verify()
    existing=ig.find(receipt["edition"])
    if existing:
        print("Instagram edition already published",existing["id"])
        return
    if state.read(prefix+"-instagram-intent"):
        raise ValueError("Prior publish intent unresolved; no duplicate submission")
    while ig.status(receipt["id"]) == "IN_PROGRESS" and now() < due+timedelta(minutes=10):
        time.sleep(20)
    if ig.status(receipt["id"]) != "FINISHED" or now()>due+timedelta(minutes=15):
        raise ValueError("Instagram not ready within window")
    state.write(prefix+"-instagram-intent",{"edition":receipt["edition"],"container":receipt["id"]})
    p=ig.publish(receipt["id"],receipt["edition"])
    state.write(prefix+"-instagram-result",{"id":p["id"],"edition":receipt["edition"]})
    print("Instagram publish accepted",p["id"])

def reconcile():
    instant=now()
    day=instant.astimezone(NY).date()
    state=State()
    b=Buffer(os.environ.get("BUFFER_API_KEY"))
    ig=Instagram(os.environ.get("META_PAGE_ACCESS_TOKEN"))
    ig.verify()
    failures=[]
    for slot in (1,2,3):
        prefix=f"{day}-slot{slot}"
        for platform in CHANNELS:
            due=slot_time(day,platform,slot)
            rows=list(b.posts(CHANNELS[platform],due-timedelta(seconds=1),due+timedelta(seconds=1)))
            receipt=state.read(prefix+"-"+platform+"-result")
            if len(rows)!=1 or rows[0]["status"]!="sent" or not rows[0].get("sentAt"):
                failures.append(f"{platform} slot {slot}: missing, duplicate or not sent")
            elif receipt and rows[0]["id"]!=receipt["id"]:
                failures.append(f"{platform} slot {slot}: unexpected post identity")
            else:
                print(platform,slot,"confirmed sent",rows[0]["id"])
        receipt=state.read(prefix+"-instagram-container")
        found=ig.find(receipt["edition"]) if receipt else None
        if not found or not found.get("permalink"):
            failures.append(f"instagram slot {slot}: no verified published media")
        else:
            print("instagram",slot,"verified media",found["id"])
    if failures:
        raise RuntimeError("; ".join(failures))

def verify_connections():
    b=Buffer(os.environ.get("BUFFER_API_KEY"))
    result=b.gql("query { account { organizations { id } } }")
    if not any(x["id"]=="6b10c7324e7d59d54ca59304" for x in result["account"]["organizations"]):
        raise ValueError("Buffer organization mismatch")
    expected = {"tiktok": "fpl_vortex", "facebook": "fpl vortex"}
    for platform, c in CHANNELS.items():
        query = ("query { channel(input: { id: " + json.dumps(c)
                 + " }) { id name service isDisconnected isLocked isQueuePaused } }")
        channel = b.gql(query)["channel"]
        if (channel["id"] != c or channel["service"].lower() != platform
                or channel["name"].lower().lstrip("@") != expected[platform]
                or channel["isDisconnected"] or channel["isLocked"]
                or channel["isQueuePaused"]):
            raise ValueError("Incorrect or unavailable Buffer destination: " + platform)
        next(iter(b.posts(c)), None)
        print("Verified connected Buffer destination:", platform)
    Instagram(os.environ.get("META_PAGE_ACCESS_TOKEN")).verify()
    print("Read-only API credentials verified; publishing scopes still require a live test")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["stage","instagram","check","reconcile"])
    p.add_argument("--slot",type=int,choices=[1,2,3,4])
    p.add_argument("--root",type=Path)
    a=p.parse_args()
    if a.command=="check":
        verify_connections()
    elif a.command=="reconcile":
        reconcile()
    elif a.command=="stage":
        stage(a.slot,a.root)
    else:
        publish_instagram(a.slot)
