"""All eight original WC/FH content categories, drawn from notebook reports.
Preview-only entrypoint. No landscape video or publishing credentials accepted.
"""
import argparse
import json
import math
from pathlib import Path
from zipfile import ZipFile
from PIL import ImageDraw
from wc_fh_report import read_plan
from wc_fh_portrait import base, fit, font, pitch, captain, photo, points, make_preview, GOLD, MINT, MUTED, WHITE
from wc_fh_preview import photos
from legacy_schedule import EPISODES

KEYS = ("selection",) + tuple(x["key"] for x in EPISODES)

def wrap(d, value, width, size):
    words=str(value).split()
    result=[]; current=""
    for word in words:
        candidate=(current+" "+word).strip()
        if current and d.textlength(candidate,font=font(size))>width:
            result.append(current);current=word
        else:
            current=candidate
    if current:result.append(current)
    return result

def paragraph(d, x, y, value, width=744, size=31, max_lines=5, color=WHITE):
    lines=wrap(d,value,width,size)
    if len(lines)>max_lines:
        raise ValueError("Source text exceeds allotted portrait area")
    for i,line in enumerate(lines):
        fit(d,(x,y+i*(size+12)),line,size,width,color)

def cards(title, subtitle, chip, gw, rows):
    if not 1<=len(rows)<=5:raise ValueError("Invalid number of cards")
    im,d=base(title,subtitle,chip,gw)
    step=1030//len(rows)
    for i,(label,metric,detail) in enumerate(rows):
        y=440+i*step
        d.rounded_rectangle((94,y,886,y+step-13),radius=20,fill="#1B334D")
        fit(d,(116,y+18),label,34,520,WHITE)
        fit(d,(858,y+18),metric,34,220,GOLD,"rt")
        paragraph(d,116,y+65,detail,730,25,max(1,(step-80)//37),MUTED)
    return im

def squad_page(plan, assets, group, title):
    gw=plan["weeks"][0]
    im,d=base(title,"Original model squad • purchase prices",plan["chip"],gw)
    for i,p in enumerate(group):
        y=440+i*202
        d.rounded_rectangle((94,y,888,y+187),radius=18,fill="#1B334D")
        photo(im,assets,p["id"],(112,y+16,145,150))
        fit(d,(275,y+19),p["name"],40,570)
        fit(d,(275,y+73),f"{p['club']}  •  {p['position']}  •  £{p['price_tenths']/10:.1f}m",27,570,MUTED)
        fit(d,(275,y+122),f"GW{gw}  {points(p,gw):.1f} xPts",31,570,MINT)
    return im

def fixture_pages(case, chip, gw):
    weeks=case["gameweeks"]
    for label,rows in (("Fixture targets",case["targets"]),("Difficult fixtures",case["avoids"])):
        if not rows or len(rows)>5:raise ValueError("Unexpected fixture list")
        im,d=base(label,"Vortex model FDR • lower is easier",chip,gw)
        count=len(weeks)
        cell= min(110, 565//count)
        for i,w in enumerate(weeks):
            fit(d,(320+i*cell,465),f"GW{w}",22,cell-3,MUTED,"mt")
        for j,row in enumerate(rows):
            y=520+j*182
            d.rounded_rectangle((94,y,888,y+165),radius=18,fill="#1B334D")
            fit(d,(113,y+24),row["club"],33,165)
            fit(d,(113,y+82),f"{row['average_fdr']:.1f}",43,165,GOLD)
            if [w["gameweek"] for w in row["weeks"]]!=weeks:raise ValueError("Fixture horizon mismatch")
            for i,w in enumerate(row["weeks"]):
                fs=w["fixtures"]
                if len(fs)>2:raise ValueError("Fixture cell cannot represent all matches")
                for k,f in enumerate(fs):
                    v=float(f["fdr"])
                    if not math.isfinite(v):raise ValueError("Missing FDR")
                    x=320+i*cell; yy=y+18+k*68
                    col=f["fdr_style"]["background"]
                    d.rounded_rectangle((x-cell//2+3,yy,x+cell//2-3,yy+62),radius=8,fill=col)
                    ink=f["fdr_style"]["text"]
                    fit(d,(x,yy+5),f"{f['opponent']} {'H' if f['home'] else 'A'}",18,cell-8,ink,"mt")
                    fit(d,(x,yy+29),f"{v:.1f}",23,cell-8,ink,"mt")
                if not fs:fit(d,(320+i*cell,y+35),"BLANK",18,cell-8,MUTED,"mt")
        names=", ".join(r["name"] for r in rows)
        yield im, f"The source model identifies these {label.lower()}: {names}. The table shows the original fixture difficulty values. A lower rating means an easier fixture, not guaranteed points."

def source_scenes(report,chip,gw):
    with ZipFile(report) as z:
        scenes=json.loads(z.read(f"analysis/{chip}_auto_scene_manifest.json"))
    if len(scenes)!=4 or any(s["gameweek"]!=gw for s in scenes):
        raise ValueError("Wrong source scenes")
    return {s["visual_type"]:s for s in scenes}

def episode(report, key, gw, out, assets=None):
    if key not in KEYS:raise ValueError("Unknown episode")
    chip=next((x["chip"] for x in EPISODES if x["key"]==key),"free_hit")
    plan=read_plan(report,chip,gw)
    scenes=source_scenes(report,chip,gw)
    byid={p["id"]:p for p in plan["players"]}
    lineup=plan["lineups"][0]
    out.mkdir(parents=True,exist_ok=True)
    if assets is None:
        assets=out/"photos"
        photos(plan,assets)
    title=next((x["title"].format(gw=gw) for x in EPISODES if x["key"]==key),f"Player Selection for Gameweek {gw}")
    result=[]
    def add(image,narration):
        path=out/f"scene-{len(result):02}.png"
        image.save(path)
        result.append(dict(file=path.name,narration=narration))
    label="FPL VORTEX" if key in ("selection","value","briefing") else plan["chip"]
    if key=="selection":
        case=scenes["fixture_heatmap"]["matchday_case"]
        ps=case["featured_players"]
        if len(ps)!=case["verification"]["featured_players"] or not ps:raise ValueError("Missing shortlist")
        for start in range(0,len(ps),4):
            group=ps[start:start+4]
            rows=[(p["name"],f"{p['xpts']:.1f} xPts",f"{p['club']} • £{p['price']:.1f}m • {p['expected_minutes']:.0f} expected minutes") for p in group]
            add(cards("Player selection",f"GW{gw} shortlist • source model",label,gw,rows),
                ". ".join(f"{p['spoken_name']}, {p['xpts']:.1f} expected points, at {p['price']:.1f} million pounds" for p in group)+". These are model estimates.")
    elif key in ("value","squad"):
        add(pitch(plan,lineup,byid,assets),f"Gameweek {gw}. Here is the original suggested starting eleven in a {lineup['formation'].replace('-', ', ')} formation. The squad costs {plan['cost']/10:.1f} million pounds. Expected points including captain: {lineup['captain_adjusted_xpts']:.1f}.")
        for i in range(0,15,5):
            group=plan["players"][i:i+5]
            add(squad_page(plan,assets,group,"Squad build" if key=="squad" else "Value board"),
                "The source squad includes "+", ".join(p["name"] for p in group)+". Prices and projections are shown on screen. Review availability before the deadline.")
    elif key=="captain":
        case=scenes["fh_captain_final"]["captain_pick"]
        cs=case["candidates"]
        if case["captain"]["id"]!=lineup["captain_id"]:raise ValueError("Captain source mismatch")
        add(cards("Captain contenders","Original captain model",label,gw,
            [(p["name"],f"{p['projected_points']:.1f} xPts",f"{p['fixture_text']} • {p['minutes']:.0f} expected minutes") for p in cs]),
            "The original captain model compares "+", ".join(p["name"] for p in cs)+". These are the source projections, not guarantees.")
        add(captain(plan,lineup,byid,assets),f"The suggested captain is {byid[lineup['captain_id']]['name']}. The vice captain is {byid[lineup['vice_captain_id']]['name']}.")
    elif key in ("briefing","fixtures"):
        case=scenes["fixture_heatmap" if key=="briefing" else "wc_analysis"]["fixture_case"]
        for im,narration in fixture_pages(case,label,gw):
            add(im,narration)
    elif key=="wildcard":
        case=scenes["wc_blueprint"]["wildcard_case"]
        reasons=case["reasons"]
        if not reasons:raise ValueError("Missing decision evidence")
        for r in reasons:
            im,d=base("Wildcard decision",case["verdict_label"],label,gw)
            fit(d,(110,460),r["label"],45,750,MINT)
            fit(d,(110,550),r["metric_value"],85,750,GOLD)
            paragraph(d,110,670,r["evidence_text"],740,34,6)
            paragraph(d,110,1020,r["recommendation"],740,30,5,MUTED)
            add(im,r["evidence_text"]+" "+r["recommendation"])
        im,d=base("Decision status",case["verdict_label"],label,gw)
        paragraph(d,110,500,case["verdict_reason"],740,41,9)
        add(im,case["verdict_reason"])
    elif key=="plan":
        case=scenes["wc_captaincy_final"]["captaincy_plan"]
        rows=case["captaincy_plan"]
        if [r["gw"] for r in rows]!=plan["weeks"]:raise ValueError("Captaincy horizon mismatch")
        for i in range(0,len(rows),3):
            group=rows[i:i+3]
            add(cards("Captaincy roadmap","Source captain and vice captain",label,gw,
                [(f"GW{r['gw']} • {r['captain']['name']}",f"{r['captain_bonus_xpts']:.1f} xPts",f"Vice: {r['vice_captain']['name']}") for r in group]),
                ". ".join(f"Gameweek {r['gw']}, captain {r['captain']['name']}, vice captain {r['vice_captain']['name']}" for r in group)+". Check late team news.")
    if not result:raise ValueError("Empty episode")
    (out/"episode.json").write_text(json.dumps(dict(key=key,title=title,gameweek=gw,source_hash=plan["source_projection_hash"],scenes=result,preview_only=True),indent=2))
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("report",type=Path)
    p.add_argument("--key",choices=KEYS,required=True)
    p.add_argument("--gameweek",type=int,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--graphics-only",action="store_true")
    a=p.parse_args()
    scenes=episode(a.report,a.key,a.gameweek,a.out)
    if not a.graphics_only:make_preview(a.out,scenes,a.out/f"{a.key}.mp4")
