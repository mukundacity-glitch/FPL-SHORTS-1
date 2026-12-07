"""Isolated Wednesday 06:00 ET posting route. Never runs the older daily slots."""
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
    if local.weekday()!=2:raise ValueError('WATCH is Wednesday only')
    return local.replace(hour=6,minute=0,second=0,microsecond=0)

def identity(due):
    return hashlib.sha256(('FPL-VORTEX-SUNDAY-POSITION-WATCH-'+due.date().isoformat()).encode()).hexdigest()

def validate_fresh(ep,due,now):
    ts=timestamp(ep['source_as_of'])
    if ts>now or not timedelta(0)<=due-ts<=timedelta(hours=8):raise ValueError('Stale or future official data')
    if due>=timestamp(ep['deadline']):raise ValueError('Forecast deadline passed')

def package(root,due,now):
    ep=json.loads((root/'episode.json').read_text())
    audit=json.loads((root/'audit.json').read_text())
    video=root/'FPL_VORTEX_Sunday_Watch.mp4'
    validate_fresh(ep,due,now)
    if audit['source_sha256']!=ep['source_sha256'] or audit['music_sha256']!=MUSIC or audit['video_sha256']!=digest(video):
        raise ValueError('Source or media integrity mismatch')
    players=ep['players']
    if not 1<=sum(p['position']==2 for p in players.values())<=4 or not 1<=sum(p['position']==3 for p in players.values())<=4 or sum(p['position']==4 for p in players.values())!=3:
        raise ValueError('Original watch shortlist incomplete')
    if sorted(players)!=sorted(s['id'] for s in ep['scenes']) or sorted(players)!=sorted(s['id'] for s in audit['timeline']):
        raise ValueError('Missing narrated player')
    if not 0<audit['seconds']<=180:raise ValueError('Duration limit')
    data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(video)]))
    v=next(s for s in data['streams'] if s['codec_type']=='video')
    if (v['width'],v['height'],v['codec_name'],v['r_frame_rate'])!=(1080,1920,'h264','30/1') or not 0<float(data['format']['duration'])<=180 or not any(s['codec_type']=='audio' for s in data['streams']):
        raise ValueError('Video format failed')
    return ep,video

def description(ep,key):
    groups=[]
    for pos,label in ((2,'Defenders'),(3,'Midfielders'),(4,'Strikers')):
        groups.append(label+': '+', '.join(p['name'] for p in ep['players'].values() if p['position']==pos))
    return f"FPL VORTEX | GW{ep['gameweek']} Position Watch. "+' | '.join(groups)+". Last three completed matches, official form and next-deadline fixtures. Original editorial rankings, not expected points. AI-assisted video.\nEdition: "+key[:24]+"\n#FPL #FantasyPremierLeague #FPLVortex #FPLTips"

def live_guard():
    if os.environ.get('GITHUB_REPOSITORY')!='mukundacity-glitch/FPL-SHORTS-1' or os.environ.get('GITHUB_REF')!='refs/heads/main' or os.environ.get('GITHUB_EVENT_NAME')!='schedule':
        raise ValueError('No publishing outside scheduled main workflow')
    check_rights()

def stage(root):
    live_guard()
    now=clock();due=due_for(now)
    if not timedelta(minutes=10)<due-now<=timedelta(hours=5):
        raise ValueError('Outside Wednesday staging window')
    ep,video=package(root,due,now)
    verify_connections()
    b=Buffer(os.environ.get('BUFFER_API_KEY'))
    ig=Instagram(os.environ.get('META_PAGE_ACCESS_TOKEN'))
    state=State();key=identity(due);prefix=str(due.date())+'-sunday-watch'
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
                print(p,'existing WATCH edition',existing['id']);continue
            intent=prefix+'-'+p+'-intent'
            if state.read(intent):raise ValueError('Unresolved create intent')
            a=media()
            state.write(intent,{'edition':key,'asset_id':a['id'],'due':due.isoformat()})
            post=b.schedule(p,due,key,caption,a)
            verified=b.existing(p,due,key)
            if not verified or verified['id']!=post['id'] or marker not in (verified.get('text') or ''):
                raise RuntimeError('Buffer acceptance not reconciled')
            state.write(prefix+'-'+p+'-result',{'edition':key,'id':post['id'],'status':verified['status']})
            print(p,'WATCH scheduled',post['id'])
        except Exception as exc:errors.append(p+': '+type(exc).__name__)
    try:
        if not ig.find(key) and not state.read(prefix+'-instagram-container'):
            intent=prefix+'-instagram-prepare-intent'
            if state.read(intent):raise ValueError('Prior Instagram prepare intent unresolved')
            a=media();state.write(intent,{'edition':key,'asset_id':a['id']})
            container=ig.prepare(a['source'],caption)
            summary={k:ep[k] for k in ('source_as_of','deadline','gameweek')}
            state.write(prefix+'-instagram-container',{'id':container,'edition':key,'episode':summary})
            print('Instagram WATCH container prepared')
    except Exception as exc:errors.append('instagram: '+type(exc).__name__)
    if errors:raise RuntimeError('; '.join(errors))

def publish_instagram():
    live_guard()
    now=clock();due=due_for(now)
    if not due<=now<=due+timedelta(minutes=15):raise ValueError('Outside publication window')
    state=State();key=identity(due);prefix=str(due.date())+'-sunday-watch'
    rec=state.read(prefix+'-instagram-container')
    if not rec or rec['edition']!=key:raise ValueError('Missing verified WATCH container')
    validate_fresh(rec['episode'],now,now)
    ig=Instagram(os.environ.get('META_PAGE_ACCESS_TOKEN'));ig.verify()
    if ig.find(key):return
    intent=prefix+'-instagram-publish-intent'
    if state.read(intent):raise ValueError('Unresolved Instagram publish intent')
    if ig.status(rec['id'])!='FINISHED':raise ValueError('Instagram container not ready')
    state.write(intent,{'edition':key,'container':rec['id']})
    p=ig.publish(rec['id'],key)
    state.write(prefix+'-instagram-result',{'edition':key,'id':p['id']})
    print('Instagram WATCH published',p['id'])

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=('stage','instagram'))
    p.add_argument('--root',type=Path,default=ROOT/'output')
    a=p.parse_args()
    if a.command=='stage':stage(a.root)
    else:publish_instagram()
