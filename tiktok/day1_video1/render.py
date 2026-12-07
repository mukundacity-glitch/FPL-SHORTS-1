#!/usr/bin/env python3
"""Independent FPL Vortex portrait review; render-only, never publishes."""
import argparse, asyncio, hashlib, json, subprocess, tempfile, os
from pathlib import Path
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageOps
import requests
from tts_narration import prepare_tts
ROOT=Path(__file__).resolve().parent
W,H,FPS=1080,1920,30
VOICE=json.loads((ROOT/'sources/voice_profile.json').read_text())
MASTER_SHA='b0114ade46fcff93564b371439a6e9b358e2839bcc21a348a5dde2e1ef3b0c34'
GOLD='#ffda65'; WHITE='#f7f8ff'; CYAN='#5ce4ff'; MUTED='#c7d8ec'
FONT='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'; BOLD='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
REPOS={'mukundacity-glitch/FPL-VORTEX-YOUTUBE-POST','mukudahal/FPLVORTEX','mukundacity-glitch/MY-FPL-DATA'}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def validate(a,evidence):
    if a['source_project'] not in REPOS or a['publish_enabled'] is not False:raise ValueError('Source or publishing contract')
    if a['schema_version']!=1 or len(a['slides'])!=8 or sum(s['seconds'] for s in a['slides'])!=90:raise ValueError('Eight slides and 90 seconds required')
    for s in a['slides']:
        if s['profile'] not in ('intro','fixed') or not isinstance(s['seconds'],int) or s['seconds']<=0:raise ValueError('Voice/duration contract')
        if not 1<=len(s['cards'])<=2:raise ValueError('Each slide requires one or two official player cards')
        if not s['evidence'] or any(q not in evidence for q in s['evidence']):raise ValueError('Unverified evidence quotation')
        for c in s['cards']:
            p=a['players'][str(c['id'])]
            if not all(p.get(k) for k in ('code','team_code','name','team')):raise ValueError('Unresolved identity')
    if not a.get('archived'):
        from datetime import datetime,timezone,timedelta
        captured=datetime.fromisoformat(a['source_snapshot_at'].replace('Z','+00:00'))
        if not timedelta(0)<=datetime.now(timezone.utc)-captured<=timedelta(hours=24):raise ValueError('Stale source')
        if not a.get('source_commit') or not a.get('source_run_id'):raise ValueError('Missing repo provenance')
def download_image(url,path):
    r=requests.get(url,timeout=(5,15),headers={'User-Agent':'Mozilla/5.0 FPL-VORTEX/4.0','Accept':'image/png,image/webp,image/*'})
    r.raise_for_status()
    if len(r.content)<300 or len(r.content)>12_000_000:raise ValueError('Invalid image bytes')
    with Image.open(BytesIO(r.content)) as im:
        im.load()
        if min(im.size)<60:raise ValueError('Image resolution too small')
        im.convert('RGBA').save(path)
