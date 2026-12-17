# BGN Coordinator

Private, phone-first coordinator tool for Board Game Night WG. Tauri 2 Android
shell with bundled, framework-free JavaScript; not a PWA or a member-facing app.

The original detailed UI specification is archived in
[Historical design reference](docs/design-reference.md); it is not the current
implementation or activation contract.

## Working flows

- **Add to mailing list** approves the displayed, opted-in signups. The phone
  freezes each request offline, sends it to the approved private receiver and
  keeps the originals. Google can add directly with **Each email** or send an
  invitation. **Signup receipts** on Home shows the evidence for each address.
  **Save on phone only** keeps a separate manual queue. No daily budget.
- **Message the list:** review an editable draft and open it in your mail app.
  Nothing sends until you send it there. No scheduled-agent shortcut.
- **Luma:** read public event/calendar pages, then finish the add in Luma's UI.
  Cached event reads remain usable offline, clearly marked as last-known.
- **Private contacts:** name-only and phone/handle contacts are valid. Saving does
  not enroll anyone, send email or upload anything. Contacts and signup recovery
  use additive, on-device Downloads backups (Android API 29+); Android cloud
  backup remains disabled. Uninstall/app-data clear still removes localStorage.
- **General notes:** Home → **Take a note** opens a private multiline scratchpad.
  Save, edit, or delete with inline confirmation; edited notes move to the top.
  Fresh entry clears unsaved drafts. General notes are never sent to Meeple.
  Nonempty notes are backed up on changes and launch; an empty list offers restore
  on Home (Not now lasts this session), and Notes has an add-only file import.
  See [ADR 0011](docs/adr/0011-general-notes.md) for recovery and storage limits.
- **Send to Meeple:** Home opens a full preview of existing records **not yet
  sent**. Select up to 100 signups/private contacts and explicitly send to your
  approved private receiver for storage only. This screen also pins the destination. Requires the installed native app and Tailscale on
  the phone; ordinary browser development can preview but cannot send.

Ineligible records (for example, display-name signup emails or contact notes over
2,000 characters) remain visible with a reason and a disabled checkbox. Nothing is
truncated or rewritten; other eligible records remain selectable. Validation
failure creates no transfer ledger or manual-drain hold. Existing retry and
receipt controls remain available even when new capture cannot be previewed.

### Approval and receipts

**Received** means the receiver committed the request to SQLite. Google work
requires separate host activation. See the [operator runbook](docs/meeple-operations.md)
before installing or enabling anything. The phone and receiver can run while
the worker is off. One separately selected pilot must precede normal operation.

Use **Send to Meeple** to approve the exact HTTPS Tailscale origin including
port on this installation. Then type or paste addresses in **Add to mailing
list**. Check the group, addresses and count. The final Add tap authorizes
only the displayed list, including Google's possible invitation fallback.
Use plain email addresses without display names. One tap can create multiple
requests of up to 100 records and 128 KiB each. The app resumes delivery in
order on launch, reconnect and while open. An unknown delivery reuses only
the saved destination, key and body. A rejection stops automatic retry.
Resolve older uncertain transfers at their original destination.

Open **Signup receipts** for last-known results. Tap an address for UTC
history. Request receipt, first record receipt, actual addition, human
attestation and browser observations are separate. Unknown dates remain
unknown. Refresh reads only the private ledger. An invitation still needs
acceptance and a receipt cannot establish inbox delivery or current membership.
Never retry an uncertain click or use this history as a roster.

### Privacy and recovery

The private receiver stores approved signup facts, including name and source
when present. Meeple and its model provider may see signup data. The worker
receives only the validated target, fixed membership operation and required
context. The optional storage-only handoff can also transfer explicitly
selected private contacts, handles and contact notes. General notes stay
local. Old transfers, backups and contacts never authorize enrollment.

