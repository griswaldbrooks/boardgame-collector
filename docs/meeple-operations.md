# Meeple signup receipts · operator handoff

**Install disabled. No live test or enrollment is authorized by this release.**
Use one existing personal manager account and the existing single Tailscale owner.
A phone update, an intake receipt and installing the skill each confer zero
browser access. A supervised first signup must be selected separately. Never
run the retired processor, including from an old checkout.

## Updating a paused pilot

For a pilot stopped on identity or loading in v0.3.10 through v0.3.12, use this path
only under separate operator authorization. Keep the timer disabled. Do not repeat
pilot selection, clear the ledger or run the five-table migration below.

1. Ensure no worker or browser operation is active. Quiesce transfers,
   disable enrollment, stop intake and preserve a private database backup,
   configuration, units, source marker and installed skill. Keep the pinned
   owner and manager unchanged. Preserve the original selection and pause.
2. Stage the reviewed receiver archive as in §1. Verify the digest and
   checksums. Use §3 to point the service and source marker at the same new
   v0.3.13 release, install the matching skill separately and compare both
   copies. The worker and skill must agree on the startup stop codes. Check
   intake with enrollment off. Leave old timer instances disabled.
3. For a loading pause, use only the separately authorized passive check below
   and stop for a decision. Before considering any enrollment, repeat §4.
   Privately verify that the stop is resolved, the same approved
   pilot remains selected, normal processing is off, and the paused item
   has **no attempt** and no possible click. If evidence differs or is
   uncertain, stop and reconcile under §6.
4. Only with explicit permission to resume that pilot, restore enrollment
   to enabled with the original pins. Check the skill copy again. Use the
   reviewed worker's `resume` once (§6), confirm the same item is queued,
   then `run` once (§5). This starts a fresh inspection. On another stop,
   leave paused. Verify the receipt and actual outcome before considering
   promotion. Never repeat a possible submission.

### Passive pilot check

The operator can use a verified staged release from §1 without switching
services, installing the skill or changing any pins. Keep the timer disabled,
the worker idle and enrollment off. Confirm that local access to the existing
Chrome loopback CDP endpoint on port 9222 is already authorized. Stop if it
would require new grants, a profile change or a different endpoint. Keep the
browser free. Observe the quiet window and its 660-second lead time in §4.

Use system Python 3.11+ with `websocket-client` (tested with 1.7.0). The
receiver and synthetic suite do not need the WebSocket package. Use the
original job and item IDs from the selected approval as private shell variables.
Keep shell tracing off. With §1's paths, run once under separate authorization.

```sh
set +x
( cd "$R" && sha256sum --check --quiet SHA256SUMS ) &&
/usr/bin/python3 -B -c 'import websocket; print(websocket.__version__)' &&
printf '%s\n' "$JOB" "$ITEM" | /usr/bin/python3 -B "$R/receiver/inspect_pilot.py" --data "$D" --config "$C"
```

This standalone command takes the existing processor lock, opens the existing
database read-only and requires the original approved v2 signup, exact owner and
manager pins, pilot mode, an active `loading` pause and no attempt. Enrollment
must be `"off"` or absent. It does not inspect or change systemd, write the
ledger, dispatch Hermes, invoke a skill or alter the pause. It reads only in
one new tab, verifies the origin and path, checks the banner account, group
landmark and active Members grid in order and closes its own tab. It sends
no input. One initial blank and one missing-control pass each allow a
one-second wait on the same tab. A conflict or challenge stops immediately.

**Exit zero means startup verified.** Read the separate coverage line.

- `coverage=incomplete members=unknown` leaves membership unresolved. The
  passive reader cannot turn pages. Even an apparent exact hit on the first
  page of a multipage list produces no verdict. `reason=more_pages` means a
  reconciled first page with more to read. Unknown pager, filter, range,
  column, row or email evidence also leaves coverage incomplete.
- `coverage=complete` reports `members=match` or `members=absent` only for a
  fully reconciled, unfiltered Members list. The reader compares the whole
  standalone address from scoped StaticText in the email column or the final
  line of a combined Member cell. It ignores the abbreviated display line.
- A nonzero exit indicates a stop or invalid invocation. Keep only the codes.
  Do not retry, change accounts, solve a challenge or clear the pause.

No result establishes manager rights, invitation or join-request state,
form readiness, consent to act, or safety to resume. The reader sends no page
content to a model. Chrome itself can retain ordinary browsing history.
An interrupted process or failed close can leave the new tab open.

