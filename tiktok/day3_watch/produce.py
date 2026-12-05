"""New native animated portrait cards. No Telegram graphics, crops, or master video."""
import argparse,asyncio,json,math,subprocess,sys
from pathlib import Path
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'day1_video1'))
from build import build
from render import assets, duration, font, paste, sha, synth, template, text, VOICE
from prepare_assets import prepare
W,H,FPS=1080,1920,30
GOLD='#ffda65';CYAN='#5ce4ff';WHITE='#f7f8ff';MUTED='#c7d8ec'
COLORS={2:'#5ce4ff',3:'#c4ff63',4:'#ffbf69'}
MAX=180*FPS
def run(*args):subprocess.run(list(map(str,args)),check=True,stdout=subprocess.DEVNULL)
def allocate(durations):
    frames=[max(120,math.ceil((s+.8)*FPS)) for s in durations]
    if sum(frames)>MAX:raise ValueError('Natural narration exceeds 180 seconds; do not accelerate')
    return frames
def card(ep,scene,media):
    p=ep['players'][scene['id']];m=media[scene['id']];accent=COLORS[p['position']]
    im=Image.new('RGBA',(900,1460),(0,0,0,0));d=ImageDraw.Draw(im)
    d.rounded_rectangle((3,3,896,1456),radius=32,fill='#0a1b30',outline=accent,width=4)
    text(d,(450,25),scene['group'],46,accent,850,'mt')
    text(d,(450,90),f"GW{ep['gameweek']}  •  RANK {scene['rank']}  •  NEXT DEADLINE",25,MUTED,850,'mt')
    paste(im,m['photo'],(40,130,470,390));paste(im,m['crest'],(730,145,105,105))
    text(d,(850,280),f"{p['form']:g}",100,GOLD,345,'rt')
    text(d,(850,400),'FPL FORM',27,MUTED,320,'rt')
    text(d,(450,533),p['name'],65,WHITE,830,'mt')
    text(d,(450,620),f"{p['team']}  •  £{p['price']:.1f}m  •  {p['ownership']:.1f}% owned",31,accent,840,'mt')
    stats=list(p['stats'].items())
    for i,(name,value) in enumerate(stats):
        x=30+(i%2)*425;y=690+(i//2)*105
        d.rounded_rectangle((x,y,x+410,y+94),radius=12,fill='#192f47')
        text(d,(x+20,y+10),name,24,MUTED,370)
        text(d,(x+390,y+45),str(value),35,WHITE,370,'rt')
    text(d,(450,1130),f"NEXT GW{ep['gameweek']} FIXTURE",33,accent,830,'mt')
    opponents=p['fixtures'][0]['opponents']
    if len(opponents)>3:raise ValueError("Cannot fit fixture evidence")
    for i,opp in enumerate(opponents):
        a=m['fixtures'][0]['opponents'][i];y=1190+i*72
        paste(im,a['crest'],(100,y,60,60))
        text(d,(180,y+12),f"{opp['name']} ({opp['venue']})",31,WHITE,450)
        text(d,(820,y+12),f"FDR {opp['fdr']}",31,GOLD,180,'rt')
    text(d,(450,1410),'LAST 3 COMPLETED MATCHES  •  RANKING NOT xPTS',21,MUTED,850,'mt')
    return im

async def render(ep,out,graphics_only=False):
    out.mkdir(parents=True,exist_ok=True)
    music,_=prepare()
    base,original=template('POSITION WATCH',ROOT.parent/'day1_video1/assets/master.png')
    base.save(out/'base.png')
    media=assets(ep,out/'media')
    for i,s in enumerate(ep['scenes']):
        layer=card(ep,s,media);layer.save(out/f'card-{i:02}.png')
        preview=base.copy();preview.paste(layer,(40,225),layer)
        for b in [(0,0,400,170),(804,0,W,170),(0,1780,W,H)]:
            if preview.crop(b).tobytes()!=original.crop(b).tobytes():raise ValueError("Locked branding altered")
        preview.save(out/f'preview-{i:02}.png')
    (out/'episode.json').write_text(json.dumps(ep,indent=2))
    if graphics_only:return
    VOICE['fixed']={**VOICE['fixed'],'rate':'-5%'}
    timeline=[];durations=[]
    for i,s in enumerate(ep['scenes']):
        audio=out/f'speech-{i:02}.mp3'
        words=await synth({'speech':s['speech'],'profile':'fixed'},audio,ep['bootstrap_names'])
        sec=duration(audio)
        if len(words)/sec*60>175:raise ValueError("Speech too fast")
        timeline.append({'id':s['id'],'speech':s['speech'],'words':words,'seconds':sec});durations.append(sec)
    frames=allocate(durations);clips=[];cursor=0
    for i,n in enumerate(frames):
        seconds=n/FPS;clip=out/f'clip-{i:02}.mp4'
        # Slide-in from right, hold, slide out, without moving any branding.
        x=f"if(lt(t,0.3),1080-1040*t/0.3,if(gt(t,{seconds-.3:.6f}),40+1040*(t-{seconds-.3:.6f})/0.3,40))"
        run('ffmpeg','-nostdin','-y','-v','error','-loop','1','-framerate',FPS,'-i',out/'base.png','-loop','1','-framerate',FPS,'-i',out/f'card-{i:02}.png','-i',out/f'speech-{i:02}.mp3','-filter_complex',f"[0:v][1:v]overlay=x='{x}':y=225,format=yuv420p[v];[2:a]adelay=300:all=1,apad[a]",'-map','[v]','-map','[a]','-frames:v',n,'-t',f'{seconds:.9f}','-c:v','libx264','-preset','veryfast','-crf','19','-threads','2','-c:a','aac','-ar','48000','-ac','2',clip)
        timeline[i].update(start=cursor/FPS,end=(cursor+n)/FPS);cursor+=n;clips.append(clip)
    listing=out/'concat.txt';listing.write_text(''.join(f"file '{p.resolve()}'\n" for p in clips))
    final=out/'FPL_VORTEX_Sunday_Watch.mp4'
    run('ffmpeg','-nostdin','-y','-v','error','-f','concat','-safe','0','-i',listing,'-stream_loop','-1','-i',music,'-filter_complex','[0:a]loudnorm=I=-16:TP=-1.5:LRA=9[v];[1:a]volume=0.08[m];[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]','-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-t',f'{cursor/FPS:.9f}','-movflags','+faststart',final)
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(final)]))
    v=next(x for x in probe['streams'] if x['codec_type']=='video')
    sec=float(probe['format']['duration'])
    if (v['width'],v['height'],v['codec_name'])!=(W,H,'h264') or not 0<sec<=180 or not any(x['codec_type']=='audio' for x in probe['streams']):raise ValueError('Portrait delivery contract')
    (out/'audit.json').write_text(json.dumps({'source_sha256':ep['source_sha256'],'music_sha256':sha(music),'video_sha256':sha(final),'seconds':sec,'frames':cursor,'timeline':timeline,'media':media,'publish_enabled':False},indent=2))
    print(final)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,default=ROOT/'output');p.add_argument('--graphics-only',action='store_true');a=p.parse_args()
    asyncio.run(render(build(),a.out,a.graphics_only))
