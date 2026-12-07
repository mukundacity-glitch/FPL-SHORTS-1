"""Vortex-native portrait video: animated rank boards and ten narrated club spotlights."""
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
sys.path.insert(0,str(ROOT/'tiktok/day1_video1'))
from render import template,text,paste,download_image,sha,synth,duration
from prepare_assets import prepare
from data import build,TITLE,sha_obj

W,H,FPS=1080,1920,30
TOTAL=118*FPS
WHITE='#F3F8FF';MUTED='#B5CADF';CYAN='#5CE4FF';GOLD='#FFDA65'
HIGH='#FF7189';LOW='#6DE0A2';PANEL='#10243B'
LOCKED=((0,0,400,170),(804,0,W,170),(0,1780,W,H))

def run(*args):
    subprocess.run(list(map(str,args)),check=True,stdout=subprocess.DEVNULL)

def scenes(ep):
    rows={r['id']:r for r in ep['rows']}
    result=[dict(group='top',id=None,speech=f"Elite FPL points against this season. Through gameweek {ep['gameweek']}, which clubs give opponents the most fantasy points?")]
    for group in ('top','bottom'):
        for tid in ep[group]:
            r=rows[tid]
            group_text='most' if group=='top' else 'fewest'
            speech=(f"{r['name']}, {r['points']} points against. Opponents scored {r['goals_against']} goals and kept "
                    f"{r['opp_clean_sheets']} clean sheets in {r['matches']} games.")
            result.append(dict(group=group,id=tid,speech=speech))
    result.append(dict(group='bottom',id=None,speech="Use points against per match to compare fixture exposure. Past fantasy returns are evidence, not guaranteed future points."))
    return result

def crest_assets(ep,out):
    out.mkdir(parents=True,exist_ok=True);receipts={}
    for r in ep['rows']:
        if r['id'] not in ep['top']+ep['bottom']:continue
        dest=out/f"crest-{r['code']}.png"
        for size in (100,70):
            url=f"https://resources.premierleague.com/premierleague/badges/{size}/t{r['code']}.png"
            try:
                download_image(url,dest)
                receipts[str(r['id'])]={'path':str(dest),'url':url,'sha256':sha(dest)}
                break
            except Exception:continue
        else:raise ValueError('Official club crest unavailable: '+r['name'])
    return receipts

