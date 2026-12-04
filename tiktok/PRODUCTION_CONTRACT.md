# FPL VORTEX independent TikTok — production contract

Day 1 / Video 1: Previous gameweek and season-to-date player intelligence, eight scenes, exactly 90 seconds, native 2160×3840 at 30 fps. Use the approved portrait header logos and footer, with the central title and enlarged data cards; preserve existing landscape graphics. Background accents vary by gameweek.

Official player photographs and matching club crests are required. Missing media must stop rendering, never be replaced with synthetic faces or shirts.

Analysis uses the immediately preceding gameweek and season-to-date official history through that round, plus the owner's matching prospective Vortex forecast. If the preceding round is unfinished, label it provisional rather than substituting an older completed round. Include current price, ownership, explicitly scoped sampled EO, next fixtures, xPTS/xMins and position-relevant season metrics. DefCon denotes qualifying actions, not points. Keep private data and credentials out of this public repository.

The production notebook's Ryan settings are recorded in voice_profile.json. No voice substitute. The existing saved FPL instrumental is pinned in production_assets.json and reused at an 8% body mix; no vocals or newly generated substitute soundtrack.

Connected production: the six-hour official refresh triggers `produce-day1.yml`. `player_episode.py` selects the immediately preceding round and season history through that round, fetches the matching fresh next-GW model, and requires official player and fixture media. It renders eight native 4K scenes and 90 seconds. Missing or stale sources stop the run. A separate scheduled ChatGPT preparation task uses connected Buffer tools to schedule one verified daily video for 07:00 America/New_York from December 4, 2026, with generated discovery copy and hashtags. GitHub creates the artifact and social.json; Buffer publication is not a GitHub credential-based step. The first scheduled post has been replaced with the 4K revision and remains subject to morning source-freshness checks.
