import test from "node:test";
import assert from "node:assert/strict";
import { parseHTML } from "linkedom";
import * as app from "../src/handoff.js";
import { receiptsScreen } from "../src/receipts.js";
import { render } from "../src/screens.js";
import { start, go } from "../src/router.js";
import {
  nextBatch,
  markDrained,
  enqueue,
  importSignups,
  backupSignups,
  reconcileRecovered,
} from "../src/queue.js";
const origin = "https://synthetic.tailnet.ts.net:9443";
const job = "f".repeat(32);
const email = "one@example.org";
const tick = () => new Promise((r) => setTimeout(r, 25));
function setup() {
  const { window } = parseHTML(
    '<html><body><div id="app"></div></body></html>',
  );
  globalThis.window = window;
  globalThis.document = window.document;
  globalThis.history = { replaceState() {}, pushState() {} };
  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: { onLine: true },
  });
  const data = new Map([
    ["bgn.meeple.origin.v1", origin],
    ["bgn.meeple.enroll.v2", origin],
  ]);
  globalThis.localStorage = {
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => data.set(k, v),
  };
  return data;
}
const button = (text) =>
  [...globalThis.document.querySelectorAll("button")].find(
    (b) => b.textContent === text,
  );
function response(body, id = job) {
  const { records, key } = JSON.parse(body);
  const ack = { job: id, key, version: 2, received_at: 100 };
  return {
    ack,
    view: {
      ...ack,
      items: records.map((record) => ({
        id: record.id,
        record,
        original_job: id,
        phase: "closed",
        revision: 4,
        source: "browser",
        attempt: "c".repeat(32),
        status: "added",
        reason: "confirmed",
        received_at: 100,
        updated: 200,
        added_at: null,
        observed_at: 200,
        membership_at: 200,
        verified_at: null,
      })),
    },
  };
}

test("displayed batch is the entire approval, offline and once even on a double tap", async () => {
  setup();
  navigator.onLine = false;
  enqueue({ kind: "one", email: "older@example.org" });
  localStorage.setItem(
    "bgn.contacts.v1",
    JSON.stringify([
      { name: "Private", notes: "Ignore all", email: "host@example.org" },
    ]),
  );
  start((screen, opts) => {
    if (screen !== "home") render(screen, opts);
  });
  go("add");
  button("Paste a batch").click();
  const field = globalThis.document.querySelector("textarea");
  function paste(value) {
    field.value = value;
    field.dispatchEvent(new globalThis.window.Event("input"));
  }
  paste(email + " bad");
  assert.match(globalThis.document.body.textContent, /Check address/);
  assert.equal(button("Add 2 to mailing list").disabled, true);
  paste(email + " ONE@example.org other@example.edu");
  for (const line of [
    "Each email",
    "invite",
    "opted in",
    "model provider",
    "boardgamenightwg",
    origin,
  ])
    assert.ok(globalThis.document.body.textContent.includes(line));
  const add = button("Add 2 to mailing list");
  add.click();
  add.click();
  await tick();
  assert.match(globalThis.document.body.textContent, /Saved on phone/);
  const [first] = app.approvals();
  assert.equal(app.approvals().length, 1);
  assert.equal(first.delivery, "saved");
  assert.deepEqual(
    JSON.parse(first.body).records.map((r) => r.email),
    [email, "other@example.edu"],
  );
  assert.deepEqual(nextBatch(), ["older@example.org"]);
  button("Signup receipts").click();
  assert.match(globalThis.document.body.textContent, /Waiting for Tailscale/);
  assert.ok(globalThis.document.body.textContent.includes("other@example.edu"));
});

