import { h, header } from "./ui.js";
import { back, go } from "./router.js";
import {
  approvals,
  approved,
  ledger,
  nativeRequest,
  deliver,
  refreshJob,
} from "./handoff.js";
import { outcomes, reasons, transfer } from "./receipt-copy.js";
import { dateLabel } from "./handoff-screen.js";

function rows(state) {
  return approvals(state)
    .reverse()
    .flatMap((entry) => {
      const body = JSON.parse(entry.body);
      return body.records.map((record, i) => {
        const item = entry.items?.find((r) => r.id === record.id);
        const status =
          item?.status ??
          (state.pending === entry ? entry.delivery : "waiting");
        const attention = [
          "review",
          "failed",
          "paused",
          "blocked",
          "inactive",
          "invitation_required",
          "access",
          "rejected",
          "conflict",
          "unknown",
        ].includes(status);
        return {
          entry,
          item,
          status,
          attention,
          email: record.email,
          id: body.key + i,
        };
      });
    })
    .sort((a, b) => Number(b.attention) - Number(a.attention));
}

function count(list) {
  const n = list.filter((r) => r.attention).length;
  const waiting = list.filter((r) => !r.item || r.status === "received").length;
  return [
    list.length + " signup" + (list.length === 1 ? "" : "s"),
    n ? n + (n === 1 ? " needs attention" : " need attention") : null,
    waiting ? waiting + " awaiting outcomes" : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

export function receiptCard() {
  const summary = h("span", { class: "action-sub" });
  const card = h(
    "button",
    { class: "action-card action-mail", onclick: () => go("receipts") },
    h("span", { class: "tile" }, "✓"),
    h(
      "span",
      { class: "action-text" },
      h("span", { class: "action-title" }, "Signup receipts"),
      summary,
    ),
    h("span", { class: "action-chevron" }, "›"),
  );
  watch(card, () => {
    try {
      const list = rows(ledger());
      summary.textContent = list.length
        ? count(list)
        : "Track each mailing list approval";
    } catch {
      summary.textContent = "History unavailable. Check the private ledger.";
    }
  });
  return card;
}

function watch(root, paint) {
  paint();
  function change() {
    if (!root.isConnected) window.removeEventListener("meeple-change", change);
    else paint();
  }
  window.addEventListener("meeple-change", change);
}

function receiptRow({ entry, item, status, attention, email, id }, expanded) {
  const [label, description] = item
    ? [outcomes[status][0], reasons[item.reason]]
    : transfer[status];
  let note = description;
  if (status === "review" && item.attempt && item.reason !== "uncertain") {
    note += " A change may have gone through. Meeple won’t submit again.";
  } else if (
    status === "review" &&
    !item.attempt &&
    ["incomplete", "conflict", "join", "checking"].includes(item.reason)
  )
    note += " This approval made no submission.";
  const detail = h(
    "details",
    { class: "receipt-row", "data-id": id },
    h(
      "summary",
      {},
      h(
        "span",
        { class: "receipt-line" },
        h("strong", {}, email),
        h(
          "span",
          { class: "receipt-state" + (attention ? " attention" : "") },
          label,
        ),
      ),
      h("span", { class: "receipt-reason" }, note),
      entry.stale
        ? h(
            "span",
            { class: "receipt-reason attention" },
            entry.stale === "missing"
              ? "Receipt missing. Showing the last saved result. Compare with the private ledger before any manual action."
              : "Couldn’t refresh. Showing the last saved result. No new confirmation.",
          )
        : null,
    ),
    h(
      "div",
      { class: "receipt-history" },
      h("div", {}, entry.origin),
      entry.job ? h("div", {}, "Job " + entry.job) : null,
      item?.original_job && item.original_job !== entry.job
        ? h(
            "div",
            {},
            "Shared history from " +
              item.original_job +
              ". No additional submission.",
          )
        : null,
      h("div", {}, "Source · " + (item?.source ?? "phone")),
      item?.phase ? h("div", {}, "Phase · " + item.phase) : null,
      item?.attempt ? h("div", {}, "Attempt · " + item.attempt) : null,
      ...[
        ["Request received", entry.received_at],
        ["Record first received", item?.received_at],
        ["Actual addition", item?.added_at],
        ["Last membership attestation", item?.verified_at],
        ["Last browser observation", item?.observed_at],
        ["Last membership observation", item?.membership_at],
        ["Last successful refresh", entry.synced],
      ].map(([name, at]) => h("div", {}, name + " · " + dateLabel(at))),
    ),
  );
  if (expanded.has(id)) detail.open = true;
  return detail;
}

export function receiptsScreen({ request = nativeRequest } = {}) {
  const content = h("main", { class: "content meeple-content" });
  const root = h(
    "div",
    { class: "screen" },
    header("Mailing list · Meeple", "Signup receipts", back),
    content,
  );
  let busy = false;
  const notice = h("p", { class: "card-body", role: "status" });
  async function update(retry) {
    if (busy) return;
    busy = true;
    notice.textContent = retry
      ? "Recovering saved request…"
      : "Refreshing saved receipts…";
    paint();
    try {
      if (retry) await deliver(request, true);
      else
        for (const job of approvals().reverse())
          if (job.job) await refreshJob(job.job, request);
      notice.textContent = "";
    } catch {
      notice.textContent =
        "Couldn’t save an update. Check phone storage and the private ledger.";
    } finally {
      busy = false;
      paint();
    }
  }
  function paint() {
    try {
      const state = ledger();
      const list = rows(state);
      const expanded = new Set(
        [...content.querySelectorAll("details[open]")].map(
          (el) => el.dataset.id,
        ),
      );
      const refresh = h(
        "button",
        { class: "cta", onclick: () => update(false) },
        "Refresh outcomes",
      );
      refresh.disabled = busy || !list.some((row) => row.item);
      const retry = h(
        "button",
        { class: "btn-secondary", onclick: () => update(true) },
        "Retry saved request",
      );
      retry.disabled = busy;
      const actions = [];
      if (approved(state.pending) && state.pending.delivery !== "conflict")
        actions.push(retry);
      if (
        state.pending &&
        !approved(state.pending) &&
        list.some((r) => !r.item)
      ) {
        actions.push(
          h(
            "button",
            { class: "btn-secondary", onclick: () => go("meeple") },
            "Resolve earlier transfer",
          ),
        );
      }
      content.replaceChildren(
        h("h2", { class: "card-title" }, count(list)),
        notice,
        ...actions,
        list.length
          ? h(
              "section",
              { class: "card rows-card" },
              list.map((row) => receiptRow(row, expanded)),
            )
          : h(
              "p",
              { class: "empty" },
              "Approved signups will appear here. Earlier transfers are in Send to Meeple.",
            ),
        refresh,
        h(
          "p",
          { class: "card-body" },
          "Tap a signup for UTC history. Refresh reads the private ledger. It doesn’t check Google or submit a request.",
        ),
      );
    } catch {
      content.replaceChildren(
        h(
          "p",
          { role: "alert" },
          "Can’t read signup history. Reconcile with the host before any manual action.",
        ),
      );
    }
  }
  watch(root, paint);
  void update(false);
  return root;
}
