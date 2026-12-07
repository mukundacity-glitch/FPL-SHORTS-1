"""Build exactly one fresh, validated report. A failure cannot reuse old media."""
import hashlib
import json
import math
import sys
from pathlib import Path
from datetime import datetime
from PIL import Image
import analytics as a
from catalog import REPORTS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.append(str(ROOT/'tiktok/day1_video1'))
from refresh_data import refresh

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def seal(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()

def validate(name, meta, layout):
    _, _, kind, _ = REPORTS[name]
    if meta.get('report') != kind or not meta.get('fixture_count') or not meta.get('gameweek'):
        raise ValueError("No current complete reporting period")
    if (layout.get('width'), layout.get('height')) != (2160,3840):
        raise ValueError("Wrong report page dimensions")
    if kind=="CHIP_STRATEGY":
        if layout['rows']!=4 or set(meta['cards'])!=set(a.CHIPS) or not meta['weeks']:
            raise ValueError("Incomplete chip outlook")
        return
    table=layout['rows']
    # The original renderer nests club_crests in its rows object, not at the top.
    if table['club_crests']!=20 or len({r['team'] for r in table['data']})!=20:
        raise ValueError("Missing clubs or badges")
    if kind=='OPPONENT_EXPLOIT':
        if not .8<=meta['coverage']<=1 or not meta['targets'] or not meta['target_gw']:
            raise ValueError("Insufficient verified shot history")
        return
    if len(table['data'])!=20 or meta['team_count']!=20: raise ValueError("Invalid club count")
    if kind=='GAME_STATE':
        if meta['verified_fixture_count']!=meta['fixture_count'] or not all(abs(sum(r[k] for k in ('winning','drawing','losing'))-100)<1e-5 for r in table['data']):
            raise ValueError("Score-verified timelines incomplete")
    else:
        key,target=('xg_total','total_xg') if kind=='xG' else ('actions','total_actions')
        if not math.isclose(sum(r['metrics'][key] for r in table['data']),meta[target],abs_tol=1e-6):
            raise ValueError("Club totals do not reconcile")
        if kind=='xG' and (not meta['source_cutoff_verified'] or sum(r['metrics']['goals'] for r in table['data'])!=meta['total_goals']):
            raise ValueError("Official goals do not reconcile")

def partial_round(after, events, fixtures, as_of):
    locked={r['id'] for r in events if r['id']>after and r.get('deadline_time')
            and datetime.fromisoformat(r['deadline_time'].replace('Z','+00:00'))<=as_of}
    for gw in sorted(locked):
        games=[f for f in fixtures if f.get('event')==gw and f.get('kickoff_time')]
        if games:
            ended=[a.fixture_has_ended(f) for f in games]
            if any(ended) and not all(ended):return gw
    return None

def build(name, out):
    root=Path(out).resolve()/'tables';root.mkdir(parents=True,exist_ok=True)
    kind=REPORTS[name][2]
    snap=refresh(root/'_assets'/'official.json')
    a._RUN_BOOT, a._RUN_FIXTURES, a.REPORT_ROOT=snap['bootstrap'],snap['fixtures'],root
    try:
        a.load_fonts(root/'_assets'/'fonts')
        if set(a.FONTS)!=set(a.FONT_FILES): raise ValueError("Required original fonts unavailable")
        a.EO=None if kind=='GAME_STATE' else a.sample_eo(snap['bootstrap'],root)
        funcs={'xG':lambda:a.generate_xg_bundle(a.parse()),'DEFCON':a.defcon_main,'GAME_STATE':a.game_state_main,
               'CHIP_STRATEGY':a.chip_main,'OPPONENT_EXPLOIT':a.exploit_main}
        if not funcs[kind]():raise ValueError(f"{kind}: upstream report unavailable; no post created")
        base=root/kind
        meta=json.loads((base/'1.metadata.json').read_text())
        layout=json.loads((base/'1.layout.json').read_text())
        validate(name,meta,layout)
        with Image.open(base/'1.png') as pic:
            if pic.size!=(2160,3840):raise ValueError("Wrong report image")
            pic.verify()
        ep=dict(report=name,meta=meta,rows=layout['rows'],caption=(base/'1.txt').read_text().strip(),
                source_as_of=snap['retrieved_at'],source_receipts=snap['receipts'],
                image_sha256=digest(base/'1.png'),layout_sha256=digest(base/'1.layout.json'))
        if kind in ('xG','DEFCON','GAME_STATE'):
            ep['partial_gameweek']=partial_round(meta['gameweek'],snap['bootstrap']['events'],snap['fixtures'],
                                                  datetime.fromisoformat(snap['retrieved_at'].replace('Z','+00:00')))
        if kind=='CHIP_STRATEGY':
            ep['club_names']={t['short_name']:t['name'] for t in snap['bootstrap']['teams']}
        ep['source_sha256']=seal(ep)
        return ep
    finally:
        a._RUN_BOOT=a._RUN_FIXTURES=a.REPORT_ROOT=a.EO=None