def assets(a,directory,allow_missing_photo=False):
    directory.mkdir(parents=True,exist_ok=True);manifest={}
    for pid,p in a['players'].items():
        code=int(p['code']);team=int(p['team_code']);photo=directory/f'player_{int(pid)}_{code}_{team}.png';badge=directory/f'team_{team}.png'
        urls=[f'https://resources.premierleague.com/premierleague25/photos/players/{size}/{code}.png' for size in ('500x500','250x250')]
        crest=[f'https://raw.githubusercontent.com/mukundacity-glitch/Telegram-Bot/962a1ac7f5d4a51fea9419065582bb5c20584416/.fpl-reports/assets/crests/official/t{team}.png',f'https://resources.premierleague.com/premierleague/badges/70/t{team}.png']
        if allow_missing_photo:
            urls += [f'https://resources.premierleague.com/premierleague/photos/players/250x250/p{code}.png', f'https://resources.premierleague.com/premierleague/photos/players/110x140/p{code}.png']
        photo_available=True
        for path,candidates,kind in [(photo,urls,'photo'),(badge,crest,'crest')]:
            receipt=path.with_suffix('.json');valid=False
            if path.is_file() and receipt.is_file():
                try:
                    old=json.loads(receipt.read_text());valid=old.get('sha256')==sha(path) and old.get('url') in candidates
                    with Image.open(path) as im:im.verify()
                except Exception:valid=False
            if not valid:
                for url in candidates:
                    try:
                        download_image(url,path);receipt.write_text(json.dumps({'url':url,'sha256':sha(path)}));valid=True;break
                    except (requests.RequestException,OSError,ValueError):continue
            if not valid:
                if kind=='photo' and allow_missing_photo:
                    photo_available=False
                    print(f'Official photo unavailable for {p["name"]}; use explicitly labelled text-only portrait area.')
                    continue
                raise RuntimeError(f'Mandatory official {kind} unavailable for {p["name"]}; no substitute image.')
        manifest[pid]={'photo':str(photo) if photo_available else None,'crest':str(badge),'photo_receipt':json.loads(photo.with_suffix('.json').read_text()) if photo_available else {'status':'official_photo_unavailable','player_code':code},'crest_receipt':json.loads(badge.with_suffix('.json').read_text())}
        if p.get('fixtures'):
            fixture_rows=[]
            for fixture in p['fixtures']:
                opponents=[]
                for opponent in fixture['opponents']:
                    code=int(opponent['code']);path=directory/f'fixture_team_{code}.png';receipt=path.with_suffix('.json')
                    candidates=[f'https://resources.premierleague.com/premierleague/badges/{size}/t{code}.png' for size in (100,70)]
                    valid=False
                    if path.is_file() and receipt.is_file():
                        old=json.loads(receipt.read_text());valid=old.get('sha256')==sha(path) and old.get('url') in candidates
                    if not valid:
                        for url in candidates:
                            try:
                                download_image(url,path);receipt.write_text(json.dumps({'url':url,'sha256':sha(path)}));valid=True;break
                            except (requests.RequestException,OSError,ValueError):continue
                    if not valid:raise RuntimeError('Mandatory official fixture crest unavailable')
                    opponents.append({**opponent,'crest':str(path),'receipt':json.loads(receipt.read_text())})
                fixture_rows.append({**fixture,'opponents':opponents})
            manifest[pid]['fixtures']=fixture_rows
    return manifest
def font(n,bold=True):return ImageFont.truetype(BOLD if bold else FONT,n)
def text(d,xy,s,size=42,color=WHITE,maxw=800,anchor=None):
    s=str(s)
    while size>=20 and d.textlength(s,font=font(size))>maxw:size-=1
    if d.textlength(s,font=font(size))>maxw:raise ValueError('Text overflow: '+s)
    d.text(xy,s,font=font(size),fill=color,anchor=anchor)
def wrap(d,s,maxw,size):
    lines=[];line=''
    for w in s.split():
        v=(line+' '+w).strip()
        if line and d.textlength(v,font=font(size))>maxw:lines.append(line);line=w
        else:line=v
    if line:lines.append(line)
    return lines
def template(heading,master):
    if not master.is_file() or sha(master)!=MASTER_SHA:raise RuntimeError('Exact approved portrait master missing or changed')
    orig=Image.open(master).convert('RGB').resize((W,H),Image.Resampling.LANCZOS);im=orig.copy()
    background=ROOT/'assets/studio_background.png'
    if background.is_file():
        im=Image.open(background).convert('RGB').resize((W,H),Image.Resampling.LANCZOS)
        for box in [(0,0,W,182),(0,1780,W,H)]:im.paste(orig.crop(box),(box[0],box[1]))
    d=ImageDraw.Draw(im)
    d.rectangle((408,18,796,154),fill='#09090f');parts=heading.split(' ',1)
    for i,p in enumerate(parts):text(d,(602,40+i*55),p,45,WHITE if i==0 else GOLD,365,'mt')
    d.line((425,22,780,22),fill=GOLD,width=2);d.line((425,146,780,146),fill=GOLD,width=2)
    return im,orig
