# Portable Wizard Social MVP

Approved outcome: four humans use agent-installed personal portals, one Cloudflare-native invitation-only Nostr relay, one owner identity each, chronological following, existing rich cards, versioned installation/update/rollback. Existing pilot preserved until verified cutover.

Lane: consequential reusable release. Triggers: authentication, cross-origin API, schema/data migration, new hosting dependency, distributable installer. Parent Archimedes owns implementation/integration; Fable reviewed architecture in two substantive rounds. No native Authority, full ID broker, agent delegation or automatic curation in this release. No autonomous messages/invitations to participants.

Acceptance:
1. Two distinct portal origins exchange signed notes/replies through real Cloudflare DO; outsider reads/writes fail and reconnect/persisted history pass.
2. Connect/import/create uses a signer adapter; encrypted device-local storage/recovery preserves identity, exact human owner actions remain. Current key never silently replaced.
3. Packaged install works in a clean environment with only declared dependencies; version check/apply/health/rollback preserve identity/data, signatures checked against pinned publisher.
4. Existing pilot migration preserves exact event IDs/signatures/deletion/replaceable state and private per-owner preferences, with reversible backup/cutover.
5. Independent security review, mobile/browser user-job checks, and a verified canonical live URL plus prepared onboarding instructions. Real humans' device enrollments may remain explicitly human gates.

First slice: Cloudflare DO relay port with existing NIP42/98 semantics; configured portal origins authenticate directly to shared network API. One product semver and protocol v1. GitHub publication requires confirmed namespace/visibility; prepare sanitized package meanwhile. No production identity-secret reading.
