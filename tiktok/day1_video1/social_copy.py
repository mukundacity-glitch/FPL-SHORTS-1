"""Build accurate TikTok discovery copy from the rendered episode, not fixed players."""
import hashlib
import json
from datetime import datetime
from zoneinfo import ZoneInfo


def create_social_copy(episode):
    review,next_gw=episode['gameweek'],episode['next_gameweek']
    names=episode['players']
    def player(card):return names[str(card['id'])]['name']
    returns=[s['cards'][0] for s in episode['slides'][1:5]]
    forecasts=episode['slides'][5]['cards']
    title=f'FPL GW{review} Review & GW{next_gw} Transfer Watch | FPL Vortex'
    tags=['#FPL','#FantasyPremierLeague',f'#GW{next_gw}','#FPLTips','#FPLVortex']
    checked=datetime.fromisoformat(episode['source_snapshot_at'].replace('Z','+00:00')).astimezone(ZoneInfo('America/New_York'))
    body=(f'FPL VORTEX | DAILY BRIEFING\n{title}\n\n'
          f"Confirmed GW{review} returns: "+'; '.join(f'{player(c)} {c["metric"]} points' for c in returns)+'.\n\n'
          f"GW{next_gw} Vortex model watch: "+'; '.join(f'{player(c)} {c["metric"]} expected points' for c in forecasts)+'.\n'
          'Compare projected minutes, starting role, fixtures and availability before your next Fantasy Premier League transfer. '
          'Model forecasts are estimates, not guaranteed returns.\n\n'
          f'GW{review} is the latest fully confirmed review at production. Data checked {checked:%b %d, %Y, %I:%M %p} Eastern. '
          'Which player is on your watchlist?\n\n'+' '.join(tags))
    if len(body)>2200:raise ValueError('TikTok caption exceeds 2,200 characters')
    content={'speech':[s['speech'] for s in episode['slides']],
             'cards':[s['cards'] for s in episode['slides']],
             'players':{k:{v:p[v] for v in ('name','code','team_code')} for k,p in names.items()}}
    return {'title':title,'text':body,'hashtags':tags,
            'content_sha256':hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest(),
            'source_snapshot_at':episode['source_snapshot_at'],
            'model_computed_at':episode.get('model_computed_at'),
            'metadata':{'tiktok':{'title':title,'isAiGenerated':True}},
            'schedulingType':'automatic','thumbnail_offset_ms':2000}
