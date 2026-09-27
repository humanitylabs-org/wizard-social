# Wizard Social 0.1

A working invitation-only Nostr social network. Canonical app: https://social.wizard001.com/ · Relay: wss://social.wizard001.com/relay

## Product

A phone-first, installable web app for link curation and conversation. Follow specific members or deliberately choose Everyone; posts are chronological, with no recommendation injection. Link + commentary, profiles, threaded replies, likes/unlikes, author-only deletion, mute, personal saved posts, owner-issued one-use invitations, key backup/restore, signed-event export, share-target route, retained drafts, explicit relay acknowledgement, and safe retry.

Custom focused client using nostr-tools, not a Coracle fork. Claude Fable provided the design review; Archimedes implemented and exercised the complete system. The empty-feed guide is UI copy, never a fabricated user event. Test accounts and test posts are removed after each live QA run.

## Privacy and identity

- Public app shell. Private reads and writes require an admitted Nostr public key.
- Signed events and metadata are plaintext at the server. This is access-controlled privacy, **not E2E encryption**. Members and the operator can read group content; copies held by another client cannot be recalled.
- Member identities are generated in the browser or supplied by a NIP-07 signer. No server-held signing keys. Local browser keys are stored in localStorage, so preserving a recovery-key download matters. Export is an explicitly labelled plaintext secret file; keep it in a password manager. Sign-out clears the app's local namespace.
- Browser HTTP operations use short-lived, payload-bound NIP-98 signatures plus replay rejection. Relay read/write uses fresh NIP-42 challenge authentication. Event signatures, admitted authors, timestamps, size ceilings, rate limits and relevant kinds are enforced server-side.
- Invitations carry random 192-bit capabilities in URL fragments. The invitations table holds hashes; owner-only command receipts retain issued links for idempotent recovery. Invitations last 14 days and admit one key. Bootstrap owner invitation is delivered only to James; no one is contacted automatically.
- Saves are private per-member HTTP preferences. Follows and mute lists are signed relay events visible inside the group.
- Link cards are generated from the URL alone. No authenticated-X scraping, external favicons, image proxies, arbitrary URL fetches or automatic title extraction.
- Browser service worker handles only same-origin navigation fallback and does not cache API responses or feed content. CSP restricts scripts, connections and images to this origin.

## Architecture

Node 22 + SQLite + ws on loopback port 9160. Standard Nostr kind 0 profiles, 1 notes/replies, 3 follows, 5 deletions, 7 reactions and 10000 mute lists. NIP-11 relay information is available at /relay. Limited pilot relay, not a full implementation of every Nostr extension.

Dedicated Cloudflare Worker/custom domain -> strictly allowlisted fixed paths at the Access-authenticated apps.wizard001.com/wizard-social upstream -> existing route adapter -> loopback app. The Worker possesses an existing Access service credential in secret bindings; it never allows arbitrary paths/hosts and strips cookies and Access credentials from responses. All Nostr authorization remains at the origin. The share-artifact edge is uninvolved.

The Worker compatibility date is pinned to the tested 2025-01-01 contract. A newer date gave a deceptive one-way WebSocket in live testing (server challenge arrived but client frames did not). Verification must include AUTH, REQ/EOSE and signed EVENT/OK round trips, never just HTTP 101. Both directions of the explicit WebSocketPair bridge register listeners before accept. Browser handshake deadlines and protocol keepalives recover from silent intermediary or origin-restart stalls.

Private is the deployed mode. `MODE=public` supports public relay reads and authenticated writes on a **separate** database; protocol-tested but not exposed as a second user-facing product. The database records immutable visibility to prevent publishing old private content through a config change.

## Run and verify

```sh
npm ci
npm run build
PORT=9160 PUBLIC_ORIGIN=http://127.0.0.1:9160 DATA_DIR=/path/to/private-data npm start
npm test
npm run test:browser
LIVE=1 npm run test:browser
```

The live browser suite deliberately restarts wizard-social.service and uses removable QA identities. Run during a maintenance window once real people have joined. Browser tests use Playwright Chromium; install with `npx playwright install chromium` if needed. QA includes two members, live posts/replies/likes, actual follow exclusion, deletions, private saves, reload, profile persistence, key export/import in a fresh context, server restart/reconnection, share-target prefill, Back/draft retention, invite controls, transient HTTP failure, mobile 360/390/430 widths, and desktop 1280. Screenshots and JSON receipts are under artifacts/ and excluded from git.

The mobile share-target URL is browser-tested. Actual Samsung/Android share-sheet appearance and physical Back behavior remain handset checks; paste-a-link works independently. Automatic Wizard account provisioning, advanced weighting/discovery controls, rich media uploads, public-mode UI, and E2E groups are future slices.

## Operations

- `systemctl --user status wizard-social.service`
- `journalctl --user -u wizard-social.service` (no event bodies or secrets logged)
- Persistent state: `/home/telos/.local/share/wizard-social/social.sqlite`, WAL enabled, restricted permissions.
- `scripts/admin.mjs` creates an invitation with `DATA_DIR`, `PUBLIC_ORIGIN`, `INVITE_LABEL` and optional `INVITE_ROLE=owner`. Owner role is privileged; never put an owner link in a group chat.
- `scripts/deploy_edge.py` reads the existing Access credential locally and uses the account-scoped Cloudflare token without printing either. It publishes only this Worker, reads back the domain/binding metadata, and disables alternate workers.dev preview ingress.
- `scripts/backup.py` uses the SQLite online-backup API and verifies integrity. The user-systemd timer retains seven daily **local** backups. These are not off-host/disaster-recovery copies.
- Safe deployment: `npm test && npm run build`, restart only this service if server code changed, exercise the live protocol/UI, then commit. Preserve the data directory. The frontend has content-versioned script/CSS links.
- Rollback: restore a known code revision and rebuild, restart the app, redeploy its prior Worker if needed. Never reset the database to roll back frontend code. Restore a tested SQLite backup only as an explicit data-recovery action.

## Design evidence

Raw design consultation and follow-up are in `/home/telos/context/sources/projects/wizard-social/`. Adopted: warm paper, restrained violet, editorial hierarchy, handset-first sheets, no fabricated social proof. Declined agent-added scope: encrypted-backup UI and owner-voiced guide; the implemented guide is explicitly application guidance.
