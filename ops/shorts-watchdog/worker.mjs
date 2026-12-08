import schedule from "./schedule.json" with { type: "json" };

const API = "https://api.github.com/repos/mukundacity-glitch/FPL-SHORTS-1";
const WORKFLOW = `${API}/actions/workflows/weekly-publishing.yml`;
const NY = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23", weekday: "short",
});
const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MINUTE = 60_000;
const PRIMARY_GRACE = 15;
const MAX_RUN_AGE = 35;
const SUBMISSION_TTL = 10 * MINUTE;

export function activeSlots(now, rows = schedule) {
  const p = Object.fromEntries(NY.formatToParts(now).map(({ type, value }) => [type, value]));
  const minute = Number(p.hour) * 60 + Number(p.minute);
  return rows.flatMap(r => {
    if (r.weekday !== weekdays.indexOf(p.weekday)) return [];
    const open = r.hours[0] * 60 - r.leadMinutes;
    // Match the repository planner's latest eligible destination. An earlier
    // TikTok cutoff never moves or removes the original Facebook/Instagram time.
    const instagram = r.hours.at(-1) * 60;
    const close = instagram - r.cutoffMinutes;
    const key = `${p.year}-${p.month}-${p.day}/${r.name}`;
    if (minute >= open + PRIMARY_GRACE && minute < close) {
      return [{ key, minutesOpen: minute - open }];
    }
    // The planner will wait at most 15 minutes for Meta. A run earlier than
    // that cannot be counted as an Instagram release opportunity.
    if (minute >= instagram && minute < instagram + 10) {
      return [{ key: key + "/instagram", minutesOpen: minute - instagram + 15 }];
    }
    return [];
  });
}

export function healthyRunFor(slot, runs, now) {
  return runs.some(r => {
    if (!r || r.head_branch !== "main" || r.event !== "schedule") return false;
    const start = Date.parse(r.created_at);
    const age = (now - start) / MINUTE;
    return age >= 0 && age <= Math.min(slot.minutesOpen, MAX_RUN_AGE) &&
      (["queued", "requested", "pending", "waiting", "in_progress"].includes(r.status) ||
       (r.status === "completed" && r.conclusion === "success"));
  });
}

function headers(token) {
  return {
    "Authorization": `Bearer ${token}`, "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "FPL-Shorts-Recovery",
    "Content-Type": "application/json",
  };
}

export async function inspectAndRecover({ now, token, enabled, store, request = fetch }) {
  if (!(now instanceof Date) || !Number.isFinite(now.getTime())) throw new Error("Invalid clock");
  const slots = activeSlots(now);
  if (!slots.length) return { status: "outside-staging", candidateCount: 0 };
  if (!token || typeof token !== "string") return { status: "missing-github-auth", candidateCount: slots.length };

  const options = { headers: headers(token), redirect: "error", signal: AbortSignal.timeout(8_000) };
  let listed;
  try {
    const r = await request(`${WORKFLOW}/runs?branch=main&per_page=30`, options);
    if (!r.ok) return { status: "cannot-verify-runs", httpStatus: r.status, candidateCount: slots.length };
    listed = (await r.json()).workflow_runs;
  } catch {
    return { status: "cannot-verify-runs", candidateCount: slots.length };
  }
  // Do not dispatch when visibility is ambiguous or the provider's schema changed.
  if (!Array.isArray(listed) || listed.some(r => !r || !Number.isFinite(Date.parse(r.created_at)))) {
    return { status: "invalid-run-feed", candidateCount: slots.length };
  }
  const missing = slots.filter(s => !healthyRunFor(s, listed, now));
  if (!missing.length) return { status: "primary-run-seen", candidateCount: 0 };
  if (!enabled) return { status: "observe-missing-primary", candidateCount: missing.length, slots: missing.map(s => s.key) };

  // Record intent first, in one atomic transaction. A timeout, malformed reply,
  // or process restart can never cause a second POST for these slot keys.
  const claimed = await store.claim(missing.map(s => s.key), now.getTime());
  if (!claimed.length) return { status: "already-attempted", candidateCount: missing.length };

  let outcome;
  try {
    const r = await request(`${WORKFLOW}/dispatches`, {
      ...options, method: "POST", signal: AbortSignal.timeout(8_000),
      body: JSON.stringify({ ref: "main", inputs: { live: "true" } }),
    });
    outcome = {
      status: (r.status === 200 || r.status === 204) ? "dispatch-accepted"
        : (r.status >= 500 ? "dispatch-uncertain" : "dispatch-rejected"),
      httpStatus: r.status,
    };
  } catch {
    outcome = { status: "dispatch-uncertain" };
  }
  await store.record(claimed, { ...outcome, at: now.getTime() });
  return { ...outcome, candidateCount: claimed.length, slots: claimed };
}

export class RecoveryLedger {
  constructor(ctx, env) {
    this.ctx = ctx;
    this.env = env;
  }

  async fetch(req) {
    if (req.method !== "POST" || new URL(req.url).pathname !== "/tick") {
      return new Response(null, { status: 405 });
    }
    const store = {
      claim: (keys, at) => this.ctx.storage.transaction(async tx => {
        const claimed = [];
        // Serialize dispatches even if adjacent reports' windows overlap.
        const busy = await tx.get("last-dispatch");
        if (busy != null && at - busy < SUBMISSION_TTL) return claimed;
        for (const key of keys) {
          if (!(await tx.get(key))) {
            await tx.put(key, { status: "dispatch-intent", at });
            claimed.push(key);
          }
        }
        if (claimed.length) await tx.put("last-dispatch", at);
        return claimed;
      }),
      record: (keys, result) => this.ctx.storage.put(Object.fromEntries(keys.map(k => [k, result]))),
    };
    const outcome = await inspectAndRecover({
      now: new Date(), store, token: this.env.GITHUB_ACTIONS_TOKEN,
      enabled: this.env.ENABLE_SHORTS_RECOVERY === "true",
    });
    // No credentials, upstream bodies or provider private data enter the logs.
    console.log(JSON.stringify(outcome));
    return Response.json(outcome);
  }
}

export default {
  async scheduled(_event, env) {
    const ledger = env.RECOVERY_LEDGER.get(env.RECOVERY_LEDGER.idFromName("shorts-main"));
    const r = await ledger.fetch("https://shorts-recovery.internal/tick", { method: "POST" });
    if (!r.ok) throw new Error(`Recovery ledger HTTP ${r.status}`);
  },
};
