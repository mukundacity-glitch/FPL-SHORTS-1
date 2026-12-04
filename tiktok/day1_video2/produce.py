import asyncio,json
from pathlib import Path
import build
from render_reports import render
from prepare_assets import prepare
if __name__=='__main__':
    prepare();build.main();out=Path(__file__).resolve().parent/'output'
    print(asyncio.run(render(json.loads((out/'episode.json').read_text()),out)))
