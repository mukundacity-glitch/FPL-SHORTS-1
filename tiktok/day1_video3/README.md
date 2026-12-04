# Evening scouting — third daily post

90 seconds, four 22.5-second technical reports, native 2160×3840, 30 fps. Exact existing portrait header/footer, official player photos and matching crests, five upcoming fixtures, large source metrics and Vortex forecast cards, fixed Ryan profile and unchanged approved instrumental.

## Source preservation

`vendor/weekly_analysis.py` and `vendor/scouting_rotation.py` are byte-identical copies of owner repository Telegram-Bot commit `f86b344f47c76ec354a89c2021eaefb4bdb2e282`. `sources/vendor_manifest.json` pins SHA-256 checks. `copied_math.py` compiles an explicit allowlist of their unmodified calculation definitions, without executing Telegram bot or publishing code. Source rank thresholds and tie breaks are retained; portraits feature the first five of the twelve original ranked rows.

## Independent data and safety

The archived official snapshot comes from MY-FPL-DATA. `refresh_technical.py` copies the pinned FPL-Core-Insights Premier League player CSVs into an owned gzip archive, filling a missing match only from its public server-rendered report after round, kickoff, score, identity and minute checks. Rendering then reads saved inputs. External providers are ingestion sources, not runtime chart dependencies. Original source blank-value conventions are documented in the technical archive; a missing metric column is never equivalent to zero.

The immediately preceding round and season through it must match the next official deadline. An unfinished FPL confirmation is labelled provisional. An older round is never substituted. Missing matches or missing tackles-won block the fourth report and publication. Total tackles are not silently mapped to tackles won. Any owner-approved alternative must have independent, full match coverage and a matching axis label.

## Run

From this directory, after mirroring the latest successful MY-FPL-DATA `independent_data/archive/latest.json.gz` into `sources/owned_archive.json.gz`:

```
python -m pip install -r requirements.txt
python -m unittest -v
python -u produce.py
```

Output: video, episode, narration timing, source receipts, audit and social copy. The producer never publishes. `publishing_schedule.json` requests daily 18:00 America/New_York, preparation at 17:00, starting 2026-12-04. Buffer preparation must check the channel and same-day queue, deduplicate by ledger and semantic hash, validate freshness at 18:00, upload/confirm the finished MP4 and schedule automatic publication. A blocked production does not create a scheduled post.

The first and second posts and their workflows are untouched.
