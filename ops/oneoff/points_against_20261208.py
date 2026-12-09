"""One authorized recovery of the missed 2026-12-08 Points Against edition.

Never changes recurring slots. No blind replay, other repository, or Meta mutation.
"""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "shorts/points_against"))
from publish import package, caption, edition, freshness
from native import Buffer, CHANNELS, NY, timestamp
from run import State, check_rights, verify_connections
from weekly_runner import platform_link

REPO = "mukundacity-glitch/FPL-SHORTS-1"
START = datetime(2026, 12, 9, 3, 55, tzinfo=timezone.utc)
END = datetime(2026, 12, 9, 5, 0, tzinfo=timezone.utc)
ORIGINAL = datetime(2026, 12, 8, 13, tzinfo=NY)
KEY = edition(ORIGINAL)
PREFIX = "2026-12-08-points-against"
SAMPLE = PREFIX + "-sample-recovery"
PLATFORMS = ("tiktok", "facebook")


def now():
    return datetime.now(timezone.utc)


def guard():
    if (os.environ.get("GITHUB_REPOSITORY") != REPO
            or os.environ.get("GITHUB_REF") != "refs/heads/main"
            or os.environ.get("GITHUB_EVENT_NAME") != "push"):
        raise ValueError("One-time sample requires approved main push")
    if not START <= now() < END - timedelta(minutes=12):
        raise ValueError("One-time recovery staging window closed")
    check_rights()


def preflight(state, buffer):
    if state.read(SAMPLE + "-claim"):
        raise ValueError("Sample already claimed; no second submission")
    marker = "Edition: " + KEY[:24]
    for platform in PLATFORMS:
        verify_connections(only=platform)
        for suffix in ("-intent", "-result"):
            if state.read(PREFIX + "-" + platform + suffix):
                raise ValueError("Original delivery has evidence; preserve it")
            if state.read(SAMPLE + "-" + platform + suffix):
                raise ValueError("Sample delivery has evidence; preserve it")
        for post in buffer.posts(CHANNELS[platform]):
            if (marker in (post.get("text") or "") or
                    (post.get("dueAt") and timestamp(post["dueAt"]) == ORIGINAL)):
                raise ValueError(platform + ": original edition or slot occupied; no duplicate")


def choose_due(instant):
    due = (instant + timedelta(minutes=9)).replace(second=0, microsecond=0)
    if not START <= instant or due >= END:
        raise ValueError("Not enough time for one-time sample")
    return due


def confirm_platform(buffer, state, platform, due):
    marker = "Edition: " + KEY[:24]
    rows = list(buffer.posts(CHANNELS[platform], due - timedelta(seconds=1),
                             due + timedelta(seconds=1)))
    exact = [p for p in rows if p.get("dueAt") and timestamp(p["dueAt"]) == due]
    if len(exact) != 1:
        return None
    post = exact[0]
    intent = state.read(SAMPLE + "-" + platform + "-intent")
    result = state.read(SAMPLE + "-" + platform + "-result")
    if (not intent or intent.get("edition") != KEY or intent.get("due") != due.isoformat()
            or (result and result.get("id") != post.get("id"))
            or post.get("channelId") != CHANNELS[platform]
            or post.get("status") != "sent" or post.get("schedulingType") != "automatic"
            or marker not in (post.get("text") or "")
            or not platform_link(post.get("externalLink"), platform + ".com")
            or not post.get("sentAt")):
        return None
    sent = timestamp(post["sentAt"])
    if not due <= sent <= due + timedelta(minutes=25):
        return None
    return {"id": post["id"], "link": post["externalLink"], "sent_at": sent.isoformat()}


def recover(root):
    guard()
    state = State()
    buffer = Buffer(os.environ.get("BUFFER_API_KEY"))
    preflight(state, buffer)
    instant = now()
    # Validate the existing media/data integrity and freshness contract against
    # the recovery time, while retaining the missed edition's identity.
    episode, video = package(root, choose_due(instant), instant)
    state.write(SAMPLE + "-claim", {"edition": KEY, "at": instant.isoformat()})
    asset = buffer.upload(video)
    due = choose_due(now())
    freshness(episode, due, now())
    state.write(SAMPLE + "-plan", {"edition": KEY, "due": due.isoformat(),
                                  "original_due": ORIGINAL.isoformat()})
    text = caption(episode, KEY) + "\nOne-time recovery of the December 8 report; data refreshed for this upload."
    # Check both recovery slots before submitting either platform.
    for platform in PLATFORMS:
        if buffer.existing(platform, due, KEY):
            raise ValueError(platform + ": recovery slot or edition already occupied")
    for platform in PLATFORMS:
        try:
            if now() >= due - timedelta(minutes=3):
                raise ValueError("Sample staging cutoff passed")
            if buffer.existing(platform, due, KEY):
                raise ValueError("Recovery slot or edition already occupied")
            state.write(SAMPLE + "-" + platform + "-intent",
                        {"edition": KEY, "asset_id": asset["id"], "due": due.isoformat()})
            post = buffer.schedule(platform, due, KEY, text, asset)
            accepted = buffer.existing(platform, due, KEY)
            if (not accepted or accepted.get("id") != post.get("id")
                    or timestamp(accepted["dueAt"]) != due
                    or "Edition: " + KEY[:24] not in (accepted.get("text") or "")
                    or accepted.get("status") not in ("scheduled", "sending", "sent", "buffer")):
                raise ValueError("Sample acceptance uncertain")
            state.write(SAMPLE + "-" + platform + "-result",
                        {"edition": KEY, "id": post["id"], "status": accepted["status"]})
            print(platform, "sample accepted", post["id"], "due", due.isoformat(), flush=True)
        except Exception as exc:
            print("::error::" + platform + " sample staging incomplete (" + type(exc).__name__ + ")", flush=True)
    # Read-only reconciliation of both destinations; never retry a create.
    proofs = {}
    deadline = due + timedelta(minutes=25)
    while True:
        for platform in PLATFORMS:
            if platform in proofs:
                continue
            try:
                proof = confirm_platform(buffer, state, platform, due)
                if proof:
                    proofs[platform] = proof
                    print(platform, "confirmed actual publication", json.dumps(proof), flush=True)
            except Exception as exc:
                print(platform, "proof unavailable", type(exc).__name__, flush=True)
        if len(proofs) == len(PLATFORMS) or now() >= deadline:
            break
        time.sleep(30)
    if len(proofs) != len(PLATFORMS):
        print("::error::Sample publication unconfirmed: " + ", ".join(p for p in PLATFORMS if p not in proofs))
        raise ValueError("Sample incomplete; no duplicate will be submitted")
    state.write(SAMPLE + "-verified", {"edition": KEY, "due": due.isoformat(),
                                      "platforms": proofs, "confirmed_at": now().isoformat()})
    print("SAMPLE PUBLICATION CONFIRMED", json.dumps(proofs), flush=True)


if __name__ == "__main__":
    try:
        recover(ROOT / "shorts/points_against/output")
    except Exception as exc:
        print("::error::One-time recovery stopped (" + type(exc).__name__ + ")", flush=True)
        sys.exit(1)
