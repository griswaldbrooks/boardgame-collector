# 13. Signup approval and evidence

This supersedes the manual-only add and daily budget in ADR 0005, the
processing section of ADR 0010 and the automation deferral in ADR 0012.
The phone release does not activate the private worker. See the
[operator runbook](../meeple-operations.md).

## Approval boundary

A coordinator may press Add only for the displayed opted-in signups. The
existing Tailscale-only native origin pin must be explicitly confirmed for
this use. Save on phone only and the legacy explicit transfer do not enroll.
The localStorage ledger keeps prior version-1 jobs and pending bytes. New
approvals append immutable bodies, keys and destinations in one write.
At most one POST is outstanding. All delegated addresses remain excluded
from manual work. Never redirect a possibly accepted request. An unknown
acknowledgment may be replayed at the pinned origin. A definite rejection
requires intervention. Conflict or missing history requires private review.
Local storage failure cannot start a new transfer. Downloads backups contain
facts only. Restore creates a hold for reconciliation.

The native transport retains ADR 0010's exact HTTPS endpoint, TLS,
no redirects, route restrictions, size limits, JSON header and loopback
Serve identity boundary. POST `/v1/jobs` retains the v1 envelope for
intake only. For enrollment send this closed envelope with a random 32-hex
key, at most 100 records and at most 128 KiB. IDs retain ADR 0010's
SHA-256 normalized signup identity. The example shows field shapes.

```json
{
  "version": 2,
  "approval": "enroll_with_invitation_fallback",
  "key": "<32 lowercase hex>",
  "records": [
    {"id": "<64 lowercase hex>", "kind": "signup", "email": "test@example.org", "name": "", "source": ""}
  ]
}
```

No caller-specified group, role, instruction, contact or subscription. The
receiver enforces one allowlisted owner for v2, validates a conservative
ASCII mailbox subset and commits the job, original facts and work eligibility
in one SQLite transaction. A repeated owner/key with identical canonical body
returns the same job. Conflicting keys or facts fail atomically. Versions
before this change reject v2. No old job is converted or scanned into work.

The v2 ACK includes version, key, job and received_at. Authenticated
GET `/v1/jobs/<job>` adds items with original record, id, status, reason,
source, original_job, revision, phase, nullable attempt and timestamps.
The app validates the frozen facts, receipt identity, reason vocabulary,
revision and time continuity before replacing a saved result. It reads after
acceptance, on receipts entry and on refresh. No GET starts processing.
Failure preserves prior data. Browser timestamps `observed_at` and
`membership_at` are recorded separately from ADR 0012's request and record
`received_at`, operator `verified_at` and actual `added_at`. All are UTC
Unix seconds, null when unknown. Original facts and the append-only audit
remain available in private export. v1 jobs use recognized conservative
outcomes with explanatory evidence for shared targets.

## Enrollment boundary

There is one durable enrollment per owner, internal group key `bgn-wg` and
trimmed lowercase address. New capture variants reference the original
decision. No guessing address equivalence or eligibility. Public Chrome
navigation uses `boardgamenightwg`. A prior action or attestation allows
read-only reconciliation at most. Loss of membership can mean unsubscribe.
No re-enrollment from history or automatic retry after any possible click.

The local worker serializes with flock and preserves a run-wide interlock
before invoking Hermes. It checks the pinned owner and permanent personal
manager at each step. The browser skill receives one narrow operation and
one validated target, never free-form capture fields. It must verify both
complete lists and join requests, actual management rights, full email
visibility, account, group, form and context. An exact existing member or
pending invitation ends work without a submission. A pending join request,
incomplete lookup or ambiguous match goes to review.

Only a fresh, clearly absent target can enter the possible-submission phase.
Commit its unique attempt before dispatch. One ordinary member, direct on,
Each email, fixed welcome note, one click. Google chooses fallback. Check
quiet hours and the pinned config before committing the attempt. Stop
immediately on verification or any run-wide failure. Require human resolution
before resuming. Per-address results, including an unclear response, hold only
that target. Quiet hours or a disabled config end a run without a stop. A
pilot that verifiably made no change (found before a click, a definite refusal
confirmed by a read-back showing neither list, or operator-attested) may be
replaced by explicit selection. Withdrawal and removal stay manual, outside
enrollment. An address that appears before the click
is skipped. Read-back shows it with attribution unconfirmed. A separate inspection checks both lists. A specific add
result plus a member match confirms Added. An explicit duplicate with the
address in neither list can identify an alias. A duplicate label plus a member
match is Member found. Membership without attribution is Member
found. A specific new invitation plus a matching pending entry confirms
Invited. Invitation needed requires explicit evidence that none was sent.
Conflicts or insufficient evidence remain under review. Read-only rechecks
of held work can confirm delayed evidence, and an invitation can become
Joined on a member match. A recheck never changes another settled result.
Work held before submission keeps its reason and needs private reconciliation.
A duplicate alone records no membership observation. Failure, expiry
and absence cannot authorize another click. The worker cannot guarantee
Google effects or the accuracy of agent observations independently.
