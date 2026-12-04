# Day 1, Post 2 — source audit

The user-owned Colab was copied as a math-only AST extraction, preserving its original live-event validation and cumulative calculations. Original notebook SHA-256 and copied symbols are recorded in source_manifest.json. Installation, Drive mounting, private execution metadata and autorun cells are excluded.

## Findings

- **xG: verified.** Recalculated using each official event/live response for GW1–13, including played minutes, fixture identities and player goal reconciliation. Sample checks: Brighton 24.88 xG; Liverpool 24.50; Arsenal 22.59. The figures describe current-club attribution, not a historical club-at-the-time ledger.
- **DefCon: verified.** Bournemouth 1,134 actions, Brentford 1,133 and Crystal Palace 1,120. Raw actions are not FPL points. Notebook actions/90 divides by summed outfield player-minutes; it is not team actions per match. Player cards label the raw count explicitly.
- **Game state: the supplied image is stale.** It covers GW1–12 despite the other images covering GW1–13. FotMob returns HTTP 401 for the attempted refresh. The notebook catches that failure and can return existing image paths, allowing a stale chart to travel downstream.
- **Repair: verified ESPN timelines.** All 130 official fixtures through GW13 are matched by home/away identity, kickoff and final score. Every scoring event must reconcile to the official result, be chronological and lie within the regulation clock. First-half stoppage maps to 45 and second-half stoppage to 90, consistent with the source's 90-minute, stoppage-excluded basis. Each club's three states must sum to all its regulation minutes. No old chart is read on failure.
- Corrected GW1–13 time ahead: Bournemouth 49.23%, Brighton 40.43%, Arsenal 39.15%, Manchester City 34.79%, Newcastle 34.36%. These are time shares, not win probabilities.
- Featured players' minutes, xG and DefCon totals independently reconcile against official element-summary histories through the same cutoff.

## Editorial and publication rules

Exactly three chapters: DefCon leaders, xG leaders, and one eligible forecast watch player per leading time-ahead club. Each chapter features five players with synchronized row highlights and a hero card. The third chapter selects the highest Vortex next-GW xPTS player at each club with available status and at least 60 forecast minutes; team-state statistics do not establish individual causality. The first two rankings are descriptive season evidence, not automatic transfer advice.

The next deadline and immediately preceding complete gameweek are resolved at runtime. Older gameweeks are never silently substituted. Provisional data stays labeled provisional. Official player images and club logos are mandatory. Ownership and observed top-50 sample EO are separate. Native 2160×3840, 30 fps; the encoded file must be <=70 seconds. The approved instrumental and protected header/footer pixels from Post 1 are reused.

The video is held if any source, identity, timeline, player image, audio duration, or branding check fails. Forecasts must remain fresh at the intended publication time, not merely at rendering time. The publishing automation must refresh or replace the pending 13:00 post when needed, and must preserve the 07:00 post and unrelated queue entries.

## Owned archive integration — December 4

The source is now MY-FPL-DATA's complete stored archive. Current coverage: 129 FPL-Core-Insights goal-shot timelines and one ESPN supplemental timeline (Spurs–Fulham), all reconciled to official FPL fixture identities and scores. FotMob denied access for the gap. All 130 timelines, GW1–13 official live statistics, sampled EO and GW14 Vortex forecasts are copied into one checksummed archive. The existing Colab math and this builder passed with all network calls blocked. Provider access occurs only at ingestion; historical source attribution is preserved.
