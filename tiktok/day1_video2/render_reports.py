"""Native 4K, exactly three chapters with five synchronized hero-card highlights each."""
import asyncio,hashlib,json,subprocess,sys
from pathlib import Path
from PIL import Image
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'day1_video1'))
from render import assets,synth,duration,template,sha
from player_cards import Painter,metrics,display
from prepare_assets import prepare
CREAM='#F4EFE4';INK='#111827';MUTED='#526071';COLORS={'defcon':'#27AE60','xg':'#3B82F6','state':'#49B675'}
LOCKED=[(0,0,400,170),(804,0,1080,170),(0,1780,1080,1920)]

def image(episode,chapter,active,media,base,original,hero=True):
    im=base.resize((2160,3840),Image.Resampling.LANCZOS).convert('RGB');p=Painter(im);c=COLORS[chapter['kind']]
    p.box((0,182,1080,1778),CREAM,radius=0);p.text((48,215),chapter['title'],42,INK,984)
    status='FINAL' if episode['review_confirmed'] else 'PROVISIONAL'
    p.text((48,275),f"GW1–{episode['gameweek']} {status}  →  GW{episode['next_gameweek']}",29,MUTED,985)
    p.text((48,324),chapter['cards'][0]['label'],24,c,985)
    for i,card in enumerate(chapter['cards']):
        y=370+i*78;v=episode['players'][str(card['id'])];a=media[str(card['id'])];on=i==active
        p.box((42,y-8,1038,y+62),'#0B1B3A' if on else '#EAE5DA',c if on else None,radius=12)
        p.text((59,y+5),f'{i+1:02}',30,c,55);p.photo(a['photo'],(111,y-4,63,65));p.photo(a['crest'],(187,y+5,44,44))
        p.text((248,y+8),v['name'],33,'#FFFFFF' if on else INK,510)
        suffix='%' if chapter['kind']=='state' else ''
        value=f"{card['metric']:.1f}" if chapter['kind']!='defcon' else str(round(card['metric']))
        p.text((1015,y+3),value+suffix,39,c,220,'rt')
    card=chapter['cards'][active];v=episode['players'][str(card['id'])];a=media[str(card['id'])]
    if hero:
        p.box((42,794,1038,1635),'#0B1B3A',c,radius=24)
        p.text((66,815),'PLAYER SPOTLIGHT',23,c,600);p.text((1012,815),f'{active+1}/5',26,'#FFFFFF',100,'rt')
        p.photo(a['photo'],(56,863,324,310));p.photo(a['crest'],(382,863,65,65))
        p.text((465,875),v['name'],47,'#FFFFFF',540);p.text((383,947),f"{v['position']}  ·  £{v['price']:.1f}m",37,c,620)
        p.text((383,1007),f"Owned {v['ownership']:.1f}%  ·  EO {v['eo']:.1f}%",29,'#FFFFFF',620)
        p.text((383,1056),v['eo_label']+f" • GW{episode['gameweek']}",23,'#BAC8D8',620)
        pairs=[('DefCon actions' if label=='DefCon' else label,value) for label,value in metrics(v,episode)]
        for j,(label,value) in enumerate(pairs):
            x=63+j%3*320;y=1181+j//3*103
            p.box((x,y,x+307,y+94),'#FFFFFF',radius=12);p.text((x+14,y+9),label,23,MUTED,278);p.text((x+14,y+39),value,39,INK,279)
    note={'defcon':'Raw actions ≠ FPL points. Check role and availability.','xg':'xG measures chances. Forecasts are not guarantees.','state':'Team time ahead ≠ win probability or player impact.'}[chapter['kind']]
    p.text((48,1661),note,26,MUTED,984)
    p.text((48,1714),f"{episode['slides'].index(chapter)+1} / 3   •   SEASON EVIDENCE → NEXT DEADLINE",24,INK,984)
    scaled=original.resize((2160,3840),Image.Resampling.LANCZOS)
    for b in LOCKED:
        box=tuple(v*2 for v in b);im.paste(scaled.crop(box),(box[0],box[1]))
        if im.crop(box).tobytes()!=scaled.crop(box).tobytes():raise ValueError('Branding mismatch')
    return im

def run(args):subprocess.run([str(v) for v in args],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)

