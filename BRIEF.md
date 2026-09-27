# Wizard Social MVP — outcome owner: Archimedes

User authorized a working impressive MVP: private preferred, public acceptable, initially James/Novaire/Robert/Miguel, future any Wizard can connect. No external invitations/messages are authorized.

## Acceptance
1. A recipient-accessible HTTPS application supports invite redemption with locally held Nostr identity (or NIP-07 signer), profiles, and recovery-key export/import.
2. Two independent users share external links/comments, receive live updates, follow/unfollow, react, and reply. Feed is chronological; recommendations 0. Saved items and draft custody work.
3. Standard signed Nostr events and NIP-42 relay auth persist through restart. Uninvited users cannot read/write in private mode. Public-read mode is tested in an isolated fixture, never switches existing private data automatically.
4. Mobile and desktop browser journeys, share-target URL handling, root/nested Back, errors, and reload pass. Actual device share-sheet installation remains a disclosed hardware gate.
5. Durable loopback service, dedicated HTTPS hostname, one-use owner entry link and in-app invite creation; independent read-only review before final handoff.

## Route and preflight
Consequential: new runtime dependency, storage, auth, public edge and user flow. Isolated greenfield repository on mvp baseline 4a94a58. Direct Hermes implementation. Claude Fable CLI product/visual design; prompt and raw response under context/sources/projects/wizard-social. Read-only fresh review after integration.

Coracle inspected upstream .env.template and engine/core.ts: broad routing/indexer/signer/search surfaces, closed-groups documentation drift, full app includes markets/zaps and a large default-follow set. Choose a focused standards-based nostr-tools client rather than invasive stripping of full Coracle. Reuse tested signing/event primitives. Dedicated Node HTTP/WebSocket relay using durable SQLite, signed HTTP NIP-98 requests and NIP-42 subscription auth. Membership-gated reads/writes cost little beyond public-read, so prefer private. No end-to-end encryption claim.

## Independent engineering position (before designer response)
Scope first: one relay, one group, URL+comment, replies, likes, follows, owner-issued one-use invites. Avoid source scraping, external preview fetching, bots, content seeding as named humans, or modifying Wizard itself. Authentic empty state with app-guide content only if explicitly attributed. Build a compact client using a small local bundle and enforce self-only network CSP; browser-generated key remains on device and requires backup. Public shell exposes no member records. Public-mode future change requires new deployment/data store so private history cannot silently become public. HTTPS candidate hostname social.wizard001.com subject to DNS/edge preflight.
