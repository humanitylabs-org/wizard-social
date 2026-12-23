"""Synthetic social providers for the Social tab (wizard-signal#22). Never real accounts.

Served by qa_fake_server.py. Point Wizard Social at it with:
  SOCIAL_YOUTUBE_WEB_BASE=http://<host>:<port>        YouTube channel pages and /feeds/videos.xml
  SOCIAL_REDDIT_BASE=http://<host>:<port>             /r/<a+b>/new/.rss
  SOCIAL_BSKY_BASE=http://<host>:<port>               /xrpc/app.bsky.graph.getFollows, app.bsky.feed.getAuthorFeed
  SOCIAL_MASTODON_BASE=http://<host>:<port>           /api/v1/accounts/...
  SOCIAL_APIFY_BASE=http://<host>:<port>  + APIFY_TOKEN=fixture   Instagram and TikTok
  SOCIAL_SOCIALDATA_SEARCH=http://<host>:<port>/twitter/search + SOCIALDATA_API_KEY=fixture   X
  SOCIAL_X_EMBED_BASE=http://<host>:<port>            X's public embed (/tweet-result) for one post opened from its link
                                                       (/?post=<link>, #39): ids 20 and 1900000000000000001 (photo, quote,
                                                       3 replies via SocialData); 1900000000000000002 only via SocialData
  WIZARD_GRANTS_FILE=<file from --grants>              the Google app's /consumer/v1 (YouTube subscriptions) and
                                                       Messenger's /consumer/v1/own-accounts (X @fixture_me, Instagram)
                                                       and the Browser app's sign-in handoff (/consumer/v1/handoff,
                                                       /consumer/v1/read): its fixture viewer at /browser/handoff/ has a
                                                       "Done, give it back" button; the following page then links the
                                                       three IG_ACCOUNTS (TikTok: TT_ACCOUNTS, Reddit: 2 subreddits)
                                                       and the TwitterAPI.io app's /api/status, /api/x-user-followings
                                                       (@fixture_me follows 3) and /api/x-search (wizard-os#1826)
  (X without a SocialData key, #40: the Browser's x.com reads show @fixture_me's following page and timelines whose
   posts the /tweet-result embed serves; see x_browser_page)
  SOCIAL_FAKE_BLOCKED=instagram.com[,tiktok.com]      (on this fake) the Browser's read of that sign-in page shows Chrome's
                                                       "HTTP ERROR 429" page, as Instagram does to a data-center Wizard (#27)
Every account posts a few synthetic posts; one post per X and Instagram account is about crypto, so a rule like
"no posts about crypto" has something to leave out.

`python3 qa_fake_social.py --write <dir>` writes sample data-download files there: instagram-download.zip
(connections/followers_and_following/following.json, 3 accounts), tiktok-user_data.json (3), x-archive.zip
(data/following.js, 2 account ids) and handles.txt (3 X handles). Add `--grants http://<host>:<port>` to also write
google-grants.json, an App Manager grants file whose wizard-google endpoint is this fake: the first YouTube import from
Google answers grant_required, the app's access request stands in for the owner's Allow tap, and the next import reads
the 2 fixture channels.
"""
import datetime as dt
import io
import json
import os
import re
import zipfile
from urllib.parse import parse_qs, urlsplit

IG_ACCOUNTS = ['fixture_ig_anna', 'fixture_ig_ben', 'fixture_ig_cleo']
TT_ACCOUNTS = ['fixture_tt_dan', 'fixture_tt_eve', 'fixture_tt_fin']
X_IDS = {'1000000001': 'fixture_x_gus', '1000000002': 'fixture_x_hal'}
YT = {'@fixturechan': 'UCfixture000000000000001', '@fixturetwo': 'UCfixture000000000000002'}
SHORT_IDS = {'UCfixture000000000000001': ['fxShort0001', 'fxShort0002', 'fxShort0003']}
BSKY_FOLLOWS = ['fixture-iris.bsky.social', 'fixture-jon.bsky.social']
MASTO_FOLLOWS = ['kim@fixture.social', 'lou@fixture.social']
CALLS = []
GOOGLE = {'allowed': False, 'requests': []}
GOOGLE_GRANT = 'fixture-google-grant'
# The owner's own accounts as Messenger knows them, and who @fixture_me follows on X (SocialData), for the Connect screen.
MESSENGER_PATH = '/consumer/v1/own-accounts'
MESSENGER_GRANT = 'fixture-messenger-grant'
MESSENGER_ACCOUNTS = [{'network': 'twitter', 'username': 'fixture_me'}, {'network': 'instagram', 'username': 'fixture_me_ig'}]
X_USERS = {'fixture_me': '3000000001'}
X_FOLLOWING = {'3000000001': ['fixture_x_gus', 'fixture_x_hal', 'fixture_x_ivy']}
# The Browser app's sign-in handoff (humanitylabs-org/browser, /consumer/v1/handoff and /read) for Instagram/TikTok/Reddit.
BROWSER_GRANT = 'fixture-browser-grant'
TWITTERAPI_GRANT = 'fixture-twitterapi-grant'
TWITTERAPI = {'status': 'connected', 'fail': None, 'calls': []}  # the owner's TwitterAPI.io app (wizard-os#1826)
BROWSER = {'session': None, 'done': False, 'page': None, 'reads': 0, 'checks': 0, 'blocked': set()}
# Sites whose sign-in page this fake Browser shows as Chrome's "HTTP ERROR 429" page, like Instagram does to a
# data-center Wizard (wizard-social#27): BROWSER['blocked'] in tests, or SOCIAL_FAKE_BLOCKED=instagram.com,tiktok.com.
CHROME_429 = ('This page isn\u2019t working\n%s is currently unable to handle this request.\nHTTP ERROR 429\nReload')
RD_SUBS = ['fixturesub_one', 'fixturesub_two']
VIEWER = ('<!doctype html><meta name="viewport" content="width=device-width"><title>Browser</title><body style="font:16px '
          'system-ui;margin:16px"><p>Fixture sign-in for <b>%s</b>. In a Wizard this is your signed-in browser; sign in, '
          'then:</p><button id="d" style="font-size:18px;padding:12px">Done, give it back</button><p id="n"></p><script>'
          'd.onclick=async()=>{await fetch("done",{method:"POST"});n.textContent="Your agent has the browser back."}</script>')


