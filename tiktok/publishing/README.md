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
- Verify Buffer's 4K video acceptance and a directly downloadable upload source usable by Meta, including rights and platform delivery constraints.
- Confirm the Instagram cadence before enabling production.

## Safety

A missed deadline, stale evidence, failed source validation, incorrect destination, missing secret, unresolved API intent or missing rights verification blocks publication. No synthetic values, no unrelated queue edits and no fallback to the mantra channel. A successful API acceptance is not proof of public publication. Platform sent-status reconciliation and end-to-end testing are still required before the project is considered production ready.

Run the `GitHub native social publishing` workflow with action `check` for a read-only connection test. The PR test job checks scheduling, freshness, incomplete episodes, captions and duplicate guards without live posting.

References: Buffer GraphQL API createPost and tus hosting documentation; Meta Graph API v26 Instagram media and media_publish endpoints.