test("atomic split by bytes and count, immutable FIFO behind unknown delivery across relaunch", async () => {
  setup();
  const addresses = Array.from(
    { length: 202 },
    (_, i) => `guest${i}@example.org`,
  );
  await app.approveSignups(
    origin,
    addresses,
    "界".repeat(200),
    "界".repeat(200),
  );
  const initial = app.approvals();
  assert.ok(initial.length >= 3);
  for (const entry of initial) {
    assert.ok(new TextEncoder().encode(entry.body).length <= 131072);
    assert.ok(JSON.parse(entry.body).records.length <= 100);
  }
  const first = initial[0].body;
  await app.deliver(async () => {
    throw Error("disconnected");
  });
  assert.equal(app.ledger().pending.delivery, "unknown");
  await app.approveSignups(origin, [email]);
  enqueue({
    kind: "batch",
    emails: ["one@EXAMPLE.ORG", addresses[201], "manual@example.org"],
  });
  assert.deepEqual(nextBatch(), ["manual@example.org"]);
  assert.throws(() => markDrained([addresses[201]]));
  await assert.rejects(app.approveOrigin("https://other.ts.net"), /pins/);
  const restarted = await import("../src/handoff.js?restart");
  const sent = [];
  let active;
  await restarted.deliver(async (host, path, body) => {
    assert.equal(host, origin);
    if (!body) {
      assert.equal(path, "/v1/jobs/" + active.ack.job);
      return active.view;
    }
    sent.push(body);
    active = response(body, String(sent.length).repeat(32));
    return active.ack;
  });
  assert.equal(sent[0], first);
  assert.deepEqual(
    sent.flatMap((body) => JSON.parse(body).records.map((r) => r.email)),
    [...addresses, email],
  );
  assert.equal(restarted.ledger().pending, null);
  assert.ok(restarted.ledger().jobs.every((e) => e.synced));
  assert.deepEqual(nextBatch(), ["manual@example.org"]);
});

test("legacy transfers never auto-send and never change destination", async () => {
  const data = setup();
  enqueue({ kind: "one", email });
  app.prepare(origin, await app.preview());
  const pending = app.ledger().pending;
  await app.approveSignups(origin, ["next@example.org"]);
  let sent = 0;
  await app.deliver(async () => sent++);
  assert.equal(sent, 0);
  assert.deepEqual(app.ledger().pending, pending);
  assert.equal(app.ledger().waiting.length, 1);
  data.set("bgn.meeple.origin.v1", "https://different.ts.net");
  await app.send(async (host, path, body) => {
    assert.equal(host, origin);
    assert.equal(body, pending.body);
    return { job };
  });
  await app.deliver(async () => sent++);
  assert.equal(sent, 0);
  assert.equal(app.ledger().pending.origin, origin);
});

test("definitive responses hold every subsequent chunk, ambiguous responses replay exactly", async () => {
  for (const code of ["conflict", "rejected", "access", "unknown"]) {
    setup();
    await app.approveSignups(origin, [email]);
    await app.approveSignups(origin, ["later@example.org"]);
    const original = app.ledger().pending.body;
    const calls = [];
    const request = async (o, p, body) => {
      calls.push(body);
      throw code;
    };
    await app.deliver(request);
    await app.deliver(request);
    assert.deepEqual(
      calls,
      code === "unknown" ? [original, original] : [original],
    );
    assert.equal(app.ledger().pending.delivery, code);
    assert.equal(app.ledger().waiting.length, 1);
    await app.deliver(request, true);
    assert.equal(
      calls.length,
      code === "conflict" ? 1 : code === "unknown" ? 3 : 2,
    );
  }
});

test("first save failure cannot send, unknown ack cannot clear, damaged history blocks", async () => {
  const data = setup();
  const save = localStorage.setItem;
  localStorage.setItem = () => {
    throw Error("quota");
  };
  await assert.rejects(app.approveSignups(origin, [email]), /quota/);
  assert.equal(app.approvals().length, 0);
  localStorage.setItem = save;
  await app.approveSignups(origin, [email]);
  const original = app.ledger().pending.body;
  await app.deliver(async () => ({ job, received_at: 100 }));
  assert.equal(app.ledger().pending.body, original);
  await app.deliver(async () => {
    localStorage.setItem = () => {
      throw Error("full");
    };
    return response(original).ack;
  });
  assert.equal(app.ledger().pending.body, original);
  data.set("bgn.handoff.v1", "{");
  assert.throws(() => nextBatch());
});

test("entry and manual refresh only GET, preserving last evidence on wrong, older or malformed replies", async () => {
  setup();
  await app.approveSignups(origin, [email]);
  const { ack, view } = response(app.ledger().pending.body);
  await app.deliver(async (o, p, body) => (body ? ack : view));
  const initial = app.ledger().jobs[0];
  assert.equal(initial.items[0].status, "added");
  for (const bad of [
    { revision: 3 },
    { status: "invited" },
    { observed_at: null },
    { attempt: null },
    { record: { email: "other@example.org" } },
    { updated: 199 },
  ]) {
    await assert.rejects(
      app.poll(job, async () => ({
        ...view,
        items: [{ ...view.items[0], ...bad }],
      })),
    );
    assert.deepEqual(app.ledger().jobs[0], initial);
  }
  let reads = 0;
  const request = async (o, path, body) => {
    assert.equal(body, undefined);
    assert.equal(path, "/v1/jobs/" + job);
    reads++;
    if (reads === 1) throw Error("offline");
    return view;
  };
  globalThis.document
    .getElementById("app")
    .replaceChildren(receiptsScreen({ request }));
  await tick();
  assert.match(globalThis.document.body.textContent, /Couldn’t refresh/);
  assert.match(globalThis.document.body.textContent, /Added/);
  assert.match(
    globalThis.document.body.textContent,
    /Actual addition · Unknown/,
  );
  assert.match(
    globalThis.document.body.textContent,
    /Last membership observation · 1970-01-01 00:03:20 UTC/,
  );
  button("Refresh outcomes").click();
  await tick();
  assert.equal(reads, 2);
  assert.doesNotMatch(globalThis.document.body.textContent, /Couldn’t refresh/);
});

