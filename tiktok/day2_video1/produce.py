"""Render a new transfer edition using the unchanged Day 1 portrait card."""
import asyncio,hashlib,json,math,subprocess,sys
from pathlib import Path
from PIL import Image
from build import build,ROOT
from prepare_assets import prepare
from render import assets,template,synth,duration,sha,stamp
from player_cards import frame,Painter
from datetime import datetime,timezone

COLORS={'buy':'#00E68A','sell':'#FF526E','hold':'#FFC857'}
LOCKED=[(0,0,400,170),(804,0,1080,170),(0,1780,1080,1920)]
FPS=30
def run(*args):subprocess.run([str(x) for x in args],check=True,stdout=subprocess.DEVNULL)
def branding(im,original):
    scaled=original.resize((2160,3840),Image.Resampling.LANCZOS)
    for b in LOCKED:
        box=tuple(v*2 for v in b);im.paste(scaled.crop(box),box[:2])
    return im

def intro_frame(base,original,kind):
    im=base.resize((2160,3840),Image.Resampling.LANCZOS).convert('RGB')
    p=Painter(im)
    p.text((540,430),'WHO TO',86,'#F5F8FF',970,'mt')
    p.text((540,750),kind.upper(),225,COLORS[kind],970,'mt')
    p.text((540,1380),'TRANSFER WATCH',54,'#F5F8FF',970,'mt')
    return branding(im,original)

def card_frame(ep,row,i,media,base,original,caption):
    scene={'title':row['kind'].upper()+' WATCH  •  '+str(i%4+1)+' / 4','cards':[{'id':row['id']}]}
    im=frame(ep,scene,i,media,base,original,caption)
    p=Painter(im)
    p.box((52,306,1028,346),'#08192D',radius=9)
    p.text((540,309),row['banner'],28,COLORS[row['kind']],944,'mt')
    # Override only Day 1's hardcoded eight-card progress label, not its layout.
    p.box((250,1657,830,1700),'#051326',radius=6)
    p.text((540,1680),f'{i+1:02} / 12  •  FPL VORTEX',22,'#b8cbe0',560,'mt')
    return branding(im,original)