## 1. Prepare a reviewed release and rehearse offline

Use a clean copy of the reviewed commit. From its root, run the following on
the build machine. Set `STAGE` to a new private directory outside the checkout.
Transfer only the resulting release tree and its independently verified digest
through the approved private installation channel. Do not put config, old jobs,
Chrome state, credentials or backups into the artifact.

```sh
npm ci
npm run lint
npm run format:check
npm run build
npm test
python3 -B -m unittest discover -s receiver -v
cargo fmt --manifest-path src-tauri/Cargo.toml --check
cargo test --locked --manifest-path src-tauri/Cargo.toml --lib
git rev-parse HEAD
git archive --format=tar --output="$STAGE/receiver.tar" HEAD receiver
sha256sum "$STAGE/receiver.tar"
```

The Node approval fixture talks only to a temporary loopback receiver. Its
fake browser returns an invitation and a prior member after an ACK loss and
restart. Python uses synthetic SQLite, mocked Hermes and fake browser results
including verification and a kill between dispatch and read-back. Never send
synthetic records to a production database or Google. The integration tests
cannot establish the actual grants, model behavior, Chrome state or delivery.
The Python skill fixture checks that the published startup turns query
buttons under the unnamed banner and Members content under main, each in a
later turn than its scope, and reread the document. It applies the account,
group-landmark, Members and view patterns to independently written
synthetic labels, including line breaks before the address, slugs, suffixes,
count badges and other views' labels. Synthetic CDP replies also exercise
the local code, including first-page reconciliation, multipage lists left
incomplete, unrelated navigation landmarks, incomplete evidence, startup stops,
target cleanup, the passive command's method restrictions and unchanged
SQLite state. These tests cannot establish live labels, pagination layout,
tool availability, model behavior or time to finish a real page.

On the host, run as the existing unprivileged Meeple user. These are plain
commands for an operator shell. Set `SHA` to the full reviewed commit and
`ARCHIVE` to the private archive path. Use a fresh release directory. Stop
on any failure or difference, including a failed checksum. Keep the old release.

```sh
umask 077
P=/home/meeple/.hermes/profiles/meeple
S=$P/receiver-service
D=$P/state/club/intake
C=$S/config.json
U=$HOME/.config/systemd/user
OLD=$(cat "$S/SOURCE_COMMIT")
O=$S/releases/$OLD
R=$S/releases/$SHA
RX=$R/receiver/meeple_receiver.py
W=$R/receiver/enrollment.py
K=$P/skills/club-ops/bgn-enrollment
sha256sum "$ARCHIVE"
mkdir -m 700 "$R"
tar -xf "$ARCHIVE" -C "$R"
( cd "$R" && sha256sum receiver/*.py receiver/skills/bgn-enrollment/SKILL.md receiver/systemd/* > SHA256SUMS )
( cd "$R" && sha256sum --check SHA256SUMS )
/usr/bin/python3 -B -m unittest discover -s "$R/receiver" -v
```

The baseline is `f13da257025c6a502f96836d43991c4a58b1a76b`. Check
`SOURCE_COMMIT`, the running receiver's user unit, working directory and
checksum preflight agree. The procedure includes the intervening ledger
migration. The prior service has five tables and may contain private data.
If the schema, paths or user differ, reconcile before proceeding.

## 2. Quiesce, back up and migrate

Prevent new phone transfers. Stop any worker timer, wait for every writer and
browser operation to finish, and disable all old processor invocations. Do
not force-kill a possible click. Use a new mode-0700 backup directory outside
any checkout. Secure the files like the live database. Do not print records.

```sh
systemctl --user stop meeple-receiver.service
systemctl --user is-active meeple-receiver.service
B=$(mktemp -d "$S/upgrade.XXXXXXXX")
cp -p "$U/meeple-receiver.service" "$B/meeple-receiver.service"
cp -p "$S/SOURCE_COMMIT" "$C" "$B/"
test -s "$D/intake.sqlite3"
/usr/bin/python3 -B "$O/receiver/meeple_receiver.py" --data "$D" backup --output "$B/before.sqlite3"
/usr/bin/python3 -B "$R/receiver/verify_upgrade.py" --data "$D" --backup "$B/before.sqlite3"
/usr/bin/python3 -B "$R/receiver/verify_upgrade.py" --data "$D" --backup "$B/before.sqlite3" --migrate
```

