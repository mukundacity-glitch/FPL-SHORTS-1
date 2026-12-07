"""Native portrait FDR board, measured narration, individually animated player cards."""
import argparse, asyncio, hashlib, json, math, subprocess, sys
from pathlib import Path
from PIL import Image, ImageDraw
from build import build, ROOT
from source_style import metric_band, metric_text, PALETTE
from render import assets, download_image, duration, font, paste, sha, synth, template, text, VOICE
from prepare_assets import prepare

W,H,FPS=1080,1920,30
WHITE='#f3f8ff'; CYAN='#60eaff'; GOLD='#ffda65'; INK='#081522'
X=30; TEAM_W=174; CELL=85; ROW=105; Y=360
BOARD_END=X+TEAM_W+8*CELL+100
TOTAL=180*FPS
# Exact WC-FH fixture_heatmap profile (production notebook Cell 14).
WC_FH_RYAN_PROFILE={'rate':'+16%','pitch':'+4Hz','volume':'+0%'}
RYAN_TEMPO=1.1
CARD_X,CARD_Y,CARD_W,CARD_H=335,665,410,650
PLAYER_BOARD_END=480
MAX_NARRATION_WPM=210

def box(d,rect,fill,outline=None,width=1,radius=5):
    d.rounded_rectangle(rect,radius=radius,fill=fill,outline=outline,width=width)

def label(d,x,y,s,size=24,maxw=150,color=WHITE,anchor='mt'):
    s=str(s)
    while size>12 and d.textlength(s,font=font(size))>maxw:size-=1
    if d.textlength(s,font=font(size))>maxw:raise ValueError('Text overflow: '+s)
    d.text((x,y),s,font=font(size),fill=color,anchor=anchor)

def crest_assets(ep,folder):
    folder.mkdir(parents=True,exist_ok=True)
    results={}
    for t in ep['teams']:
        dest=folder/f"club-{t['code']}.png"
        url=f"https://resources.premierleague.com/premierleague/badges/100/t{t['code']}.png"
        download_image(url,dest)
        results[t['id']]=str(dest)
    return results

