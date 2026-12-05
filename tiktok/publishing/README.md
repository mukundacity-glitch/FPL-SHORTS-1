# GitHub-native FPL VORTEX publishing migration

All rendering, scheduling, publishing and receipts belong to GitHub Actions. ChatGPT scheduled tasks are not part of this system. Existing approved renderer, data math, music and graphics are not replaced.

## Schedule (Eastern, daylight saving aware)

| Slot | Prepare | TikTok via Buffer | Facebook via Buffer | Instagram via Meta (proposed) |
|---|---|---|---|---|
| 1 | 05:15 | 07:00 | 09:00 | 09:00 |
| 2 | 11:15 | 13:00 | 14:00 | 14:00 |
| 3 | 16:15 | 18:00 | 19:00 | 19:00 |

Instagram times are proposed to match Facebook. GitHub cron is best effort; Instagram direct API publishes when the job runs within a 15-minute window, not an exact-time guarantee. Buffer schedules the exact requested future time. Missed slots are not silently backdated.

## Cutover prerequisites (not yet certified)

- GitHub repository secret `BUFFER_API_KEY` with organization/channel read, posts read/write and assets read/write scopes. Do not reuse or expose connector-only credentials.
- Existing `META_PAGE_ACCESS_TOKEN` must have Instagram publishing permission as well as read permission. The existing read-only test is not proof of publish permission.
- Confirm cross-platform rights for the embedded music, logos and player photographs; record rights evidence before setting `MEDIA_RIGHTS_VERIFIED=true`.
- Keep `NATIVE_PUBLISHING_ENABLED` unset until the read-only preflight, fixture tests, live approved test, source freshness and duplicate reconciliation pass. No paid services or subscriptions are introduced here.
- Confirm the independent archive is available on every scheduled run. Evening source must contain the required tackles-won metric, not a substitute. Existing blocked production remains blocked.
- Reconcile pre-cutover published content before enabling, including old posts without semantic markers. New posts carry edition markers; the remote `publishing-state` branch records exclusive write-once intents and results. Never reset this branch.
- The renderer retains the approved native 4K master. A separate 1080×1920 H.264/AAC delivery copy is generated to meet publishing API constraints, without altering the original master, graphics, voice or music. Verify Buffer's asset acceptance and anonymously downloadable source usability by Meta.
- Confirm the Instagram cadence before enabling production.

## Safety

A missed deadline, stale evidence, failed source validation, incorrect destination, missing secret, unresolved API intent or missing rights verification blocks publication. No synthetic values, no unrelated queue edits and no fallback to the mantra channel. A successful API acceptance is not proof of public publication. A nightly 20:30 Eastern GitHub reconciliation job checks the three Buffer slots per channel and Instagram media/permalinks. It fails on missing or unconfirmed results. End-to-end testing and verified recovery from unresolved submission intents are still required before production activation.

Run the `GitHub native social publishing` workflow with action `check` for a read-only connection test. The PR test job checks scheduling, freshness, incomplete episodes, captions and duplicate guards without live posting.

References: Buffer GraphQL API createPost and tus hosting documentation; Meta Graph API v26 Instagram media and media_publish endpoints.

## Repository isolation and controlled cutover

- The destination is exclusively FPL-SHORTS-1. YouTube/WC-FH and all other repositories remain read-only. Telegram-Bot retains its existing Telegram and other non-TikTok services unchanged.
- Both NATIVE_PUBLISHING_ENABLED and LEGACY_TIKTOK_CUTOVER_VERIFIED must remain unset until destination credentials, media rights, current source and render gates, queue reconciliation and legacy publisher quiescence have been independently verified. Never set the cutover flag while the old TikTok scheduler can still submit posts.
- Before cutover, record the existing Buffer sent/queued history across both FPL channels, reconcile legacy GW episodes that lack edition markers, and preserve all queued posts. Keep the old scheduler in service until the destination is ready. Disable only its TikTok-specific publishing trigger during the coordinated switch, verify no in-flight legacy publishing jobs remain, and then enable the destination. Do not alter Telegram reports or unrelated workflows.
- Rollback: first disable destination publishing and confirm no in-flight submissions remain; reconcile any new receipts and existing Buffer queue; only then restore legacy TikTok scheduling if safe. Never reset the receipt branch.
- As of the Dec 4 preflight, the destination lacked BUFFER_API_KEY. The existing Telegram-Bot credential passed a read-only TikTok/Facebook check; that does not transfer the secret or certify the destination. Supply the destination secret through GitHub Settings or an approved organization secret grant, never in source, logs, or chat. Do not rotate or remove the existing working key during migration.
- No live test post is authorized during this staging phase. Offline tests and read-only preflight do not establish successful public publication. If any prerequisite fails, stop with the existing scheduler unchanged.

## WC/FH portrait renderer (preview only)

`wc_fh_portrait.py` draws a fresh 1080x1920 starting-XI and captaincy scene for each supplied gameweek using the structured source plan contract from WC-FH's `make_plan` and `scene_copy`. It does not open or crop the YouTube master. The original plan must contain the authentic model label, squad, weekly projections and lineups. No forecast substitution is permitted. The standalone plan schema has been used as a reference; the production notebook report adapter and real player photo provenance still require verification before this can replace the live WC-FH episode renderer.

For an authentic compatible plan and verified player PNGs named by player ID, run:

```sh
python -m pip install 'Pillow>=11,<13' 'edge-tts>=7,<8'
python tiktok/publishing/wc_fh_portrait.py plan.json preview --photos photos --preview
```

The optional local MP4 preview uses Ryan at -10% narration rate, holds each scene to measured speech length with a short pause, and rejects narration above 165 words per minute. It never submits a social post. CI fixture checks use synthetic data for geometry and guards only; those fixtures are not real forecasts. No production scheduling, caption synchronization, animation, music integration, additional episode types, or real-source preview has yet been certified for this renderer. Leave the existing publisher unchanged until these gates pass.

## Latest migration checkpoint

- The original archived WC-FH notebook artifact was reconciled by CI for both chips. Use archive data for regression/preview only, never live publication.
- Buffer TikTok and Facebook destination and Meta identity preflight passed; read-only verification is not proof of publishing scope.
- The earlier proposed daily-slot schedule above is **not approved** and has been removed from workflow triggers; live route is explicitly disabled. The copied `legacy_schedule.py` retains the existing hourly trigger, original seven episode keys/titles and timing function, plus the separate player-selection marker. The new scheduler must use these contracts rather than the proposed fixed daily slots.
- The portrait-preview job generates archived opening-lineup/captain previews using verified official player photos and slow fresh narration, without a publishing credential. It is not yet a replacement for all eight live episode types. Review visual/audio output and complete remaining categories, source freshness, upload/write scope, caption/music rights, and schedule integration before any live cutover.
