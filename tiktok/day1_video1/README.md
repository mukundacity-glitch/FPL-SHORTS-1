# Day 1 Video 1 — render-only integration

The portrait renderer and original WC-FH spoken-text normalizer are committed. The original landscape design files at repository root remain unchanged. This is not the live publishing engine.

Provide the approved portrait PNG (SHA-256 pinned in render.py), approved WC-FH background music, and an episode JSON plus its verified source evidence privately at render time. The original release package supplies an archival example and the portrait PNG. Do not commit personal team history, private data, or credentials to this public repository.

Install FFmpeg, ffprobe, DejaVu fonts and Python 3.11. Run:

    python -m pip install -r requirements.txt
    python -m unittest -v
    python render.py --episode episode.json --evidence source.txt --master master.png --music Background_music.mp3

An archival review is explicitly labelled and never published. The source contract requires fresh evidence and source commit/run identifiers for non-archive content. Matching evidence quotations and timestamps alone do not prove factual entailment; review source data and identities before approval. Missing photos, missing crests, voice failures, changed master bytes and video duration failures stop rendering.

The workflow runs only offline regression contracts. Full render QA, private input delivery, colour rotation, fresh report adapters, queue management and publishing remain unimplemented or unverified. No schedule or publishing mutation is activated.
