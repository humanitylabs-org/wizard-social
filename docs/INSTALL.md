# Install Wizard Social 0.2.0

This is a local, signed release-bundle workflow. It intentionally does **not** fetch a URL or execute a remote install script. Publication destination remains a release gate: replace `<REPOSITORY_RELEASE_URL>` only after the repository namespace and visibility are approved.

## Preconditions and human gates

- Node.js **22+**, `npm`, GNU/BSD `tar`, and a local release bundle directory received through an approved channel.
- Docker is the preferred runtime. The supplied Docker path needs a working Docker daemon. `--runtime node` is the tested fallback for a host-managed process; it is not a systemd unit by itself. A systemd operator must point `ExecStart` at the installed immutable `app/portal.mjs` and keep the same explicit environment.
- Obtain the publisher's Ed25519 **public** key through a separate trusted bootstrap channel and verify its fingerprint with the publisher. Do not accept a key downloaded with an update bundle. Publisher private keys stay in release CI/HSM; installer scripts never generate keys.
- Choose and approve HTTPS/domain termination separately. The portal binds loopback by default (`127.0.0.1`); expose it only through an operator-configured HTTPS reverse proxy. Confirm `PUBLIC_ORIGIN` is the final HTTPS origin before installing.
- Obtain the exact shared `NETWORK_API` URL and make the human identity/key enrollment and Cloudflare access decisions separately. Never put owner keys in a release bundle.

## Package a release (publisher only)

Build `dist/` first, then sign on the trusted publisher system. `portal.mjs` is the Node 22 portal entry point supplied by the application lane. The source must contain `portal.mjs`, `package.json`, `package-lock.json`, built `dist/`, `Dockerfile`, and any `preview/*.mjs` or `preview-*.mjs` files.

```sh
node scripts/release.mjs --source . --out ./release-0.2.0 --version 0.2.0 \
  --publisher wizard-social-release --signing-key /secure/path/publisher-ed25519-private.pem
```

The output directory is immutable: `wizard-social-0.2.0.tar.gz`, `manifest.json`, and detached `manifest.sig`. The manifest signs the artifact digest, version, protocol, and publisher identity. Never overwrite it in place.

## First install

All portal values are explicit. Use a dedicated state/data directory outside the code checkout.

```sh
node scripts/install.mjs \
  --bundle /approved/media/release-0.2.0 \
  --install-dir /srv/wizard-social \
  --data-dir /srv/wizard-social-data \
  --public-origin https://portal.example.invalid \
  --network-api https://network.example.invalid \
  --port 8787 \
  --publisher wizard-social-release \
  --publisher-key /approved/media/publisher-ed25519-public.pem \
  --runtime docker
```

`--runtime docker` builds from the verified local artifact and publishes only `127.0.0.1:PORT`. If Docker is unavailable, use `--runtime node`; supervise that loopback-only process with the reviewed `deployment/portable/wizard-social-node.service.template` (replace immutable release and `/etc/wizard-social/portal.env` paths after each approved update). The release still runs `npm ci --omit=dev` from its included lockfile, so Node mode needs registry access (or a pre-populated approved npm cache).

## Check, update, rollback, and diagnose

```sh
node scripts/update-check.mjs --install-dir /srv/wizard-social --bundle /approved/media/release-next
node scripts/update-apply.mjs --install-dir /srv/wizard-social --bundle /approved/media/release-next
node scripts/doctor.mjs --install-dir /srv/wizard-social
node scripts/rollback.mjs --install-dir /srv/wizard-social
```

An update validates the pre-pinned publisher identity, signature, and artifact hash before extraction. It locks the install, makes a pre-migration data backup, stops the old runtime, starts and checks `/health`, and only then switches state. A failed health check restores the backup and old runtime and exits nonzero; an unsuccessful compensating rollback also exits nonzero. Releases stay under `INSTALL_DIR/releases`; state, backups, logs, and identity data are outside them.

Current application semver is **0.2.0**. `/health` is JSON with `ok`, `version: "0.2.0"`, and `protocol: 1`. API protocol v1 accepts v1 and v0 (N-1); a future protocol removal requires a staged compatibility release.

Publication placeholder: `<REPOSITORY_RELEASE_URL>`.
