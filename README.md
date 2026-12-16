# Social

Everyone you follow on YouTube, Instagram, TikTok, X, Reddit, Bluesky and Mastodon, in one feed your agent ranks.
Social is a WizardOS app: it opens on a network switcher (All · YouTube · Instagram · TikTok · X · Reddit ·
Bluesky · Mastodon · Wizard Social) and one feed of the people you follow there, ranked by your agent against your own
plain-language rules ("no posts about crypto", "news from Reddit first").

<p>
  <img src="docs/screenshots/feed-phone.png" alt="Social's feed on a phone: the network switcher and posts from Reddit and Bluesky" width="280">
  <img src="docs/screenshots/feed-desktop.png" alt="Social's feed in a desktop window" width="520">
</p>

<sub>Screenshots use the app's synthetic test accounts, never real ones.</sub>

## Install it from the WizardOS Store

1. On your Wizard, open the **Store**, find **Social** and tap **Install**. Updates arrive through the Store
   like any other app.
2. Open it and connect your networks: each network has a tile that says its state in plain words, and one tap runs the
   best way your Wizard has (the Google app for YouTube subscriptions, your username for X, the public API for a
   Bluesky or Mastodon handle, your own sign-in for Instagram, TikTok and Reddit while your agent reads the following
   page once). Data-download files, pasted handles and subreddit names are under "More ways and settings".
3. Ask your agent to set your rules, or tap **Set rules** in the feed.

What it does with your data:

- Your Wizard fetches the public posts of the accounts you follow itself, every 2 hours. It is read-only: it never
  posts, likes or signs in to those networks on its own.
- Free public feeds cover YouTube, Reddit, Bluesky and Mastodon. X (SocialData) and Instagram/TikTok (Apify, capped at
  $0.50 a run) use your own optional keys; with none, the free networks still work. Every run keeps a receipt and its
  cost. X also works with no key: sign in to X once in your Wizard's browser and Social reads a few X pages there
  every couple of hours, read-only (X may lock accounts it sees reading automatically, more likely on a server).
- Everything stays in the app's own data folder on your Wizard.

The invite-only Wizard Social network is one more network in the switcher, with its own screens inside the app
(Network: your people, invites, your posts and your identity). It is described below as the network layer.

## For developers: the Wizard app (`feed/`)

On a Wizard, the app is called Social: an App Store app (`wizard.md`, `runtipi/`, `runtime.package: source`): the App Manager
mounts this repository read-only and runs `python feed/server.py` on the stock Python image (standard library only;
`feed/httplite.py` stands in for `requests`). It opens on the network switcher (All · YouTube · Instagram · TikTok ·
X · Reddit · Bluesky · Mastodon · Wizard Social) and the agent-ranked feed that used to be Wizard Signal's Social tab
(wizard-signal#22). Following holds who you follow per network and this app's provider keys (SocialData, Apify,
YouTube Data API, Jev); MCP at `POST /mcp` offers `social_rules_get` / `social_rules_set`; `/api/switches` lists no
switches (on for everyone). Data: `/data` (`social-feed.sqlite`, `keys.json`, `receipts/`, `social-agent.key`,
`portal-preferences.json`).

Network (`/network/`) is this repository's portal client built for the app (`web/vendor/wizard-social-network.js`,
`npm run build`; CI fails when it drifts): people, invites, your posts and identity, with the owner's key in their
browser as in a personal portal. `feed/portal_host.py` answers its `api/config` and `api/preferences` and passes its
network calls and relay socket through to the network unchanged (still signed by the owner for the network's own
address), so it also works in a sandboxed app window. Signed in, the client links the app's reading key (kind 10090).

- Tests: `cd feed && SOCIAL_TEST_SCRATCH=$TMPDIR python3 -m unittest test_socialfeed` (synthetic providers only).
- Run it like a box with fake providers: `python3 feed/qa_fake_server.py --port 19707` and the `SOCIAL_*` variables in
  `feed/qa_fake_social.py`, then `SOCIAL_DATA=<scratch> SOCIAL_PORT=<port> python3 feed/server.py` and open
  `http://127.0.0.1:<port>/wizard-social/`. `python3 feed/qa_fake_social.py --write <dir>` writes sample downloads.
- Moving an old Signal Social tab over: `feed/move_from_signal.py` (skill/SKILL.md).

# The Wizard Social network layer

Below the feed sits the Wizard Social network: personal, agent-hosted Nostr portals sharing an invitation-only
network. Each person hosts their own portal; the shared relay distributes signed events. Following and chronological
display happen on each client. No recommendation injection. On a Wizard you reach it from the app's Network screen;
the sections below are for running a personal portal on your own host.

## Install a personal portal with your agent

Read [the agent installation instructions](docs/INSTALL.md). Signed portal releases (v0.2.x, the GitHub Releases that carry `manifest.sig`) contain a versioned bundle and installation/update tools; use a tagged release, not an unattended pull of a moving branch.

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

A member can link their Wizard Signal agent (an owner-attested agent key, kind 10090) so it publishes the channels they share and pools what it finds into friends' channels; members subscribe from People → Channels. It stays out of sight until a member links an agent, and Signal offers that only behind its off-by-default `channels` switch. Protocol and relay rules: [docs/CHANNELS.md](docs/CHANNELS.md). Local try-out: `node test/qa-channels-network.mjs` (synthetic members only).

# License

MIT, see [LICENSE](LICENSE).
