# Day 1 Video 1 — render-only integration

The portrait renderer and original WC-FH spoken-text normalizer are committed. The original landscape design files at repository root remain unchanged. This is not the live publishing engine.

The exact approved portrait PNG is restored at `assets/master.png` and its SHA-256 is checked in regression tests. Provide approved WC-FH background music and an episode JSON plus its verified source evidence privately at render time. The original release package contains an archival example; its personal team history is not copied into this public repository. Keep private data and credentials out of Git.

Install FFmpeg, ffprobe, DejaVu fonts and Python 3.11. Run:

    python -m pip install -r requirements.txt
    python -m unittest -v
    python render.py --episode episode.json --evidence source.txt --master master.png --music Background_music.mp3

An archival review is explicitly labelled and never published. The source contract requires fresh evidence and source commit/run identifiers for non-archive content. Matching evidence quotations and timestamps alone do not prove factual entailment; review source data and identities before approval. Missing photos, missing crests, voice failures, changed master bytes and video duration failures stop rendering.

Code checks run automatically on relevant pushes and pull requests, including tests of the actual approved master, header/footer preservation and both card layouts.

## Automatic official data refresh

`refresh-fpl-data.yml` refreshes the official FPL bootstrap and fixtures every six hours (00:17, 06:17, 12:17 and 18:17 UTC), on updater changes pushed to main, and on manual dispatch. GitHub schedule execution can be delayed. Each successful run saves a three-day artifact named `official-fpl-<run_id>`, containing `official-fpl.json`. API requests retry transient failures, reject invalid identities and fixtures, record retrieval time and response hashes, and replace a local snapshot only after both responses validate. Failed refreshes fail visibly in Actions. Data is not committed to the public repository.

For a local refresh:

    python refresh_data.py

This is official source data, not the owner's Vortex forecasts or an editorial episode. It does not supply xPTS, optimized decisions, narration or a ready-to-publish video. Consumers must check snapshot age before using an older artifact. The renderer still takes the explicit `--episode` and `--evidence` inputs; the updater is not connected to episode creation.

Full 90-second render QA, original music recovery, private episode delivery, colour rotation, Vortex report adapters, queue management and publishing remain unfinished. Automated data refresh and code checks do not enable TikTok posting.
