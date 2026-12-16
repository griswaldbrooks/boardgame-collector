// Legacy intake and explicit enrollment share the durable outbox (ADRs 0010, 0013).
import { invoke } from "@tauri-apps/api/core";

import { outcomes, transfer } from "./receipt-copy.js";

const APPROVAL = "enroll_with_invitation_fallback";
const KEY = "bgn.handoff.v1";
const JOB = /^[a-f0-9]{32}$/;
const ID = /^[a-f0-9]{64}$/;
const validJob = (value) => typeof value === "string" && JOB.test(value);
const LIMIT = 128 * 1024;
const STATES = [
  "received",
  "added",
  "already_member",
  "invitation_required",
  "blocked",
  "needs_verification",
];

export function validOrigin(value) {
  if (
    typeof value !== "string" ||
    !/^https:\/\/[a-z0-9-]+(?:\.[a-z0-9-]+)*\.ts\.net(?::[0-9]+)?\/?$/.test(
      value,
    )
  )
    throw Error(
      "Use an HTTPS Tailscale .ts.net origin only, without path or credentials.",
    );
  return new URL(value).origin;
}

function fields(kind, value, checkEmail = false) {
  const limits =
    kind === "signup"
      ? { email: 254, name: 200, source: 200 }
      : { name: 200, email: 254, phone: 100, notes: 2000, tag: 200 };
  const result = { kind };
  for (const [key, bound] of Object.entries(limits)) {
    const text = value[key] ?? "";
    if (
      typeof text !== "string" ||
      text.length > bound ||
      [...text].some((c) => c.charCodeAt(0) < 32 && !["\n", "\t"].includes(c))
    )
      throw Error(
        `Invalid ${key}: use text up to ${bound} characters without control characters. Original kept; nothing sent.`,
      );
    result[key] =
      kind === "signup" && key === "email" ? text.trim().toLowerCase() : text;
  }
  // Match the receiver boundary, not capture's deliberately permissive parser.
  if (
    checkEmail &&
    kind === "signup" &&
    // Python's Unicode whitespace also includes NEL (U+0085).
    !/^[^\s@\u0085]+@[^\s@\u0085]+\.[^\s@\u0085]+$/.test(result.email)
  )
    throw Error(
      "Invalid signup email: use one plain address (person@example.org), without display names or internal whitespace. Original kept; capture a corrected signup separately.",
    );
  if (kind === "contact" && !result.name.trim())
    throw Error("Invalid contact name; nothing sent.");
  return result;
}

function validateBatch(body, checkEmail = false) {
  const value = JSON.parse(body);
  if (
    ![1, 2].includes(value.version) ||
    (value.version === 2 &&
      (value.approval !== APPROVAL || Object.keys(value).length !== 4)) ||
    !validJob(value.key) ||
    !Array.isArray(value.records) ||
    !value.records.length ||
    value.records.length > 100 ||
    new TextEncoder().encode(body).length > LIMIT
  )
    throw Error("Invalid transfer batch.");
  const seen = new Set();
  for (const r of value.records) {
    if (
      (value.version === 2 &&
        (r.kind !== "signup" ||
          !plainAddress(r.email) ||
          Object.keys(r).length !== 5)) ||
      typeof r.id !== "string" ||
      !ID.test(r.id) ||
      seen.has(r.id) ||
      !["signup", "contact"].includes(r.kind)
    )
      throw Error("Invalid transfer record.");
    fields(r.kind, r, checkEmail);
    seen.add(r.id);
  }
  return value;
}

export function ledger() {
  const text = localStorage.getItem(KEY);
  if (text === null)
    return { version: 1, pending: null, jobs: [], waiting: [] };
  const value = JSON.parse(text);
  if (
    value?.version !== 1 ||
    !Array.isArray(value.jobs) ||
    !("pending" in value)
  )
    throw Error("Unreadable Meeple transfer history; nothing changed.");
  if (!("waiting" in value)) value.waiting = [];
  if (!Array.isArray(value.waiting) || (!value.pending && value.waiting.length))
    throw Error("Unreadable queue.");
  for (const entry of entries(value)) {
    validOrigin(entry.origin);
    // Keep legacy pending bytes readable under the new validation rules.
    const envelope = validateBatch(entry.body);
    if (value.jobs.includes(entry)) {
      if (!validJob(entry.job) || !Array.isArray(entry.items))
        throw Error("Unreadable Meeple receipt.");
    } else if (envelope.version === 2) {
      if (
        !Object.hasOwn(transfer, entry.delivery) ||
        entry.origin !== value.pending.origin
      )
        throw Error("Unreadable approval.");
    } else if (entry !== value.pending) throw Error("Invalid queued transfer.");
  }
  return value;
}
const save = (value) => {
  localStorage.setItem(KEY, JSON.stringify(value));
  globalThis.window?.dispatchEvent?.(new window.Event("meeple-change"));
};

