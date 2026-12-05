"""Isolated Saturday 18:00 ET posting route. Never runs the older daily slots."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime,timedelta,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'publishing'))
from native import Buffer, Instagram, NY, CHANNELS, MUSIC, digest, timestamp
from run import State, check_rights, verify_connections

def clock():
    return datetime.now(timezone.utc)

def due_for(now):
    local=now.astimezone(NY)
    if local.weekday()!=5:raise ValueError('FDR is Saturday only')
    return local.replace(hour=18,minute=0,second=0,microsecond=0)

def identity(due):
    return hashlib.sha256(('FPL-VORTEX-SATURDAY-FDR-'+due.date().isoformat()).encode()).hexdigest()

def validate_fresh(ep,due,now):
    for name in ('source_as_of','source_snapshot_at','model_computed_at','model_retrieved_at'):
        ts=timestamp(ep[name])
        if ts>now or not timedelta(0)<=due-ts<=timedelta(hours=24):
            raise ValueError('Stale or future forecast: '+name)
    if due>=timestamp(ep['deadline']):raise ValueError('Forecast deadline passed')
    if ep['weeks']!=list(range(ep['gameweek'],ep['gameweek']+8)):
        raise ValueError('Wrong forecast horizon')

def package(root,due,now):
    ep=json.loads((root/'episode.json').read_text())
    audit=json.loads((root/'audit.json').read_text())
    video=root/'FPL_VORTEX_Saturday_FDR.mp4'
    validate_fresh(ep,due,now)
    if audit['source_sha256']!=ep['source_sha256'] or audit['music_sha256']!=MUSIC or audit['video_sha256']!=digest(video):
        raise ValueError('Source or media integrity mismatch')
    if audit['seconds']!=180 or audit['frames']!=5400 or len(ep['teams'])!=20 or len(ep['players'])!=10 or len(ep['next_targets'])!=5:
        raise ValueError('FDR episode completeness failed')
    data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(video)]))
    v=next(s for s in data['streams'] if s['codec_type']=='video')
    if (v['width'],v['height'],v['codec_name'],v['r_frame_rate'])!=(1080,1920,'h264','30/1') or abs(float(data['format']['duration'])-180)>.1 or not any(s['codec_type']=='audio' for s in data['streams']):
        raise ValueError('Video format failed')
    return ep,video

def description(ep,key):
    names={t['id']:t['name'] for t in ep['teams']}
    return (f"FPL VORTEX | GW{ep['gameweek']} Fixture Difficulty Rating. Next eight gameweeks: easiest runs, three difficult runs, projected goals and clean sheet probabilities. Next-round targets: "+', '.join(names[i] for i in ep['next_targets'])+". Two players per club ranked using original Vortex projections. Model estimates, not guarantees. AI-assisted video.\nEdition: "+key[:24]+"\n#FPL #FantasyPremierLeague #FPLVortex #FDR #FPLTips")

def live_guard():
    if os.environ.get('GITHUB_REPOSITORY')!='mukundacity-glitch/FPL-SHORTS-1' or os.environ.get('GITHUB_REF')!='refs/heads/main' or os.environ.get('GITHUB_EVENT_NAME')!='schedule':
        raise ValueError('No publishing outside scheduled main workflow')
    check_rights()

def stage(root):
    live_guard()
    now=clock();due=due_for(now)
    if not timedelta(minutes=10)<due-now<=timedelta(hours=4):
        raise ValueError('Outside Saturday staging window')
    ep,video=package(root,due,now)
    verify_connections()
    b=Buffer(os.environ.get('BUFFER_API_KEY'))
    ig=Instagram(os.environ.get('META_PAGE_ACCESS_TOKEN'))
    state=State();key=identity(due);prefix=str(due.date())+'-fdr'
    caption=description(ep,key);marker='Edition: '+key[:24]
    asset=None
    def media():
        nonlocal asset
        if asset is None:asset=b.upload(video)
        return asset
    errors=[]
    for p in CHANNELS:
        try:
            existing=b.existing(p,due,key)
            if existing:
                if marker not in (existing.get('text') or '') or existing['status'] not in ('scheduled','sending','sent','buffer'):
                    raise ValueError('Occupied slot; existing post preserved')
                print(p,'existing FDR edition',existing['id']);continue
            intent=prefix+'-'+p+'-intent'
            if state.read(intent):raise ValueError('Unresolved create intent')
            a=media()
            state.write(intent,{'edition':key,'asset_id':a['id'],'due':due.isoformat()})
            post=b.schedule(p,due,key,caption,a)
            verified=b.existing(p,due,key)
            if not verified or verified['id']!=post['id'] or marker not in (verified.get('text') or ''):
                raise RuntimeError('Buffer acceptance not reconciled')
            state.write(prefix+'-'+p+'-result',{'edition':key,'id':post['id'],'status':verified['status']})
            print(p,'FDR scheduled',post['id'])
        except Exception as exc:errors.append(p+': '+type(exc).__name__)
    try:
        if not ig.find(key) and not state.read(prefix+'-instagram-container'):
            intent=prefix+'-instagram-prepare-intent'
            if state.read(intent):raise ValueError('Prior Instagram prepare intent unresolved')
            a=media();state.write(intent,{'edition':key,'asset_id':a['id']})
            container=ig.prepare(a['source'],caption)
            summary={k:ep[k] for k in ('source_as_of','source_snapshot_at','model_computed_at','model_retrieved_at','deadline','weeks','gameweek')}
            state.write(prefix+'-instagram-container',{'id':container,'edition':key,'episode':summary})
            print('Instagram FDR container prepared')
    except Exception as exc:errors.append('instagram: '+type(exc).__name__)
    if errors:raise RuntimeError('; '.join(errors))

def publish_instagram():
    live_guard()
    now=clock();due=due_for(now)
    if not due<=now<=due+timedelta(minutes=15):raise ValueError('Outside publication window')
    state=State();key=identity(due);prefix=str(due.date())+'-fdr'
    rec=state.read(prefix+'-instagram-container')
    if not rec or rec['edition']!=key:raise ValueError('Missing verified FDR container')
    validate_fresh(rec['episode'],now,now)
    ig=Instagram(os.environ.get('META_PAGE_ACCESS_TOKEN'));ig.verify()
    if ig.find(key):return
    intent=prefix+'-instagram-publish-intent'
    if state.read(intent):raise ValueError('Unresolved Instagram publish intent')
    if ig.status(rec['id'])!='FINISHED':raise ValueError('Instagram container not ready')
    state.write(intent,{'edition':key,'container':rec['id']})
    p=ig.publish(rec['id'],key)
    state.write(prefix+'-instagram-result',{'edition':key,'id':p['id']})
    print('Instagram FDR published',p['id'])

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=('stage','instagram'))
    p.add_argument('--root',type=Path,default=ROOT/'output')
    a=p.parse_args()
    if a.command=='stage':stage(a.root)
    else:publish_instagram()