def _now(minutes=0):
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=minutes)).replace(microsecond=0)


def _iso(minutes=0):
    return _now(minutes).isoformat().replace('+00:00', 'Z')


def _send(h, code, body, ctype='application/json'):
    raw = body if isinstance(body, bytes) else (json.dumps(body) if not isinstance(body, str) else body).encode()
    h.send_response(code)
    h.send_header('Content-Type', ctype)
    h.send_header('Content-Length', str(len(raw)))
    h.end_headers()
    h.wfile.write(raw)
    return True


def _num(s):
    return sum(ord(c) for c in s)


# One X post opened from its link (wizard-social#39): X's public embed (/tweet-result, no key) and SocialData's
# single-post lookup and replies (/twitter/tweets/<id>[/comments]). 20 is @jack's first post as the embed serves it;
# X_FX_POST has a photo, a quoted post and 3 replies (2 per page); X_FX_PRIVATE is gone from the embed (a protected
# account) but SocialData has it; any other id is gone from both.
X_FX_POST, X_FX_PRIVATE = '1900000000000000001', '1900000000000000002'
_FX_PIC = 'https://picsum.photos/seed/fxpost/800/600'
X_EMBED = {
    '20': {'__typename': 'Tweet', 'id_str': '20', 'text': 'just setting up my twttr', 'lang': 'en', 'created_at': '2006-03-21T20:50:14.000Z',
           'favorite_count': 326956, 'conversation_count': 19255, 'entities': {},
           'user': {'id_str': '12', 'name': 'jack', 'screen_name': 'jack', 'is_blue_verified': True,
                    'profile_image_url_https': 'https://picsum.photos/seed/fxjack/96/96'}},
    X_FX_POST: {'__typename': 'Tweet', 'id_str': X_FX_POST, 'text': 'Fixture post with a photo, quoting a friend. https://t.co/fxpic', 'lang': 'en',
                'created_at': '2026-12-01T10:00:00.000Z', 'favorite_count': 12, 'conversation_count': 3,
                'entities': {'media': [{'url': 'https://t.co/fxpic'}]},
                'mediaDetails': [{'type': 'photo', 'media_url_https': _FX_PIC, 'url': 'https://t.co/fxpic'}],
                'user': {'name': 'Fixture Poster', 'screen_name': 'fixture_poster', 'profile_image_url_https': 'https://picsum.photos/seed/fxav/96/96'},
                'quoted_tweet': {'__typename': 'Tweet', 'id_str': '1800000000000000009', 'text': 'The quoted fixture post.',
                                 'created_at': '2026-11-30T09:00:00.000Z',
                                 'user': {'name': 'Fixture Friend', 'screen_name': 'fixture_friend'}}},
}
X_REPLIES = {X_FX_POST: [{'id_str': str(1900000000000000100 + i), 'full_text': f'@fixture_poster Fixture reply {i + 1}.', 'lang': 'en',
                          'tweet_created_at': '2026-12-01T11:0%d:00Z' % i, 'in_reply_to_status_id_str': X_FX_POST,
                          'in_reply_to_screen_name': 'fixture_poster',
                          'user': {'screen_name': f'fixture_replier{i + 1}', 'name': f'Fixture Replier {i + 1}'}} for i in range(3)]}