Expect `inactive` (nonzero exit for is-active). Back up any existing drop-ins
and skill separately before replacing them. Verify the old CLI backup succeeded
**before** running the new CLI against this store. The verifier uses read-only
SQLite integrity checks, compares all original columns and row IDs across
all five tables, then checks again after transactional schema extension.
It rejects existing work or activation. Unknown legacy dates remain null.
There is no backfill of approval, membership or browser observations.

## 3. Install intake and the disabled worker

Keep the existing private JSON, one exact owner in `owners`, exact HTTPS
`origin`, and `port` 18646. Leave `enrollment` absent or set to `"off"`.
Use a private editor to set `manager` to the exact personal manager email
before activation. No alternate login, club account, credentials or URL
overrides. Use mode 0600 for config and DB and 0700 for their directories.
The worker reads the **same file** and pins both owner and manager at pilot
selection. Changing either prevents processing. Use atomic config replacement.

Edit only the receiver release paths in the existing user unit with a private
editor. Substitute literal absolute paths for the shell variables below in
the unit. Keep all existing hardening, including the following directives.

```ini
[Service]
WorkingDirectory=$R
ExecStartPre=/usr/bin/sha256sum --check SHA256SUMS
ExecStart=/usr/bin/python3 -B $R/receiver/meeple_receiver.py --data $D serve --config $C
UMask=0077
NoNewPrivileges=yes
RestrictAddressFamilies=AF_INET AF_UNIX
```

```sh
install -d -m 700 "$K"
install -m 600 "$R/receiver/skills/bgn-enrollment/SKILL.md" "$K/SKILL.md"
cmp -s "$R/receiver/skills/bgn-enrollment/SKILL.md" "$K/SKILL.md"
install -m 600 "$R/receiver/systemd/meeple-enrollment@.service" "$U/"
install -m 600 "$R/receiver/systemd/meeple-enrollment@.timer" "$U/"
printf '%s\n' "$SHA" > "$S/SOURCE_COMMIT"
systemctl --user daemon-reload
systemctl --user start meeple-receiver.service
systemctl --user is-active meeple-receiver.service
/usr/bin/python3 -B "$W" --data "$D" --config "$C" run
```

Expect active intake and `Enrollment inactive: disabled`. Leave the timer
**disabled**. Preserve loopback-only 127.0.0.1 and the existing private
Tailscale Serve mapping on HTTPS 9443. Verify the existing proxy strips
spoofed identity headers, rejects unauthorized callers and matches the pin
before relying on it. Local host processes are trusted. No Serve changes,
Funnel, root commands, unrelated profile edits or gateway restart. Preserve
the existing Hermes policy, hooks and empty command allowlist. Do not grant
approval exceptions.

Upgrade the kept phone with the normal same-signer release. Preserve app
data. Resolve any pending legacy transfer **only at its original pin**.
Do not repoint an uncertain request to a new host. In Home → Send to Meeple,
explicitly approve the exact private HTTPS origin including port supplied by
the host owner. Old app pins alone cannot authorize automatic enrollment.
A pre-upgrade receiver rejects version 2. Upgrade intake before enabling
the phone, then use Retry saved request for a definite version rejection.
After phone data loss reconcile against the private ledger before any manual
add. A Downloads restore recovers facts only. Release only individually
verified untouched manual records from Recover pending signups.

## 4. Host acceptance before selecting anyone

Verify independently, under separate authorization, that applicable terms,
site instructions, manager access, privacy settings and provider handling
permit this use. Keep writes off if unclear. Confirm the approved club note
in `WELCOME` and the exact direct-mode disclosure. Establish complete,
reliable lookup of Members, Pending invitations and Join requests, including
full emails and pagination, and distinguish an explicit per-address response
from a generic banner. Never export a roster. Verify actual manager rights
and the shared Chrome context read-only. Nothing in the synthetic suite
proves a negative lookup or a successful form submission.

### Hermes 1.0.4 preflight

Keep enrollment off and the timer disabled during these checks. When separately
enabled, the worker first runs the local checks described above before each
inspection, possible submission and read-back. It needs the same local Python
dependency and existing Chrome route. Neither local reader turns pages or
sends input. A known limitation: a multipage Members list leaves the local
check incomplete, so the target is held for review without dispatch, even
after an apparent hit on the first page. Any uncertainty blocks submission.
A local match at the submit check skips dispatch. Only a complete local read
allows the separate Hermes inspection, which must agree about Members. The
local reader sends no page evidence to Hermes. The skill independently
reads its own tab and can expose page data to the configured model provider.

