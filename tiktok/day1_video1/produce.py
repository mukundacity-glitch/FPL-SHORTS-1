"""Refresh -> verified episode -> mandatory media -> exact Ryan -> portrait render."""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

from prepare_assets import prepare
from render import ROOT, validate, assets, render
from social_copy import create_social_copy


def main():
    music,_=prepare()
    subprocess.run([sys.executable,str(ROOT/'player_episode.py')],check=True)
    directory=ROOT/'data/episode'
    episode=json.loads((directory/'episode.json').read_text())
    validate(episode,(directory/'source.txt').read_text())
    media=assets(episode,ROOT/'assets/media')
    out=ROOT/'output'/f"review-gw{episode['gameweek']}-outlook-gw{episode['next_gameweek']}"
    asyncio.run(render(episode,media,out,music,ROOT/'assets/master.png'))
    (out/'episode.json').write_text(json.dumps(episode,ensure_ascii=False,indent=2))
    (out/'narration.txt').write_text('\n\n'.join(s['speech'] for s in episode['slides']))
    (out/'social.json').write_text(json.dumps(create_social_copy(episode),ensure_ascii=False,indent=2))
    print(f'VIDEO_OUTPUT={out/"day1_video1.mp4"}')


if __name__=='__main__':
    main()
