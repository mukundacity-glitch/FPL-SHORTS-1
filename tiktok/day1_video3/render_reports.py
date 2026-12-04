"""Native 4K portrait technical reports with synchronized official player spotlights."""
import asyncio,hashlib,json,math,subprocess,sys
from pathlib import Path
from PIL import Image
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'day1_video1'))
from render import assets,synth,duration,template,sha
from player_cards import Painter,display
from prepare_assets import prepare
NAVY='#0B0D2C';PANEL='#172842';CYAN='#23DEEA';GOLD='#FFD456';WHITE='#F8FAFF';MUTED='#B6CAE3'
LOCKED=[(0,0,400,170),(804,0,1080,170),(0,1780,1080,1920)]

def frame(episode,chapter,active,media,base,original):
    im=base.resize((2160,3840),Image.Resampling.LANCZOS).convert('RGB');p=Painter(im)
    p.box((0,182,1080,1778),NAVY,radius=0)
    p.text((44,210),chapter['title'],40,WHITE,990)
    status='FINAL' if episode['review_confirmed'] else 'PROVISIONAL'
    p.text((44,271),f"GW1–{episode['gameweek']} {status}  →  GW{episode['next_gameweek']}",28,GOLD,990)
    if chapter['kind'] in ('sweeper','box'):
        p.text((44,321),f"TOTALS + PER 90  •  {chapter['minimum_minutes']}+ MIN",25,CYAN,990)
        maximum=max(r['value'] for r in chapter['featured']) or 1
        for i,r in enumerate(chapter['featured']):
            y=369+i*82;on=i==active;v=episode['players'][str(r['player_id'])];a=media[str(r['player_id'])]
            p.box((38,y-8,1042,y+65),PANEL,GOLD if on else None,14)
            p.text((53,y+7),str(i+1),29,GOLD,40);p.photo(a['crest'],(97,y,53,53));p.text((170,y),r['name'],32,WHITE,460)
            p.text((170,y+36),f"{r['rate']:.2f}/90 · {r['minutes']} min",24,MUTED,480)
            p.box((660,y+23,935,y+34),'#40556D',radius=6);p.box((660,y+23,660+275*r['value']/maximum,y+34),GOLD if on else CYAN,radius=6)
            p.text((1018,y+2),str(round(r['value'])),38,GOLD if on else WHITE,100,'rt')
    else:
        # Chart coordinates are drawn at native output resolution; no chart raster upscaling.
        left,top,width,height=115,370,866,360
        xmax=max(r['x'] for r in chapter['rows'])*1.1;ymax=max(r['y'] for r in chapter['rows'])*1.1
        p.box((left,top,left+width,top+height),PANEL,'#45617C',radius=0)
        for tick in range(5):
            x=left+width*tick/4;y=top+height-height*tick/4
            p.draw.line((x*2,top*2,x*2,(top+height)*2),fill='#324762',width=2)
            p.draw.line((left*2,y*2,(left+width)*2,y*2),fill='#324762',width=2)
            p.text((x,top+height+12),f'{xmax*tick/4:.2f}',22,MUTED,140,'mt')
            p.text((left-13,y),f'{ymax*tick/4:.2f}',22,MUTED,96,'rm')
        for r in chapter['rows']:
            x=left+width*r['x']/xmax;y=top+height-height*r['y']/ymax
            p.draw.ellipse(((x-3)*2,(y-3)*2,(x+3)*2,(y+3)*2),fill='#79B3D4')
        for i,r in enumerate(chapter['featured']):
            x=left+width*r['x']/xmax;y=top+height-height*r['y']/ymax;radius=15 if i==active else 12
            p.draw.ellipse(((x-radius)*2,(y-radius)*2,(x+radius)*2,(y+radius)*2),fill=GOLD,outline=WHITE if i==active else GOLD,width=3)
            p.text((x,y),str(i+1),22,NAVY,40,'mm')
        p.text((44,319),'Y: '+chapter['axes'][1],24,GOLD,995)
        p.text((540,775),'X: '+chapter['axes'][0],24,CYAN,995,'mt')
    row=chapter['featured'][active];pid=str(row['player_id']);v=episode['players'][pid];a=media[pid]
    p.box((38,837,1042,1658),PANEL,GOLD,radius=20)
    p.text((62,853),f"PLAYER SPOTLIGHT  {active+1}/5",24,CYAN,950)
    p.photo(a['photo'],(54,905,296,270));p.photo(a['crest'],(380,915,66,66));p.text((463,922),v['name'],43,WHITE,545)
    p.text((382,994),f"{v['position']} · £{v['price']:.1f}m",32,GOLD,620)
    p.text((382,1053),f"Owned {v['ownership']:.1f}% · EO {v['eo']:.1f}%",27,WHITE,620)
    p.text((382,1106),'Observed top-50 EO sample',22,MUTED,620)
    if 'rates' in row:pairs=[(chapter['axes'][0],f"{row['rates'][0]:.2f}"),(chapter['axes'][1],f"{row['rates'][1]:.2f}")]
    else:pairs=[(chapter['unit'].upper(),str(round(row['value']))),('PER 90',f"{row['rate']:.2f}")]
    pairs += [(f"GW{episode['next_gameweek']} xPTS",display(v['next_xpts'],2)),(f"GW{episode['next_gameweek']} xMins",display(v['next_xmins'],1))]
    s=v['season_stats']
    pairs += [('Saves' if v['position_id']==1 else 'Season xG',display(s['saves'] if v['position_id']==1 else s['expected_goals'],0 if v['position_id']==1 else 2)),('Clean sheets' if v['position_id']==1 else 'Season xA',display(s['clean_sheets'] if v['position_id']==1 else s['expected_assists'],0 if v['position_id']==1 else 2))]
    for j,(label,value) in enumerate(pairs):
        x=60+j%2*486;y=1185+j//2*104
        p.box((x,y,x+466,y+94),'#0C1932',radius=10);p.text((x+14,y+9),label,23,MUTED,438);p.text((x+14,y+42),value,35,WHITE,438)
    p.text((61,1502),'NEXT FIVE FIXTURES',22,CYAN,900)
    for j,f in enumerate(a['fixtures']):
        x=61+j*193;p.box((x,1539,x+179,1641),'#0B1934',radius=9)
        label=' / '.join(o['short_name']+' '+o['venue'] for o in f['opponents']) or 'BLANK'
        p.text((x+89,1545),f"GW{f['gameweek']}",22,MUTED,173,'mt')
        if f['opponents']:p.photo(f['opponents'][0]['crest'],(x+9,1580,43,43))
        p.text((x+59,1588),label,23,WHITE,115)
    note={'sweeper':'Sweeper actions are not direct FPL points.','box':'Box touches measure involvement, not chance quality.','box_xa':'Both axis leaders + combined profiles; 350+ min.','midfield':chapter['note']}[chapter['kind']]
    p.text((43,1681),note,24,MUTED,994)
    p.text((43,1732),f"{episode['slides'].index(chapter)+1}/4 · CHECK ROLE, MINUTES & FIXTURES",24,GOLD,994)
    scaled=original.resize(im.size,Image.Resampling.LANCZOS)
    for rect in LOCKED:
        b=tuple(v*2 for v in rect);im.paste(scaled.crop(b),(b[0],b[1]))
    return im

