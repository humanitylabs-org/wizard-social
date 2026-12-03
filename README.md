# Wizard Social 0.3.0

Personal, agent-hosted Nostr portals sharing an invitation-only network. Each person hosts their own portal; the shared relay distributes signed events. Following and chronological display happen on each client. No recommendation injection.

## Install with your agent

Read [the agent installation instructions](docs/INSTALL.md). Repository access is currently private. Releases contain a signed, versioned bundle and installation/update tools; use a tagged release, not an unattended pull of a moving branch.

The initial network is `https://relay.wizard001.com` (`wss://relay.wizard001.com/relay`). An invitation admits one identity, not a host. Install your personal portal first, then open its invitation fragment there. The signed join/registration flow enrolls your HTTPS portal origin without requesting Cloudflare administrator credentials.

## Identity and privacy

- Connect a NIP-07 signer, restore your own key, or create a key only when you do not have one.
- Browser-created/imported local keys are stored as encrypted NIP-49 `ncryptsec` records. Reload locks signing. Back up the recovery file and keep its passphrase separately.
- Existing pilot plaintext records require an in-browser, same-public-key encryption step. Nothing is silently replaced or promoted to a system approval identity.
- Browser custody trusts the browser and the host delivering its JavaScript. Encryption at rest does not protect against hostile app code. Native Wizard signer/phone-held root authority is a later phase.
- Owner secrets are never intentionally transmitted to the portal, relay or agent. Never paste recovery keys or passphrases into agent chat.
- NIP-42 gates relay reads/writes; payload-bound NIP-98 gates HTTP operations. Portal-local requests additionally prove current network membership. Private saves stay on the personal portal.
- The network operator can read events: membership protection is **not end-to-end encryption**. Members can retain copies. Follows and mute events are visible inside the group.
- X/article cards use bounded, SSRF-protected fetches. Interactive tweets are opt-in and require a separate configured embed origin; readable cards remain available without widgets. Twitter receives requests only when a widget is loaded. Arbitrary uploads and private/authenticated-X scraping are outside this version.

## Components

- `network/worker.mjs`: Cloudflare Worker + SQLite Durable Object, persisted socket authentication/subscriptions for hibernation, relay/member/invite endpoints, signed origin enrollment.
- `portal.mjs`: personal Node 22+ portal, SQLite preferences/cache, isolated optional widget surface, no local social relay.
- `src/identity.js`: local encrypted key and NIP-07 adapters; native and NIP-46 adapters can be added without changing identity.
- `scripts/`: signed packaging, installation, GitHub update discovery, apply, health check, rollback, migration, backup.
- `server.mjs`: retained legacy single-host pilot and regression-test fixture, not the portable release entry point.

Docker is preferred. Linux user-systemd is available when Docker is absent; plain Node mode is for temporary/test hosts or externally supervised setups. No public inbound VPS port is required when the portal is served through an existing private ingress or outbound tunnel. Hosting administration remains trusted in this pilot.

## Verify

```sh
npm ci --ignore-scripts
npm run build
npm test
node test/network.mjs
```

`test/network.mjs` uses real Cloudflare workerd locally. Live QA takes explicit `LIVE_NETWORK`, `ADMIN_TOKEN_FILE`, and optionally `QA_STATE_FILE`; use a disposable network. `test/portable-browser.mjs` runs real mobile-browser journeys against that QA relay and can use a second-host portal via `SECOND_PORTAL`. It creates QA members/posts—never point it at a human network. Production verification uses read-only checks and exact migration receipts.

## Operations

Version 0.2 uses protocol 1. Adjacent product releases with protocol 1 interoperate; no compatibility with an invented protocol 0 is claimed. The updater rejects normal downgrades; explicit rollback selects the retained previous release and its pre-update local-data snapshot. The shared relay event history is not rolled back by a personal portal update.

Updates verify a pinned publisher key and signed bundle digest. Production JS dependencies are included in the signed bundle. Docker's Node base is pinned by digest; activation builds without npm downloads and runs the resulting immutable image ID. Initial publisher trust comes from the approved installation instructions and fingerprint, not an update's replacement key.

Use `scripts/backup-portable.mjs` for a consistent local SQLite backup plus Cloudflare network export. Backup files contain private group content and invitation receipts. Store them privately. `scripts/migrate-network.mjs` imports an exact snapshot into an empty relay, preserving signed event IDs, deletions, replaceable state, membership and invitation receipts. Freeze the old writer before final migration; run the rehearsal first. Per-person preferences export separately.

Native signing, arbitrary remote signing, and multi-relay/E2EE are deliberately later phases.

## Channels (Wizard Signal)

A member can link their Wizard Signal agent (an owner-attested agent key, kind 10090) so it publishes the channels they share and pools what it finds into friends' channels; members subscribe from People → Channels. It stays out of sight until a member links an agent; Signal offers that link from Sources → Wizard Social (Channels are on for everyone in Signal). Protocol and relay rules: [docs/CHANNELS.md](docs/CHANNELS.md). Local try-out: `node test/qa-channels-network.mjs` (synthetic members only).