X_SOCIALDATA_ONLY = {X_FX_PRIVATE: {'id_str': X_FX_PRIVATE, 'full_text': 'A fixture post only SocialData can read.', 'lang': 'en',
                                    'tweet_created_at': '2026-12-02T08:00:00Z', 'user': {'screen_name': 'fixture_private', 'name': 'Fixture Private'}}}


# X read in the owner's signed-in browser (wizard-social#40): @fixture_me's following page links X_FOLLOWING; the home
# timeline and each profile link recent posts (real-looking X post numbers, so their time is in the number) that X's
# embed (/tweet-result) then serves. @fixture_stranger is on the home timeline but not followed.
X_BROWSER_POSTS = {}
X_EPOCH_MS = 1288834974657
X_BROWSER_AT = {}  # one time per post, so every page that shows it links the same post number


def _x_post_at(handle, i):
    return X_BROWSER_AT.setdefault((handle, i), _now(10 + _num(handle) % 50 + 45 * i))


def _x_post_id(handle, i):
    ms = int(_x_post_at(handle, i).timestamp() * 1000)
    return str(((ms - X_EPOCH_MS) << 22) + _num(handle) * 10 + i)


def x_browser_page(url):
    path = urlsplit(url).path.rstrip('/')
    nav = [{'href': 'https://x.com/home', 'text': 'Home'}, {'href': 'https://x.com/explore', 'text': 'Explore'},
           {'href': 'https://x.com/fixture_me', 'text': 'Profile'}]
    if path.endswith('/following'):
        people = X_FOLLOWING[X_USERS['fixture_me']]
        return {'title': 'People followed by @fixture_me / X', 'text': 'Following',
                'links': nav + [{'href': f'https://x.com/{n}', 'text': '@' + n} for n in people]}
    authors = (['fixture_x_gus', 'fixture_x_hal', 'fixture_stranger'] if path == '/home' else [path.strip('/')])
    links = []
    for a in authors:
        for i in range(2):
            pid = _x_post_id(a, i)
            X_BROWSER_POSTS[pid] = {'__typename': 'Tweet', 'id_str': pid, 'lang': 'en', 'entities': {},
                                    'text': f'{a} wrote this on X, read in the signed-in browser (post {i + 1}).',
                                    'created_at': _x_post_at(a, i).isoformat().replace('+00:00', '.000Z'),
                                    'user': {'screen_name': a, 'name': a.replace('_', ' ').title(),
                                             'profile_image_url_https': f'https://picsum.photos/seed/fxav{_num(a) % 7}/96/96'}}
            links += [{'href': f'https://x.com/{a}', 'text': '@' + a}, {'href': f'https://x.com/{a}/status/{pid}', 'text': f'{i + 1}h'},
                      {'href': f'https://x.com/{a}/status/{pid}/analytics', 'text': ''}]
    return {'title': 'Home / X' if path == '/home' else f'{path.strip("/")} / X', 'text': 'Home', 'links': nav + links}


def handle_x_post(h, path, q):
    """X's embed endpoint and SocialData's single post and replies (wizard-social#39); False for any other path."""
    if path == '/tweet-result':
        CALLS.append(f"{path}?id={q.get('id', '')}")
        post = X_EMBED.get(q.get('id', '')) or X_BROWSER_POSTS.get(q.get('id', ''))
        return _send(h, 200, post) if post else _send(h, 404, '<!DOCTYPE html><html><title>X / ?</title></html>', 'text/html')
    m = re.fullmatch(r'/twitter/tweets/(\d+)(/comments)?', path)
    if not m:
        return False
    if not h.headers.get('Authorization', '').startswith('Bearer '):
        return _send(h, 401, {'message': 'missing key'})
    CALLS.append(path + ('?cursor=' + q['cursor'] if q.get('cursor') else ''))
    if m[2]:
        page = int(q.get('cursor') or 0)
        rows = X_REPLIES.get(m[1], [])
        return _send(h, 200, {'tweets': rows[page * 2:page * 2 + 2], 'next_cursor': str(page + 1) if (page + 1) * 2 < len(rows) else None})
    post = X_SOCIALDATA_ONLY.get(m[1])
    return _send(h, 200, post) if post else _send(h, 404, {'status': 'error', 'message': 'Tweet not found'})