def page_for(ep,scene):
    if 'team' in scene:
        return next(i//10 for i,t in enumerate(ep['teams']) if t['id']==scene['team'])
    return scene['page']

def metric(d,x,y,w,h,kind,value,show=None):
    band=metric_band(kind,value);bg=PALETTE[band]
    ink='white' if band=='red' else '#07111b'
    box(d,(x,y,x+w-2,y+h-2),bg,radius=4)
    label(d,x+w/2,y+2,show or metric_text(kind,value),16 if h<=25 else 22,w-6,ink)

def board(ep,scene,base,crests):
    im=base.copy();d=ImageDraw.Draw(im);page=page_for(ep,scene)
    active=scene.get('team')
    label(d,500,190,'FIXTURE DIFFICULTY',49,900)
    spotlight='player' in scene
    subtitle=f"GW{ep['weeks'][0]}–{ep['weeks'][-1]}   •   "+('PLAYER SPOTLIGHT' if spotlight else f'CLUBS {page*10+1:02}–{page*10+10:02}')
    label(d,500,249,subtitle,30,900,CYAN)
    box(d,(X,300,BOARD_END,PLAYER_BOARD_END if spotlight else 1430),'#102338','#355470',2,9)
    label(d,X+8,319,'RANK / CLUB',20,TEAM_W-10,WHITE,'lt')
    for i,gw in enumerate(ep['weeks']):label(d,X+TEAM_W+i*CELL+CELL/2,319,f'GW{gw}',22,CELL-5,CYAN if i==0 else WHITE)
    label(d,BOARD_END-50,319,'AVG FDR',20,94)
    for k,t in enumerate(ep['teams'][page*10:page*10+10]):
        selected=t['id']==active
        if spotlight and not selected:continue
        y=Y if spotlight else Y+k*ROW
        box(d,(X+2,y,BOARD_END-2,y+ROW-4),'#213f58' if selected else '#152d44',CYAN if selected else '#101f32',3 if selected else 1)
        label(d,X+8,y+11,f'{page*10+k+1:02}',20,34,CYAN,'lt')
        paste(im,crests[t['id']],(X+37,y+6,50,45))
        label(d,X+91,y+15,t['short'],25,74,WHITE,'lt')
        # Show club name as two lines where possible, without replacing the official crest.
        words=t['name'].split();line1='';lines=[]
        for word in words:
            candidate=(line1+' '+word).strip()
            if line1 and d.textlength(candidate,font=font(20))>TEAM_W-12:lines.append(line1);line1=word
            else:line1=candidate
        if line1:lines.append(line1)
        for j,line in enumerate(lines[:2]):label(d,X+7,y+54+j*23,line,19,TEAM_W-12,WHITE,'lt')
        for i,g in enumerate(t['games']):
            x=X+TEAM_W+i*CELL;games=g['rows']
            if not games:
                box(d,(x,y+4,x+CELL-2,y+ROW-7),'#26374b')
                label(d,x+CELL/2,y+42,g['empty'],20,CELL-5,'#b8cbe0');continue
            for j,r in enumerate(games):
                yy=y+4+j*48;hh=48 if len(games)==2 else 96
                c=PALETTE[metric_band('fdr',r['overall_fdr'])]
                ink=WHITE if metric_band('fdr',r['overall_fdr'])=='red' else INK
                box(d,(x,yy,x+CELL-2,yy+hh-2),c)
                label(d,x+CELL/2,yy+1,f"{r['opponent']}[{r['venue']}]" + (' '+metric_text('fdr',r['overall_fdr']) if len(games)==2 else ''),17 if len(games)==2 else 20,CELL-5,ink)
                if len(games)==1:label(d,x+CELL/2,yy+29,metric_text('fdr',r['overall_fdr']),23,CELL-5,ink)
                if len(games)==1:
                    metric(d,x,yy+58,CELL//2,36,'goals',r['projected_goals'])
                    metric(d,x+CELL//2,yy+58,CELL-CELL//2,36,'cs',r['cs_probability'])
                else:
                    metric(d,x,yy+21,CELL//2,25,'goals',r['projected_goals'])
                    metric(d,x+CELL//2,yy+21,CELL-CELL//2,25,'cs',r['cs_probability'])
        metric(d,BOARD_END-98,y+4,96,96,'fdr',t['fdr'])
        if selected:
            d.rectangle((X,y,BOARD_END,y+ROW-4),outline=GOLD,width=4)
    label(d,510,1450,'FDR  •  PROJECTED GOALS  •  CLEAN SHEET %',23,920,CYAN)
    label(d,510,1487,'GREEN easier   /   CYAN medium   /   GREY hard   /   RED hardest',20,920)
    if active is not None:
        t=next(t for t in ep['teams'] if t['id']==active)
        box(d,(X,1520,BOARD_END,1718),'#08192d',GOLD,2,14)
        label(d,50,1536,t['name'].upper(),32,900,WHITE,'lt')
        if scene.get('next'):
            for i,r in enumerate(t['games'][0]['rows']):
                label(d,50,1585+i*53,f"{r['opponent']} [{r['venue']}]   FDR {metric_text('fdr',r['overall_fdr'])}   Goals {metric_text('goals',r['projected_goals'])}   CS {metric_text('cs',r['cs_probability'])}",28,900,WHITE,'lt')
        else:
            label(d,50,1590,f"AVG FDR {metric_text('fdr',t['fdr'])}    TOTAL GOALS {metric_text('goals',t['goals'])}    AVG CS {metric_text('cs',t['cs'])}",27,900,CYAN,'lt')
    else:
        label(d,510,1555,'Premier League forecasts only • Cup fixtures not rated',24,920)
        label(d,510,1600,'BLANK = no fixture  /  TBC = unresolved',23,920)
        label(d,510,1640,'Double fixtures shown separately; selected club metrics below',22,920)
    return im

def card(ep,p,media):
    # Independent transparent layer; the FDR board underneath is not cropped or resized.
    im=Image.new('RGBA',(CARD_W,CARD_H),(0,0,0,0));d=ImageDraw.Draw(im)
    box(d,(2,2,407,647),'#081f39',CYAN,4,20)
    a=media[str(p['id'])]
    paste(im,a['photo'],(48,22,314,266));paste(im,a['crest'],(20,24,70,70))
    label(d,205,296,p['name'],40,380)
    label(d,205,350,f"{p['position']}  •  £{p['price']:.1f}m",30,380,CYAN)
    label(d,205,402,f"GW{ep['gameweek']} EXPECTED POINTS",22,380)
    label(d,205,435,f"{p['next_xpts']:.2f}",68,380,GOLD)
    label(d,205,524,f"{p['next_xmins']:.0f} expected minutes",28,380)
    label(d,205,570,f"Owned {p['ownership']:.1f}%",27,380)
    return im

def run(*args):
    subprocess.run([str(x) for x in args],check=True,stdout=subprocess.DEVNULL)

def allocate(durations):
    # Keep each measured, pitch-preserved segment intact in the original 180s timeline.
    frames=[max(90,math.ceil((s+.6)*FPS)) for s in durations]
    if sum(frames)>TOTAL:raise ValueError(f'Narration exceeds 180 seconds: {sum(frames)/FPS:.2f}; shorten the script')
    surplus=TOTAL-sum(frames)
    for i in range(len(frames)):frames[i]+=surplus//len(frames)+(i<surplus%len(frames))
    return frames

async def synth_fdr(scene,audio,bootstrap):
    """Use the actual WC-FH fixture profile, then speed only the spoken track."""
    original=VOICE['fixed']
    raw=audio.with_name(audio.stem+'-ryan-original.mp3')
    try:
        VOICE['fixed']=dict(WC_FH_RYAN_PROFILE)
        words=await synth({'speech':scene['speech'],'profile':'fixed'},raw,bootstrap)
    finally:
        VOICE['fixed']=original
    try:
        run('ffmpeg','-nostdin','-y','-v','error','-i',raw,'-af',f'atempo={RYAN_TEMPO}', '-c:a','libmp3lame','-q:a','2',audio)
    finally:
        raw.unlink(missing_ok=True)
    return [(start/RYAN_TEMPO,length/RYAN_TEMPO,word) for start,length,word in words]

def pace_pause(audio,words):
    """Add a measured breathing pause at a word boundary; retain exact 1.1x speech tempo."""
    sec=duration(audio)
    extra=max(0,len(words)*60/MAX_NARRATION_WPM-sec)
    if extra<=0:return words,sec,0.0
    extra+=.12  # encoder duration rounding margin
    if len(words)<2:
        split=sec
        index=len(words)
    else:
        gaps=[(max(0,words[i][0]-(words[i-1][0]+words[i-1][1])),i) for i in range(1,len(words))]
        safe=[(gap,i) for gap,i in gaps if gap>=.025]
        if safe:
            _,index=max(safe,key=lambda q:(-abs(q[1]-len(words)/2),q[0]))
            split=min(sec,max(0,(words[index][0]+words[index-1][0]+words[index-1][1])/2))
        else:
            split=sec
            index=len(words)
    padded=audio.with_name(audio.stem+'-paced.mp3')
    if index==len(words):
        run('ffmpeg','-nostdin','-y','-v','error','-i',audio,'-af',f'apad=pad_dur={extra:.6f}','-c:a','libmp3lame','-q:a','2',padded)
    else:
        filt=(f'[0:a]asplit=2[a][b];[a]atrim=end={split:.6f},asetpts=PTS-STARTPTS,apad=pad_dur={extra:.6f}[pre];'
              f'[b]atrim=start={split:.6f},asetpts=PTS-STARTPTS[post];[pre][post]concat=n=2:v=0:a=1[out]')
        run('ffmpeg','-nostdin','-y','-v','error','-i',audio,'-filter_complex',filt,'-map','[out]','-c:a','libmp3lame','-q:a','2',padded)
    padded.replace(audio)
    return [(start+(extra if i>=index else 0),length,word) for i,(start,length,word) in enumerate(words)],duration(audio),extra

async def render(ep,out,graphics_only=False):
    out.mkdir(parents=True,exist_ok=True)
    music,_=prepare()
    base,original=template('FIXTURE FDR',ROOT.parent/'day1_video1/assets/master.png')
    media=assets(ep,out/'media');crests=crest_assets(ep,out/'media')
    for i,s in enumerate(ep['scenes']):
        board(ep,s,base,crests).save(out/f'board-{i:02}.png')
        if 'player' in s:card(ep,ep['players'][str(s['player'])],media).save(out/f'card-{i:02}.png')
    (out/'episode.json').write_text(json.dumps(ep,indent=2))
    if graphics_only:return
    # Only this renderer uses WC-FH fixture narration plus the requested tempo.
    # The shared profile and all other reports remain unchanged on disk.
    if VOICE['voice']!='en-GB-RyanNeural':raise ValueError('WC-FH Ryan voice required')
    durations=[];narration=[]
    for i,s in enumerate(ep['scenes']):
        audio=out/f'speech-{i:02}.mp3'
        words=await synth_fdr(s,audio,ep['bootstrap_names'])
        words,sec,pause=pace_pause(audio,words)
        if len(words)/sec*60>MAX_NARRATION_WPM:raise ValueError('Narration pace too fast after breathing pause')
        narration.append({'speech':s['speech'],'words':words,'audio_seconds':sec,'breathing_pause_seconds':pause})
        durations.append(sec)
    frames=allocate(durations)
    clips=[];cursor=0
    for i,(s,n) in enumerate(zip(ep['scenes'],frames)):
        clip=out/f'clip-{i:02}.mp4';seconds=n/FPS
        # In/out transitions of 0.25s, then hold during spoken player analysis.
        common=['ffmpeg','-nostdin','-y','-v','error','-loop','1','-framerate',FPS,'-i',out/f'board-{i:02}.png']
        if 'player' in s:
            common+=['-loop','1','-framerate',FPS,'-i',out/f'card-{i:02}.png','-i',out/f'speech-{i:02}.mp3']
            # Independent card lane: no fixture row, legend, detail or footer can be covered.
            x=f"if(lt(t,0.25),{W}-({W}-{CARD_X})*t/0.25,if(gt(t,{seconds-.25:.6f}),{CARD_X}+({W}-{CARD_X})*(t-{seconds-.25:.6f})/0.25,{CARD_X}))"
            common+=['-filter_complex',f"[0:v][1:v]overlay=x='{x}':y={CARD_Y}:shortest=1,format=yuv420p[v];[2:a]adelay=250:all=1,apad[a]",'-map','[v]','-map','[a]']
        else:
            common+=['-i',out/f'speech-{i:02}.mp3','-map','0:v','-map','1:a','-vf','format=yuv420p','-af','apad']
        run(*common,'-frames:v',n,'-t',f'{seconds:.9f}','-c:v','libx264','-preset','veryfast','-crf','19','-threads','2','-c:a','aac','-ar','48000','-ac','2',clip)
        narration[i].update(start=cursor/FPS,end=(cursor+n)/FPS,team=s.get('team'),player=s.get('player'))
        cursor+=n;clips.append(clip)
    listing=out/'concat.txt';listing.write_text(''.join(f"file '{p.resolve()}'\n" for p in clips))
    final=out/'FPL_VORTEX_Saturday_FDR.mp4'
    run('ffmpeg','-nostdin','-y','-v','error','-f','concat','-safe','0','-i',listing,'-stream_loop','-1','-i',music,'-filter_complex','[0:a]loudnorm=I=-16:TP=-1.5:LRA=9[v];[1:a]volume=0.08[m];[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]','-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-t','180','-movflags','+faststart',final)
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-show_format','-of','json',str(final)]))
    v=next(x for x in probe['streams'] if x['codec_type']=='video')
    if (v['width'],v['height'],int(v['nb_read_frames']))!=(W,H,TOTAL) or abs(float(probe['format']['duration'])-180)>.1 or not any(x['codec_type']=='audio' for x in probe['streams']):
        raise ValueError('Final portrait audio/video duration mismatch')
    audit={'source_sha256':ep['source_sha256'],'model':ep['source_model'],'timeline':narration,'voice':VOICE['voice'],'voice_profile':WC_FH_RYAN_PROFILE,'voice_tempo':RYAN_TEMPO,'video_sha256':sha(final),'media':media,'music_sha256':sha(music),'frames':TOTAL,'seconds':180,'publish_enabled':False}
    (out/'audit.json').write_text(json.dumps(audit,indent=2))
    print(final)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('report',type=Path)
    parser.add_argument('--out',type=Path,default=ROOT/'output')
    parser.add_argument('--graphics-only',action='store_true')
    args=parser.parse_args()
    asyncio.run(render(build(args.report),args.out,args.graphics_only))
