import test from "node:test";
import assert from "node:assert/strict";

// Survives module reloads, like the device's localStorage survives a restart.
const store = new Map();
globalThis.localStorage = {
  getItem: (k) => store.get(k) ?? null,
  setItem: (k, v) => store.set(k, v),
};

let run = 0;
// A cold start: fresh module state, same persisted queue.
const relaunch = () => import(`../src/queue.js?run=${run++}`);
const reset = () => store.clear();

test("door submissions queue locally and survive a kill/relaunch", async () => {
  reset();
  const app = await relaunch();
  app.enqueue({ kind: "one", email: "alex@example.com", name: "Alex" });
  app.enqueue({ kind: "batch", emails: ["jo@example.com", "sam@example.com"] });

  // Offline the whole time — there is no handoff to attempt any more.
  const restarted = await relaunch();
  assert.deepEqual(
    restarted.pendingAddresses(),
    ["alex@example.com", "jo@example.com", "sam@example.com"],
    "capture order survives the restart",
  );
});

test("the drain batch is capped at 100; the rest stays queued", async () => {
  reset();
  const app = await relaunch();
  app.enqueue({
    kind: "batch",
    emails: Array.from({ length: 130 }, (_, i) => `guest${i}@example.com`),
  });

  const restarted = await relaunch();
  assert.equal(restarted.DRAIN_LIMIT, 100);
  assert.equal(
    restarted.nextBatch().length,
    100,
    "no mega-batch that could trip the throttle",
  );
  assert.equal(
    restarted.pendingAddresses().length,
    130,
    "the rest waits for the next batch",
  );
});

test("markDrained clears drained entries, rewrites a split batch, keeps the rest", async () => {
  reset();
  const app = await relaunch();
  app.enqueue({ kind: "one", email: "alex@example.com" });
  app.enqueue({
    kind: "batch",
    emails: ["jo@example.com", "sam@example.com", "kim@example.com"],
  });

  app.markDrained(["alex@example.com", "jo@example.com"]);
  const restarted = await relaunch();
  assert.deepEqual(restarted.pendingAddresses(), [
    "sam@example.com",
    "kim@example.com",
  ]);
});

test("manual blocks have no daily cap", async () => {
  reset();
  const app = await relaunch();
  const emails = Array.from({ length: 105 }, (_, i) => `guest${i}@example.com`);
  app.enqueue({ kind: "batch", emails });
  app.markDrained(emails.slice(0, 100));

  store.set("bgn.drainlog.v1", JSON.stringify({ n: 100 }));
  const restarted = await relaunch();
  assert.deepEqual(restarted.nextBatch(), emails.slice(100));
});

test("markDrained ignores addresses that were never queued", async () => {
  reset();
  const app = await relaunch();
  app.enqueue({ kind: "one", email: "alex@example.com" });
  app.markDrained(["ghost@example.com"]); // not in the queue

  assert.deepEqual(app.pendingAddresses(), ["alex@example.com"]);
});
