"""Accurate caption and a deduplicatable 13:00 Eastern scheduling request."""
import hashlib,json
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from build import fresh

def package(episode,verification,now=None):
    now=now or datetime.now(timezone.utc);local=now.astimezone(ZoneInfo('America/New_York'));due=local.replace(hour=13,minute=0,second=0,microsecond=0)
    if due<=local:raise ValueError('Today\'s 13:00 publication time has passed; never backdate or silently shift')
    for field in ('source_snapshot_at','model_computed_at','model_retrieved_at'):fresh(episode[field],due)
    if verification['seconds']>70 or verification['chapters']!=3 or verification['highlights']!=15:raise ValueError('Wrong video contract')
    names=lambda c:', '.join(episode['players'][str(p['id'])]['name'] for p in c['cards'])
    gw,nxt=episode['gameweek'],episode['next_gameweek'];title=f'FPL GW{nxt}: DefCon, xG & Game State'
    text=(f'FPL VORTEX | DAILY REPORT\n{title}\n\n'
          f'Season GW1–{gw} evidence for GW{nxt}. '+('Results final.' if episode['review_confirmed'] else 'Latest round provisional; totals may change.')+'\n\n'
          f'DefCon action leaders: {names(episode["slides"][0])}. Raw defensive actions, not FPL points.\n\n'
          f'xG leaders: {names(episode["slides"][1])}. Expected goals describe chance quality, not guaranteed returns.\n\n'
          f'Game-state watch: {names(episode["slides"][2])}. Highest eligible Vortex xPTS player at each of the five clubs spending most time ahead. Team context does not measure individual impact.\n\n'
          f'All {episode["timeline_count"]} match timelines verified against official scores. Regulation 90 minutes; stoppage excluded. Time ahead is not win probability. '
          'Player hero cards show price, ownership, sampled EO, xPTS, xMins and season stats. EO is an observed top-50 Overall sample, not global EO. '
          'xG/actions use current-club attribution. Check availability and starting roles. Forecasts are estimates.\n'
          'Data: MY-FPL-DATA archive, official FPL and FPL-Core-Insights; verified provider supplements where needed.\n\n'
          f'#FPL #FantasyPremierLeague #GW{nxt} #FPLTips #FPLVortex')
    if len(text)>2200:raise ValueError('Caption exceeds TikTok limit')
    content={'gameweek':gw,'next':nxt,'slides':episode['slides'],'players':episode['players']}
    return {'channel_id':'6b10cff88541f09ecb280824','scheduling_type':'automatic','due_at':due.isoformat(),'title':title,'text':text,'is_ai_generated':True,'semantic_hash':hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest(),'video_sha256':verification['video_sha256']}
if __name__=='__main__':
    root=Path(__file__).resolve().parent/'output';result=package(json.loads((root/'episode.json').read_text()),json.loads((root/'verification.json').read_text()));(root/'post.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(result['due_at'])