def run(args):subprocess.run([str(v) for v in args],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
async def render(episode,out,preview=False):
    if not preview and (not episode['publish_ready'] or len(episode['slides'])!=4):raise ValueError(episode.get('blocker') or 'Four reports required')
    prepare();out=Path(out);out.mkdir(exist_ok=True);base,original=template('SCOUTING REPORT',ROOT.parent/'day1_video1/assets/master.png')
    music=ROOT.parent/'day1_video1/assets/Background_music.mp3'
    if sha(music)!='b6f9077c66637ba7d35caa0f454bef4916a0f21203e9885f078f50986d7abb43':raise ValueError('Approved instrumental changed')
    media=assets(episode,ROOT/'data/media');(out/'media_receipts.json').write_text(json.dumps(media,indent=2));timeline=[]
    for ci,c in enumerate(episode['slides']):
        audio=out/f'chapter{ci+1}.mp3';receipt=audio.with_suffix('.speech.json')
        if not audio.exists() or not receipt.exists() or json.loads(receipt.read_text()).get('speech')!=c['speech']:
            words=await synth({'speech':c['speech'],'profile':'fixed'},audio)
            receipt.write_text(json.dumps({'speech':c['speech'],'words':words}))
        seconds=duration(audio);print(f'Chapter {ci+1} narration: {seconds:.2f}s',flush=True)
        if seconds>22.35:raise ValueError(f'Chapter {ci+1} narration too long: {seconds}')
        words=json.loads(receipt.read_text())['words']
        # Name mentions determine the spotlight entrances; the leader starts on screen.
        def norm(s):
            import unicodedata
            return ''.join(ch for ch in unicodedata.normalize('NFKD',s.casefold()) if ch.isalnum())
        starts=[0.]
        for r in c['featured'][1:]:
            from tts_narration import prepare_tts
            name=norm(prepare_tts(r['name'])['tts_cleaned_narration']);matches=[]
            for wi,w in enumerate(words):
                for count in (1,2,3):
                    if norm(''.join(v[2] for v in words[wi:wi+count]))==name:matches.append(w[0])
            if not matches:raise ValueError('No synchronized name boundary for '+r['name'])
            starts.append(float(matches[-1]))
        if starts!=sorted(starts) or starts[-1]>=22.5:raise ValueError('Invalid spotlight timeline')
        c['highlight_starts']=starts
        for pi,r in enumerate(c['featured']):
            im=frame(episode,c,pi,media,base,original);png=out/f'{ci+1}_{pi+1}.png';im.save(png)
            start=round(starts[pi]*30);end=round(starts[pi+1]*30) if pi<4 else 675
            if end<=start:raise ValueError('Empty spotlight')
            clip=out/f'{ci+1}_{pi+1}.silent.mp4'
            run(['ffmpeg','-y','-v','error','-loop','1','-framerate','30','-i',png,'-frames:v',end-start,'-c:v','libx264','-preset','veryfast','-crf','20','-threads','2','-pix_fmt','yuv420p',clip])
            timeline.append({'chapter':ci+1,'player_id':r['player_id'],'start':ci*22.5+start/30,'frames':end-start,'frame':png.name})
        listing=out/f'chapter{ci+1}.txt';listing.write_text('\n'.join(f"file '{(out/f'{ci+1}_{pi+1}.silent.mp4').resolve()}'" for pi in range(5)))
        run(['ffmpeg','-y','-v','error','-f','concat','-safe','0','-i',listing,'-i',audio,'-af','apad','-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-t','22.5',out/f'chapter{ci+1}.mp4'])
    listing=out/'concat.txt';listing.write_text('\n'.join(f"file '{(out/f'chapter{ci+1}.mp4').resolve()}'" for ci in range(len(episode['slides']))))
    final=out/('PREVIEW_NOT_FOR_PUBLICATION.mp4' if preview else 'FPL_VORTEX_Day1_Post3_4K.mp4');seconds=len(episode['slides'])*22.5
    run(['ffmpeg','-y','-v','error','-f','concat','-safe','0','-i',listing,'-stream_loop','-1','-i',music,'-filter_complex','[0:a]loudnorm=I=-16:TP=-1.5:LRA=9[v];[1:a]volume=0.08[m];[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]','-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-b:a','192k','-t',seconds,'-movflags','+faststart',final])
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-show_format','-of','json',str(final)]));video=next(s for s in probe['streams'] if s['codec_type']=='video')
    if (video['width'],video['height'],video['r_frame_rate'],int(video['nb_read_frames']))!=(2160,3840,'30/1',int(seconds*30)):raise ValueError('Output contract mismatch')
    content={'gameweek':episode['gameweek'],'next_gameweek':episode['next_gameweek'],'reports':[{k:c[k] for k in ('kind','rows','minimum_minutes')} for c in episode['slides']],'players':episode['players']}
    semantic=hashlib.sha256(json.dumps(content,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
    audit={'video_sha256':sha(final),'content_sha256':semantic,'width':2160,'height':3840,'fps':30,'frames':int(seconds*30),'seconds':float(probe['format']['duration']),'reports':len(episode['slides']),'music_sha256':sha(music),'source_commit':episode['source_commit'],'core_commit':episode['core_commit'],'source_snapshot_at':episode['source_snapshot_at'],'technical_generated_at':episode['technical_generated_at'],'model_computed_at':episode['model_computed_at'],'model_retrieved_at':episode['model_retrieved_at'],'timeline':timeline,'publish_ready':not preview and episode['publish_ready']}
    from render import stamp
    subtitles=[];subtitle_index=1
    for ci,c in enumerate(episode['slides']):
        words=json.loads((out/f'chapter{ci+1}.speech.json').read_text())['words']
        for wi in range(0,len(words),5):
            group=words[wi:wi+5];start=ci*22.5+group[0][0];end=ci*22.5+group[-1][0]+group[-1][1]
            subtitles.append(f"{subtitle_index}\n{stamp(start)} --> {stamp(end)}\n"+' '.join(w[2] for w in group)+'\n');subtitle_index+=1
    (out/'captions.srt').write_text('\n'.join(subtitles));(out/'narration.txt').write_text('\n\n'.join(c['speech'] for c in episode['slides']))
    (out/'audit.json').write_text(json.dumps(audit,indent=2));(out/'episode.json').write_text(json.dumps(episode,ensure_ascii=False,indent=2));return final
if __name__=='__main__':
    out=ROOT/'output';episode=json.loads((out/'episode.json').read_text());print(asyncio.run(render(episode,out,'--preview' in sys.argv)))
