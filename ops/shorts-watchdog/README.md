# Optional independent Shorts watchdog

The existing GitHub scheduler stays primary. A separate Cloudflare Worker reads
only the Shorts recovery workflow's run list. It can invoke the workflow's
existing `main` / `live: true` entry point if the primary has not appeared
after a 15-minute grace period, while at least one destination is still
inside its preparation window. A separate bounded release opportunity protects
prepared Instagram posts at their unchanged due time. It cannot
dispatch on another repository, move post times, upload social media, or
retrieve any Buffer or Meta credential. A durable ledger records the intent
before every dispatch and never blindly retries an ambiguous API write.
The workflow itself remains the authority for edition state and social dedup.

## Deployment, initially read-only

1. In the authorized Cloudflare account, use an eligible Workers plan and the
   repo's `wrangler.toml` to deploy this specific Worker and SQLite Durable
   Object. No public workers.dev or preview route is configured.
2. In GitHub, use a dedicated fine-grained credential for **FPL-SHORTS-1 only**.
   Use **Actions: Read** for a read-only canary or **Actions: Read and Write**
   when authorized to dispatch. Store it as the Cloudflare secret
   `GITHUB_ACTIONS_TOKEN`; never put it in Git, a plaintext config, or chat.
3. Keep `ENABLE_SHORTS_RECOVERY=false` and verify the Worker runs at least
   one representative staging window. It logs only sanitized outcomes.
4. Enable recovery only after CI, repo recovery tests and observe-mode checks
   pass. Monitor a real scheduled week using independent actual social
   receipts. A successful workflow dispatch is not a social post.

The checked-in manifest comes from `tiktok/publishing/weekly_clock.py`.
Verify it with `python3 ops/shorts-watchdog/export_schedule.py --check`.
This is independent of GitHub's cron scheduler, not its runner/API service.
If the GitHub API or runners are down, posts may still miss their deadlines.
The external watchdog does not replay expired editions or recover arbitrary old
news. Cloudflare worker logs flag a missing primary even in observe mode; they
are not an installed user notification integration.
