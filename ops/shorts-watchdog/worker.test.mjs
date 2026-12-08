import test from "node:test";
import assert from "node:assert/strict";
import { activeSlots, healthyRunFor, inspectAndRecover } from "./worker.mjs";
import schedule from "./schedule.json" with { type: "json" };

const at = new Date("2026-12-08T10:30:00Z");
const reply = (runs = []) => Response.json({ workflow_runs: runs });
const okRun = {
  created_at: "2026-12-08T10:15:00Z", head_branch: "main", event: "schedule",
  status: "completed", conclusion: "success",
};
const fixture = () => {
  const sent = new Set(), results = [];
  const store = {
    async claim(keys) {
      return keys.filter(k => { if (sent.has(k)) return false; sent.add(k); return true; });
    },
    async record(keys, outcome) { results.push({ keys, outcome }); },
  };
  return { store, sent, results };
};

test("all original schedule entries retained and DST resolved in New York", () => {
  assert.equal(schedule.length, 14);
  assert.equal(activeSlots(at)[0].key, "2026-12-08/tuesday-transfer");
  assert.equal(activeSlots(new Date("2027-04-06T09:30:00Z"))[0].key, "2027-04-06/tuesday-transfer");
  assert.deepEqual(activeSlots(new Date("2026-12-08T08:55:00Z")), []);
  assert.equal(activeSlots(new Date("2026-12-08T11:15:00Z"))[0].key, "2026-12-08/tuesday-transfer");
  assert.equal(activeSlots(new Date("2026-12-08T13:15:00Z")).some(x => x.key.endsWith("/tuesday-transfer")), false);
  assert.deepEqual(activeSlots(new Date("2026-12-12T10:30:00Z")), []);
});
test("only a recent eligible scheduled main run suppresses recovery", () => {
  const [slot] = activeSlots(at);
  assert.equal(healthyRunFor(slot, [okRun], at), true);
  for (const row of [{ event: "pull_request" }, { event: "workflow_dispatch" }, { head_branch: "x" },
    { conclusion: "failure" }, { created_at: "2026-12-08T09:00:00Z" },
    { created_at: "2026-12-08T10:31:00Z" }]) {
    assert.equal(healthyRunFor(slot, [{ ...okRun, ...row }], at), false);
  }
});
test("default observation never changes GitHub or claims a dispatch", async () => {
  const { store, sent } = fixture();
  const result = await inspectAndRecover({ now: at, token: "test", enabled: false, store,
    request: async (_, opt) => { assert.equal(opt.method, undefined); return reply(); } });
  assert.equal(result.status, "observe-missing-primary");
  assert.equal(sent.size, 0);
});
test("enabled uses only approved main recovery input; persists an ambiguous attempt", async () => {
  const { store, results } = fixture();
  let writes = 0;
  const request = async (url, opt) => {
    assert(url.startsWith("https://api.github.com/repos/mukundacity-glitch/FPL-SHORTS-1/actions/workflows/weekly-publishing.yml/"));
    if (!opt.method) return reply();
    assert.equal(opt.method, "POST");
    assert.deepEqual(JSON.parse(opt.body), { ref: "main", inputs: { live: "true" } });
    writes++;
    throw new Error("simulated connection loss after submission");
  };
  const args = { now: at, token: "test", enabled: true, store, request };
  assert.equal((await inspectAndRecover(args)).status, "dispatch-uncertain");
  assert.equal((await inspectAndRecover(args)).status, "already-attempted");
  assert.equal(writes, 1);
  assert.equal(results.length, 1);
});
test("authentication and malformed provider feed fail without a write", async () => {
  for (const r of [new Response(null, { status: 403 }), Response.json({ workflow_runs: "bad" }),
    reply([{ created_at: "bad" }])]) {
    const { store, sent } = fixture();
    const result = await inspectAndRecover({ now: at, token: "test", enabled: true, store,
      request: async (_, opt) => { assert.equal(opt.method, undefined); return r; } });
    assert(["cannot-verify-runs", "invalid-run-feed"].includes(result.status));
    assert.equal(sent.size, 0);
  }
});
test("a 204 is a dispatch acceptance, not a social receipt", async () => {
  const { store, results } = fixture();
  const result = await inspectAndRecover({ now: at, token: "test", enabled: true, store,
    request: async (_, opt) => opt.method ? new Response(null, { status: 204 }) : reply() });
  assert.equal(result.status, "dispatch-accepted");
  assert.equal(result.httpStatus, 204);
  assert.equal(results[0].outcome.status, "dispatch-accepted");
});

test("Instagram has its own release tick; a too-early GitHub run cannot hide it", () => {
  const due = new Date("2026-12-08T14:00:00Z");
  const target = activeSlots(due).find(s => s.key.endsWith("tuesday-transfer/instagram"));
  assert.equal(target.minutesOpen, 15);
  assert.equal(healthyRunFor(target, [{ ...okRun, created_at: "2026-12-08T13:40:00Z" }], due), false);
  assert.equal(healthyRunFor(target, [{ ...okRun, created_at: "2026-12-08T13:52:00Z" }], due), true);
  assert.equal(activeSlots(new Date("2026-12-08T14:12:00Z"))
    .some(s => s.key.endsWith("tuesday-transfer/instagram")), false);
});