def board(ep,scene,base,original,media,progress):
    im=base.copy();d=ImageDraw.Draw(im)
    accent=HIGH if scene['group']=='top' else LOW
    top=scene['group']=='top'
    rows={r['id']:r for r in ep['rows']}
    selected=rows.get(scene['id'])
    # Custom Vortex analysis layout; the reference screenshot is never used as artwork.
    text(d,(540,190),'ELITE FPL POINTS AGAINST',46,WHITE,980,'mt')
    text(d,(540,249),'THIS SEASON',43,GOLD,750,'mt')
    for radius in (32,22,10):d.ellipse((935-radius,250-radius,935+radius,250+radius),outline=CYAN,width=4)
    text(d,(540,306),f"GW1–{ep['gameweek']}  •  "+('PROVISIONAL' if ep['provisional'] else 'OFFICIAL MATCH TOTALS'),27,MUTED,950,'mt')
    d.rounded_rectangle((42,360,1038,1115),radius=25,fill=PANEL,outline=accent,width=3)
    text(d,(540,387),'TOP 5 • MOST POINTS ALLOWED' if top else 'BOTTOM 5 • FEWEST POINTS ALLOWED',33,accent,936,'mt')
    scale=max(r['points'] for r in ep['rows'])
    for i,tid in enumerate(ep[scene['group']]):
        r=rows[tid];y=454+126*i;active=selected is not None and selected['id']==tid
        d.rounded_rectangle((62,y,1018,y+115),radius=15,fill='#23445E' if active else '#182F47',outline=accent if active else '#2A4157',width=3 if active else 1)
        text(d,(81,y+20),f"#{r['rank']:02}",30,accent,85)
        paste(im,media[str(tid)]['path'],(170,y+13,68,68))
        text(d,(260,y+12),r['name'],38,WHITE,570)
        text(d,(995,y+11),f"{r['points']:,}",48,WHITE,170,'rt')
        text(d,(260,y+57),f"{r['per_match']:.1f} / match",24,MUTED,500)
        width=round(715*r['points']/max(1,scale)*progress)
        d.rounded_rectangle((260,y+93,975,y+104),radius=5,fill='#354C62')
        if width>0:d.rounded_rectangle((260,y+93,260+width,y+104),radius=5,fill=accent)
    d.rounded_rectangle((42,1140,1038,1690),radius=24,fill='#091B30',outline=accent,width=3)
    if selected:
        r=selected
        text(d,(540,1164),r['name'].upper(),45,accent,930,'mt')
        text(d,(540,1222),f"{r['matches']} MATCHES  •  {r['per_match']:.1f} FPL PTS / MATCH",27,MUTED,940,'mt')
        cells=[('Goals conceded',r['goals_against']),('Opponent clean sheets',r['opp_clean_sheets']),
               ('Opponent goal/assist pts',r['goal_assist_points']),('Opponent bonus points',r['bonus_points'])]
        for i,(label,value) in enumerate(cells):
            x=63+480*(i%2);y=1275+145*(i//2)
            d.rounded_rectangle((x,y,x+459,y+130),radius=12,fill='#19334C')
            text(d,(x+15,y+12),label,27,MUTED,430)
            text(d,(x+15,y+52),f"{value:,}",56,WHITE,430)
        text(d,(540,1585),f"League average: {ep['league_per_match']:.1f} points / club / match",26,CYAN,930,'mt')
        text(d,(540,1632),'Actual opposition FPL returns, not predicted points.',23,MUTED,930,'mt')
    else:
        text(d,(540,1180),'HOW TO READ THIS',40,accent,930,'mt')
        for i,line in enumerate(['Actual points scored by opposition FPL players.',
                                 'No captaincy, chips or fantasy-manager totals.',
                                 'Includes goals, assists, clean sheets and bonus.',
                                 'Use points per match when games played differ.',
                                 'Historical evidence is not a forecast.']):
            text(d,(540,1265+68*i),line,28,WHITE,930,'mt')
    text(d,(540,1734),'SOURCE: OFFICIAL FPL  •  COMPLETED LEAGUE FIXTURES',22,MUTED,1000,'mt')
    for box in LOCKED:
        if im.crop(box).tobytes()!=original.crop(box).tobytes():raise ValueError('Protected branding changed')
    return im

def allocate(durations):
    frames=[max(120,math.ceil((s+.6)*FPS)) for s in durations]
    if sum(frames)>TOTAL:raise ValueError('Narration cannot fit within two minutes')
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
    final=out/'FPL_VORTEX_Points_Against.mp4'
    run('ffmpeg','-nostdin','-y','-v','error','-f','concat','-safe','0','-i',listing,'-stream_loop','-1','-i',music,
        '-filter_complex','[0:a]loudnorm=I=-16:TP=-1.5:LRA=9[v];[1:a]volume=0.08[m];[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]',
        '-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-t',TOTAL/FPS,'-movflags','+faststart',final)
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-show_format','-of','json',str(final)]))
    v=next(s for s in probe['streams'] if s['codec_type']=='video');seconds=float(probe['format']['duration'])
    if (v['width'],v['height'],v['codec_name'],v['r_frame_rate'],int(v['nb_read_frames']))!=(W,H,'h264','30/1',TOTAL) or not 0<seconds<=120 or not any(s['codec_type']=='audio' for s in probe['streams']):
        raise ValueError('Final two-minute portrait contract failed')
    (out/'episode.json').write_text(json.dumps(ep,indent=2))
    (out/'audit.json').write_text(json.dumps({'source_sha256':ep['source_sha256'],'video_sha256':sha(final),'music_sha256':sha(music),'seconds':seconds,'frames':TOTAL,'timeline':timeline,'media':media},indent=2))
    print(f'Verified {seconds:.2f}s; all ten club spotlights and source receipts present.')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=HERE/'output');parser.add_argument('--graphics-only',action='store_true');args=parser.parse_args()
    asyncio.run(render(build(),args.out,args.graphics_only))
