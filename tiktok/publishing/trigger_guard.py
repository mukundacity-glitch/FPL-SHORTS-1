"""Fail-closed trigger contract for the dedicated publishing repository."""
import json
import os

REPO = "mukundacity-glitch/FPL-SHORTS-1"


def check_live_trigger():
    if os.environ.get("GITHUB_REPOSITORY") != REPO or os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise ValueError("Live publishing requires dedicated main branch")
    event = os.environ.get("GITHUB_EVENT_NAME")
    if event == "schedule":
        return
    if event in ("workflow_run", "workflow_dispatch"):
        try:
            with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as stream:
                payload = json.load(stream)
        except (KeyError, OSError, ValueError):
            raise ValueError("Cannot verify live trigger") from None
        if event == "workflow_dispatch" and payload.get("inputs", {}).get("live") in (True, "true"):
            return
        upstream = payload.get("workflow_run", {})
        if (event == "workflow_run" and upstream.get("name") in ("Refresh official FPL data", "Shorts scheduler heartbeat", "Produce FPL three-report post")
                and upstream.get("event") == "schedule"
                and (upstream.get("conclusion") == "success" or
                     (upstream.get("name") == "Produce FPL three-report post" and
                      upstream.get("conclusion") == "failure"))
                and upstream.get("head_branch") == "main"
                and upstream.get("head_repository", {}).get("full_name") == REPO):
            return
    raise ValueError("Live publishing requires an approved scheduled or recovery trigger")