def paste(im,path,rect):
    x,y,w,h=rect
    with Image.open(path) as p:
        p=ImageOps.contain(p.convert('RGBA'),(w,h),Image.Resampling.LANCZOS)
        im.paste(p,(x+(w-p.width)//2,y+(h-p.height)//2),p)
def frame(a,s,i,media,base,original,caption):
    if a.get('visual_style')=='player-cards-4k':
        from player_cards import frame as player_frame
        return player_frame(a,s,i,media,base,original,caption)
    if a.get('visual_style')=='studio-v2':
        from visuals import premium_frame
        return premium_frame(a,s,i,media,base,original,caption)
    im=base.copy();d=ImageDraw.Draw(im)
    d.rounded_rectangle((58,228,894,1400),radius=34,fill='#07162c',outline='#397f9d',width=3)
    text(d,(94,253),f'GW{a["gameweek"]}  •  '+('ARCHIVED REVIEW' if a.get('archived') else 'REPO VERIFIED'),29,CYAN,780)
    text(d,(94,313),s['title'],59,WHITE,760)
    for k in range(len(a['slides'])):d.rounded_rectangle((96+k*94,405,175+k*94,420),radius=6,fill=GOLD if k<=i else '#2b4761')
    cards=s['cards'];single=len(cards)==1
    for j,c in enumerate(cards):
        pid=str(c['id']);p=a['players'][pid];m=media[pid];y=470 if single else 465+j*390;h=805 if single else 360
        d.rounded_rectangle((95,y,860,y+h),radius=28,fill='#101f38',outline=GOLD,width=3)
        paste(im,m['photo'],(112,y+34,330 if single else 235,450 if single else 285))
        paste(im,m['crest'],(713,y+30,105,105))
        x=465 if single else 370;maxw=350 if single else 425
        text(d,(x,y+153 if single else y+70),p['name'],47,WHITE,maxw)
        text(d,(x,y+218 if single else y+126),p['team'],30,CYAN,maxw)
        text(d,(x,y+285 if single else y+180),c['metric'],112 if single else 76,GOLD,maxw)
        for k,line in enumerate(wrap(d,c['label'],maxw,28)):text(d,(x,y+(420 if single else 264)+k*33),line,28,MUTED,maxw)
        if single and c.get('stats'):
            for k,(label,value) in enumerate(c['stats']):
                yy=y+530+k*75;text(d,(130,yy),label,34,WHITE,430);text(d,(805,yy),value,39,GOLD,150,'ra')
                d.rounded_rectangle((130,yy+49,800,yy+61),radius=6,fill='#263b58')
                d.rounded_rectangle((130,yy+49,130+int(670*value/max(1,max(v for _,v in c['stats']))),yy+61),radius=6,fill=CYAN)
    d.rounded_rectangle((58,1430,894,1648),radius=24,fill='#061020',outline='#4a7194',width=3)
    lines=wrap(d,caption,755,43)
    if len(lines)>2:raise ValueError('Caption overflow')
    for k,line in enumerate(lines):text(d,(476,1460+k*53),line,43,WHITE,760,'mt')
    text(d,(476,1592),f'{i+1:02d} / {len(a["slides"]):02d}  •  FPL VORTEX',25,MUTED,780,'mt')
    if a.get('archived'):text(d,(476,1690),'ARCHIVE PREVIEW • NOT FOR PUBLICATION',24,GOLD,820,'mt')
    for b in [(0,0,400,170),(804,0,W,170),(0,1780,W,H)]:
        if im.crop(b).tobytes()!=original.crop(b).tobytes():raise ValueError('Locked branding changed')
    return im
def run(*args):subprocess.run(list(map(str,args)),check=True,stdout=subprocess.DEVNULL)
def duration(path):return float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(path)]))
async def synth(s,path,bootstrap=None):
    import edge_tts
    import edge_tts.communicate as transport
    # Add the deployment's trusted CA without disabling certificate verification.
    if os.environ.get('SSL_CERT_FILE'):
        transport._SSL_CTX.load_verify_locations(cafile=os.environ['SSL_CERT_FILE'])
    profile=VOICE[s['profile']];report=prepare_tts(s['speech'],bootstrap)
    if not report['validation_passed']:raise ValueError(report['unresolved_tokens'])
    for attempt in range(VOICE['tts_max_attempts']):
        words=[]
        try:
            with path.open('wb') as out:
                comm=edge_tts.Communicate(report['tts_cleaned_narration'],VOICE['voice'],**profile,boundary='WordBoundary',proxy=os.environ.get('HTTPS_PROXY'),connect_timeout=10,receive_timeout=30)
                async for chunk in comm.stream():
                    if chunk['type']=='audio':out.write(chunk['data'])
                    elif chunk['type']=='WordBoundary':words.append((chunk['offset']/1e7,chunk['duration']/1e7,chunk['text']))
            if path.stat().st_size<1000 or not words:raise RuntimeError('Missing Ryan audio or timing')
            await asyncio.sleep(VOICE['tts_min_gap_seconds']);return words
        except Exception:
            path.unlink(missing_ok=True)
            if attempt==VOICE['tts_max_attempts']-1:raise RuntimeError('WC-FH Ryan unavailable; no fallback permitted') from None
            await asyncio.sleep(max(3,2**(attempt+1)))