async def render_episode(ep,out):
    out.mkdir(parents=True,exist_ok=True);music,_=prepare()
    base,original=template('TRANSFER WATCH',ROOT.parent/'day1_video1/assets/master.png')
    media=assets(ep,ROOT/'data/media',allow_missing_photo=True)
    # Synthesize one continuous hook so word appearance follows actual word boundaries.
    hook=out/'hook.mp3';words=await synth({'speech':'Who to buy? Who to sell? Who to hold?','profile':'intro'},hook)
    starts={}
    for start,length,word in words:
        token=word.strip('?!.,').lower()
        if token in COLORS:
            if token in starts:raise ValueError('Repeated hook marker')
            starts[token]=(start,length)
    if list(starts)!=['buy','sell','hold']:raise ValueError('Ryan hook timing not verified')
    n_hook=math.ceil((duration(hook)+.22)*FPS)
    timings=[];audio_rows=[];total=n_hook
    for i,row in enumerate(ep['slides']):
        audio=out/f'player_{i+1:02}.mp3';bounds=await synth({'speech':row['speech'],'profile':'fixed'},audio,ep['bootstrap_names'])
        frames=max(7*FPS,math.ceil((duration(audio)+.15)*FPS))
        audio_rows.append((audio,bounds,frames));total+=frames
    if total>120*FPS:raise ValueError(f'Narration cannot fit 120 seconds: {total/FPS:.2f}; no audio speedup or truncation')
    # Render the hook as alternating blank and colored words. A word begins at
    # the measured Ryan onset and disappears after its measured spoken duration.
    blank=base.resize((2160,3840),Image.Resampling.LANCZOS).convert('RGB');branding(blank,original)
    p=Painter(blank);p.text((540,520),'WHO TO...',90,'#F5F8FF',970,'mt')
    empty=out/'hook_blank.png';blank.save(empty)
    segments=[];cursor=0
    for kind,(start,length) in starts.items():
        begin=max(cursor,round(start*FPS));end=min(n_hook,max(begin+1,math.ceil((start+length+.12)*FPS)))
        if begin>cursor:segments.append((empty,begin-cursor))
        pic=out/f'hook_{kind}.png';intro_frame(base,original,kind).save(pic);segments.append((pic,end-begin))
        timings.append({'kind':kind,'first_frame':begin,'end_frame_exclusive':end,'ryan_word_start':start})
        cursor=end
    if cursor<n_hook:segments.append((empty,n_hook-cursor))
    clips=[];captions=[];offset=n_hook
    def encode(parts,audio,frames,clip,motion=False):
        listing=clip.with_suffix('.txt');listing.write_text(''.join(f"file '{p.resolve()}'\noption framerate 30\nduration {n/FPS:.9f}\n" for p,n in parts)+f"file '{parts[-1][0].resolve()}'\noption framerate 30\n")
        filt='fps=30,format=yuv420p'
        if motion:
            filt="fps=30,split=2[s][m];[m]crop=2160:3200:0:360,scale=2200:3260,crop=2160:3200:x='20+12*sin(t*0.45)':y='30+10*cos(t*0.35)'[b];[s][b]overlay=0:360:shortest=1,format=yuv420p"
        run('ffmpeg','-nostdin','-v','error','-y','-f','concat','-safe','0','-i',listing,'-i',audio,'-vf',filt,'-af','apad','-frames:v',frames,'-t',frames/FPS,'-c:v','libx264','-preset','veryfast','-crf','20','-threads','4','-c:a','aac','-ar','48000','-ac','2',clip)
    clip=out/'intro.mp4';encode(segments,hook,n_hook,clip);clips.append(clip)
    for i,(row,(audio,bounds,frames)) in enumerate(zip(ep['slides'],audio_rows)):
        groups=[bounds[j:j+4] for j in range(0,len(bounds),4)]
        parts=[];cursor=0
        for j,g in enumerate(groups):
            end=frames if j==len(groups)-1 else min(frames,max(cursor+1,round(groups[j+1][0][0]*FPS)))
            if end<=cursor:continue
            phrase=' '.join(w[2] for w in g);pic=out/f'card_{i+1:02}_{j:02}.png'
            card_frame(ep,row,i,media,base,original,phrase).save(pic);parts.append((pic,end-cursor))
            captions.append(f'{len(captions)+1}\n{stamp((offset+cursor)/FPS)} --> {stamp((offset+end)/FPS)}\n{phrase}\n');cursor=end
        if cursor!=frames:raise ValueError('Card narration/frame coverage mismatch')
        clip=out/f'player_{i+1:02}.mp4';encode(parts,audio,frames,clip,True);clips.append(clip);offset+=frames
    listing=out/'concat.txt';listing.write_text(''.join(f"file '{p.resolve()}'\n" for p in clips))
    final=out/'FPL_VORTEX_Day2_Post1_4K.mp4'
    run('ffmpeg','-nostdin','-v','error','-y','-f','concat','-safe','0','-i',listing,'-stream_loop','-1','-i',music,'-filter_complex','[0:a]loudnorm=I=-16:TP=-1.5:LRA=11[v];[1:a]volume=0.08[m];[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]','-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-b:a','192k','-t',total/FPS,'-movflags','+faststart',final)
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-show_format','-of','json',str(final)]));v=next(x for x in probe['streams'] if x['codec_type']=='video')
    seconds=float(probe['format']['duration'])
    if (v['width'],v['height'],v['r_frame_rate'],int(v['nb_read_frames']))!=(2160,3840,'30/1',total) or seconds>120 or not any(x['codec_type']=='audio' for x in probe['streams']):raise ValueError('Final video contract failed')
    social={'title':f"FPL GW{ep['next_gameweek']} Buy, Sell or Hold",'text':f"FPL VORTEX | GW{ep['next_gameweek']} transfer watch. Four most bought, four most sold and four official price target watch players. Price target progress is not probability. Check minutes, fixtures and availability; Vortex forecasts are estimates.\n\n"+'\n'.join(k.upper()+': '+', '.join(ep['players'][str(r['id'])]['name'] for r in ep['slides'] if r['kind']==k) for k in COLORS)+f"\n\n#FPL #FantasyPremierLeague #GW{ep['next_gameweek']} #FPLTransfers #FPLVortex",'content_sha256':hashlib.sha256(json.dumps({'gw':ep['next_gameweek'],'rows':ep['slides'],'players':ep['players']},sort_keys=True).encode()).hexdigest()}
    audit={'video_sha256':sha(final),'music_sha256':sha(music),'seconds':seconds,'frames':total,'intro_word_timings':timings,'groups':{k:sum(r['kind']==k for r in ep['slides']) for k in COLORS},'media_receipts':media,'publish_enabled':False}
    for name,data in [('episode',ep),('audit',audit),('social',social)]: (out/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2))
    (out/'captions.srt').write_text('\n'.join(captions));print(final,seconds)

if __name__=='__main__':
    asyncio.run(render_episode(build(),ROOT/'output'))
