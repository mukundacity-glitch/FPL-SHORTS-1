"""Fail-closed native social publishing primitives; no ChatGPT dependency."""
import base64
import hashlib
import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

NY = ZoneInfo("America/New_York")
ORG = "6b10c7324e7d59d54ca59304"
CHANNELS = {"tiktok": "6b10cff88541f09ecb280824", "facebook": "6b12b5f08541f09ecb427520"}
IG = "17841405904548002"
PAGE = "873850552477666"
MUSIC = "b6f9077c66637ba7d35caa0f454bef4916a0f21203e9885f078f50986d7abb43"
HOURS = {"tiktok": (7, 13, 18, 7), "facebook": (9, 14, 19, 9), "instagram": (9, 14, 19, 9)}
FILES = ("day1_video1.mp4", "FPL_VORTEX_Day1_Post2_4K.mp4", "FPL_VORTEX_Day1_Post3_4K.mp4", "FPL_VORTEX_Day2_Post1_4K.mp4")

def timestamp(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Timestamp lacks timezone")
    return result

def slot_time(day, platform, slot):
    if slot not in (1, 2, 3, 4):
        raise ValueError("Unknown slot")
    if slot == 4 and day.weekday() != 1:
        raise ValueError("Transfer Watch is Tuesday only")
    return datetime.combine(day, datetime.min.time(), NY).replace(hour=HOURS[platform][slot-1])

def require_fresh(episode, due, now):
    for key in ("source_snapshot_at", "model_computed_at", "model_retrieved_at"):
        captured = timestamp(episode[key])
        if captured > now or not timedelta(0) <= due - captured <= timedelta(hours=24):
            raise ValueError("Stale or future source: " + key)
    if episode.get("archived") or episode.get("publish_ready") is False:
        raise ValueError("Archived or incomplete content")
    if episode["next_gameweek"] != episode["gameweek"] + 1:
        raise ValueError("Wrong gameweek")
    if episode.get("deadline") and due >= timestamp(episode["deadline"]):
        raise ValueError("Upcoming deadline has passed")

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def require_transfer_fresh(episode, due, now):
    require_fresh(episode, due, now)
    price_at = timestamp(episode["price_source_updated_at"])
    captured = timestamp(episode["source_snapshot_at"])
    # Preserve original price-clock tolerance at collection and never post
    # the prior price projection after its own update deadline.
    if price_at > now or not -timedelta(minutes=2) <= captured-price_at <= timedelta(minutes=45):
        raise ValueError("Stale or future official price clock")
    if due >= timestamp(episode["price_update_at"]):
        raise ValueError("Price projection deadline passed")

def validate_transfer_package(episode, audit):
    slides = episode["slides"]
    groups = [r["kind"] for r in slides]
    if groups != ["buy"]*4+["sell"]*4+["hold"]*4 or len({r["id"] for r in slides}) != 12:
        raise ValueError("Incomplete original twelve-player transfer report")
    if audit["groups"] != {"buy":4,"sell":4,"hold":4}:
        raise ValueError("Transfer group audit mismatch")
    if not all(str(r["id"]) in episode["players"] for r in slides):
        raise ValueError("Missing verified player")
    if not all(r.get("price_target") is not None and 50 <= abs(r["price_target"]) <= 70 for r in slides if r["kind"]=="hold"):
        raise ValueError("Invalid official price target")
    if not 0 < audit["seconds"] <= 120 or not audit.get("frames"):
        raise ValueError("Transfer video duration audit mismatch")

def load_package(root, slot, due, now, probe=True):
    root = Path(root)
    candidates = list(root.rglob(FILES[slot-1]))
    if len(candidates) != 1:
        raise ValueError("Exactly one approved final MP4 required")
    video = candidates[0]
    folder = video.parent
    read = lambda name: json.loads((folder/name).read_text())
    episode = read("episode.json")
    audit = read("verification.json" if slot == 2 else "audit.json")
    social = read("post.json" if slot == 2 else "social.json")
    require_fresh(episode, due, now)
    if slot == 4:
        require_transfer_fresh(episode, due, now)
        validate_transfer_package(episode, audit)
    if slot == 3 and not audit.get("publish_ready"):
        raise ValueError("Evening report failed its production gate")
    if audit["music_sha256"] != MUSIC or digest(video) != audit["video_sha256"]:
        raise ValueError("Audio or video checksum mismatch")
    if probe:
        data = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)]))
        v = next(s for s in data["streams"] if s["codec_type"] == "video")
        seconds = float(data["format"]["duration"])
        if (v["width"], v["height"], v["r_frame_rate"], v["codec_name"]) != (2160, 3840, "30/1", "h264"):
            raise ValueError("Video format mismatch")
        if not (0 < seconds <= 120 if slot == 4 else 0 < seconds <= 70 if slot == 2 else abs(seconds - 90) < .2):
            raise ValueError("Video duration mismatch")
        if not any(s["codec_type"] == "audio" for s in data["streams"]):
            raise ValueError("Missing audio")
    key = social.get("content_sha256") or social.get("semantic_hash")
    if not key or not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("Missing semantic identity")
    return video, episode, social, key