def x_posts(handles):
    """Synthetic X search rows shaped like SocialData's: photos, a long post, a quote, a reply and a native repost
    (wizard-social#18). Pictures are public placeholder photos (https, as the app's CSP allows only https images)."""
    def img(seed):
        return f'https://picsum.photos/seed/fx{seed}/96/96' if seed.startswith('av') else f'https://picsum.photos/seed/fx{seed}/800/600'
    out = []
    for h in handles:
        user = {'screen_name': h, 'name': h.replace('_', ' ').title(), 'profile_image_url_https': img(f'av{_num(h) % 7}_normal')}
        for i, text in enumerate([f'{h} shares a concrete build log, step {_num(h) % 9}. ' + ' '.join(
                                      f'Day {d}: measured, fixed one thing, wrote it down, and moved on to the next part.' for d in range(1, 9)),
                                  f'{h}: crypto prices again, buy the dip on this token.',
                                  f'{h} posted a photo from the trail.']):
            rid = str(10 ** 17 + _num(h) * 1000 + i)
            row = {'id_str': rid, 'full_text': text, 'user': user, 'tweet_created_at': _iso(30 * i + _num(h) % 20 + 1), 'lang': 'en'}
            if i == 1:
                row['quoted_status'] = {'id_str': str(10 ** 17 + 9), 'full_text': 'Markets are a voting machine in the short run and a weighing machine in the long run.',
                                        'user': {'screen_name': 'fixture_quoted', 'name': 'Quoted Person', 'profile_image_url_https': img('av3_normal')},
                                        'tweet_created_at': _iso(300), 'extended_entities': {'media': [{'media_url_https': img('q1')}]}}
            if i == 2:
                row['extended_entities'] = {'media': [{'media_url_https': img(f'p{k}')} for k in range(3)]}
            out.append(row)
        out.append({'id_str': str(10 ** 17 + _num(h) * 1000 + 5), 'full_text': f'2/ {h} again: the part that took longest was writing it down.', 'user': user,
                    'lang': 'en', 'tweet_created_at': _iso(_num(h) % 20), 'in_reply_to_status_id_str': out[-3]['id_str'], 'in_reply_to_screen_name': h})
        reply = str(10 ** 17 + _num(h) * 1000 + 3)
        out.append({'id_str': reply, 'full_text': f'@fixture_friend Agreed, {h} will try that next week.', 'user': user, 'lang': 'en',
                    'tweet_created_at': _iso(_num(h) % 20 + 10), 'in_reply_to_status_id_str': str(10 ** 17 + 7), 'in_reply_to_screen_name': 'fixture_friend'})
        out.append({'id_str': str(10 ** 17 + _num(h) * 1000 + 4), 'full_text': 'RT @fixture_original: A good map...', 'user': user,
                    'tweet_created_at': _iso(_num(h) % 20 + 5), 'lang': 'en',
                    'retweeted_status': {'id_str': str(10 ** 17 + 8), 'full_text': 'A good map is worth a thousand directions. Here is the trail we walked today.',
                                         'user': {'screen_name': 'fixture_original', 'name': 'Original Author', 'profile_image_url_https': img('av5_normal')},
                                         'tweet_created_at': _iso(600), 'lang': 'en', 'extended_entities': {'media': [{'media_url_https': img('rt1')}]}}})
    return out


