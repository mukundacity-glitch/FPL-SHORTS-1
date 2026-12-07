"""Native 9:16 WC/FH scene renderer. Consumes source plan JSON; never opens a landscape video.

The plan contract follows WC-FH's make_plan/scene_copy in FPL-VORTEX-YOUTUBE-POST.
Do not substitute the standalone forecast for notebook model data. Unknown schemas fail closed.
"""
import argparse
import json
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H = 1080, 1920
LEFT, RIGHT = 64, 916  # reserve platform controls on the right
WHITE, MUTED, GOLD, MINT = "#F4F6FF", "#A7B8CC", "#F6CE77", "#65E3BA"
POSITIONS = ("GK", "DEF", "MID", "FWD")
VOICE = "en-GB-RyanNeural"
VOICE_RATE = "+20%"  # 1.2x normal Ryan speech, never compressed from long-form audio
SCENE_PAUSE = 1.0
MAX_EFFECTIVE_WPM = 165

def validate(plan):
    if plan["chip"] not in ("Wildcard", "Free Hit"):
        raise ValueError("Unknown chip")
    players = plan["players"]
    byid = {p["id"]: p for p in players}
    if len(players) != 15 or len(byid) != 15:
        raise ValueError("Need 15 distinct source players")
    if tuple(sum(p["position"] == pos for p in players) for pos in POSITIONS) != (2,5,5,3):
        raise ValueError("Invalid squad positions")
    if not plan.get("model") or not plan.get("lineups"):
        raise ValueError("Source model and lineups required")
    if [x["gameweek"] for x in plan["lineups"]] != plan["weeks"]:
        raise ValueError("Source horizon mismatch")
    if plan["chip"] == "Free Hit" and len(plan["weeks"]) != 1:
        raise ValueError("Free Hit horizon must be one week")
    for x in plan["lineups"]:
        ids = [p["id"] for p in x["starting_xi"]]
        if len(ids)!=11 or len(set(ids))!=11 or not set(ids)<=set(byid):
            raise ValueError("Invalid starting XI")
        if x["captain_id"] not in ids or x["vice_captain_id"] not in ids or x["captain_id"]==x["vice_captain_id"]:
            raise ValueError("Invalid captaincy")
        for p in ids:
            v = points(byid[p], x["gameweek"])
            if not math.isfinite(v) or v < 0:
                raise ValueError("Missing source projection")
        v = float(x["captain_adjusted_xpts"])
        if not math.isfinite(v) or v < 0:
            raise ValueError("Invalid source total")
    return byid

def points(p, gw):
    return float(p["weekly_points"][str(gw)] if str(gw) in p["weekly_points"] else p["weekly_points"][gw])

def font(size):
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)

def fit(d, xy, text, size, width, fill=WHITE, anchor="lt"):
    text=str(text)
    while size>20 and d.textlength(text,font=font(size))>width:
        size-=1
    if d.textlength(text,font=font(size))>width:
        raise ValueError("Text overflow: "+text)
    d.text(xy,text,font=font(size),fill=fill,anchor=anchor)

def fit_name(d, cx, y, value, width):
    """Keep full names in at most two centered lines."""
    value=str(value)
    for size in range(26,17,-1):
        ft=font(size)
        if d.textlength(value,font=ft)<=width:
            d.text((cx,y),value,font=ft,fill=WHITE,anchor="mt")
            return
        words=value.split()
        for i in range(1,len(words)):
            a,b=" ".join(words[:i])," ".join(words[i:])
            if max(d.textlength(a,font=ft),d.textlength(b,font=ft))<=width:
                d.text((cx,y),a,font=ft,fill=WHITE,anchor="mt")
                d.text((cx,y+size+1),b,font=ft,fill=WHITE,anchor="mt")
                return
    raise ValueError("Full player name does not fit: "+value)