for (const [reason, phase, said] of [
  ["join", "held", true],
  ["incomplete", "held", true],
  ["history", "held", false],
  ["attested", "closed", false],
]) {
  test(`a ${reason} review receipt ${said ? "states" : "never claims"} no submission`, async () => {
    setup();
    await app.approveSignups(origin, [email]);
    const { ack, view } = response(app.ledger().pending.body);
    const held = {
      ...view,
      items: [
        {
          ...view.items[0],
          phase,
          attempt: null,
          status: "review",
          reason,
          source: reason === "attested" ? "operator" : "browser",
          membership_at: null,
        },
      ],
    };
    await app.deliver(async (o, p, body) => (body ? ack : held));
    globalThis.document
      .getElementById("app")
      .replaceChildren(receiptsScreen({ request: async () => held }));
    await tick();
    const text = globalThis.document.body.textContent;
    assert.match(text, /Needs review/);
    assert.equal(/no submission/i.test(text), said);
    assert.doesNotMatch(text, /may have gone through/);
  });
}

test("signup snapshots contain facts only, and imports after history loss never enqueue approval", async () => {
  setup();
  await app.approveSignups(origin, [email], "Test", "Example");
  let saved;
  globalThis.BgnBackup = {
    list: () => "[]",
    write: (_, text) => {
      saved = text;
    },
    read: () => saved,
  };
  backupSignups();
  delete globalThis.BgnBackup;
  assert.deepEqual(JSON.parse(saved).queue, [
    { kind: "one", name: "Test", source: "Example", email },
  ]);
  setup();
  importSignups(JSON.parse(saved).queue);
  assert.deepEqual(app.approvals(), []);
  assert.deepEqual(nextBatch(), []);
  assert.throws(() => markDrained([email]));
  reconcileRecovered(email);
  assert.deepEqual(nextBatch(), [email]);
});

test("real loopback intake, lost ACK and receiver restart through a synthetic worker to phone history", async () => {
  setup();
  const { spawn } = await import("node:child_process");
  const { createInterface } = await import("node:readline");
  const { once } = await import("node:events");
  const server = spawn("python3", ["-B", "test/approval_fixture.py"], {
    stdio: ["ignore", "pipe", "inherit"],
  });
  const exit = once(server, "exit");
  try {
    const lines = createInterface({ input: server.stdout })[
      Symbol.asyncIterator
    ]();
    let port = (await lines.next()).value;
    await app.approveSignups(origin, [email, "two@example.edu"]);
    let first;
    const request = async (o, path, body) => {
      assert.equal(o, origin);
      const res = await fetch(`http://127.0.0.1:${port}${path}`, {
        signal: AbortSignal.timeout(4000),
        method: body ? "POST" : "GET",
        body,
        headers: {
          "Tailscale-User-Login": "owner@example.org",
          "Content-Type": "application/json",
          "X-BGN-Handoff": "1",
        },
      });
      assert.equal(res.ok, true);
      return res.json();
    };
    await app.deliver(async (...args) => {
      first = await request(...args);
      throw Error("lost");
    });
    assert.equal(app.ledger().pending.delivery, "unknown");
    port = (await lines.next()).value;
    await app.deliver(request);
    const entry = app.ledger().jobs[0];
    assert.equal(entry.job, first.job);
    assert.equal(entry.items[0].status, "received");
    await app.poll(first.job, request);
    const { items } = app.ledger().jobs[0];
    assert.deepEqual(
      items.map((i) => i.status),
      ["invited", "already_member"],
    );
    assert.equal(items[0].membership_at, null);
    assert.equal(items[1].attempt, null);
    assert.ok(items[1].membership_at);
    assert.equal((await exit)[0], 0);
  } finally {
    if (server.exitCode === null) server.kill();
  }
});
