# Agent installation instructions — Wizard Social 0.3.0

## Outcome

Install a **personal portal on your user's own host**, join the supplied Nostr network, and return the user's own HTTPS URL. Each member keeps their own identity and feed preferences. Never send them to the network owner's portal to sign up.

Repository: `defleur-agents/wizard-social` (currently private; obtain repository access or the publisher's installation kit before proceeding).
Network: `https://relay.wizard001.com`
Publisher: `wizard-social-release`
Publisher public-key fingerprint (SHA-256 of DER SPKI):
`87985416ee733a054f98f22e9bda95d7defab9fa946d0580f4f5d641f47f8bcc`

## 1. Preflight and obtain the signed release

Use Node 22+, `tar`, and GitHub CLI for repository downloads. Prefer a working Docker daemon. On Linux without Docker, select user-systemd. Select `node` only if another supervisor will manage the process or for a temporary test.

```sh
gh repo clone defleur-agents/wizard-social
cd wizard-social
git checkout v0.3.0
mkdir release
gh release download v0.3.0 --repo defleur-agents/wizard-social --dir release
```

A supplied installation kit contains the same source/tooling and release directory; it is an alternative transport, not a different release. The first installation trusts the approved source and fingerprint. Later updates must retain the pin.

Verify the shipped public key before installing:

```sh
node --input-type=module -e "import{readFileSync}from'node:fs';import{publisherFingerprint}from'./deployment/portable/lib.mjs';if(publisherFingerprint(readFileSync('publisher-public.pem'))!=='87985416ee733a054f98f22e9bda95d7defab9fa946d0580f4f5d641f47f8bcc')process.exit(1);console.log('Publisher pin verified')"
```

Choose an unused loopback port and a **personal HTTPS origin** using the host's existing private ingress or outbound tunnel. Avoid opening a public host port. Ask for missing domain/account permission through the agent's normal secure access workflow; do not invent domain credentials or replace their current apps. The host serving this portal is trusted with its browser code.

## 2. Install

Replace the example paths, port and personal origin below with actual values. Keep data outside release code. On a Docker host:

```sh
node scripts/install.mjs \
  --bundle ./release \
  --install-dir "$HOME/.local/share/wizard-social-install" \
  --data-dir "$HOME/.local/share/wizard-social-data" \
  --public-origin https://YOUR-PERSONAL-PORTAL \
  --network-api https://relay.wizard001.com \
  --port 8787 \
  --publisher wizard-social-release \
  --publisher-key ./publisher-public.pem \
  --runtime docker
```

Use `--runtime systemd` on Linux when Docker is unavailable. This installs a user unit with restart and reboot persistence (the user service manager must itself run at boot). No root/host Docker socket is passed to the application. Source-update tools still have their ordinary host user's installation authority.

The signed bundle includes production dependencies; installation never runs npm lifecycle scripts. Docker builds from a digest-pinned Node base and runs its built image ID. Its port is published only on `127.0.0.1`.

Optional interactive tweets require a second HTTPS origin that routes **only `/embed/tweet`** to this portal, preserving the original Host header or setting the trusted ingress marker `X-Wizard-Social-Surface: embed`. Set `--embed-origin https://YOUR-EMBED-ORIGIN`. Keep that origin distinct from the app. Without it, readable tweet/article cards work and interactive widgets gracefully fall back. A reverse proxy must forward `Authorization` and `X-Network-Authorization` unchanged; disable API response caching. The main portal must not expose `/embed/tweet` as a same-origin document.

## 3. Enroll the human, preserve their key

Return one already-prepared personal-portal link:
`https://YOUR-PERSONAL-PORTAL/#invite=SUPPLIED_TOKEN&network=https%3A%2F%2Frelay.wizard001.com`

Treat the one-use invitation token as a capability: keep it out of public repositories, issues and logs. The shared relay verifies the invitation and signed proof, then enrolls the new portal origin. Existing members register a new portal with signed NIP-98 proof; no Cloudflare API credential is needed on member hosts.

The human connects a NIP-07 signer, imports their own recovery backup, or creates a key if they have none. **The agent never handles the owner's secret or passphrase.** Supply their actual name at the onboarding screen. Existing browser pilot users encrypt their existing identity in place; preserve the same public key.

Have them download their encrypted recovery backup, keep its passphrase separately, and choose who to follow. Browser custody is an MVP limitation; importing the key into a native signer later preserves identity but does not erase prior copies or promote it to a system-approval root.

## 4. Verify before handing it over

```sh
node scripts/doctor.mjs --install-dir "$HOME/.local/share/wizard-social-install"
```

Check the HTTPS page and `/api/config`: it must name the expected shared network. Open the actual personal URL on mobile. Verify membership, following and history. Posting a human-attributed test requires the human's explicit action. Never fabricate a human post or read their browser secrets for QA. Use disposable identities on a separate QA network for automated write tests.

## 5. Updates

```sh
node scripts/check-latest.mjs --install-dir "$HOME/.local/share/wizard-social-install" --repository defleur-agents/wizard-social
```

This downloads inert release assets and verifies them against the installed publisher pin. It looks at the newest stable release that carries a signed portal bundle (the Wizard app's own releases, 0.4 and later, carry none and are skipped), and prints the exact verified bundle path and whether it is newer. It never executes or applies downloaded code. To apply an approved update:

```sh
node scripts/update-apply.mjs --install-dir "$HOME/.local/share/wizard-social-install" --bundle /EXACT/VERIFIED/BUNDLE
node scripts/doctor.mjs --install-dir "$HOME/.local/share/wizard-social-install"
```

The updater confirms the old runtime has stopped, stages and verifies a complete data backup, starts the candidate, checks health, and commits state atomically. Failed startup restores the original local data/runtime. Normal updates reject downgrades and altered publisher keys.

```sh
node scripts/rollback.mjs --install-dir "$HOME/.local/share/wizard-social-install"
```

Explicit rollback uses the prior immutable code and its saved pre-update local data. It can remove local preference changes since the update; the shared relay's signed posts are unaffected. API protocol 1 supports adjacent product releases that use protocol 1. This does not claim compatibility with an unimplemented older protocol.

## Future relay operators

Use `scripts/deploy_network.py` with your own Cloudflare token supplied through secure environment injection, your explicit zone, hostname and account. It provisions a Worker/SQLite Durable Object and verifies domain bindings. The generated admin token stays in an operator-only directory. Members need neither that token nor their own relay. Network export/import and invitation administration are operator functions; keep them separate from owner signing.
