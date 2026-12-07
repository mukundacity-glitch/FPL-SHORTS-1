"""Thin production adapter around the unmodified uploaded notebook."""
import hashlib,json,sys
from pathlib import Path
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.append(str(ROOT))
sys.path.append(str(ROOT/'tiktok/day1_video1'))
from shorts.unified_reports import engine
from refresh_data import refresh
from shorts.points_against.data import sha_obj
TITLE="Who Creates Each Team's xG"

def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def build(out):
    out=Path(out).resolve(); root=out/'notebook';root.mkdir(parents=True,exist_ok=True)
    # Existing production freshness gate for bootstrap and fixtures. The notebook
    # retains its own official event validation and cumulative calculations.
    snap=refresh(root/'_assets'/'official.json')
    engine._RUN_BOOT=snap['bootstrap'];engine._RUN_FIXTURES=snap['fixtures']
    try:
        engine.EO=engine.sample_eo(engine._RUN_BOOT,root)
        args=engine.parse(['--source','fpl','--out-dir',str(root),'--no-photos'])
        result=engine.generate_xg_bundle(args)
        if result is None:raise ValueError('No complete gameweek available')
        # Exact typography required; do not silently accept a fallback font.
        if set(engine.FONTS)!=set(engine.FONT_FILES):raise ValueError('Original notebook fonts unavailable')
        report=root/'xG'
        meta=json.loads((report/'1.metadata.json').read_text())
        layout=json.loads((report/'1.layout.json').read_text())
        if meta['team_count']!=20 or layout['width']!=2160 or layout['height']!=3840 or layout['club_crests']!=20 or not meta['source_cutoff_verified']:
            raise ValueError('Incomplete notebook graphics or official data')
        rows=[]
        for i,r in enumerate(layout['data'],1):
            m=r['metrics']
            rows.append(dict(id=i,rank=i,name=r['team'],xg=m['xg_total'],goals=int(m['goals']),delta=m['diff'],
                             shares=r['position_percent'],players=r['players']))
        if len(rows)!=20 or len({r['name'] for r in rows})!=20:raise ValueError('Missing clubs')
        if abs(sum(r['xg'] for r in rows)-meta['total_xg'])>1e-6 or sum(r['goals'] for r in rows)!=meta['total_goals']:
            raise ValueError('Notebook totals do not reconcile')
        pending=any(f.get('event') and f['event']>meta['gameweek'] and not engine.fixture_has_ended(f) for f in engine._RUN_FIXTURES if f.get('kickoff_time') and datetime.fromisoformat(f['kickoff_time'].replace('Z','+00:00'))<=datetime.now(timezone.utc))
        ep=dict(kind='team_xg',title=TITLE,gameweek=meta['gameweek'],source_as_of=snap['retrieved_at'],fixture_count=meta['fixture_count'],
                provisional=meta['provisional'],pending_matches=pending,rows=rows,original_metadata=meta,source_receipts=snap['receipts'],
                notebook_hashes=engine.HASHES,graphics_sha256=digest(report/'1.png'),layout_sha256=digest(report/'1.layout.json'))
        ep['source_sha256']=sha_obj(ep)
        return ep
    finally:
        engine._RUN_BOOT=None;engine._RUN_FIXTURES=None;engine.EO=None
