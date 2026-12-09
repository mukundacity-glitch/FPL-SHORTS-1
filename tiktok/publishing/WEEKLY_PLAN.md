# Active weekly FPL Vortex publishing schedule

The sole recurring delivery entry point in this repository is
[weekly-publishing.yml](../../.github/workflows/weekly-publishing.yml).
Times below are America/New_York (including daylight saving). Some renderer names
still say Friday, Saturday or Sunday for compatibility; those names do not
control the current schedule.

| Day | Report | TikTok (Buffer) | Facebook (Buffer) | Instagram (Meta) |
| --- | --- | ---: | ---: | ---: |
| Monday | Day 1 Video 1 | 7 AM | 9 AM | 9 AM |
| Monday | Day 1 Video 2 | 1 PM | 2 PM | 2 PM |
| Monday | Day 1 Video 3 | 6 PM | 7 PM | 7 PM |
| Tuesday | Transfer Watch | 7 AM | 9 AM | 9 AM |
| Tuesday | Points Against | 1 PM | 1 PM | 1 PM |
| Tuesday | FDR | 6 PM | 6 PM | 6 PM |
| Wednesday | Position Watch | 6 AM | 6 AM | 6 AM |
| Wednesday | Most Bought | 1 PM | 1 PM | 1 PM |
| Wednesday | Fixture Guide | 7 PM | 7 PM | 7 PM |
| Thursday | Team xG by position | 7 AM | 7 AM | 7 AM |
| Thursday | Defensive contribution | 1 PM | 1 PM | 1 PM |
| Thursday | Team game state | 7 PM | 7 PM | 7 PM |
| Friday | Chip strategy | 7 AM | 7 AM | 7 AM |
| Friday | Opponent Exploit | 1 PM | 1 PM | 1 PM |

There are 14 weekly videos (nine Monday–Wednesday plus five Thursday–Friday). No weekend delivery slots.

GitHub produces fresh media and stages each edition during its own same-day
window. Lead time is up to five hours, bounded by the gap between the first
and last platform deadlines and the hosted runner time limit. An empty Buffer queue before that window is normal. PR and ordinary manual
preview runs never publish. The central workflow has an explicit live recovery
input for main only; it cannot backdate a missed slot. Successful scheduled
main data refreshes and a separate lightweight scheduled heartbeat provide
additional triggers. Both are GitHub-hosted and may be delayed together; the
optional external watchdog is still needed for independent recovery. Missing edition evidence
is reported as a missed slot rather than an attempted publication. Do not manually queue duplicates: live outputs use
edition IDs, per-slot checks and write-once receipts on `publishing-state`.

Before delivery, the runner verifies the intended accounts, the media-rights
setting, the report package and data freshness. It does not publish a stale
report or backdate a missed slot. Buffer receives the exact intended time;
Instagram is direct and permits the configured 15-minute window. A staging
runner with a prepared Instagram container stays available until release and
verification; it does not need a second successful cron tick. The read-only
Publishing credential preflight checks credentials independently, without
creating any post. GitHub cron
and external APIs are best effort. Successful staging is not proof of actual
publication: inspect the report's Buffer sent records, Instagram permalink
and weekly verification receipt.

WC/FH and the legacy Telegram-Bot route are outside this schedule. Their
cutover requirements and destinations are unchanged.

### Delivery evidence and recovery

Each destination is inspected independently, even when another provider fails. Buffer automatic publication must include its matching edition, exact due time, actual send timestamp within the existing verification window and destination permalink. Instagram requires the matching media and permalink within its original window. The job prints a per-platform proof summary and fails unless all three are confirmed. Read-only verification is retried within the existing bounded window; ambiguous write intents are never replayed. The configured FPL Buffer organization and channel identity remain authoritative; do not substitute another personal Buffer organization. GitHub failure annotations and job summaries expose missed or unconfirmed slots. The checked-in external watchdog is not an active deployment until an authorized host and repository-scoped credential are configured.

The scheduled three-report producer is also an approved recovery signal (successful scheduled main runs only). The coordinator retries a failed staging subprocess at most twice with the identical edition and existing durable per-destination intents; it stops before the original cutoff. Neither change moves any posting deadline or provides an independent external scheduler.
