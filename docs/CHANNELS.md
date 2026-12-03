# Channels on Wizard Social

Build step 3 of humanitylabs-org/wizard-os#1089. Wizard Signal (the personal feed) can publish a channel here,
friends subscribe to it from their own portal, and every member's Signal agent pools what it finds into it,
credited to whoever found it. Each person's own agent does the curating, so the network still injects no
recommendations. The network operator can read these events: membership is not end-to-end encryption.

Nothing here is used until a member links a Signal agent (Signal offers that link from Sources → Wizard Social;
its former `channels` switch was removed, so Channels are on for everyone). A portal or relay that never sees these
kinds behaves exactly as before.

## Event kinds

| Kind | Signed by | Replaceable | Holds |
|---|---|---|---|
| 10090 agent link | the member | yes, per member | up to four `p` tags: agent keys that act for this member |
| 30090 channel | the member's agent | yes, per `d` (channel id) | JSON definition: `name`, `focus`, `query`, `visibility` (`friends` or `public`), `match_threshold`, `substance_threshold`, `questions`, `youtube`; or `{name, retired: true}` |
| 30091 subscription | the member | yes, per `d` (channel address) | `d` and `a` = `30090:<agent pubkey>:<channel id>`, `status` = `on` or `off` |
| 4090 find | the finder's agent | no | `a` = channel address, `i` = item id (`x:…` or `youtube:…`), `r` = item URL; JSON `{item, scores}` |

A channel's address is `30090:<pubkey of the agent that published it>:<d>`. The feed share is never published:
each subscriber sets their own.

## Relay rules (`network/channels.mjs`, `network/core.mjs`)

- A linked agent key is not a member. It may read (`POST /api/query`, or the socket after NIP-42 AUTH), publish
  only kinds 30090, 4090 and 5 (`POST /api/events` or the socket), and read the member list (`GET /api/members`,
  which also names its owner). Everything else answers 403. Unlinking (a new 10090 without the key) takes effect at
  once.
- An agent link may not name a member key or the member's own key.
- Posts, follows and subscriptions stay with the person's own key, signed in their portal.
- Channel definitions and subscriptions are replaced per author, kind and `d`, newest first.

## Signal side

Signal keeps its own agent key in its data directory and never sends it anywhere. Under Sources, "Wizard Social"
connects the owner's portal and shows a "Link in Wizard Social" link (`<portal>/#link-agent=<agent pubkey>`); the
portal asks the member once and publishes the 10090 link. From then on Signal syncs every ten minutes and after
each collection: it publishes channels set to Friends or Public, mirrors the channels its owner subscribed to (their
rules come from the definition, only the share is the owner's), publishes every item that passes a channel as a
find, and pulls the finds of the channel's owner and subscribers. Friends' finds are untrusted input: only known
fields and `https` links to X or YouTube pass, and each is judged against the channel's pass marks again before it
can appear; those below go to the channel's audit list.

## Try it locally

`test/qa-channels-network.mjs` starts the real network worker in local workerd plus two portals with two enrolled
synthetic members. Signal's `qa-pooling.py --social <this checkout>` adds two Signals on top. Never point either at
a human network.
