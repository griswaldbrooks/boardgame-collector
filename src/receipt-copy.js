// Closed wire vocabulary. Never render a server-provided browser message.
export const outcomes = {
  received: ["Received", "waiting"],
  added: ["Added", "confirmed", "attested"],
  already_member: ["Already a member", "existing", "duplicate", "attested"],
  member_found: ["Member found", "unattributed"],
  invited: ["Invited", "sent"],
  already_invited: ["Already invited", "pending"],
  joined: ["Joined after invite", "accepted"],
  inactive: ["Invitation inactive", "expired"],
  invitation_required: ["Invitation needed", "unsent", "attested"],
  failed: ["Failed", "invalid", "restricted", "ineligible", "declined"],
  paused: [
    "Paused",
    "signin",
    "verification",
    "identity",
    "browser",
    "limit",
    "quiet_hours",
  ],
  blocked: ["Blocked", "permission", "attested"],
  review: [
    "Needs review",
    "withdrawn",
    "checking",
    "uncertain",
    "history",
    "incomplete",
    "conflict",
    "join",
    "left",
    "disappeared",
    "attested",
    "signin",
    "verification",
    "identity",
    "permission",
    "browser",
    "limit",
    "quiet_hours",
  ],
};

export const reasons = {
  withdrawn: "Consent withdrawn. Do not add or invite this person.",
  waiting: "Saved by the receiver. No Google result yet.",
  confirmed: "Membership confirmed after the add.",
  existing: "Found in Members. No change needed.",
  duplicate:
    "Google identified an existing member, possibly under another address.",
  unattributed: "Who added them is unknown.",
  sent: "New invitation pending. Acceptance is still needed.",
  pending: "An invitation was pending. Nothing resent.",
  accepted: "Membership confirmed after an invitation.",
  expired:
    "The invitation expired or was canceled. No replacement sent. A fresh signup is needed.",
  unsent: "No invitation was sent. Review the address in Groups.",
  invalid: "Google rejected the address. Check the spelling.",
  restricted:
    "This account doesn’t allow the requested change. No further attempt.",
  ineligible: "Google won’t allow this address to join. No further attempt.",
  declined: "Google declined without giving a reason. Review in Groups.",
  signin: "The personal manager needs to sign in on the host.",
  verification: "Google needs a human check. Meeple stopped all submissions.",
  identity: "Meeple couldn’t confirm the account and group. Check Chrome.",
  permission: "The manager lacks access. Check group permissions.",
  browser:
    "Meeple couldn’t safely use the form. Check Chrome before continuing.",
  limit: "Google has limited changes. Submissions are on hold.",
  quiet_hours: "Shared Chrome is reserved. Check the worker before continuing.",
  checking:
    "Check in progress or interrupted. Check the worker if this persists.",
  uncertain:
    "The change may have gone through. Check both lists. Meeple won’t submit again.",
  history:
    "Earlier work needs reconciliation with the private ledger. No automatic add.",
  incomplete: "Meeple couldn’t check both lists.",
  conflict: "The results disagree. Check both lists before taking action.",
  join: "A request to join is waiting in Groups. Check it privately.",
  left: "The person may have left the group. No automatic re-add.",
  disappeared: "The invitation is no longer visible. No replacement sent.",
  attested: "Recorded by the operator after private review.",
};

export const transfer = {
  saved: ["Saved on phone", "Waiting for Tailscale and an open app."],
  waiting: [
    "Waiting",
    "An earlier request needs a receipt first. This signup is saved.",
  ],
  unknown: [
    "Delivery unknown",
    "The receiver may have it. Retry only the same saved request.",
  ],
  access: [
    "Access blocked",
    "Check the approved receiver and Tailscale account. Request kept.",
  ],
  rejected: [
    "Request rejected",
    "Check app and receiver versions. No automatic retry.",
  ],
  conflict: [
    "Needs review",
    "Compare with the private ledger before adding anyone manually.",
  ],
};
