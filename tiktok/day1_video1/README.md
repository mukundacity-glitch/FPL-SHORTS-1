# FPL VORTEX — native 4K player intelligence

Run `python produce.py` after installing `requirements.txt`, FFmpeg/ffprobe and DejaVu fonts. This refreshes data, builds the current episode, resolves official media, synthesizes the pinned Ryan profiles and renders eight scenes at **2160×3840, 30 fps, 2,700 frames / 90 seconds**. Text and data are drawn at the final resolution. Official photographs retain their supplied source resolution.

## Correct gameweek basis

`player_episode.py` derives the next future deadline from official FPL events and selects the immediately preceding gameweek. Unfinished rounds are explicitly provisional. It never silently substitutes an older completed round: a GW14 outlook uses GW13 and season GW1–13 evidence, not a GW12 review.

Season totals are independently aggregated from official per-player fixture history, filtering `1 <= round <= previous_gameweek`. Future rounds are excluded. Upcoming xPTS and xMins come from the owner's matching fresh Vortex forecast archive at an immutable Git commit. Source/model timestamps must be within 24 hours at generation, forecast targets/deadlines must match and identities must agree. Forecasts remain estimates; calibration is unverified.

## Readable player cards

Every scene uses one full card with a larger portrait, current club crest, name, position, current price, overall ownership, sampled effective ownership and five upcoming fixture tiles with opponent crests, home/away markers and official FDR colors. The 12-cell grid uses larger values and labels.

| Shared metrics | Position-specific metrics |
| --- | --- |
| Season points, appearances/starts, minutes, next-GW xPTS, next-GW xMins, previous-GW points | GK: saves, clean sheets, conceded goals, xGC, penalty saves, bonus |
| Same shared metrics | DEF: goals, assists, clean sheets, xG, xA, DefCon |
| Same shared metrics | MID/FWD: goals, assists, xG, xA, xGI, DefCon |

DefCon is the sum of official qualifying defensive actions in the filtered season history, not awarded FPL points. EO is observed from multiplier-weighted public picks of the first 50 entries in the verified official Overall standings. It accounts for captain/bench multipliers, requires at least 20 valid observed squads and displays its cohort label. It is not global or top-10k EO, and is distinct from ordinary ownership. Manager names and squad IDs are not shown.

The approved instrumental is locked by asset ID, URL and SHA-256 in `sources/production_assets.json` and reused for every video. `prepare_assets.py` restores those exact bytes. Ryan settings remain unchanged. The body has subtle motion; approved header logos/footer remain stationary, captions follow actual word timings and the mix targets -16 LUFS.

## Production and publishing

The successful six-hour official refresh triggers `produce-day1.yml`. Outputs include MP4, scene PNGs, captions, narration, audit, episode and `social.json`. Discovery copy and five relevant hashtags derive from the actual episode; a semantic content hash prevents timestamp-only reposts. GitHub retains artifacts for 14 days.

The publishing target is @fpl_vortex at 07:00 America/New_York from December 4, 2026. A separate ChatGPT preparation task at 06:00 validates the current render and schedules or replaces the single daily post through connected Buffer tools. It rejects legacy 1080p/GW12-for-GW14 artifacts and stale content at posting time. Post `6b123407714919c4a863ca35` was replaced with the validated 4K revision and restored to December 4 at 07:00; morning preparation refreshes that same slot when needed. Other channels and unrelated queue items are preserved. GitHub stores no Buffer credentials. The embedded instrumental is retained because TikTok catalog music requires a manual notification flow.

The legacy `build_episode.py` remains an archival contract and shared immutable forecast fetcher. Current `produce.py` calls `player_episode.py`; legacy episodes do not meet the 4K publishing gate.