def base(title, subtitle, chip, gw):
    im=Image.new("RGB",(W,H),"#081323")
    d=ImageDraw.Draw(im)
    for y in range(H):
        d.line((0,y,W,y),fill=(8+int(y/H*15),19+int(y/H*9),35+int(y/H*25)))
    d.rounded_rectangle((LEFT,170,RIGHT,1550),radius=36,fill="#10233A",outline="#385570",width=3)
    fit(d,(LEFT,104),"FPL VORTEX",38,650,MINT)
    fit(d,(LEFT+30,208),f"{chip.upper()}  /  GW {gw}",27,790,GOLD)
    fit(d,(LEFT+30,275),title,60,790)
    fit(d,(LEFT+30,360),subtitle,28,790,MUTED)
    d.line((LEFT+30,410,RIGHT-30,410),fill="#39536B",width=3)
    fit(d,(490,1610),"Model estimates • review before deadline",25,840,MUTED,"mt")
    fit(d,(490,1660),"@fpl_vortex",33,840,MINT,"mt")
    return im,d

def photo(im, assets, pid, box):
    if assets is None:
        return
    path=assets/f"{pid}.png"
    if not path.is_file():
        raise ValueError(f"Missing verified player photo: {pid}")
    with Image.open(path) as img:
        p=ImageOps.contain(img.convert("RGBA"), (box[2],box[3]))
        im.paste(p,(box[0]+(box[2]-p.width)//2,box[1]+(box[3]-p.height)//2),p)

def pitch(plan, lineup, byid, assets=None):
    gw=lineup["gameweek"]
    im,d=base("Starting XI",lineup["formation"]+"  •  Source xPts",plan["chip"],gw)
    x0,y0,x1,y1=92,455,888,1260
    d.rounded_rectangle((x0,y0,x1,y1),radius=24,fill="#12634F",outline="#9BDECA",width=3)
    d.line((x0,858,x1,858),fill="#8DC8B5",width=3)
    d.ellipse((425,793,555,923),outline="#8DC8B5",width=3)
    for row,pos in enumerate(POSITIONS):
        group=[byid[p["id"]] for p in lineup["starting_xi"] if byid[p["id"]]["position"]==pos]
        for col,p in enumerate(group):
            cx=x0+(x1-x0)*(col+.5)/len(group)
            y=465+row*195
            width=min(152,(x1-x0)/len(group)-6)
            photo(im,assets,p["id"],(int(cx-54),y,108,100))
            tag=" (C)" if p["id"]==lineup["captain_id"] else " (VC)" if p["id"]==lineup["vice_captain_id"] else ""
            fit_name(d,cx,y+100,p["name"]+tag,width)
            fit(d,(cx,y+157),f"{points(p,gw):.1f} xPts",23,width,GOLD,"mt")
    ids={p["id"] for p in lineup["starting_xi"]}
    bench=[p for p in plan["players"] if p["id"] not in ids]
    fit(d,(104,1290),"BENCH",25,750,MINT)
    for i,p in enumerate(bench):
        cx=190+i*196
        fit_name(d,cx,1330,p["name"],182)
        fit(d,(cx,1392),p["club"],22,182,MUTED,"mt")
    fit(d,(104,1460),f"Expected points incl. captain: {lineup['captain_adjusted_xpts']:.1f}",34,780,GOLD)
    return im

def captain(plan,lineup,byid,assets=None):
    gw=lineup["gameweek"]
    c=byid[lineup["captain_id"]]; v=byid[lineup["vice_captain_id"]]
    im,d=base("Captaincy plan","One gameweek • no cropped panels",plan["chip"],gw)
    photo(im,assets,c["id"],(140,470,360,430))
    fit(d,(520,520),"CAPTAIN",31,350,MINT)
    fit(d,(520,580),c["name"],52,350)
    fit(d,(520,690),f"{points(c,gw):.1f}",90,350,GOLD)
    fit(d,(520,802),"Projected points",26,350,MUTED)
    d.rounded_rectangle((98,970,882,1140),radius=22,fill="#1C344B")
    fit(d,(126,996),"VICE CAPTAIN",24,720,MINT)
    fit(d,(126,1040),v["name"],44,720)
    d.rounded_rectangle((98,1190,882,1465),radius=22,fill="#1C344B")
    fit(d,(126,1220),"TEAM ESTIMATE • CAPTAIN INCLUDED",27,720,MUTED)
    fit(d,(126,1290),f"{lineup['captain_adjusted_xpts']:.1f}",110,720,GOLD)
    return im

def render(plan, out, assets=None):
    byid=validate(plan)
    out.mkdir(parents=True,exist_ok=True)
    manifest=[]
    for x in plan["lineups"]:
        gw=x["gameweek"]; c=byid[x["captain_id"]]; v=byid[x["vice_captain_id"]]
        for kind, image, narration in (
            ("xi",pitch(plan,x,byid,assets),f"Gameweek {gw}. Here is the suggested starting eleven in a {x['formation'].replace('-', ', ')} formation. Review the bench and the latest team news before the deadline."),
            ("captain",captain(plan,x,byid,assets),f"For Gameweek {gw}, {c['name']} is the suggested captain. {v['name']} is vice captain. The team is projected to earn {x['captain_adjusted_xpts']:.1f} points, including the captain. This is an estimate, not a guaranteed return."),
        ):
            file=f"gw{gw}-{kind}.png"
            image.save(out/file)
            manifest.append({"file":file,"kind":kind,"gameweek":gw,"narration":narration,"voice":VOICE,"rate":VOICE_RATE})
    (out/"scenes.json").write_text(json.dumps({"model":plan["model"],"scenes":manifest},indent=2),encoding="utf-8")
    return manifest

def scene_seconds(words, speech_seconds):
    """Let the scene breathe; never shorten or accelerate its narration."""
    if words<=0 or not math.isfinite(speech_seconds) or speech_seconds<=0:
        raise ValueError("Missing measured narration")
    return max(speech_seconds+SCENE_PAUSE, words*60/MAX_EFFECTIVE_WPM)

def make_preview(out, scenes, target):
    """Render audio-paced native scenes to a local MP4; never publish."""
    import asyncio
    import subprocess
    import edge_tts
    work=out/"preview_work"
    work.mkdir(exist_ok=True)
    common=["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y"]
    clips=[]; timing=[]
    for index,scene in enumerate(scenes):
        audio=work/f"{index:02}.mp3"
        asyncio.run(edge_tts.Communicate(scene["narration"],VOICE,rate=VOICE_RATE).save(str(audio)))
        duration=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration",
            "-of","default=noprint_wrappers=1:nokey=1",str(audio)]))
        words=len(scene["narration"].split())
        seconds=scene_seconds(words,duration)
        pause=seconds-duration
        timing.append({"scene":index,"voice":VOICE,"rate":VOICE_RATE,"words":words,
                       "audio_seconds":duration,"pause_seconds":pause,"scene_seconds":seconds})
        clip=work/f"{index:02}.mp4"
        subprocess.run(common+["-loop","1","-framerate","30","-i",str(out/scene["file"]),"-i",str(audio),
            "-vf","setsar=1,format=yuv420p","-af",f"apad=pad_dur={pause:.6f}","-t",str(seconds),"-c:v","libx264",
            "-preset","fast","-crf","19","-c:a","aac","-ar","48000","-ac","2","-movflags","+faststart",
            str(clip)],check=True,timeout=180)
        clips.append(clip)
    (out/"narration-timing.json").write_text(json.dumps({"voice":VOICE,"rate":VOICE_RATE,"scenes":timing,"total_seconds":sum(t["scene_seconds"] for t in timing)},indent=2))
    listing=work/"concat.txt"
    listing.write_text("\n".join("file '"+c.name+"'" for c in clips)+"\n")
    subprocess.run(common+["-f","concat","-safe","1","-i",str(listing),"-c","copy","-movflags","+faststart",
        str(target)],check=True,timeout=180)
    probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(target)]))
    video=next(s for s in probe["streams"] if s["codec_type"]=="video")
    if (video["width"],video["height"],video["codec_name"])!=(W,H,"h264") or not any(s["codec_type"]=="audio" for s in probe["streams"]):
        raise ValueError("Preview failed portrait export checks")

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("plan",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--photos",type=Path,required=True)
    p.add_argument("--preview",action="store_true")
    a=p.parse_args()
    scenes=render(json.loads(a.plan.read_text()),a.out,a.photos)
    if a.preview:
        make_preview(a.out,scenes,a.out/"wc-fh-preview.mp4")
