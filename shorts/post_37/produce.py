"""Fresh animated post 37, retaining the exact approved FPL-SHORTS-1 template."""
import argparse, hashlib, json, subprocess, sys
from pathlib import Path
from PIL import Image, ImageDraw

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'tiktok/day1_video1'))
from render import template, text, paste, download_image, sha
from prepare_assets import prepare
from data import build, COUNT

W,H,FPS=1080,1920,30
SECONDS=22
FRAMES=SECONDS*FPS
WHITE='#f7f8ff';MUTED='#c7d8ec';GOLD='#ffda65';CYAN='#5ce4ff'
def run(*args): subprocess.run(list(map(str,args)),check=True,stdout=subprocess.DEVNULL)
def official_asset(urls,path):
    for url in urls:
        try:
            download_image(url,path)
            return {"path":str(path),"url":url,"sha256":sha(path)}
        except Exception: continue
    raise ValueError("Official photo or crest unavailable: "+path.name)

def media_for(p,folder):
    folder.mkdir(parents=True,exist_ok=True)
    code=p["code"];team=p["team_code"]
    return {"photo":official_asset([f"https://resources.premierleague.com/premierleague25/photos/players/{size}/{code}.png" for size in ("500x500","250x250")],folder/f"photo-{code}.png"),
            "crest":official_asset([f"https://resources.premierleague.com/premierleague/badges/{size}/t{team}.png" for size in (100,70)],folder/f"crest-{team}.png")}