def handle_get(h):
    u = urlsplit(h.path)
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    path = u.path
    if path == '/api/status':
        return handle_twitterapi(h, path, {}) or True
    if path.startswith('/v2/'):
        return handle_apify_get(h, path)
    m = re.fullmatch(r'/r/([A-Za-z0-9_+]+)/new\.json', path)
    if m:  # Reddit's JSON listing (score, comments, self text); the RSS route below is its fallback
        CALLS.append(path)
        kids = [{'kind': 't3', 'data': {'id': f'fx{n}{i}{sub[:3].lower()}', 'subreddit': sub, 'author': f'fixture_user{i}',
                                        'title': f'Fixture thread {i} in r/{sub}', 'score': 120 * (i + 1) + n, 'num_comments': 14 * (i + 1),
                                        'selftext': (f'Synthetic post {i} in r/{sub}. ' * 30).strip() if i == 0 else '',
                                        'permalink': f'/r/{sub}/comments/fx{n}{i}{sub[:3].lower()}/fixture_post_{i}/',
                                        'created_utc': _now(20 * i + n + 2).timestamp()}}
                for n, sub in enumerate(m[1].split('+')) for i in range(2)]
        return _send(h, 200, {'kind': 'Listing', 'data': {'children': kids}})
    if path == MESSENGER_PATH:  # Messenger's read-only list of the owner's own signed-in accounts (wizard-social#11)
        if h.headers.get('X-Wizard-Grant') != MESSENGER_GRANT:
            return _send(h, 401, {'error': {'code': 'caller_unknown', 'message': 'Send X-Wizard-Grant.'}})
        return _send(h, 200, {'accounts': MESSENGER_ACCOUNTS})
    if path in ('/browser/handoff/', '/handoff/'):  # the real Browser serves it at /handoff/ (its owner route)
        site = urlsplit(BROWSER['page'] or '').hostname or ''
        if _blocked(site):  # what the owner's browser frame shows on a blocked sign-in page
            return _send(h, 200, ('<!doctype html><meta name="viewport" content="width=device-width"><body style="font:16px system-ui;'
                                  'margin:16px"><pre style="white-space:pre-wrap;font:inherit">%s</pre>' % (CHROME_429 % site)).encode(), 'text/html')
        return _send(h, 200, (VIEWER % (BROWSER['page'] or 'nothing')).encode(), 'text/html')
    if path == '/consumer/v1/handoff':
        if h.headers.get('X-Wizard-Grant') != BROWSER_GRANT:
            return _send(h, 401, {'error': 'a Wizard app grant (X-Wizard-Grant) is required'})
        return _send(h, 200, {'active': bool(BROWSER['session']) and not BROWSER['done'], 'owner_done': BROWSER['done'],
                              'owner_opened': bool(BROWSER['session']), 'session_id': BROWSER['session']})
    if handle_x_post(h, path, q):
        return True
    if path == '/twitter/friends/list':  # SocialData: who a user follows (public), by user id
        if not h.headers.get('Authorization', '').startswith('Bearer '):
            return _send(h, 401, {'message': 'missing key'})
        CALLS.append(path + '?' + u.query)
        names = X_FOLLOWING.get(q.get('user_id'), [])
        page = int(q.get('cursor') or 0)
        rows = names[page * 2:page * 2 + 2]  # two per page, so paging is exercised
        more = (page + 1) * 2 < len(names)
        return _send(h, 200, {'users': [{'id_str': str(2000000000 + _num(n)), 'screen_name': n, 'name': n.title()} for n in rows],
                              'next_cursor': str(page + 1) if more else None})
    if path.startswith('/twitter/user/'):
        uid = path.rsplit('/', 1)[-1]
        if uid.lower() in X_USERS:
            CALLS.append(path)
            return _send(h, 200, {'id_str': X_USERS[uid.lower()], 'screen_name': uid.lower(), 'name': 'Fixture Me'})
        name = X_IDS.get(uid)
        CALLS.append(path)
        return _send(h, 200 if name else 404, {'id_str': uid, 'screen_name': name, 'name': (name or '').title()} if name else {'message': 'not found'})
    if path.startswith('/@') and path[1:].lower() in YT:
        return _send(h, 200, f'<html><script>var ytInitialData={{"metadata":{{"channelMetadataRenderer":{{"externalId":"{YT[path[1:].lower()]}"}}}}}}</script></html>', 'text/html')
    if path == '/feeds/videos.xml':
        CALLS.append(path + '?' + u.query)
        cid = q.get('channel_id') or ('UC' + q['playlist_id'][4:] if q.get('playlist_id', '').startswith('UUSH') else '')
        if cid not in YT.values():
            return _send(h, 404, b'', 'text/html')
        shorts = SHORT_IDS.get(cid, [])
        vids = shorts if q.get('playlist_id') else shorts + [f'fxVideo0{cid[-2:]}{i}' for i in range(2)]
        entries = ''.join(f'''<entry><id>yt:video:{v}</id><yt:videoId>{v}</yt:videoId><yt:channelId>{cid}</yt:channelId><title>Fixture video {v}</title>
<link rel="alternate" href="https://www.youtube.com/watch?v={v}"/><author><name>Fixture Channel {cid[-1]}</name></author><published>{_iso(45 * n + 5)}</published>
<media:group><media:title>Fixture video {v}</media:title><media:thumbnail url="https://i.ytimg.com/vi/{v}/hqdefault.jpg" width="480" height="360"/><media:description>A synthetic fixture video.</media:description></media:group></entry>'''
                          for n, v in enumerate(vids))
        return _send(h, 200, f'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/">{entries}</feed>', 'application/atom+xml')
    m = re.fullmatch(r'/r/([A-Za-z0-9_+]+)/new/\.rss', path)
    if m:
        CALLS.append(path)
        entries = ''
        for n, sub in enumerate(m[1].split('+')):
            for i in range(2):
                pid = f'fx{n}{i}{sub[:3].lower()}'
                entries += f'''<entry><author><name>/u/fixture_user{i}</name></author><category term="{sub}"/><content type="html">&lt;p&gt;Synthetic post {i} in r/{sub}.&lt;/p&gt;</content>
<id>t3_{pid}</id><link href="https://www.reddit.com/r/{sub}/comments/{pid}/fixture_post_{i}/"/><updated>{_iso(20 * i + n + 2)}</updated><published>{_iso(20 * i + n + 2)}</published><title>Fixture thread {i} in r/{sub}</title></entry>'''
        return _send(h, 200, f'<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom">{entries}</feed>', 'application/atom+xml')
    if path == '/xrpc/app.bsky.graph.getFollows':
        return _send(h, 200, {'follows': [{'did': f'did:plc:{"fixture" + str(i):0<24}'[:32], 'handle': f, 'displayName': f.split('.')[0].title()} for i, f in enumerate(BSKY_FOLLOWS)]})
    if path == '/xrpc/app.bsky.feed.getAuthorFeed':
        actor = q.get('actor', '')
        handle = next((f for i, f in enumerate(BSKY_FOLLOWS) if actor in (f, f'did:plc:{"fixture" + str(i):0<24}'[:32])), actor)
        feed = [{'post': {'uri': f'at://{actor}/app.bsky.feed.post/3fx{_num(handle) % 97}{i}', 'author': {'handle': handle, 'displayName': handle.split('.')[0].title()},
                          'record': {'text': f'Synthetic Bluesky post {i} by {handle}.', 'createdAt': _iso(25 * i + 3)}}} for i in range(2)]
        return _send(h, 200, {'feed': feed})
    if path == '/api/v1/accounts/lookup':
        acct = q.get('acct', '')
        return _send(h, 200, {'id': str(_num(acct)), 'acct': acct, 'display_name': acct.title()})
    m = re.fullmatch(r'/api/v1/accounts/(\d+)/(following|statuses)', path)
    if m:
        if m[2] == 'following':
            return _send(h, 200, [{'id': str(_num(a)), 'acct': a, 'display_name': a.split('@')[0].title(), 'url': f'https://fixture.social/@{a.split("@")[0]}'} for a in MASTO_FOLLOWS])
        return _send(h, 200, [{'id': f'{m[1]}{i}', 'created_at': _iso(35 * i + 4), 'content': f'<p>Synthetic Mastodon post {i}.</p>', 'visibility': 'public',
                               'url': f'https://fixture.social/@x/{m[1]}{i}', 'account': {'display_name': 'Fixture'}, 'media_attachments': []} for i in range(2)])
    return False