def caption(social, platform, slot, key):
    source = social.get("text") or social.get("description")
    if not source or not social.get("title"):
        raise ValueError("Missing verified copy")
    tags = list(dict.fromkeys(re.findall(r"(?<!\w)#[\w]+", source)))[:5]
    body = re.sub(r"(?<!\w)#[\w]+", "", source).strip()
    # Preserve source facts and caveats; vary the framing by destination.
    question = {
        "facebook": ("Which player is on your watchlist?", "Which metric drives your next transfer?", "Which scouting profile stands out?", "Who would you buy, sell or hold?"),
        "instagram": ("Save this before your next transfer.", "Save this data breakdown for your team review.", "Save this scouting shortlist.", "Save this transfer watch before the next deadline."),
        "tiktok": ("Who is on your watchlist?", "Which stat matters most?", "Who would you scout?", "Buy, sell or hold?")
    }[platform][slot-1]
    result = f"{body}\n\n{question} AI-assisted video.\nEdition: {key[:24]}\n" + " ".join(tags)
    if len(result) > 2200 or not tags:
        raise ValueError("Caption exceeds contract or lacks hashtags")
    return result

def delivery_copy(master, target):
    """Keep the verified native 4K master; transcode only the delivery copy."""
    subprocess.run(["ffmpeg","-nostdin","-v","error","-y","-i",str(master),
                    "-map","0:v:0","-map","0:a:0","-vf","scale=1080:1920:flags=lanczos",
                    "-c:v","libx264","-preset","fast","-crf","19","-maxrate","8M","-bufsize","16M",
                    "-pix_fmt","yuv420p","-r","30","-c:a","aac","-b:a","192k","-ar","48000",
                    "-movflags","+faststart",str(target)],check=True)
    data=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(target)]))
    v=next(s for s in data["streams"] if s["codec_type"]=="video")
    if (v["width"],v["height"],v["codec_name"],v["r_frame_rate"])!=(1080,1920,"h264","30/1") or not any(s["codec_type"]=="audio" for s in data["streams"]):
        raise ValueError("Delivery video contract mismatch")
    return target

def read_retry(request, safe):
    import time
    for attempt in range(3 if safe else 1):
        try:
            response = request()
        except (requests.ConnectionError, requests.Timeout):
            if not safe or attempt == 2:
                raise
        else:
            if not safe or response.status_code not in (429,500,502,503,504) or attempt == 2:
                return response
        time.sleep(2 ** attempt)