The durable outbox and receipt history are in `bgn.handoff.v1`. Downloads
signup backups contain only original capture facts. Delegated addresses stay
out of manual drain even on failed delivery. After a reinstall, check restored
records individually against the private host ledger before allowing manual
work. Never use manual and agent paths in parallel. The phone and receiver
retain history until deliberately cleared. Protect their data and backups.

## Development and tests

```sh
npm ci
npm run lint
npm run format:check
npm run build
npm test
python3 -m unittest discover -s receiver -v
# Linux desktop prerequisites: WebKitGTK 4.1, GTK3, xdo, OpenSSL, appindicator.
cd src-tauri
cargo fmt --check
CARGO_BUILD_JOBS=2 cargo clippy --all-targets -- -D warnings
CARGO_BUILD_JOBS=2 cargo test --lib
CARGO_BUILD_JOBS=2 cargo check
```

`npm run dev -- --host 127.0.0.1` starts Vite. All automated fixtures are synthetic.
`node --test test/handoff-integration.test.js` exercises real JS storage, ephemeral
loopback HTTP, SQLite restart/lost-ACK retry, local CLI gating/outcomes, and polling.
It is **not** native Android/Tailscale/Google proof. It stops its receiver and
removes its synthetic database. `test/handoff-screen.test.js` exercises selection,
privacy/full-field preview, retry, outcomes and manual-drain exclusion in linkedom.

### General-notes browser smoke

Start a dedicated server with `npm run dev -- --host 127.0.0.1 --port 4186 --strictPort`,
then run `python tools/notes-smoke.py` in a Python environment with Playwright and
Chromium installed. Optional `BGN_SMOKE_URL` and `PLAYWRIGHT_CHROMIUM_EXECUTABLE`
override the server and browser executable. The script uses only synthetic data,
stubs external reads and **BgnBackup**, and writes screenshots to
`/tmp/bgn-notes-evidence`. It verifies 320/390/1280px navigation, CRUD, restore,
picker parsing, persistence/relaunch backup, failure messages, and no overflow.
It does not verify Android MediaStore, native document-picker ownership after
reinstall, or the soft keyboard. Stop the temporary server when finished.

## Private receiver and Meeple

Follow the [deployment, pilot and rollback runbook](docs/meeple-operations.md).
[ADR 0013](docs/adr/0013-signup-receipts.md) describes the versioned protocol,
worker and compatibility guarantees. The older `run --owner-session-ready`
path is retired. Local private export and SQLite backup remain available.

```sh
python3 receiver/meeple_receiver.py --data "$PRIVATE_DIR" export --output "$NEW_PRIVATE_JSON"
python3 receiver/meeple_receiver.py --data "$PRIVATE_DIR" backup --output "$NEW_PRIVATE_SQLITE"
```

Export covers signup facts, attempts, timestamps and evidence. The SQLite
backup includes private contacts too. Both outputs must be new files outside
the checkout. Do not log or commit them. No HTTP listing, export, processing
or outcome-mutation endpoint exists.

## Packaging and design

Version **0.3.13** adds local Groups checks and a [passive pilot check](docs/meeple-operations.md#passive-pilot-check).
See the [release notes](docs/releases/v0.3.13.md). Merging this version bump triggers the
existing signed-release workflow, so merge/release remains an owner gate.
Release pipeline, package identity and signer continuity remain in
[ADR 0006](docs/adr/0006-release-pipeline.md) and
[ADR 0007](docs/adr/0007-in-app-self-updater.md). Never install a debug-signed APK
over a kept user installation. See `AGENTS.md` for native build details; physical
phone/Tailscale and same-signer update verification remain separate release gates.

`Coordinator App.dc.html`, `ios-frame.jsx`, and `support.js` are historical design
reference only. Their generic Discord-agent tasks and fabricated statuses are not
production features. Current structure/copy lives in `src/screens.js`,
`src/handoff-screen.js`, `src/notes-screen.js` and the ADRs; colors/typography in
`src/styles.css`. IBM Plex
fonts are bundled, tap targets are phone-sized, and every text field renders as
text rather than HTML.