function timestamp(value) {
  if (value == null) return null; // Old receivers have no timestamp fields.
  if (!Number.isSafeInteger(value) || value < 0 || value > 8640000000000)
    throw Error("Invalid receiver timestamp.");
  return value;
}

// Called synchronously by manual drain, including stale confirmation screens.
export function delegatedEmails() {
  const state = ledger();
  return new Set(
    entries(state).flatMap((e) =>
      JSON.parse(e.body)
        .records.filter((r) => r.kind === "signup")
        .map((r) => r.email.trim().toLowerCase()),
    ),
  );
}

export async function preview() {
  const state = ledger();
  const queue = JSON.parse(localStorage.getItem("bgn.adds.v1") ?? "[]");
  const contacts = JSON.parse(localStorage.getItem("bgn.contacts.v1") ?? "[]");
  if (!Array.isArray(queue) || !Array.isArray(contacts))
    throw Error("Unreadable local records; nothing sent.");
  const records = queue.flatMap((it) =>
    (it?.kind === "batch" && Array.isArray(it.emails)
      ? it.emails
      : [it?.email]
    ).map((email) => ({ ...it, kind: "signup", email })),
  );
  records.push(...contacts.map((c) => ({ ...c, kind: "contact" })));
  const known = new Set(
    entries(state).flatMap((e) => JSON.parse(e.body).records.map((r) => r.id)),
  );
  const result = [];
  for (const raw of records) {
    let r;
    try {
      r = fields(raw.kind, raw, true);
    } catch (e) {
      // Ineligible capture is still visible, never truncated, rewritten or delegated.
      result.push({
        ...Object.fromEntries(
          Object.entries(raw).filter(([k]) =>
            [
              "kind",
              "email",
              "name",
              "source",
              "phone",
              "notes",
              "tag",
            ].includes(k),
          ),
        ),
        error: e.message,
      });
      continue;
    }
    const { id } = await identify(r);
    if (!known.has(id)) result.push({ id, ...r });
    known.add(id);
  }
  return result;
}

export function prepare(origin, records) {
  const state = ledger();
  if (state.pending)
    throw Error(
      "Resolve pending transfer before selecting another batch or destination.",
    );
  const body = JSON.stringify({
    version: 1,
    key: crypto.randomUUID().replaceAll("-", ""),
    records,
  });
  validateBatch(body, true);
  state.pending = { origin: validOrigin(origin), body };
  save(state); // Must succeed before network; frozen body + endpoint in one write.
}

export async function nativeRequest(origin, path, body) {
  validOrigin(origin);
  if (!globalThis.window?.__TAURI_INTERNALS__)
    throw Error("Sending requires the installed app with Tailscale connected.");
  return JSON.parse(
    await invoke("meeple_request", { origin, path, body: body ?? null }),
  );
}

export async function approveOrigin(origin) {
  const normalized = validOrigin(origin);
  const current = ledger();
  if (current.pending && current.pending.origin !== normalized)
    throw Error("Pending transfer pins its destination; retry it first.");
  if (!globalThis.window?.__TAURI_INTERNALS__)
    throw Error("Endpoint approval requires the installed app.");
  await invoke("meeple_approve_origin", { origin: normalized });
  localStorage.setItem("bgn.meeple.origin.v1", normalized);
  localStorage.setItem("bgn.meeple.enroll.v2", normalized);
  return normalized;
}

let sending = false;
export async function send(request = nativeRequest) {
  return postPending(request);
}

async function postPending(request, approvedBody) {
  if (sending) throw Error("Transfer already in progress.");
  const state = ledger();
  if (!state.pending) throw Error("No pending transfer.");
  sending = true;
  try {
    const pending = state.pending;
    const envelope = JSON.parse(pending.body);
    if (envelope.version === 2 && approvedBody !== pending.body)
      throw Error("Use Signup receipts.");
    const result = await request(pending.origin, "/v1/jobs", pending.body);
    if (
      envelope.version === 2 &&
      (result?.version !== 2 ||
        result.key !== envelope.key ||
        result.received_at == null)
    )
      throw Error("Mismatched approval receipt");
    if (!validJob(result?.job))
      throw Error("Invalid receipt; retry the same batch.");
    const received_at = timestamp(result.received_at);
    const latest = ledger();
    if (
      latest.pending?.body !== pending.body ||
      latest.pending.origin !== pending.origin
    )
      throw Error("Pending transfer changed; reconcile before retry.");
    if (latest.jobs.some((e) => e.job === result.job)) throw Error("conflict");
    latest.jobs.push({
      origin: pending.origin,
      body: pending.body,
      job: result.job,
      received_at,
      items: JSON.parse(pending.body).records.map((r) => ({
        id: r.id,
        status: r.kind === "signup" ? "received" : "stored_contact",
        ...(envelope.version === 2
          ? { reason: "waiting", source: "receiver" }
          : { evidence: "" }),
      })),
    });
    latest.pending = latest.waiting.shift() ?? null;
    save(latest); // Failure retains original on-disk batch and blocks false success.
    return result.job;
  } finally {
    sending = false;
  }
}