class Buffer:
    def __init__(self, key, session=None):
        if not key:
            raise ValueError("BUFFER_API_KEY missing")
        self.s = session or requests.Session()
        self.s.headers["Authorization"] = "Bearer " + key

    def gql(self, query, variables=None):
        # Read-only GraphQL queries can be retried; mutations cannot be blindly replayed.
        r = read_retry(lambda: self.s.post("https://api.buffer.com", json={"query": query, "variables": variables or {}}, timeout=(15, 90), allow_redirects=False), query.lstrip().startswith("query"))
        if r.status_code != 200:
            raise RuntimeError(f"Buffer HTTP {r.status_code}")
        body = r.json()
        if body.get("errors") or "data" not in body:
            raise RuntimeError("Buffer GraphQL operation failed")
        return body["data"]

    def posts(self, channel, start=None, end=None):
        filters = {"channelIds": [channel]}
        if start is not None:
            filters["dueAt"] = {"start": start.isoformat(), "end": end.isoformat()}
        query = """query Posts($input:PostsInput!, $after:String) {
          posts(first:100, after:$after, input:$input) {
            pageInfo { hasNextPage endCursor }
            edges { node { id text status dueAt sentAt channelId schedulingType externalLink assets { id source } } }
          }
        }"""
        after = None
        while True:
            result = self.gql(query, {"input": {"organizationId": ORG, "filter": filters}, "after": after})["posts"]
            yield from (e["node"] for e in result["edges"])
            page = result["pageInfo"]
            if not page["hasNextPage"]:
                return
            if not page["endCursor"] or page["endCursor"] == after:
                raise RuntimeError("Invalid Buffer pagination")
            after = page["endCursor"]

    def upload(self, path):
        size = path.stat().st_size
        if not 0 < size <= 1024**3:
            raise ValueError("Buffer upload size limit")
        encoded = lambda value: base64.b64encode(value.encode()).decode()
        headers = {"Tus-Resumable":"1.0.0", "Upload-Length":str(size),
                   "Upload-Metadata":f"filename {encoded(path.name)},organizationId {encoded(ORG)}"}
        with path.open("rb") as f:
            if size <= 100 * 1024**2:
                response = self.s.post("https://uploads.buffer.com/uploads", headers={**headers,"Content-Type":"application/offset+octet-stream"}, data=f, timeout=(20,600), allow_redirects=False)
            else:
                response = self.s.post("https://uploads.buffer.com/uploads", headers=headers, timeout=(20,90), allow_redirects=False)
                if response.status_code != 201:
                    raise RuntimeError("Buffer upload initialization failed")
                from urllib.parse import urljoin, urlsplit
                location = urljoin("https://uploads.buffer.com/uploads", response.headers["Location"])
                if urlsplit(location).netloc != "uploads.buffer.com" or urlsplit(location).scheme != "https":
                    raise RuntimeError("Unexpected upload host")
                offset = 0
                while offset < size:
                    chunk = f.read(48 * 1024**2)
                    response = self.s.patch(location, data=chunk, headers={"Tus-Resumable":"1.0.0","Upload-Offset":str(offset),"Content-Type":"application/offset+octet-stream"}, timeout=(20,600), allow_redirects=False)
                    offset += len(chunk)
                    if response.status_code not in ((200,) if offset == size else (204,)):
                        raise RuntimeError("Buffer chunk failed; no post submitted")
        if response.status_code not in (200,201):
            raise RuntimeError("Buffer upload failed")
        asset = response.json()
        if asset.get("status") != "ready" or asset.get("type") != "video" or not asset.get("id"):
            raise RuntimeError("Buffer asset not ready")
        return asset

    def existing(self, platform, due, key):
        marker = "Edition: " + key[:24]
        for p in self.posts(CHANNELS[platform]):
            exact = p.get("dueAt") and timestamp(p["dueAt"]) == due
            repeat = marker in (p.get("text") or "")
            if exact or repeat:
                return p
        return None

    def schedule(self, platform, due, key, text, asset):
        existing = self.existing(platform, due, key)
        if existing:
            return existing
        if due <= datetime.now(timezone.utc):
            raise ValueError("Publication time passed")
        metadata = {"facebook":{"type":"reel","annotations":[]}} if platform == "facebook" else {"tiktok":{"isAiGenerated":True}}
        inp = {"channelId":CHANNELS[platform], "text":text, "mode":"customScheduled",
               "schedulingType":"automatic", "dueAt":due.astimezone(timezone.utc).isoformat(),
               "assets":[{"video":{"id":asset["id"]}}], "metadata":metadata,
               "needsApproval":False, "aiAssisted":True}
        query = """mutation Create($input:CreatePostInput!) {
          createPost(input:$input) {
            ... on PostActionSuccess { post { id status dueAt channelId } }
            ... on MutationError { message }
          }
        }"""
        try:
            post = self.gql(query, {"input":inp})["createPost"].get("post")
            if not post:
                raise RuntimeError("Buffer rejected scheduled post")
        except (requests.RequestException, RuntimeError, ValueError, KeyError):
            # Never blindly retry an ambiguous create.
            post = self.existing(platform, due, key)
            if not post:
                raise RuntimeError("Uncertain Buffer result; do not retry blindly") from None
        if post["channelId"] != CHANNELS[platform] or timestamp(post["dueAt"]) != due:
            raise RuntimeError("Unexpected scheduling result")
        return post