DATASETS = {}


def apify_items(actor, body):
    out = []
    if actor == 'apify~instagram-scraper':
        for url in body.get('directUrls', []):
            owner = url.rstrip('/').rsplit('/', 1)[-1]
            for i, (cap, kind) in enumerate([(f'{owner} at the beach', 'Image'), (f'{owner} on crypto: my token went up', 'Image'), (f'{owner} reel', 'Video')]):
                code = f'FX{owner[-4:]}{i}'
                out.append({'shortCode': code, 'url': f'https://www.instagram.com/p/{code}/', 'caption': cap, 'type': kind, 'ownerUsername': owner,
                            'timestamp': _iso(40 * i + 6), 'displayUrl': f'https://picsum.photos/seed/{code}/600/600',
                            **({'productType': 'clips', 'videoUrl': f'https://example.com/{code}.mp4'} if kind == 'Video' else {})})
    elif actor == 'clockworks~tiktok-scraper':
        for p in body.get('profiles', []):
            for i in range(2):
                vid = str(7300000000000000000 + _num(p) * 10 + i)
                out.append({'id': vid, 'text': f'{p} dance number {i}', 'webVideoUrl': f'https://www.tiktok.com/@{p}/video/{vid}', 'createTimeISO': _iso(50 * i + 7),
                            'authorMeta': {'name': p, 'nickName': p.title()}, 'videoMeta': {'coverUrl': f'https://picsum.photos/seed/{vid}/360/640', 'height': 1024, 'width': 576}})
    return out


def handle_apify_get(h, path):
    if not h.headers.get('Authorization', '').startswith('Bearer '):
        return _send(h, 401, {'error': {'message': 'token required'}})
    m = re.fullmatch(r'/v2/datasets/([^/]+)/items', path)
    if m:
        return _send(h, 200, DATASETS.get(m[1], []))
    m = re.fullmatch(r'/v2/actor-runs/([^/]+)', path)
    if m and m[1] in DATASETS:
        return _send(h, 200, {'data': {'id': m[1], 'status': 'SUCCEEDED', 'defaultDatasetId': m[1], 'usageTotalUsd': round(len(DATASETS[m[1]]) * 0.0023, 4)}})
    return _send(h, 404, {'error': 'unknown'})


def handle_google(h, path, body):
    """The Google app's typed app API: youtube.subscriptions for a caller holding the fixture grant."""
    if h.headers.get('X-Wizard-Grant') != GOOGLE_GRANT:
        return _send(h, 401, {'error': {'code': 'caller_unknown', 'message': 'Send X-Wizard-Grant.'}})
    if path == '/consumer/v1/request':
        GOOGLE['requests'].append(body)
        GOOGLE['allowed'] = True  # stands in for the owner's Allow tap in the Google app
        return _send(h, 201, {'request': {'id': 'rq1', 'status': 'pending', 'operations': body.get('operations')}})
    if body.get('operation') != 'youtube.subscriptions':
        return _send(h, 400, {'error': {'code': 'unknown_operation', 'message': 'Unknown operation.'}})
    if not GOOGLE['allowed']:
        return _send(h, 403, {'error': {'code': 'grant_required', 'message': 'The owner has not allowed this yet.'}})
    return _send(h, 200, {'account': 'fixture@example.com', 'complete': True,
                          'channels': [{'id': cid, 'title': 'FAKE ' + handle[1:]} for handle, cid in YT.items()]})


