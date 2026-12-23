---
wizard: 0.2
id: wizard-social
name: Social
type: service
category: app
version: 0.4.18
summary: Everyone you follow on YouTube, Instagram, TikTok, X, Reddit, Bluesky and Mastodon in one feed your agent ranks.
personal_data: reads who you follow and their public posts
tags: [communication]
license: MIT
icon: feed/static/icon.png
source: https://github.com/humanitylabs-org/wizard-social
runtime:
  kind: runtipi
  package: source
  config: runtipi/config.json
  compose: runtipi/docker-compose.yml
api:
  port: 9197
  path: /api
mcp:
  path: /mcp
  port: 9197
  transport: streamable-http
skill: skill/SKILL.md
view:
  path: /
  port: 9197
provides: [social-feed]
system: false
uses: [wizard-google, messenger, browser, wizard-twitterapi]
needs: []
health: /healthz
# Other sites' links Wizard opens here (wizard-os spec/WIZARD_MD.md "Links the app opens", wizard-ux#3037): an X post
# tapped anywhere in Wizard opens this app's post view, when the owner's switch wizard/app-links is on.
opens_links:
  - match: "https://x.com/*/status/*"
    open: "/?post={url}"
  - match: "https://twitter.com/*/status/*"
    open: "/?post={url}"
  - match: "https://www.x.com/*/status/*"
    open: "/?post={url}"
  - match: "https://www.twitter.com/*/status/*"
    open: "/?post={url}"
  - match: "https://mobile.twitter.com/*/status/*"
    open: "/?post={url}"
switches:
  contract: wizard.app-switches/1
  path: /api/switches
  # X through the owner's TwitterAPI.io app (wizard-os#1826): off until the owner turns it on (DECISIONS #118).
  cloud:
    x-twitterapi:
      sends: your X username and the X handles you follow
      to: TwitterAPI.io (through your TwitterAPI.io app)
---

# Social

Opens on the network switcher (All · YouTube · Instagram · TikTok · X · Reddit · Bluesky · Mastodon)
and one feed of the people you follow there, ranked by your agent against your own plain-language rules
(humanitylabs-org/wizard-social#7; this used to be Wizard Signal's Social tab, wizard-signal#22).

Following holds who you follow per network: a platform's data-download file (Instagram, TikTok, X), pasted handles,
subreddit names, a Bluesky or Mastodon handle whose follows are read from the public API, or YouTube subscriptions
through the Google app (it asks the owner's permission there). The box fetches those accounts' public posts itself
every 2 hours (free public feeds for YouTube, Reddit, Bluesky and Mastodon; SocialData for X, or the owner's
TwitterAPI.io app once he turns on its switch `x-twitterapi`, wizard-os#1826; Apify for Instagram and TikTok,
capped at $0.50 a run), keeps a receipt and the cost of every run, and the agent ranks them with
`social_rules_get` / `social_rules_set`. Read-only: it never signs in to, posts to or likes anything on those networks.
The tabs are Feed and Following; an old `#network` or `network/` address opens the Feed (wizard-social#47).

Connect your networks (humanitylabs-org/wizard-social#11, on for everyone): the first
screen and the empty Feed become one Connect screen, a tile per network saying its state in plain words; a tap runs the
best path the box has (Google app for YouTube, SocialData by username for X, the public API for Bluesky and Mastodon,
the owner's own sign-in plus the agent reading the following page once for Instagram, TikTok and Reddit). Uploads,
pasted handles, intervals and keys move under "More ways and settings". The agent gets `social_connect_status`,
`social_import_following` and `social_signin_link`.

One X post from its link (humanitylabs-org/wizard-social#39, on for everyone): `/?post=<x.com or twitter.com
/<user>/status/<id> link>` opens that one post (text, author, photos and video, the quoted post) read free from X's
public embed and cached in `xposts/`, with Open in X; Show replies loads its replies from SocialData only on that tap
(else See replies on X); a deleted or private post shows a plain message. The agent gets `social_post_get {url}`.
`opens_links` declares those X post links (x.com, twitter.com, www./mobile.), so with the shell's switch
`wizard/app-links` on (humanitylabs-org/wizard-ux#3037) a post link tapped in Messenger, a chat, Mail or Notes opens
here beside the chat instead of on X; its top bar offers the original on X.

Keys: the optional install fields, or Following > Keys (saved in the app's data folder, never shown again).
Everything lives in the app's own data folder (`/data`: `social-feed.sqlite`, `keys.json`, `receipts/`,
`social-agent.key`). `/api/switches` lists no switch: the feed and the Connect screen are on for everyone.

Moving a Social tab over from Wizard Signal: `python3 feed/move_from_signal.py --from <Signal data folder>
--to <this app's data folder> --signal-env <Signal's app.env> --delete-source` (skill/SKILL.md).