def stamp(t):
    m=round(t*1000);return f'{m//3600000:02}:{m//60000%60:02}:{m//1000%60:02},{m%1000:03}'
async def render(a,media,out,music,master):
    out.mkdir(parents=True,exist_ok=True);base,original=template(a['heading'],master);captions=[];offset=0;clips=[]
    audio_dir=out/'narration';audio_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        t=Path(tmp)
        for i,s in enumerate(a['slides']):
            digest=hashlib.sha256(json.dumps([s['speech'],VOICE,s['profile'],a.get('bootstrap_names')],sort_keys=True).encode()).hexdigest()
            raw=audio_dir/f'{digest}.mp3';timings=raw.with_suffix('.json')
            if raw.is_file() and timings.is_file():
                cached=json.loads(timings.read_text())
                if cached['sha256']!=sha(raw):raise ValueError('Cached Ryan audio changed')
                words=cached['words']
            else:
                words=await synth(s,raw,a.get('bootstrap_names'))
                timings.write_text(json.dumps({'sha256':sha(raw),'words':words}))
            actual=duration(raw)
            if actual>s['seconds']-.1:raise RuntimeError(f'Slide {i+1} narration too long at exact Ryan profile; shorten script, never change tempo')
            if any(words[j][0]>words[j+1][0] for j in range(len(words)-1)):raise ValueError('Nonmonotonic timing')
            groups=[words[j:j+4] for j in range(0,len(words),4)];segments=[];cursor=0
            for k,g in enumerate(groups):
                end=s['seconds'] if k==len(groups)-1 else groups[k+1][0][0]
                frame_end=min(s['seconds']*FPS,max(cursor+1,round(end*FPS)));n=frame_end-cursor
                if n<=0:continue
                phrase=' '.join(v[2] for v in g);pic=t/f'{i}-{k}.png';frame(a,s,i,media,base,original,phrase).save(pic);segments.append((pic,n/FPS))
                captions.append(f'{len(captions)+1}\n{stamp(offset+cursor/FPS)} --> {stamp(offset+frame_end/FPS)}\n{phrase}\n');cursor=frame_end
            if cursor!=s['seconds']*FPS:raise RuntimeError('Frame duration mismatch')
            frame(a,s,i,media,base,original,s['caption']).save(out/f'slide_{i+1:02d}.png')
            listing=t/f'frames{i}.txt';listing.write_text(''.join(f"file '{p}'\noption framerate 30\nduration {sec:.9f}\n" for p,sec in segments)+f"file '{segments[-1][0]}'\noption framerate 30\n")
            clip=t/f'clip{i}.mp4'
            # Subtle body motion; the top logos and footer remain stationary.
            scale=2 if a.get('visual_style')=='player-cards-4k' else 1
            motion=f"fps=30,split=2[still][move];[move]crop={1080*scale}:{1600*scale}:0:{180*scale},scale={1100*scale}:{1630*scale},crop={1080*scale}:{1600*scale}:x='{10*scale}+{6*scale}*sin(t*0.45)':y='{15*scale}+{6*scale}*cos(t*0.35)'[body];[still][body]overlay=0:{180*scale}:shortest=1,format=yuv420p"
            run('ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',listing,'-i',raw,'-vf',motion if a.get('visual_style') in ('studio-v2','player-cards-4k') else 'fps=30,format=yuv420p','-af','apad','-t',s['seconds'],'-c:v','libx264','-preset','veryfast','-crf','20','-threads','4','-c:a','aac','-ar','48000','-ac','2',clip)
            clips.append(clip);offset+=s['seconds']
        listing=t/'clips.txt';listing.write_text(''.join(f"file '{x}'\n" for x in clips));joined=t/'joined.mp4'
        run('ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',listing,'-c','copy',joined)
        final=out/'day1_video1.mp4';intro=a['slides'][0]['seconds'];body=90-intro-a['slides'][-1]['seconds']
        mix=f'[1:a:0]atrim=duration={body},asetpts=PTS-STARTPTS,volume=0.08,afade=t=in:st=0:d=1,afade=t=out:st={body-1}:d=1,adelay={1000*intro}:all=1[bed];[0:a:0][bed]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11[a]'
        run('ffmpeg','-v','error','-y','-i',joined,'-stream_loop','-1','-i',music,'-filter_complex',mix,'-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-ar','48000','-t','90','-movflags','+faststart',final)
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(final)]));v=next(x for x in probe['streams'] if x['codec_type']=='video')
    expected=(2160,3840) if a.get('visual_style')=='player-cards-4k' else (W,H)
    if (v['width'],v['height'],int(v['nb_frames']),v['r_frame_rate'])!=(*expected,2700,'30/1') or abs(duration(final)-90)>=.1:raise RuntimeError('Final duration or frame contract failed')
    (out/'captions.srt').write_text('\n'.join(captions))
    (out/'audit.json').write_text(json.dumps({'source':a,'voice':VOICE,'assets':media,'music_sha256':sha(music),'video_sha256':sha(final),'audio_mastering':{'target_lufs':-16,'true_peak_ceiling_db':-1.5},'publish_enabled':False},indent=2))
def main():
    p=argparse.ArgumentParser();p.add_argument('--episode',type=Path,required=True);p.add_argument('--evidence',type=Path,required=True);p.add_argument('--master',type=Path,default=ROOT/'assets/master.png');p.add_argument('--media',type=Path,default=ROOT/'assets/media');p.add_argument('--out',type=Path,default=ROOT/'output');p.add_argument('--music',type=Path);p.add_argument('--validate-only',action='store_true');p.add_argument('--storyboard-only',action='store_true')
    x=p.parse_args();a=json.loads(x.episode.read_text());validate(a,x.evidence.read_text());print('Source, identity and duration contract passed')
    if x.validate_only:return
    base,orig=template(a['heading'],x.master);m=assets(a,x.media);x.out.mkdir(parents=True,exist_ok=True)
    if x.storyboard_only:
        for i,s in enumerate(a['slides']):frame(a,s,i,m,base,orig,s['caption']).save(x.out/f'slide_{i+1:02d}.png')
        return
    if not x.music or not x.music.is_file():raise RuntimeError('Original approved WC-FH background music required')
    asyncio.run(render(a,m,x.out,x.music,x.master))
if __name__=='__main__':main()
