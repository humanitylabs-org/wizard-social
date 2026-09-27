# Deployment-agent notes

- Only signed, immutable local bundles are install inputs. Never add a `curl | sh`, automatic arbitrary URL downloader, or a trust-on-first-use update key path.
- Publisher identity is bootstrapped once from a human-approved public key and copied under the install state directory. Updates must verify that pin before extraction.
- Keep `DATA_DIR`, install state, backups, and logs outside release directories. Do not generate owner or publisher secrets on a portal host.
- Preserve the loopback bind default. HTTPS/domain exposure, reverse proxy configuration, Cloudflare deployment, and human identity enrollment are explicit operator gates.
- Docker is preferred when its daemon is available. Node/systemd is a declared fallback; do not represent an untested Docker daemon as verified.
- Release package contents are intentionally narrow: Node production dependencies, `portal.mjs`, built `dist/`, and preview modules. Do not package credentials, local paths, or private domains.