async def render(episode,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    if len(episode['slides'])!=3 or any(len(s['cards'])!=5 for s in episode['slides']):raise ValueError('Exactly three slides and five players per slide required')
    master=ROOT.parent/'day1_video1/assets/master.png';music=ROOT.parent/'day1_video1/assets/Background_music.mp3'
    base,original=template('DAILY REPORT',master)
    if sha(music)!='b6f9077c66637ba7d35caa0f454bef4916a0f21203e9885f078f50986d7abb43':raise ValueError('Approved instrumental changed')
    media=assets(episode,ROOT/'data/media');(out/'media_receipts.json').write_text(json.dumps(media,indent=2))
    # Measure the complete narration before any video encoding.
    total_budget=0
    for ci,chapter in enumerate(episode['slides']):
        for pi,card in enumerate(chapter['cards']):
            key=f'{ci+1}_{pi+1}'; audio=out/f'{key}.mp3'; receipt=out/f'{key}.speech.json'; text=card['speech']
            if not audio.exists() or not receipt.exists() or json.loads(receipt.read_text()).get('speech')!=text:
                words=await synth({'speech':text,'profile':'fixed'},audio,episode.get('bootstrap_names'))
                receipt.write_text(json.dumps({'speech':text,'words':words}))
            total_budget+=max(3.0,duration(audio)+.12)
            print(f'Narration {key}: {duration(audio):.2f}s',flush=True)
    if total_budget>69.8:raise ValueError(f'Narration exceeds complete budget: {total_budget:.2f}s')
    rows=[];offset=0
    for ci,chapter in enumerate(episode['slides']):
        for pi,card in enumerate(chapter['cards']):
            key=f'{ci+1}_{pi+1}';audio=out/f'{key}.mp3';text=card['speech'];receipt=out/f'{key}.speech.json'
            # Word boundaries come from the exact fixed Ryan rendering, never guessed timings.
            if not audio.exists() or not receipt.exists() or json.loads(receipt.read_text()).get('speech')!=text:
                words=await synth({'speech':text,'profile':'fixed'},audio,episode.get('bootstrap_names'))
                receipt.write_text(json.dumps({'speech':text,'words':words}))
            seconds=duration(audio)+.12
            seconds=max(3.0,seconds);png=out/f'{key}.png';im=image(episode,chapter,pi,media,base,original);im.save(png)
            # A local hero overlay enters over the unchanged chapter overview; no extra slide.
            plain=image(episode,chapter,pi,media,base,original,hero=False);plain.save(out/f'{key}.base.png')
            overlay=Image.new('RGBA',im.size);overlay.paste(im.crop((84,1588,2076,3270)),(84,1588));overlay.save(out/f'{key}.hero.png')
            frames=round(seconds*30);seconds=frames/30
            clip=out/f'{key}.mp4'
            run(['ffmpeg','-y','-v','error','-loop','1','-framerate','30','-i',out/f'{key}.base.png','-loop','1','-framerate','30','-i',out/f'{key}.hero.png','-i',audio,'-filter_complex',"[0:v][1:v]overlay=x=0:y='if(lt(t,0.24),120*(1-t/0.24),0)':shortest=1,format=yuv420p[v];[2:a]apad[a]",'-map','[v]','-map','[a]','-frames:v',frames,'-t',seconds,'-c:v','libx264','-preset','veryfast','-crf','20','-threads','2','-c:a','aac','-b:a','192k',clip])
            rows.append({'chapter':ci+1,'player_id':card['id'],'start':round(offset,3),'seconds':seconds,'speech':text,'clip':clip.name,'frame':png.name});offset+=seconds
            print(f'Hero {ci+1}.{pi+1}: {seconds:.2f}s / total {offset:.2f}s',flush=True)
    if offset>70:raise ValueError('Episode exceeds 70 seconds')
    listing=out/'concat.txt';listing.write_text('\n'.join(f"file '{(out/r['clip']).resolve()}'" for r in rows))
    final=out/'FPL_VORTEX_Day1_Post2_4K.mp4'
    run(['ffmpeg','-y','-v','error','-f','concat','-safe','0','-i',listing,'-stream_loop','-1','-i',music,'-filter_complex','[0:a]loudnorm=I=-16:TP=-1.5:LRA=9[voice];[1:a]volume=0.08[music];[voice][music]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]','-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-b:a','192k','-t',offset,'-movflags','+faststart',final])
    actual=duration(final)
    if actual>70:raise ValueError('Encoded duration exceeds limit')
    receipt={'chapters':3,'highlights':15,'width':2160,'height':3840,'fps':30,'seconds':actual,'music_sha256':sha(music),'video_sha256':sha(final),'highlights_timeline':rows,'source_through':episode['gameweek'],'recommendation_for':episode['next_gameweek'],'timeline_count':episode['timeline_count']}
    (out/'verification.json').write_text(json.dumps(receipt,indent=2));return final
if __name__=='__main__':
    out=ROOT/'output';episode=json.loads((out/'episode.json').read_text());asyncio.run(render(episode,out))
