"""Render the verified current four-report episode; publishing stays with Buffer preparation."""
import asyncio,json
from pathlib import Path
import build
from refresh_technical import refresh
from render_reports import render
ROOT=Path(__file__).resolve().parent
if __name__=='__main__':
    refresh(ROOT/'sources/owned_archive.json.gz',ROOT/'sources/technical_archive.json.gz')
    build.main();out=ROOT/'output';episode=json.loads((out/'episode.json').read_text())
    if not episode['publish_ready']:raise ValueError(episode['blocker'])
    final=asyncio.run(render(episode,out))
    audit=json.loads((out/'audit.json').read_text());names=lambda i:', '.join(r['name'] for r in episode['slides'][i]['featured'])
    title=f"FPL GW{episode['next_gameweek']} Scouting | Season GW1–{episode['gameweek']}"
    status='confirmed' if episode['review_confirmed'] else 'provisional'
    copy=f"FPL VORTEX | EVENING SCOUTING\n{title}\n\nSeason GW1–{episode['gameweek']}, latest round {status}. All {episode['fixture_count']} completed match reports checked.\n\nSweeper keepers: {names(0)}.\nOpposition box touches: {names(1)}.\nBox touches versus xA: {names(2)}.\nMidfield creation versus defensive work: {names(3)}.\n\nRank boards require 220+ minutes. Box/xA profiles require 350+; midfield profiles 450+. Profiles highlight each axis leader, then normalized combined profiles, not a transfer ranking. {episode['slides'][3]['note']} Sweeper actions are not direct FPL points. xA measures chance creation, not guaranteed assists. EO is an observed top-50 sample, not global EO. Check role, availability and fixtures. Vortex forecasts are estimates. Data: copied Telegram-Bot calculations, FPL-Core-Insights archive, official FPL, and verified public match supplements.\n\n#FPL #FantasyPremierLeague #GW{episode['next_gameweek']} #FPLTips #FPLVortex"
    if len(copy)>2200:raise ValueError('Caption too long')
    social={'title':title,'description':copy,'is_ai_generated':True,'content_sha256':audit['content_sha256']}
    (out/'social.json').write_text(json.dumps(social,ensure_ascii=False,indent=2));print(final)
