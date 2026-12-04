# FPL VORTEX second daily post

Source audit: [AUDIT.md](AUDIT.md). Runtime output: exactly three chapters, five highlighted hero cards each, <=70 seconds, native 4K portrait. No fixed player IDs, gameweek numbers or forecast values are used.

Install FFmpeg, DejaVu fonts and requirements.txt. Run `python -m unittest -v`, then `python -u produce.py` from this directory. `produce.py` restores the approved music/background, refreshes official inputs, verifies every season timeline, fetches the current Vortex forecast, reconciles player histories, renders fifteen narrated highlight intervals across three chapters, and writes output/verification.json plus MP4.

The GitHub workflow generates artifacts only. The separate authorized ChatGPT publishing automation verifies freshness and deduplication, hosts the reviewed video, and schedules it to the FPL TikTok at 13:00 America/New_York. It must not treat a generated artifact or reminder as successful publication. Buffer post status and dueAt are the scheduling receipt.