export async function poll(job, request = nativeRequest) {
  const state = ledger();
  const entry = state.jobs.find((e) => e.job === job);
  if (!entry) throw Error("Unknown local receipt.");
  const response = await request(entry.origin, "/v1/jobs/" + job);
  const records = JSON.parse(entry.body).records;
  if (
    response?.job !== job ||
    !Array.isArray(response.items) ||
    response.items.length !== records.length ||
    new Set(response.items.map((r) => r.id)).size !== records.length
  )
    throw Error("Mismatched status response.");
  if (approved(entry)) {
    const latest = ledger();
    const current = latest.jobs.find((e) => e.job === job);
    if (current.body !== entry.body || current.origin !== entry.origin)
      throw Error("Changed approval");
    current.items = verifiedItems(response, current, records);
    current.synced = now();
    current.stale = false;
    save(latest);
    return response;
  }
  for (const item of response.items) {
    const record = records.find((r) => r.id === item.id);
    if (
      !record ||
      !(record.kind === "signup" ? STATES : ["stored_contact"]).includes(
        item.status,
      ) ||
      typeof item.evidence !== "string" ||
      item.evidence.length > 2000
    )
      throw Error("Invalid item outcome.");
    for (const key of ["received_at", "added_at", "verified_at", "updated"])
      timestamp(item[key]);
  }
  const received_at = timestamp(response.received_at);
  // Reload after await: concurrent new capture/send must not be rolled back by polling.
  const latest = ledger();
  const current = latest.jobs.find((e) => e.job === job);
  current.received_at = received_at ?? current.received_at ?? null;
  current.items = response.items.map((item) => {
    const previous = current.items.find((r) => r.id === item.id);
    return {
      id: item.id,
      status: item.status,
      evidence: item.evidence,
      ...Object.fromEntries(
        ["received_at", "added_at", "verified_at", "updated"].map((key) => [
          key,
          item[key] ?? previous?.[key] ?? null,
        ]),
      ),
    };
  });
  save(latest);
  return response;
}

export function plainAddress(email) {
  return (
    typeof email === "string" &&
    email.length <= 254 &&
    email.split("@")[0].length <= 64 &&
    /^[A-Za-z0-9_+%-]+(?:\.[A-Za-z0-9_+%-]+)*@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$/.test(
      email,
    )
  );
}

function entries(state) {
  return [
    ...state.jobs,
    ...(state.pending ? [state.pending] : []),
    ...state.waiting,
  ];
}

export const approved = (entry) =>
  !!entry && JSON.parse(entry.body).version === 2;

export function approvals(state = ledger()) {
  return entries(state).filter(approved);
}

export function enrollmentOrigin() {
  const origin = localStorage.getItem("bgn.meeple.origin.v1");
  if (!origin || origin !== localStorage.getItem("bgn.meeple.enroll.v2"))
    return null;
  return validOrigin(origin);
}

async function identify(record) {
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(JSON.stringify(record)),
  );
  const id = [...new Uint8Array(digest)]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
  return { id, ...record };
}

// Only the final Add tap calls this. Freeze every chunk in ONE storage write.
// Captures live in the frozen records, without an intermediate manual-drain window.
export async function approveSignups(origin, emails, name = "", source = "") {
  if (!origin || origin !== enrollmentOrigin()) throw Error("destination");
  const records = await Promise.all(
    emails.map((email) => {
      if (!plainAddress(email)) throw Error("address");
      return identify(fields("signup", { email, name, source }, true));
    }),
  );
  if (
    !records.length ||
    new Set(records.map((r) => r.email)).size !== records.length
  )
    throw Error("address");
  const state = ledger();
  if (
    origin !== enrollmentOrigin() ||
    (state.pending && state.pending.origin !== origin)
  )
    throw Error("destination");
  const targets = new Set(records.map((r) => r.email));
  if (
    state.jobs.some(
      (e) =>
        e.origin !== origin &&
        JSON.parse(e.body).records.some(
          (r) =>
            r.kind === "signup" && targets.has(r.email.trim().toLowerCase()),
        ),
    )
  )
    throw Error("destination");
  const encoder = new TextEncoder();
  let index = 0;
  while (index < records.length) {
    const envelope = {
      version: 2,
      approval: APPROVAL,
      key: crypto.randomUUID().replaceAll("-", ""),
      records: records.slice(index, index + 100),
    };
    let body = JSON.stringify(envelope);
    while (encoder.encode(body).length > LIMIT && envelope.records.length > 1) {
      envelope.records.pop();
      body = JSON.stringify(envelope);
    }
    validateBatch(body, true);
    const entry = { origin, body, delivery: "saved" };
    if (state.pending) state.waiting.push(entry);
    else state.pending = entry;
    index += envelope.records.length;
  }
  save(state);
}

