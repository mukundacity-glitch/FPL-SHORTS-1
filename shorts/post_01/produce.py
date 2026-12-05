"""Fresh animated post 1, retaining the exact approved FPL-SHORTS-1 template."""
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
SECONDS=19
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
    accent='#83e69b' if p["verdict"]=="TARGET" else GOLD
    d.rounded_rectangle((3,3,896,1456),radius=28,fill='#0a1b30',outline=accent,width=4)
    text(d,(450,22),f"{p['verdict']} #{p['rank']}  •  {p['club'].upper()}",42,accent,850,'mt')
    text(d,(450,85),f"GW{gw} FIXTURE GUIDE  •  1/51",27,MUTED,850,'mt')
    paste(im,media["photo"]["path"],(35,120,405,330))
    paste(im,media["crest"]["path"],(735,122,105,105))
    text(d,(850,255),f"{p['fdr']:.2f}",82,accent,375,'rt')
    text(d,(850,365),'AVERAGE FDR',26,MUTED,375,'rt')
    text(d,(450,455),p["name"],60,WHITE,830,'mt')
    text(d,(450,531),f"{p['position']}  •  £{p['price']:.1f}m  •  {p['ownership']:.1f}% owned",28,CYAN,850,'mt')
    metrics=[("FPL form",p["form"],10,".1f"),("Season points",p["points"],200,".0f"),
             ("Season xG",p["xg"],20,".2f"),("Season xA",p["xa"],20,".2f")]
    for i,(label,value,scale,fmt) in enumerate(metrics):
        x=30+(i%2)*425;y=590+(i//2)*120
        d.rounded_rectangle((x,y,x+410,y+112),radius=12,fill='#192f47')
        text(d,(x+15,y+7),label,23,MUTED,370)
        text(d,(x+390,y+35),format(value,fmt),32,WHITE,370,'rt')
        d.rounded_rectangle((x+15,y+77,x+395,y+87),radius=5,fill='#344a60')
        width=int(380*max(0,min(value/scale,1))*progress)
        if width:d.rounded_rectangle((x+15,y+77,x+15+width,y+87),radius=5,fill=CYAN)
        text(d,(x+390,y+90),f"0–{scale}",17,MUTED,370,'rt')
    text(d,(450,842),f"{p['home']} HOME / {p['matches']} FIXTURES",27,WHITE,850,'mt')
    text(d,(450,887),"NEXT SIX GAMEWEEKS • OFFICIAL FDR",27,CYAN,850,'mt')
    fixtures=p["fixtures"]
    if len(fixtures)>16:raise ValueError("Original fixtures cannot fit safely")
    colors={0:'#728398',1:'#83e69b',2:'#7ed7a1',3:'#b6c8dc',4:'#edaa75',5:'#e97883'}
    for i,q in enumerate(fixtures):
        x=28+(i%4)*211;y=930+(i//4)*78
        label=f"GW{q['gw']} {q['opponent']} {q['venue']}".strip()
        d.rounded_rectangle((x,y,x+203,y+69),radius=10,fill=colors[q["fdr"]])
        text(d,(x+101,y+7),label,23,'#07121b',195,'mt')
        text(d,(x+101,y+36),f"FDR {q['fdr']}" if q['fdr'] else "BLANK",21,'#07121b',195,'mt')
    if progress>=.75:
        d.rounded_rectangle((245,1254,655,1322),radius=20,fill=accent)
        text(d,(450,1265),p["verdict"],40,'#07121b',380,'mt')
    text(d,(450,1334),p["reason"],25,WHITE,850,'mt')
    text(d,(450,1375),"Season totals may include live provisional updates.",20,MUTED,850,'mt')
    text(d,(450,1408),"Fixture ranking is not a guaranteed player return.",20,MUTED,850,'mt')
    return im

def render(ep,out):
    out.mkdir(parents=True,exist_ok=True)
    music,_=prepare()
    base,original=template('FIXTURE GUIDE',ROOT/'tiktok/day1_video1/assets/master.png')
    base.save(out/'base.png')
    clips=[];timeline=[];receipts={}
    # 6 * 19 seconds = 114 seconds. Readable caption for every player,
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
    final=out/"FPL_VORTEX_Post01.mp4"
    run("ffmpeg","-nostdin","-y","-v","error","-f","concat","-safe","0","-i",listing,
        "-stream_loop","-1","-i",music,"-map","0:v","-map","1:a","-c:v","copy","-af","volume=0.18,afade=t=out:st=112:d=2",
        "-c:a","aac","-ar","48000","-t",COUNT*SECONDS,"-movflags","+faststart",final)
    probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(final)]))
    v=next(s for s in probe["streams"] if s["codec_type"]=="video");seconds=float(probe["format"]["duration"])
    if (v["width"],v["height"],v["codec_name"],v["r_frame_rate"])!=(W,H,"h264","30/1") or not 113.9<=seconds<=120 or not any(s["codec_type"]=="audio" for s in probe["streams"]):raise ValueError("Final video contract failed")
    (out/"episode.json").write_text(json.dumps(ep,indent=2))
    (out/"audit.json").write_text(json.dumps({"source_sha256":ep["source_sha256"],"video_sha256":sha(final),"music_sha256":sha(music),"seconds":seconds,"timeline":timeline,"media":receipts,"captioned":True},indent=2))
    print(f"Verified {len(timeline)} complete cards, {seconds:.2f} seconds, 1080x1920")
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--out",type=Path,default=HERE/"output");a=ap.parse_args()
    render(build(),a.out)
