"""Read-only CI rehearsal: real public tables, true renderer; local synthetic audio, always rejected by stage."""
import argparse
import asyncio
import json
import os
import subprocess
from datetime import timedelta
from pathlib import Path
from catalog import REPORTS
from data import build
from produce import render
from tts_narration import prepare_tts
from publish import package, timestamp

async def local_speech(scene,path):
    # Local, intelligible reference speech times the script without contacting TTS.
    # Neither stage nor the regular renderer selects this speaker.
    spoken=prepare_tts(scene['speech'])
    if not spoken['validation_passed']:raise ValueError(spoken['unresolved_tokens'])
    text=path.with_suffix('.txt');text.write_text(spoken['tts_cleaned_narration'],encoding='utf-8')
    proc=await asyncio.create_subprocess_exec('ffmpeg','-nostdin','-loglevel','error','-y',
        '-f','lavfi','-i',f'flite=textfile={text}:voice=slt','-c:a','libmp3lame',str(path))
    if await proc.wait():raise RuntimeError("Local fixture speech failed")
    return [(0,0.1,"QA")]

def verify(name,out,ep=None):
    os.environ['REPORT']=name
    ep=ep or build(name,out)
    asyncio.run(render(ep,out,local_speech))
    now=timestamp(ep['source_as_of'])+timedelta(seconds=1)
    package(out,now+timedelta(hours=1),now,offline_qa=True)
    try:package(out,now+timedelta(hours=1),now)
    except ValueError as error:
        if str(error)!="Not a production Ryan package":raise
    else:raise AssertionError("Offline audio escaped the production gate")
    result=json.loads((out/'audit.json').read_text())
    print(f"Verified offline: {name}: {result['seconds']:.2f}s; {len(result['timeline'])} sections; no publication.")

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--report',choices=REPORTS,required=True);p.add_argument('--out',type=Path,required=True);args=p.parse_args()
    verify(args.report,args.out.resolve())
