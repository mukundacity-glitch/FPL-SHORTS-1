"""Restore the same saved instrumental and render the original reusable backdrop."""
import hashlib
import json
from pathlib import Path
import requests
from visuals import create_background

ROOT=Path(__file__).resolve().parent


def prepare():
    contract=json.loads((ROOT/'sources/production_assets.json').read_text())
    music=ROOT/'assets/Background_music.mp3'
    if not music.is_file() or hashlib.sha256(music.read_bytes()).hexdigest()!=contract['music']['sha256']:
        response=requests.get(contract['music']['url'],timeout=(10,60))
        response.raise_for_status()
        if hashlib.sha256(response.content).hexdigest()!=contract['music']['sha256']:
            raise ValueError('Saved instrumental bytes changed; no music substitute')
        music.parent.mkdir(parents=True,exist_ok=True)
        music.write_bytes(response.content)
    background=ROOT/'assets/studio_background.png'
    if not background.is_file():create_background(background)
    if hashlib.sha256(background.read_bytes()).hexdigest()!=contract['background']['sha256']:
        raise ValueError('Reusable background changed')
    return music,background


if __name__=='__main__':
    music,background=prepare()
    print(f'Saved instrumental and reusable backdrop verified: {music.name}, {background.name}')
