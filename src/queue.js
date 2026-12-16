// Local-only manual captures. Approved records live in the durable handoff.
import { writeSignupBackup, validSignups, mergeSignups } from "./backup.js";
import { delegatedEmails, approvals } from "./handoff.js";

const KEY = "bgn.adds.v1";

function load() {
  try {
    return JSON.parse(localStorage.getItem(KEY)) ?? [];
  } catch {
    return [];
  }
}

function save(queue) {
  localStorage.setItem(KEY, JSON.stringify(queue));
  setTimeout(backupSignups, 0);
}

function readableQueue() {
  const value = JSON.parse(localStorage.getItem(KEY) ?? "[]");
  if (!validSignups(value))
    throw new Error("Unreadable local signup queue; nothing changed.");
  return value;
}

export function importSignups(incoming) {
  const current = readableQueue();
  const merged = mergeSignups(current, incoming);
  const count = (queue) =>
    queue.reduce(
      (n, it) => n + (it.kind === "batch" ? it.emails.length : 1),
      0,
    );
  const added = count(merged) - count(current);
  if (added) {
    // A restored file cannot attest whether the receiver holds a target.
    for (const it of merged.slice(current.length)) it.recovered = true;
    save(merged);
  }
  return added;
}

export function backupSignups() {
  try {
    // A recovery file contains facts only, never approval or replay authority.
    const originals = approvals().flatMap((entry) =>
      JSON.parse(entry.body).records.map(({ email, name, source }) => ({
        kind: "one",
        email,
        name,
        source,
      })),
    );
    writeSignupBackup([...readableQueue(), ...originals]);
  } catch {
    /* Preserve unreadable local data. */
  }
}

export function enqueue(intent) {
  const next = [...readableQueue(), intent];
  if (!validSignups(next)) throw new Error("Invalid signup; nothing queued.");
  save(next);
}

// Every queued address, flat, in capture (FIFO) order.
export function pendingAddresses() {
  return load().flatMap((it) => (it.kind === "batch" ? it.emails : [it.email]));
}

// A copy block remains manageable. The next block is immediately available.
export const DRAIN_LIMIT = 100;
export function recoveredAddresses() {
  const held = delegatedEmails();
  return load()
    .filter((it) => it.recovered)
    .flatMap((it) => (it.kind === "batch" ? it.emails : [it.email]))
    .filter((email) => !held.has(email.trim().toLowerCase()));
}

// Called only after a private ledger check for this exact address. A
// concurrent delegation still wins, including at mark-drained time.
export function reconcileRecovered(email) {
  if (!recoveredAddresses().includes(email))
    throw Error("Check the private ledger first.");
  const next = readableQueue().flatMap((it) => {
    if (
      !it.recovered ||
      !(it.kind === "batch" ? it.emails : [it.email]).includes(email)
    )
      return [it];
    const rest = it.emails?.filter((e) => e !== email);
    const cleared = { kind: "one", email, name: it.name, source: it.source };
    return rest?.length ? [cleared, { ...it, emails: rest }] : [cleared];
  });
  save(next);
}

function withheld() {
  const held = delegatedEmails();
  for (const email of recoveredAddresses())
    held.add(email.trim().toLowerCase());
  return held;
}

export function manualAddresses() {
  const delegated = withheld();
  return pendingAddresses().filter(
    (e) => !delegated.has(e.trim().toLowerCase()),
  );
}
export const nextBatch = () => manualAddresses().slice(0, DRAIN_LIMIT);

export function markDrained(emails) {
  const delegated = withheld();
  if (emails.some((e) => delegated.has(e.trim().toLowerCase())))
    throw Error(
      "Meeple holds these signups; reconcile on host before manual action.",
    );
  const left = [...emails];
  const next = [];
  for (const it of readableQueue()) {
    if (it.kind === "batch") {
      const keep = it.emails.filter((e) => {
        const i = left.indexOf(e);
        if (i === -1) return true;
        left.splice(i, 1);
        return false;
      });
      if (keep.length) next.push({ ...it, emails: keep });
    } else {
      const i = left.indexOf(it.email);
      if (i === -1) next.push(it);
      else left.splice(i, 1);
    }
  }
  save(next);
}