def handle_twitterapi(h, path, body):
    """The TwitterAPI.io app's box-only API (wizard-twitterapi 0.1.6): status, who an account follows, X search. Like
    the real app it refuses a browser Origin; TWITTERAPI['fail'] = (code, message) makes every data call fail."""
    TWITTERAPI['calls'].append((path, body, h.headers.get('X-Wizard-Grant')))
    if h.headers.get('Origin'):
        return _send(h, 403, {'error': 'Box-only endpoint (scripts and the agent on this box).'})
    if path == '/api/status':
        return _send(h, 200, {'status': TWITTERAPI['status'], 'credentialStored': TWITTERAPI['status'] != 'not_connected'})
    if TWITTERAPI['fail']:
        return _send(h, TWITTERAPI['fail'][0], {'error': TWITTERAPI['fail'][1]})
    if path == '/api/x-user-followings':
        uid = X_USERS.get(str(body.get('handle') or '').lower())
        if not uid:
            return _send(h, 404, {'error': f"X account @{body.get('handle')} was not found or its follows are not public."})
        users = [{'id': str(4000 + i), 'handle': a, 'name': a.replace('_', ' ').title(), 'verified': False, 'followers': 10,
                  'avatar': ''} for i, a in enumerate(X_FOLLOWING[uid])]
        return _send(h, 200, {'handle': body['handle'], 'count': len(users), 'followings': users, 'complete': True,
                              'pages': 1, 'est_usd': 0.0006})
    handles = [x for x in re.findall(r'from:([A-Za-z0-9_]+)', str(body.get('query') or '')) if x.lower().startswith('fixture_x')]
    posts = [{'id': str(10 ** 17 + _num(x) * 1000 + i), 'handle': x, 'name': x.replace('_', ' ').title(), 'verified': True,
              'text': f'{x} via TwitterAPI.io, post {i + 1}.' + (' crypto prices again, buy the dip.' if i == 1 else ''),
              'url': f'https://x.com/{x}/status/{10 ** 17 + _num(x) * 1000 + i}', 'date': _iso(30 * i + 5),
              'avatar': f'https://picsum.photos/seed/fxav{_num(x) % 7}/96/96',
              'media': [f'https://picsum.photos/seed/fxta{i}/800/600'] if i == 0 else []} for x in handles for i in range(2)]
    return _send(h, 200, {'count': len(posts), 'posts': posts, 'pages': 1, 'est_usd': round(len(posts) * 0.00015, 5)})


def handle_post(h, body):
    """Apify's run API: POST /v2/acts/<actor>/runs (Bearer token) answers a finished run; its items at /v2/datasets."""
    u = urlsplit(h.path)
    if u.path in ('/api/x-user-followings', '/api/x-search'):
        return handle_twitterapi(h, u.path, body) or True
    if u.path in ('/consumer/v1/call', '/consumer/v1/request'):
        return handle_google(h, u.path, body) or True
    if u.path in ('/consumer/v1/handoff', '/consumer/v1/read', '/browser/handoff/done', '/handoff/done'):
        return handle_browser(h, u.path, body) or True
    m = re.fullmatch(r'/v2/acts/([^/]+)/runs', u.path)
    if not m:
        return False
    CALLS.append(u.path + '?' + u.query)
    if not h.headers.get('Authorization', '').startswith('Bearer '):
        return _send(h, 401, {'error': {'message': 'token required'}})
    if 'maxTotalChargeUsd=' not in u.query:
        return _send(h, 400, {'error': {'message': 'fixture: every run must carry a charge cap'}})
    items = apify_items(m[1], body)
    rid = f'run{len(DATASETS) + 1}'
    DATASETS[rid] = items
    return _send(h, 201, {'data': {'id': rid, 'status': 'SUCCEEDED', 'defaultDatasetId': rid, 'usageTotalUsd': round(len(items) * 0.0023, 4)}})


def _blocked(site):
    blocked = BROWSER['blocked'] | {b.strip() for b in os.environ.get('SOCIAL_FAKE_BLOCKED', '').split(',') if b.strip()}
    return bool(site) and any(site == b or site.endswith('.' + b) for b in blocked)


