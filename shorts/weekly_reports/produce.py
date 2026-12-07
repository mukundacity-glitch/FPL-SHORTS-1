"""Render only the selected report, with one measured Ryan narration per highlighted region."""
import argparse
import asyncio
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw
from catalog import REPORTS
from data import HERE, build, digest
from render import synth, duration
from prepare_assets import prepare

WIDTH, HEIGHT, FPS = 1080, 1920, 30

def chapters(ep):
    kind=REPORTS[ep['report']][2];m=ep['meta'];table=ep['rows']
    description={'xG':'Expected goals measure the quality of shots, not the number of goals scored.',
      'DEFCON':'Defensive contribution counts actions, not fantasy points. Per ninety uses outfield player minutes.',
      'GAME_STATE':'The bars show time leading, level and trailing. Every goal timeline agrees with the official score.',
      'CHIP_STRATEGY':'Which chip helps the reference squad most? Compare the projected gain against saving it.',
      'OPPONENT_EXPLOIT':'Compare attacking positions against each opponent at the relevant venue. A higher rating means a better historical matchup.'}
    intro=(f"Some matches are still to play in gameweek {ep['partial_gameweek']}. Figures are through gameweek {m['gameweek']}. "
           if ep.get('partial_gameweek') else f"Through gameweek {m['gameweek']}. ")
    scenes=[(None,intro+description[kind]+(" Results are provisional." if m.get('provisional') else ""))]
    if kind in ('xG','DEFCON','GAME_STATE'):
        for i,r in enumerate(table['data']):
            team=r['team']
            if kind=='xG':
                values=r['metrics']; p=max(r['position_percent'],key=r['position_percent'].get)
                text=f"{team}: {values['xg_total']:.1f} expected, {values['goals']:.0f} scored. {p} contribute {r['position_percent'][p]:.0f} percent."
            elif kind=='DEFCON':
                v=r['metrics'];text=f"{team}: {v['actions']:.0f} actions. {v['actions90']:.1f} per ninety outfield minutes."
            else:text=f"{team}: leading {r['winning']:.0f}, level {r['drawing']:.0f}, trailing {r['losing']:.0f} percent."
            start,step=(269,65) if kind=='GAME_STATE' else (258,73)
            scenes.append(((22,start+i*step,1057,start+(i+1)*step-2),text))
    elif kind=='CHIP_STRATEGY':
        for i,(key,label) in enumerate((('wildcard','Wildcard'),('freehit','Free Hit'),('bboost','Bench Boost'),('3xc','Triple Captain'))):
            # Chart uses the source's insertion order, not alphabetical JSON key order.
            order=list(__import__('analytics').CHIPS); j=order.index(key);x=25+j%2*520;y=239+j//2*350
            pick=m['cards'][key]['pick']
            line=(f"Gameweek {pick['gw']}, estimated gain {pick['xpts']:.1f} points." if pick else "Hold. No positive eligible gain in this window.")
            scenes.append(((x,y,x+510,y+335),label+": "+line))
        for j,r in enumerate(m['targets'][:3]):
            scenes.append(((24,1390+j*35,1055,1424+j*35),f"Gameweek {r['gw']}: {r['club']} against {ep['club_names'][r['opponent']]}. Their top three sum to {r['total']:.1f} projected points."))
    else:
        positions={'2':'defenders','3':'midfielders','4':'forwards'}
        step=min(56,1120//len(table['data']))
        for i,r in enumerate(table['data']):
            valid={str(k):v for k,v in r['ratings'].items() if v is not None}
            if r['opponent'] is None:line=f"{r['team']}: no upcoming fixture."
            elif not valid:line=f"{r['team']} against {r['opponent']}: insufficient venue history."
            else:
                top=max(valid,key=valid.get);line=f"{r['team']} versus {r['opponent']}: {positions[top]}, rated {valid[top]:.0f}."
            scenes.append(((22,280+i*step,1058,279+(i+1)*step),line))
    endnotes={'xG':'Compare these totals with upcoming fixtures and minutes. Expected goals are credited to the current club.',
        'DEFCON':'Check the three individual contributors in each row before selecting a defender.',
        'GAME_STATE':'A team that spends much of the match trailing can attack more. Game state is context, not a points projection.',
        'CHIP_STRATEGY':'The model uses a hundred million pound reference squad. Chip gains are separate scenarios, not additive.',
        'OPPONENT_EXPLOIT':'Ratings use non-penalty chances and venue history. Check playing time before making a transfer.'}
    scenes.append((None,endnotes[kind]))
    return scenes

def render_still(base, region):
    im=base.copy()
    if region:ImageDraw.Draw(im).rounded_rectangle(region,radius=4,outline='#AD7900',width=4)
    return im

def ff(*args):
    subprocess.run(['ffmpeg','-nostdin','-y','-loglevel','error',*map(str,args)],check=True)

def media_check(path):
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
    v=next(s for s in probe['streams'] if s['codec_type']=='video')
    if (v['width'],v['height'],v['codec_name'],v['r_frame_rate'])!=(WIDTH,HEIGHT,'h264','30/1') or not any(s['codec_type']=='audio' and s['codec_name']=='aac' for s in probe['streams']):
        raise ValueError('Invalid final portrait media')
    seconds=float(probe['format']['duration'])
    if not 0<seconds<=180: raise ValueError('Final report exceeds three minutes')
    return seconds

async def render(ep,out,speaker=synth):
    out=Path(out); kind=REPORTS[ep['report']][2]; chapters_=chapters(ep)
    base=Image.open(out/'tables'/kind/'1.png').convert('RGB').resize((WIDTH,HEIGHT),Image.Resampling.LANCZOS)
    music,_=prepare(); timeline=[];total=0
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work=Path(tmp); clips=[]
        for i,(region,speech) in enumerate(chapters_):
            audio=work/f'{i}.mp3';words=await speaker({'speech':speech,'profile':'fixed'},audio)
            seconds=duration(audio); length=math.ceil((seconds+0.19)*FPS)
            if not words or seconds<=0: raise ValueError('Missing narration or word boundaries')
            total+=length
            if total/FPS>179.7: raise ValueError("Narration exceeds three minutes; not uploading or speeding up")
            still=work/f'{i}.png';render_still(base,region).save(still)
            if region is not None and not (out/'preview.png').exists():render_still(base,region).save(out/'preview.png')
            clip=work/f'{i}.mp4'
            ff('-loop','1','-framerate',FPS,'-i',still,'-i',audio,'-af','apad','-t',f'{length/FPS:.9f}',
               '-pix_fmt','yuv420p','-c:v','libx264','-preset','veryfast','-tune','stillimage','-threads','2',
               '-c:a','aac','-ar','48000','-ac','2',clip)
            clips.append(clip)
            timeline.append({'speech':speech,'frames':length,'speech_seconds':seconds,'focus':region})
        listing=work/'concat.txt';listing.write_text(''.join(f"file '{p.resolve()}'\n" for p in clips))
        target=out/'report.mp4'
        ff('-f','concat','-safe','0','-i',listing,'-stream_loop','-1','-i',music,'-filter_complex',
           '[0:a]loudnorm=I=-16:TP=-1.5:LRA=9[v];[1:a]volume=0.08[m];[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]',
           '-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-t',f'{total/FPS:.9f}','-movflags','+faststart',target)
        seconds=media_check(target)
    audit=dict(report=ep['report'],narration_mode=('production-ryan' if speaker is synth else 'offline-qa'),timeline=timeline,source_sha256=ep['source_sha256'],video_sha256=digest(target),music_sha256=digest(music),seconds=seconds)
    (out/'episode.json').write_text(json.dumps(ep,allow_nan=False))
    (out/'audit.json').write_text(json.dumps(audit,allow_nan=False))
    print(f"Verified {kind}: {len(timeline)} narrated sections, {seconds:.2f}s, 1080x1920.")

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--report',choices=REPORTS,default=os.environ.get('REPORT'));p.add_argument('--out',type=Path,default=HERE/'output');p.add_argument('--graphics-only',action='store_true')
    args=p.parse_args()
    if args.report not in REPORTS:p.error("Select one scheduled report")
    ep=build(args.report,args.out)
    if args.graphics_only:
        (args.out/'episode.json').write_text(json.dumps(ep,allow_nan=False));print(f"Verified {args.report} graphics, {len(chapters(ep))} sections; no audio, upload, or post.")
    else:asyncio.run(render(ep,args.out))