The worker uses the profile's Hermes launcher (private Python 3.14).
Keep the receiver and worker on their existing system Python. The following
is the fixed argument list for comparison only. Inspection uses
`--max-turns 40`. Submit alone uses `--max-turns 80` because it repeats every
check before its single click. The worker subtracts the local check's elapsed
seconds, rounded up, from the 600-second operation budget (`REMAINING`) and
660-second timeout. It preserves the 90-second reserve.
**Do not invoke the skill by hand.**

```text
/home/meeple/.local/bin/hermes -p meeple chat -Q -s bgn-enrollment -t browser --query-file QUERY_FILE --max-turns 40 --run-budget REMAINING
/home/meeple/.local/bin/hermes -p meeple chat -Q -s bgn-enrollment -t browser --query-file QUERY_FILE --max-turns 80 --run-budget REMAINING
```

1. Check the installed version, chat options and profile using read-only
   metadata. The private temporary file holds a single query. In quiet mode
   Hermes sends the answer to stdout and session info to stderr. Only one JSON
   object of at most 2048 bytes and a successful exit can pass the worker's
   transport checks. Extra output, timeouts and launch failures stop the run.
2. Confirm the profile's skill lookup resolves `bgn-enrollment` uniquely to
   `$K/SKILL.md` and the skill is enabled. The release copy alone is outside
   the profile's skill tree. The timer's service compares both copies on
   every start. Check the match before manual worker commands too. A missing
   sole preload can cause a gateway refusal before the operation begins.
3. Check the **effective** CLI tools, including any extensions. Require only
   the `browser` toolset with `browser_cdp` available. A toolset listing can
   include `browser_exec`, which runs host Python and is filtered out without
   `terminal`. Never add terminal, file or code tools to make it appear.
   The toolset can also expose dialog and vault tools. The skill permits
   only `browser_cdp`. A prompt cannot enforce that restriction.
4. Require the effective raw CDP override to point to the existing shared
   Chrome on loopback 9222. A live connection override or `BROWSER_CDP_URL`
   takes precedence over `browser.cdp_url`. The availability check only
   requires the harness package and a configured override. It makes no
   connection and proves nothing about the target. Verify the actual context
   separately under the authorization above. Require a dedicated tab and a
   fresh tab, origin, group and account check before each interaction. Never
   start, switch or restart a browser, substitute a profile copy or another
   backend, use agent-browser, run inline code or automate login.

During separately authorized read-only acceptance, verify the following
without retaining labels, addresses, page content or target IDs.

- Require a fresh `Target.createTarget` result per operation and that exact
  string `target_id` on all page calls. Confirm the depth-zero document
  lookup leads to a banner query, then a button query scoped by the banner's
  numeric `backendDOMNodeId` even when the banner name is empty. Check the
  complete parenthesized address in the single account label, including
  when a line break precedes it. Reject partial or ambiguous matches and
  matches outside that control. No full accessibility tree, page evaluation,
  console or additional grants.
- Check the observed origin, Members path and stable root, exactly one
  navigation landmark named exactly after the group (other navigation
  regions can coexist) and one active grid under main named exactly
  **Group Members** or **Members** (only the latter may carry a count).
  A neutral heading proves nothing. Pending members, Pending invitations
  and Join requests conflict in headings, grids or selected tabs. Do not record the observed labels. The display
  name **Robotics Game Night - Working Group** differs from the slug
  `boardgamenightwg`. A navigation link cannot prove the active group.
  A new target's initial `about:blank` allows one extra document read that
  is not a pass. Missing controls or Members content during initial load
  allow just one more pass with a fresh document and fresh node IDs on the
  same target. A query or fragment alone does not change the origin or
  path. Never repeat a probe after a wrong origin, path or group, a
  conflicting view, conflict, challenge or tool error.
- Check each unfiltered view independently, including the selected pending
  tab, visible email/status columns, stable contiguous page ranges, totals
  and explicit empty states. Confirm the scoped responses fit the tool and
  turn limits. Missing rows or partial searches cannot establish a hit or
  absence. Verify whole email fields independently of any display line.
  Never approve a join request.
- Require one `Target.closeTarget` for the created ID on success and every
  handled stop or error, with no other page work after a stop. An abrupt
  exit, lost create response or failed close can leave a tab behind. Verify
  privately before resuming. Never guess ownership or repeat a submission
  to recover from cleanup failure.