def handle_browser(h, path, body):
    """The Browser app: an app starts the owner's sign-in, the owner taps Done in the viewer, the app reads the page."""
    if path in ('/browser/handoff/done', '/handoff/done'):
        BROWSER['done'] = True
        return _send(h, 200, {'ok': True, 'owner_done': True})
    if h.headers.get('X-Wizard-Grant') != BROWSER_GRANT:
        return _send(h, 401, {'error': 'a Wizard app grant (X-Wizard-Grant) is required'})
    url = str((body or {}).get('url') or '')
    if path == '/consumer/v1/handoff':
        BROWSER.update(session='ho_fixture%d' % (len(CALLS) + 1), done=False, page=url)
        CALLS.append('handoff ' + url)
        # Like the real Browser (BROWSER_PUBLIC_URL unset): a path on the owner's own origin, behind the owner gateway.
        return _send(h, 200, {'url': '/browser/handoff/#fixturefixture0001', 'path': '/handoff/#fixturefixture0001', 'expires_in_s': 900,
                              'session_id': BROWSER['session']})
    site = urlsplit(url).hostname or ''
    if not BROWSER['page'] or site != urlsplit(BROWSER['page']).hostname:
        return _send(h, 403, {'error': 'Ask the owner to sign in to %s first.' % site})
    if (body or {}).get('scrolls'):  # the read of the following page after the owner's Done
        BROWSER['reads'] += 1
    else:  # the look at the page right after the sign-in starts
        BROWSER['checks'] += 1
    CALLS.append('read ' + url)
    BROWSER['last'] = body or {}
    if _blocked(site):
        return _send(h, 200, {'title': site, 'url': 'chrome-error://chromewebdata/', 'text': CHROME_429 % site, 'links': []})
    if site == 'x.com':  # Sign in to X without a SocialData key (wizard-social#40)
        return _send(h, 200, dict(x_browser_page(url), url=url))
    if 'instagram.com' in site:
        names = ['https://www.instagram.com/%s/' % a for a in IG_ACCOUNTS] + ['https://www.instagram.com/explore/']
    elif 'tiktok.com' in site:
        names = ['https://www.tiktok.com/@%s' % a for a in TT_ACCOUNTS]
    else:
        names = ['https://www.reddit.com/r/%s/' % a for a in RD_SUBS]
    return _send(h, 200, {'title': 'Following', 'url': url, 'text': 'Following',
                          'links': [{'href': n, 'text': n.rstrip('/').rsplit('/', 1)[-1]} for n in names]})


def jev_rule_answer(question, text):
    """The fake Jev's judgment of a feed rule: "no posts about <thing>" / "less <thing>" leaves out posts that mention it."""
    rules = re.search(r'rules for their social feed: "(.*?)"\. Should', question.get('instructions', ''), re.S)
    if not rules:
        return None
    low = text.lower()
    for word in re.findall(r'(?:no (?:posts? )?(?:about )?|less |without )([a-z]+)', rules[1].lower()):
        if word and word in low:
            return 0.1
    return 0.9


def grants(path, base, messenger=True):
    """An App Manager grants file (layer 2) giving Wizard Social this fake as its wizard-google (and messenger) provider."""
    doc = {'outgoing': {'wizard-google': GOOGLE_GRANT}, 'incoming': [], 'provider_endpoints': {'wizard-google': base.rstrip('/')}}
    if messenger:
        doc['outgoing']['messenger'] = MESSENGER_GRANT
        doc['provider_endpoints']['messenger'] = base.rstrip('/')
        doc['outgoing']['browser'] = BROWSER_GRANT
        doc['provider_endpoints']['browser'] = base.rstrip('/')
        doc['outgoing']['wizard-twitterapi'] = TWITTERAPI_GRANT
        doc['provider_endpoints']['wizard-twitterapi'] = base.rstrip('/')
    open(path, 'w').write(json.dumps(doc))
    return path


def samples(folder, google_base=None):
    import os
    os.makedirs(folder, exist_ok=True)
    if google_base:
        grants(os.path.join(folder, 'google-grants.json'), google_base)
    following = {'relationships_following': [{'title': '', 'media_list_data': [], 'string_list_data': [
        {'href': f'https://www.instagram.com/{a}', 'value': a, 'timestamp': 1700000000 + i}]} for i, a in enumerate(IG_ACCOUNTS)]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('connections/followers_and_following/following.json', json.dumps(following))
        z.writestr('connections/followers_and_following/followers_1.json', json.dumps([{'string_list_data': [{'value': 'someone_who_follows_me'}]}]))
        z.writestr('personal_information/personal_information.json', '{}')
    open(os.path.join(folder, 'instagram-download.zip'), 'wb').write(buf.getvalue())
    tiktok = {'Profile And Settings': {'Following': {'Following': [{'Date': '2026-01-01 10:00:00', 'UserName': a} for a in TT_ACCOUNTS]}}}
    open(os.path.join(folder, 'tiktok-user_data.json'), 'w').write(json.dumps(tiktok))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('data/following.js', 'window.YTD.following.part0 = ' + json.dumps(
            [{'following': {'accountId': k, 'userLink': f'https://twitter.com/intent/user?user_id={k}'}} for k in X_IDS]))
    open(os.path.join(folder, 'x-archive.zip'), 'wb').write(buf.getvalue())
    open(os.path.join(folder, 'handles.txt'), 'w').write('@fixture_x_one\nhttps://x.com/fixture_x_two\nfixture_x_three\n')
    return sorted(os.listdir(folder))


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', required=True)
    ap.add_argument('--grants', help='base URL of this fake, to also write google-grants.json')
    a = ap.parse_args()
    print(samples(a.write, a.grants))