def card(p,gw,media,progress=1.0):
    im=Image.new("RGBA",(900,1460));d=ImageDraw.Draw(im)
    d.rounded_rectangle((3,3,896,1456),radius=28,fill='#0a1b30',outline=CYAN,width=4)
    text(d,(450,22),f"#{p['rank']} MOST BOUGHT  •  GW{gw}",40,CYAN,850,'mt')
    text(d,(450,85),f"{p['transfers']:,} transfers in this event",28,MUTED,850,'mt')
    paste(im,media["photo"]["path"],(35,125,440,365))
    paste(im,media["crest"]["path"],(730,140,105,105))
    text(d,(850,266),f"£{p['price']:.1f}m",68,GOLD,370,'rt')
    text(d,(850,357),f"{p['ownership']:.1f}% owned",31,MUTED,370,'rt')
    text(d,(450,505),p["name"],62,WHITE,830,'mt')
    text(d,(450,580),f"{p['team']}  •  {p['position']}",31,CYAN,830,'mt')
    # Explicit scales: same across every featured player, no misleading cross-unit comparison.
    metrics=[("FPL form",p["form"],10,".1f"),("Season points",p["points"],200,".0f"),
             ("Season xG",p["xg"],20,".2f"),("Season xA",p["xa"],20,".2f")]
    for i,(label,value,scale,fmt) in enumerate(metrics):
        x=30+(i%2)*425;y=650+(i//2)*165
        d.rounded_rectangle((x,y,x+410,y+146),radius=12,fill='#192f47')
        text(d,(x+16,y+9),label,26,MUTED,375)
        text(d,(x+390,y+45),format(value,fmt),43,WHITE,370,'rt')
        d.rounded_rectangle((x+16,y+102,x+394,y+117),radius=7,fill='#344a60')
        width=int(378*max(0,min(value/scale,1))*progress)
        if width>0:d.rounded_rectangle((x+16,y+102,x+16+width,y+117),radius=6,fill=CYAN)
        text(d,(x+390,y+122),f"scale 0–{scale}",20,MUTED,375,'rt')
    text(d,(450,994),f"NEXT GW{gw} ONLY",32,CYAN,850,'mt')
    fixtures=p["fixtures"]
    if len(fixtures)>3: raise ValueError("Fixture count exceeds card")
    if not fixtures:text(d,(450,1050),"No confirmed fixture",30,WHITE,830,'mt')
    for i,f in enumerate(fixtures):
        text(d,(450,1040+i*49),f"{f['opponent']} ({f['venue']})   FDR {f['fdr'] if f['fdr'] is not None else 'N/A'}",33,WHITE,840,'mt')
    color='#83e69b' if p["verdict"]=="BUY" else GOLD
    # Verdict appears after the animated stats, alongside the permanent explanation.
    if progress>=.75:
        d.rounded_rectangle((240,1205,660,1290),radius=24,fill=color)
        text(d,(450,1220),p["verdict"],51,'#07121b',390,'mt')
    text(d,(450,1311),p["reason"],29,WHITE,835,'mt')
    text(d,(450,1380),"Season totals may include live provisional updates",20,MUTED,850,'mt')
    text(d,(450,1413),"Editorial verdict • not guaranteed points",20,MUTED,850,'mt')
    return im

def render(ep,out):
    out.mkdir(parents=True,exist_ok=True)
    music,_=prepare()
    base,original=template('MOST BOUGHT',ROOT/'tiktok/day1_video1/assets/master.png')
    base.save(out/'base.png')
    clips=[];timeline=[];receipts={}
    # 5 * 22 seconds = 110 seconds. Readable caption for every player,
    # with fresh generated card, eased bar build and animated verdict reveal.
    for i,p in enumerate(ep["players"]):
        m=media_for(p,out/'media');receipts[str(p["id"])]=m
        folder=out/f"frames-{i:02}";folder.mkdir(exist_ok=True)
        # 30 distinct animated frames plus the final held image. No video crop.
        for frame in range(31):
            progress=1-(1-frame/30)**2
            layer=card(p,ep["gameweek"],m,progress)
            slide=min(1,frame/9)
            pos=round(40+1040*(1-slide)**2)
            im=base.copy();im.paste(layer,(pos,225),layer)
            for box in [(0,0,400,170),(804,0,W,170),(0,1780,W,H)]:
                if im.crop(box).tobytes()!=original.crop(box).tobytes():raise ValueError("Protected branding altered")
            im.save(folder/f"{frame:03}.png")
        clip=out/f"clip-{i:02}.mp4"
        run("ffmpeg","-nostdin","-y","-v","error","-framerate",FPS,"-i",folder/"%03d.png",
            "-vf",f"tpad=stop_mode=clone:stop_duration={SECONDS},format=yuv420p","-frames:v",FRAMES,
            "-c:v","libx264","-preset","veryfast","-crf","19","-threads","2",clip)
        clips.append(clip);timeline.append({"id":p["id"],"start":i*SECONDS,"end":(i+1)*SECONDS,"caption":p["reason"],"verdict":p["verdict"]})
    listing=out/"concat.txt";listing.write_text("".join(f"file '{p.resolve()}'\n" for p in clips))
    final=out/"FPL_VORTEX_Post37.mp4"
    run("ffmpeg","-nostdin","-y","-v","error","-f","concat","-safe","0","-i",listing,
        "-stream_loop","-1","-i",music,"-map","0:v","-map","1:a","-c:v","copy","-af","volume=0.18,afade=t=out:st=108:d=2",
        "-c:a","aac","-ar","48000","-t",COUNT*SECONDS,"-movflags","+faststart",final)
    probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(final)]))
    v=next(s for s in probe["streams"] if s["codec_type"]=="video");seconds=float(probe["format"]["duration"])
    if (v["width"],v["height"],v["codec_name"],v["r_frame_rate"])!=(W,H,"h264","30/1") or not 109.9<=seconds<=120 or not any(s["codec_type"]=="audio" for s in probe["streams"]):raise ValueError("Final video contract failed")
    (out/"episode.json").write_text(json.dumps(ep,indent=2))
    (out/"audit.json").write_text(json.dumps({"source_sha256":ep["source_sha256"],"video_sha256":sha(final),"music_sha256":sha(music),"seconds":seconds,"timeline":timeline,"media":receipts,"captioned":True},indent=2))
    print(f"Verified {len(timeline)} complete cards, {seconds:.2f} seconds, 1080x1920")
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--out",type=Path,default=HERE/"output");a=ap.parse_args()
    render(build(),a.out)