const now = () => Math.floor(Date.now() / 1000);
const definite = ["access", "rejected", "conflict"];
let draining = false;

// Never replay an unacknowledged legacy transfer in the background.
export async function deliver(request = nativeRequest, manual = false) {
  if (draining || sending) return;
  draining = true;
  try {
    while (true) {
      const state = ledger();
      const head = state.pending;
      if (
        !approved(head) ||
        head.origin !== enrollmentOrigin() ||
        (definite.includes(head.delivery) && !manual) ||
        head.delivery === "conflict" ||
        globalThis.navigator?.onLine === false ||
        globalThis.document?.hidden
      )
        return;
      manual = false;
      // A crash from this point on must be described as unknown delivery.
      head.delivery = "unknown";
      save(state);
      let job;
      try {
        job = await postPending(request, head.body);
      } catch (error) {
        const latest = ledger();
        const code = error?.message ?? error;
        if (latest.pending?.body === head.body && definite.includes(code)) {
          latest.pending.delivery = code;
          save(latest);
        }
        return;
      }
      await refreshJob(job, request);
    }
  } finally {
    draining = false;
  }
}

export async function refreshJob(job, request = nativeRequest) {
  try {
    await poll(job, request);
    return true;
  } catch (error) {
    const state = ledger();
    const entry = state.jobs.find((e) => e.job === job);
    if (entry) {
      entry.stale = (error?.message ?? error) === "missing" ? "missing" : true;
      save(state);
    }
    return false;
  }
}

export function startDelivery() {
  const resume = () => {
    void deliver().catch(() => {});
  };
  window.addEventListener("online", resume);
  document.addEventListener("visibilitychange", resume);
  // Tailscale may reconnect without a WebView 'online' event.
  setInterval(resume, 60000);
  resume();
}

function verifiedItems(response, entry, records) {
  const body = JSON.parse(entry.body);
  if (
    response.version !== 2 ||
    response.key !== body.key ||
    timestamp(response.received_at) !== entry.received_at
  )
    throw Error("Mismatched approval");
  return records.map((record) => {
    const row = response.items.find((r) => r.id === record.id);
    const previous = entry.items.find((i) => i.id === record.id);
    if (
      !row ||
      !Object.hasOwn(outcomes, row.status) ||
      !outcomes[row.status].slice(1).includes(row.reason) ||
      Object.keys(record).some((key) => row.record?.[key] !== record[key]) ||
      !validJob(row.original_job) ||
      !(row.attempt === null || validJob(row.attempt)) ||
      ![
        "queued",
        "historical",
        "checking",
        "possible",
        "paused",
        "closed",
        "held",
      ].includes(row.phase) ||
      !["receiver", "worker", "browser", "operator"].includes(row.source) ||
      !Number.isSafeInteger(row.revision) ||
      row.revision < (previous.revision ?? 0) ||
      (previous.attempt && previous.attempt !== row.attempt) ||
      (previous.original_job && previous.original_job !== row.original_job) ||
      ["attested", "withdrawn"].includes(row.reason) !==
        (row.source === "operator") ||
      (["confirmed", "sent", "unsent"].includes(row.reason) && !row.attempt)
    )
      throw Error("Invalid approval outcome");
    const {
      id,
      status,
      reason,
      original_job,
      attempt,
      phase,
      source,
      revision,
    } = row;
    const item = {
      id,
      status,
      reason,
      original_job,
      attempt,
      phase,
      source,
      revision,
    };
    for (const key of [
      "received_at",
      "added_at",
      "verified_at",
      "updated",
      "observed_at",
      "membership_at",
    ]) {
      if (!(key in row)) throw Error("Missing date");
      item[key] = timestamp(row[key]);
      if (
        previous[key] != null &&
        (item[key] == null ||
          (["added_at", "received_at"].includes(key)
            ? previous[key] !== item[key]
            : previous[key] > item[key]))
      )
        throw Error("Stale date");
    }
    if (
      item.updated == null ||
      (item.source === "browser" && item.observed_at == null) ||
      (previous.revision === revision &&
        Object.keys(item).some((k) => item[k] !== previous[k]))
    )
      throw Error("Stale outcome");
    return item;
  });
}
