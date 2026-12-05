"""Read-only archived WC/FH preview. Never publishes or modifies a source repository."""
import argparse
import hashlib
import io
import json
from pathlib import Path

import requests
from PIL import Image
from wc_fh_report import read_plan
from wc_fh_portrait import render, make_preview

def photos(plan, directory):
    directory.mkdir(parents=True, exist_ok=True)
    receipts={}
    for p in plan["players"]:
        code=int(p["photo_code"])
        for size in ("500x500","250x250"):
            url=f"https://resources.premierleague.com/premierleague25/photos/players/{size}/{code}.png"
            response=requests.get(url,timeout=(10,25))
            if response.status_code!=200 or len(response.content)>10_000_000:
                continue
            try:
                with Image.open(io.BytesIO(response.content)) as image:
                    if image.format!="PNG" or min(image.size)<100:
                        continue
                    image.verify()
            except (OSError,ValueError):
                continue
            path=directory/f"{p['id']}.png"
            path.write_bytes(response.content)
            receipts[str(p["id"])]=dict(url=url,photo_code=code,sha256=hashlib.sha256(response.content).hexdigest())
            break
        else:
            raise ValueError(f"Verified official portrait unavailable for source player {p['id']}")
    return receipts

def preview(report, chip, gameweek, output, audio=True):
    plan=read_plan(report,chip,gameweek)
    # One opening XI and captaincy preview, with no changes to archived model data.
    plan=dict(plan,weeks=plan["weeks"][:1],lineups=plan["lineups"][:1])
    output.mkdir(parents=True,exist_ok=True)
    (output/"source_plan.json").write_text(json.dumps(plan,indent=2))
    assets=output/"photos"
    receipts=photos(plan,assets)
    (output/"photo_receipts.json").write_text(json.dumps(receipts,indent=2))
    scenes=render(plan,output,assets)
    if audio:
        make_preview(output,scenes,output/"wc-fh-preview.mp4")
    (output/"PREVIEW_ONLY.txt").write_text("Archived source. Never publish. No live publishing integration.\n")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("report",type=Path)
    p.add_argument("--chip",choices=("free_hit","wildcard"),required=True)
    p.add_argument("--gameweek",type=int,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--graphics-only",action="store_true")
    a=p.parse_args()
    preview(a.report,a.chip,a.gameweek,a.output,not a.graphics_only)
