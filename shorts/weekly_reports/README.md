# Weekly analytics shorts

These reports use the supplied unified 4K notebook as a **reference**, not an
executable dependency. The selected public statistics, formulas and Pillow
drawing routines are ordinary Python. The existing matching repo artwork is
used directly. There is no notebook interpreter, Colab, Drive delivery,
embedded image payload, private key or separate social scheduler.

All dates/times are America/New_York. See the [active weekly plan](../../tiktok/publishing/WEEKLY_PLAN.md).
The central weekly clock selects one report and one edition; a prepared post
or successful render is not confirmation of a public post. TikTok and Facebook
use Buffer; Instagram uses the already-connected native Meta route.

A read-only rehearsal (including the complete H.264/AAC file, never an upload):

    python -m pip install -r shorts/weekly_reports/requirements.txt
    python shorts/weekly_reports/verify_offline.py --report thursday-team-xg --out /tmp/fpl-report

FFmpeg with libflite is required. Rehearsals use local fixture speech after
applying the same spoken-text normalization. The delivery gate rejects those
files. Only the production renderer uses the existing Ryan voice. A missing
source, unreadable output or speech longer than three minutes stops the edition;
no stale snapshot, fake statistic, substitute public voice or late post is used.

## Data notes
- xG uses official player xG through completed gameweeks, credited to current clubs.
  Official club goals (including own goals) come from verified fixture results.
- DEFCON is a count of defensive actions, not points. Per-90 uses summed
  outfield player minutes.
- Game state needs a goal timeline for **every** included match. Goal totals
  must reproduce the official FPL score. Percentages use 90 regulation minutes.
- Chip suggestions are model estimates for a reference squad, not personalized projections.
- Opponent Exploit uses non-penalty shot history and player position/venue
  matching. Unverified or insufficient coverage is not converted into advice.
