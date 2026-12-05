"""Read-only cutover planner. Reuses the exact old slot algorithm and semantic markers.

Does not send, edit, delete, upload or create posts. A posted legacy episode always wins.
"""
from datetime import timedelta
from legacy_schedule import EPISODES, due_times, marker
from native import timestamp

ACTIVE=("scheduled","sending","sent","buffer")
KEYS=("",)+tuple(x["key"] for x in EPISODES)

def plan_cutover(season,gw,cutoff,now,history):
    """Return only new proposals; never touch existing posts or retime the queue."""
    found={}
    for post in history:
        words=(post.get("text") or "").split()
        matches=[key for key in KEYS if marker(season,gw,key) in words]
        if len(matches)>1:raise ValueError("Multiple episode markers in one post")
        if not matches:continue
        key=matches[0]
        if key in found:raise ValueError("Duplicate legacy marker; reconcile")
        if post["status"] not in ACTIVE:raise ValueError("Existing post needs attention; do not duplicate")
        found[key]=post
    existing_times=[timestamp(p["dueAt"]) for p in found.values()
                    if p["status"]=="scheduled" and p.get("dueAt")]
    if any(t>=cutoff for t in existing_times):raise ValueError("Existing queue conflicts with cutoff")
    pending=[key for key in KEYS[1:] if key not in found]
    after=max(existing_times)+timedelta(minutes=5) if existing_times else None
    slots=due_times(cutoff,len(pending),now,after=after) if pending else []
    if pending and len(slots)!=len(pending):raise ValueError("Not enough time before cutoff")
    return {"existing":{k:p["id"] for k,p in found.items()},
            "selection_pending":"" not in found and now<cutoff-timedelta(minutes=20),
            "new":[{"key":k,"due":t.isoformat(),"marker":marker(season,gw,k)} for k,t in zip(pending,slots)]}