Chat runs through the profile gateway even with `gateway.standalone: true`.
The user timer starts the worker, which sends a single query per step.
Hermes cron does not run it. With smart approvals, `single_query_mode` and
`cron_mode` are both `approve`. Applicable commands can pass without a human
prompt. `unattended_mode: deny` covers separate unattended contexts. Neither
these settings nor a mail hook restricts the session to browser tools or
authorizes a signup. The skill reports an approval request or denial as a
`browser` stop, never as `permission`, which is reserved for a visible Google
manager access denial. Never grant, bypass or retry it.

If the tool scope, route or permissions cannot be established, **leave
disabled** and escalate. Other jobs may ignore the worker's `processor.lock`
flock. Keep Chrome free for this operation. No browser work 08:00–10:00 host
local time. The 660-second timeout is reserved before 08:00.

Hermes is a trusted browser operator. Raw CDP can reach other tabs and
sensitive browser state. There is no technical per-tab or per-method sandbox.
Verify session retention, debug logs, provider exposure and browser tool
privacy before enabling. Require no sensitive logs, screenshots or saved page
content. The worker suppresses process stderr, accepts a bounded structured
response only, and records reason codes. Neither a language model nor a
Google UI provides a transactional exactly-once guarantee. No alternate
attempt on loss of evidence.

## 5. Separately selected pilot, then normal operation

**Stop here until separately authorized for one opted-in person.** Keep the
timer off. Inspect the private ledger locally without copying contents to
logs. Use the exact original version-2 job and item ID for the selected
signup (`JOB` and `ITEM`). Ensure there is no other pending work for this
person or possible prior attempt. Keep all real data private.
Set `enrollment` to `"enabled"` in the private config only at this stage.

```sh
/usr/bin/python3 -B "$W" --data "$D" --config "$C" pilot "$JOB" "$ITEM"
/usr/bin/python3 -B "$W" --data "$D" --config "$C" run
```

Selection binds one eligible original target in SQLite, even within a batch.
Only a confirmed add, invitation or join after the pilot's own submission can
promote the worker. Check the actual result against both complete lists and
the phone's Signup receipts → Refresh outcomes. If the pilot verifiably made
no change, `pilot` accepts one new explicitly chosen queued signup. That
covers a result found before any click (Already a member, Already invited,
Invitation inactive) and a definite Google refusal confirmed by a complete
read-back that shows the address in neither list (Failed, Invitation needed,
or a duplicate identifying another address). A duplicate label with the
address in Members is Member found. A click, a missing match or a model claim
alone proves nothing. An uncertain or unattributed pilot stays locked until private
reconciliation records positive evidence of no change (`already_member`,
`invitation_required` or `blocked`). Each replacement needs separate
authorization, keeps the earlier receipt, attempt and audit history, never
resubmits that address and is never automatic. A no-change result never
promotes, and an active stop blocks replacement. Do not clear the selection
or edit the database.

Only after comparing a confirmed pilot with the phone, enable normal
processing once.

```sh
/usr/bin/python3 -B "$W" --data "$D" --config "$C" promote
systemctl --user enable --now "meeple-enrollment@$SHA.timer"
systemctl --user is-active "meeple-enrollment@$SHA.timer"
```

The user timer starts the checksum-checked oneshot after one minute and two
minutes after each completed run. It does not change Hermes cron settings.
The worker drains eligible targets serially. There is no daily quota or
second per-address approval. Phone GETs never trigger the worker. A disabled
config or absent selection cannot invoke Hermes.

## 6. Stops, opt-outs and rollback

For startup stops, check the local worker's stop code before resuming.
The private pause retains that code across restarts. Existing phones keep
the same receipt vocabulary.

| Local stop | What to verify privately | Receipt reason |
| --- | --- | --- |
| `wrong_url`, `document_changed` | Canonical Members location and stable document | `identity` |
| `account_conflict`, `group_conflict`, `view_conflict` | Conflicting or lost account, duplicate or lost exact group landmark, or conflicting active grid respectively | `identity` |
| `document_loading`, `account_missing`, `group_missing`, `view_missing` | First unsettled check after the bounded wait | `browser` |
| `context` | Origin, group and the initial Members view, including another view's label under main | `identity` |
| `identity` | Pinned manager and exact account control | `identity` |
| `loading` | The tab stayed `about:blank`, or required controls and a stable document were never established within the bound. The cause is unknown. | `browser` |

These are run-wide stops. After successful startup, an ambiguous list
view, pagination or control with account and group still verified is an
incomplete per-address inspection and never submits. Losing the verified
account, group or tab, or a verification challenge, still stops the run.

