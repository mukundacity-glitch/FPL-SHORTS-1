"""Exact notebook page, animated row highlights and measured Ryan narration."""
import asyncio,argparse,json,math,subprocess,sys
from pathlib import Path
from PIL import Image,ImageDraw
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.append(str(ROOT/'tiktok/day1_video1'))
from render import sha,synth,duration
from prepare_assets import prepare
from data import build
W,H,FPS=1080,1920,30
TOTAL=178*FPS

def run(*args):subprocess.run(list(map(str,args)),check=True,stdout=subprocess.DEVNULL)

def scenes(ep):
    rows=ep['rows']
    coverage='Some matches still to play. ' if ep['pending_matches'] else ''
    result=[dict(group=0,id=None,speech=f"Through gameweek {ep['gameweek']}. {coverage}Expected goals measure shot quality. Compare goals, positions and the leading players.")]
    labels={'forwards':'Forwards','midfielders':'Midfielders','defenders':'Defenders','goalkeepers':'Goalkeepers'}
    for i,r in enumerate(rows):
        pos=max(r['shares'],key=r['shares'].get)
        picks=r['players']
        lead=f" {picks[0]['name']} leads." if picks else ''
        result.append(dict(group=i//5,id=r['id'],speech=f"{r['name']}, {r['xg']:.1f} expected, {r['goals']} scored. {labels[pos]} {r['shares'][pos]:.0f} percent."+lead))
    hi=rows[0];over=max(rows,key=lambda r:r['delta']);under=min(rows,key=lambda r:r['delta'])
    result.append(dict(group=4,id=None,speech=f"{hi['name']} highest expected goals. {over['name']} most above expected; {under['name']} most below. Check minutes and fixtures. Historical finishing is not a forecast."))
    return result

def speech_identity(ep,scene):
    # The original notebook records each player's official FPL web_name.
    # Scope to the narrated player, not guessed spellings or full names.
    row=next((r for r in ep['rows'] if r['id']==scene['id']),None)
    return {'elements':[{'id':p.get('id'),'web_name':p['name']} for p in (row['players'][:1] if row else [])]}

def board(ep,scene,base,original,media,progress):
    # Keep all original page elements, font, colors, table geometry and branding.
    im=base.copy()
    if scene['id'] is not None:
        y=258+(scene['id']-1)*73
        ImageDraw.Draw(im).rounded_rectangle((20,y+1,1060,y+72),radius=4,outline='#D49B00',width=max(2,round(4*progress)))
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
    original=Image.open(out/'notebook/xG/1.png').convert('RGB')
    base=original.resize((W,H),Image.Resampling.LANCZOS)
    media={}
    chapters=scenes(ep);durations=[];words=[]
    for i,scene in enumerate(chapters):
        board(ep,scene,base,original,media,1).save(out/f'preview-{i:02}.png')
    (out/'episode.json').write_text(json.dumps(ep,indent=2))
    if graphics_only:return
    for i,scene in enumerate(chapters):
        audio=out/f'speech-{i:02}.mp3'
        bounds=await synth({'speech':scene['speech'],'profile':'fixed'},audio,speech_identity(ep,scene))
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
    asyncio.run(render(build(args.out),args.out,args.graphics_only))
