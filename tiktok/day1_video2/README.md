# FPL VORTEX second daily post

Source audit: [AUDIT.md](AUDIT.md). Runtime output: exactly three chapters, five highlighted hero cards each, <=70 seconds, native 4K portrait. No fixed player IDs, gameweek numbers or forecast values are used.

Install FFmpeg, DejaVu fonts and requirements.txt. Run `python -m unittest -v`, then `python -u produce.py` from this directory. `produce.py` restores the approved music/background, refreshes official inputs, verifies every season timeline, fetches the current Vortex forecast, reconciles player histories, renders fifteen narrated highlight intervals across three chapters, and writes output/verification.json plus MP4.

The GitHub workflow generates artifacts only. The separate authorized ChatGPT publishing automation verifies freshness and deduplication, hosts the reviewed video, and schedules it to the FPL TikTok at 13:00 America/New_York. It must not treat a generated artifact or reminder as successful publication. Buffer post status and dueAt are the scheduling receipt.

## Owned archive bridge

All chart/player inputs now come from `sources/owned_archive.json.gz`, copied from the verified private MY-FPL-DATA archive. `build.py --archive /path/latest.json.gz` can consume another validated local copy. No FPL, FotMob or ESPN statistics request occurs during episode construction; images, fonts and narration remain separate production assets. The archive includes original provider provenance. New data is collected by MY-FPL-DATA's isolated ingestion job; the afternoon automation mirrors it to Colab and this project before production.