A per-address result affects only that signup: a rejection, existing member,
invitation, pending invitation, unclear response or incomplete read-back.
If the address appears between inspection and submission, the skill skips the
click. Read-back reports what it finds with attribution unconfirmed (Member
found, or a pending invitation under review). An uncertain signup stays held
for recheck while others continue. On sign-in,
human verification, identity drift, permission, UI, limit or interruption,
**stop**. Leave the rest queued. Never bypass or retry a challenge.
Quiet hours or a disabled config end the run without a stop. An unclicked
signup returns to the queue and a possible click is held as uncertain.
Disable the timer while resolving the problem. Verify privately
that no browser operation remains active. After actual human resolution,
`resume` clears the run-wide stop. Only a preflight with no possible click can
return to the write queue. A possible submission remains held. Recheck the
original job and item read-only at most three times, allowing for delayed
evidence. Recheck applies only to a held signup or an invitation awaiting a
join. It never changes a settled result. An invitation becomes Joined only on
a member match and keeps its invitation history. An interrupted, incomplete or
changed lookup leaves the receipt as recorded, and a stop pauses the run
without changing it. A membership match alone never counts as an add or a
successful pilot. Withdrawal and mailing list removal are manual, outside
enrollment. The worker has no withdrawal command and never removes a member or
cancels an invitation. A receipt keeps the recorded add or invite result even
if membership changes later. A completed action is never retried.

```sh
systemctl --user disable --now "meeple-enrollment@$SHA.timer"
/usr/bin/python3 -B "$W" --data "$D" --config "$C" resume
/usr/bin/python3 -B "$W" --data "$D" --config "$C" recheck "$JOB" "$ITEM"
```

These are separate remedies. Run only the applicable command. A signup held
before submission (incomplete or conflicting lookup, or a join request) keeps
its reason and shows This approval made no submission, even after a clean
recheck. It never returns to the queue, and Meeple never approves join
requests. To finish it, a manager privately inspects both complete lists,
verifies the person's consent, makes any change in Google personally and
records the actual outcome through the reconciliation below. If read-back
remains unclear, a manager may privately inspect both complete lists and
record bounded non-identifying evidence with the original IDs. Use the
appropriate legacy outcome code. Use `added` if the attempt may have caused
the membership. Supply `--added-at` only for a known actual addition time.
Never treat receipt or verification time as that date.

```sh
/usr/bin/python3 -B "$RX" --data "$D" set "$JOB" "$ITEM" already_member --reconcile --evidence-file "$PRIVATE_EVIDENCE"
```

A missing member can mean an opt-out. Never automatically re-add, resend
or release held work. Expiry, cancellation, silence, an empty list, loss of
history and new spelling of a name confer no authority. A genuinely new
request after prior membership needs fresh consent and private reconciliation.

For rollback disable the timer, switch config off, wait for the active user
service and its child to exit, quiesce the phone and stop intake. Preserve the
current store with a fresh exclusive SQLite backup. Compare the original
backup again **without** `--migrate`.

```sh
systemctl --user stop meeple-receiver.service
/usr/bin/python3 -B "$RX" --data "$D" backup --output "$B/after.sqlite3"
/usr/bin/python3 -B "$R/receiver/verify_upgrade.py" --data "$D" --backup "$B/before.sqlite3"
```

If any new receipt, work, activation or evidence exists, **do not replace
the database or run old code against it**. Keep the new intake with the
worker disabled, or keep it stopped and fix forward. Reconcile all phones
and possible attempts privately. Only if the comparison passes, no writer
has run since, and rollback is authorized, preserve the whole migrated
directory and restore a fresh directory from the verified pre-upgrade backup.
Restore the saved unit, any drop-ins, config and source marker. Leave the
worker timer disabled and the old browser processor retired.

```sh
mv "$D" "$B/migrated-intake"
mkdir -m 700 "$D"
install -m 600 "$B/before.sqlite3" "$D/intake.sqlite3"
cp -p "$B/meeple-receiver.service" "$U/"
cp -p "$B/config.json" "$B/SOURCE_COMMIT" "$S/"
systemctl --user daemon-reload
systemctl --user start meeple-receiver.service
systemctl --user is-active meeple-receiver.service
```

Keep backups private. Preserve phone data and its frozen outbox. Never
downgrade by uninstalling. A recovered server snapshot cannot prove Google
state. Keep the worker disabled after any restore until reconciliation.
