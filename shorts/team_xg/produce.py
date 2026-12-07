"""Vortex-native portrait xG report: all twenty clubs in four animated boards."""
import asyncio
import argparse
import json
import math
import subprocess
import sys
from pathlib import Path
from PIL import ImageDraw

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.append(str(ROOT/'tiktok/day1_video1'))
from render import template,text,paste,download_image,sha,synth,duration
from prepare_assets import prepare
from data import build,TITLE,sha_obj

W,H,FPS=1080,1920,30
TOTAL=178*FPS
WHITE='#F3F8FF';MUTED='#B5CADF';CYAN='#5CE4FF';GOLD='#FFDA65'
HIGH='#FF7189';LOW='#6DE0A2';PANEL='#10243B'
LOCKED=((0,0,400,170),(804,0,W,170),(0,1780,W,H))

def run(*args):
    subprocess.run(list(map(str,args)),check=True,stdout=subprocess.DEVNULL)

COLORS=('#20C65C','#167AEF','#FF9A29','#9C52D9')
def scenes(ep):
    rows=ep['rows']
    high=rows[0];above=max(rows,key=lambda r:r['delta']);below=min(rows,key=lambda r:r['delta'])
    coverage="Some matches still to play. " if ep['provisional'] else ""
    result=[dict(group=0,id=None,speech=f"Through gameweek {ep['gameweek']}. {coverage}Expected goals measure shot quality. Compare actual goals, position shares and leading players.")]
    labels=('Forwards','Midfielders','Defenders','Goalkeepers')
    for i,r in enumerate(rows):
        leader=r['leader']
        if leader:
            pos=max(range(4),key=lambda j:r['parts'][j])
            speech=f"{r['name']}, {r['xg']:.1f} expected, {r['goals']} scored. {labels[pos]} {r['shares'][pos]:.0f} percent. {leader['name']} leads."
        else:
            speech=f"{r['name']}, no recorded expected goals in completed matches."
        result.append(dict(group=i//5,id=r['id'],speech=speech))
    result.append(dict(group=4,id=None,speech=f"{high['name']} lead on shot quality. {above['name']} most above expected; {below['name']} most below. Check minutes and upcoming fixtures before transfers. Past finishing is not a forecast."))
    return result

def crest_assets(ep,out):
    out.mkdir(parents=True,exist_ok=True);receipts={}
    for r in ep['rows']:
        dest=out/f"crest-{r['code']}.png"
        for size in (100,70):
            url=f"https://resources.premierleague.com/premierleague/badges/{size}/t{r['code']}.png"
            try:
                download_image(url,dest)
                receipts[str(r['id'])]={'path':str(dest),'url':url,'sha256':sha(dest)}
                break
            except Exception:continue
        else:raise ValueError('Official crest unavailable: '+r['name'])
    return receipts

def board(ep,scene,base,original,media,progress):
    im=base.copy();d=ImageDraw.Draw(im);center=480
    text(d,(center,194),'TEAM xG BY POSITION',52,WHITE,812,'mt')
    text(d,(center,265),f"GW1–{ep['gameweek']}  •  "+('PROVISIONAL' if ep['provisional'] else 'COMPLETED FIXTURES'),30,GOLD,810,'mt')
    text(d,(center,320),'SHOT xG  •  GOALS  •  GOALS MINUS xG',29,MUTED,810,'mt')
    if scene['group']<4:
        rows=ep['rows'][scene['group']*5:scene['group']*5+5]
        for i,r in enumerate(rows):
            y=382+219*i
            active=scene['id']==r['id']
            d.rounded_rectangle((52,y,904,y+207),radius=17,fill='#23445E' if active else PANEL,outline=GOLD if active else CYAN,width=4 if active else 2)
            if active:d.polygon(((57,y+76),(57,y+96),(69,y+86)),fill=GOLD)
            paste(im,media[str(r['id'])]['path'],(68,y+10,55,55))
            text(d,(134,y+10),f"#{r['rank']}  {r['name']}",33,WHITE,340)
            text(d,(885,y+10),f"{r['xg']:.1f} | {r['goals']} | {r['delta']:+.1f}",32,LOW if r['delta']>=0 else HIGH,420,'rt')
            text(d,(72,y+62),'FORWARD / MID / DEF / GK',23,MUTED,802)
            x=72;whole=sum(r['parts'])
            for n,c in zip(r['parts'],COLORS):
                w=round(800*n/max(1,whole)*progress)
                if w:d.rectangle((x,y+92,x+w-1,y+126),fill=c)
                x+=w
            text(d,(72,y+133),'   /   '.join(f'{v:.1f}%' for v in r['shares']),28,WHITE,810)
            p=r['leader']
            label=f"TOP xG: {p['name']}   {p['xg']:.1f} ({p['share']:.1f}%)" if p else 'No recorded xG'
            text(d,(72,y+169),label,29,GOLD,810)
    else:
        rows=ep['rows']
        for i,(label,r,value) in enumerate([
            ('HIGHEST xG',rows[0],f"{rows[0]['xg']:.1f}"),
            ('MOST ABOVE xG',max(rows,key=lambda r:r['delta']),None),
            ('MOST BELOW xG',min(rows,key=lambda r:r['delta']),None)]):
            y=420+i*295
            d.rounded_rectangle((52,y,904,y+255),radius=24,fill=PANEL,outline=CYAN,width=3)
            paste(im,media[str(r['id'])]['path'],(82,y+78,110,110))
            text(d,(480,y+18),label,40,GOLD,790,'mt')
            text(d,(230,y+78),r['name'],42,WHITE,640)
            text(d,(230,y+140),value or f"{r['delta']:+.1f}",60,WHITE,640)
        text(d,(center,1350),'Historical shot quality, not a forecast.',32,MUTED,810,'mt')
    text(d,(center,1510),'FWD GREEN   MID BLUE   DEF ORANGE   GK PURPLE',23,WHITE,810,'mt')
    text(d,(center,1550),f"{ep['fixture_count']} completed fixtures | Official FPL",27,MUTED,810,'mt')
    text(d,(center,1590),ep['source_as_of'][:16].replace('T',' ')+' UTC snapshot',25,MUTED,810,'mt')
    for box in LOCKED:
        if im.crop(box).tobytes()!=original.crop(box).tobytes():raise ValueError('Protected branding changed')
    return im

def allocate(durations):
    frames=[max(90,math.ceil((s+.3)*FPS)) for s in durations]
    if sum(frames)>TOTAL:raise ValueError('Narration cannot fit within three minutes')
    slack=TOTAL-sum(frames)
    for i in range(len(frames)):frames[i]+=slack//len(frames)+int(i<slack%len(frames))
    return frames

async def render(ep,out,graphics_only=False):
    out.mkdir(parents=True,exist_ok=True)
    music,_=prepare()
    base,original=template('ELITE FPL',ROOT/'tiktok/day1_video1/assets/master.png')
    media=crest_assets(ep,out/'media')
    chapters=scenes(ep);durations=[];words=[]
    for i,scene in enumerate(chapters):
        board(ep,scene,base,original,media,1).save(out/f'preview-{i:02}.png')
    (out/'episode.json').write_text(json.dumps(ep,indent=2))
    if graphics_only:return
    for i,scene in enumerate(chapters):
        audio=out/f'speech-{i:02}.mp3'
        bounds=await synth({'speech':scene['speech'],'profile':'fixed'},audio)
        durations.append(duration(audio));words.append(bounds)
    frames=allocate(durations);clips=[];timeline=[];cursor=0
    for i,(scene,n) in enumerate(zip(chapters,frames)):
        folder=out/f'frames-{i:02}';folder.mkdir(exist_ok=True)
        for j in range(16):
            board(ep,scene,base,original,media,1-(1-j/15)**2).save(folder/f'{j:03}.png')
        clip=out/f'clip-{i:02}.mp4';seconds=n/FPS
        run('ffmpeg','-nostdin','-y','-v','error','-framerate',FPS,'-i',folder/'%03d.png','-i',out/f'speech-{i:02}.mp3',
            '-vf',f'tpad=stop_mode=clone:stop_duration={seconds:.6f},format=yuv420p','-af','apad','-frames:v',n,'-t',f'{seconds:.9f}',
            '-c:v','libx264','-preset','veryfast','-crf','19','-threads','2','-c:a','aac','-ar','48000','-ac','2',clip)
        timeline.append({**scene,'start':cursor/FPS,'end':(cursor+n)/FPS,'audio_seconds':durations[i],'words':words[i]})
        cursor+=n;clips.append(clip)
    listing=out/'concat.txt'
    listing.write_text(''.join(f"file '{p.resolve()}'\n" for p in clips))
    final=out/'FPL_VORTEX_Team_xG.mp4'
    run('ffmpeg','-nostdin','-y','-v','error','-f','concat','-safe','0','-i',listing,'-stream_loop','-1','-i',music,
        '-filter_complex','[0:a]loudnorm=I=-16:TP=-1.5:LRA=9[v];[1:a]volume=0.08[m];[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]',
        '-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-t',TOTAL/FPS,'-movflags','+faststart',final)
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-show_format','-of','json',str(final)]))
    v=next(s for s in probe['streams'] if s['codec_type']=='video');seconds=float(probe['format']['duration'])
    if (v['width'],v['height'],v['codec_name'],v['r_frame_rate'],int(v['nb_read_frames']))!=(W,H,'h264','30/1',TOTAL) or not 0<seconds<=180 or not any(s['codec_type']=='audio' for s in probe['streams']):
        raise ValueError('Final three-minute portrait contract failed')
    (out/'episode.json').write_text(json.dumps(ep,indent=2))
    (out/'audit.json').write_text(json.dumps({'source_sha256':ep['source_sha256'],'video_sha256':sha(final),'music_sha256':sha(music),'seconds':seconds,'frames':TOTAL,'timeline':timeline,'media':media},indent=2))
    print(f'Verified {seconds:.2f}s; all twenty narrated club spotlights and source receipts present.')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=HERE/'output');parser.add_argument('--graphics-only',action='store_true');args=parser.parse_args()
    asyncio.run(render(build(),args.out,args.graphics_only))