class Instagram:
    def __init__(self, token):
        if not token:
            raise ValueError("META_PAGE_ACCESS_TOKEN missing")
        self.s = requests.Session()
        self.s.headers["Authorization"] = "Bearer " + token
        self.base = "https://graph.facebook.com/v26.0/"
    def call(self, path, method="GET", **params):
        r = read_retry(lambda: self.s.request(method, self.base+path, **({"params":params} if method=="GET" else {"data":params}), timeout=(15,90), allow_redirects=False), method=="GET")
        if r.status_code != 200:
            raise RuntimeError(f"Meta HTTP {r.status_code}")
        result = r.json()
        if "error" in result:
            raise RuntimeError("Meta operation failed")
        return result
    def verify(self):
        if self.call("me", fields="id")["id"] != PAGE or self.call(IG, fields="id,username") != {"id":IG,"username":"fplvortex"}:
            raise ValueError("Wrong Meta destination")
    def find(self, key):
        marker = "Edition: " + key[:24]
        after = None
        while True:
            args = {"fields":"id,caption,timestamp,permalink", "limit":100}
            if after:
                args["after"] = after
            result = self.call(IG+"/media", **args)
            for item in result["data"]:
                if marker in (item.get("caption") or ""):
                    return item
            p = result.get("paging", {})
            if not p.get("next"):
                return None
            nxt = p["cursors"]["after"]
            if nxt == after:
                raise RuntimeError("Invalid Meta pagination")
            after = nxt
    def prepare(self, url, text):
        # URL must be a public, direct video; never attach Meta credentials to it.
        from urllib.parse import urlsplit
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Invalid public media URL")
        with requests.get(url, stream=True, timeout=(15,30), allow_redirects=False) as response:
            if response.status_code != 200 or "video/" not in response.headers.get("Content-Type",""):
                raise ValueError("Media is not anonymously downloadable video")
        return self.call(IG+"/media", method="POST", media_type="REELS", video_url=url, caption=text, share_to_feed="true")["id"]
    def status(self, container):
        return self.call(container, fields="status_code")["status_code"]
    def publish(self, container, key):
        existing = self.find(key)
        if existing:
            return existing
        if self.status(container) != "FINISHED":
            raise ValueError("Instagram container not ready")
        try:
            return self.call(IG+"/media_publish", method="POST", creation_id=container)
        except (requests.RequestException, RuntimeError, ValueError):
            existing = self.find(key)
            if existing:
                return existing
            raise RuntimeError("Uncertain Instagram publish; reconcile before retry") from None
