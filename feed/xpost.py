"""One X post opened from its link (humanitylabs-org/wizard-social#39).

A link tap (x.com or twitter.com `/<user>/status/<id>`) opens `/?post=<link>`: this module reads that one post.
- Free, no key: X's public embed endpoint (`cdn.syndication.twimg.com/tweet-result`), the one X's own embedded posts
  use. It gives the text, author, photos and video, the quoted post and counts.
- When it fails (deleted, protected, or X changed it) and the owner saved a SocialData key: SocialData's single-post
  lookup. Otherwise a plain message; the page always offers Open in X.
- Replies only on request (the owner's Show replies tap, or an agent asking for them): SocialData's comments, paged
  with its cursor, top-level replies only. Each one is paid, so opening a link never is.
Every post read is cached in `<data>/xposts/<id>.json` for an hour (the counts move), so a second tap asks nobody.
"""
import json
import os
import re
import time

import requests

import connect
import xpool

EMBED = os.environ.get('SOCIAL_X_EMBED_BASE', 'https://cdn.syndication.twimg.com').rstrip('/')
CACHE_SECONDS = 3600
LINK = re.compile(r'^(?:https?://)?(?:www\.|mobile\.)?(?:x|twitter)\.com/(?:i/(?:web/)?|(?P<user>[A-Za-z0-9_]{1,15})/)'
                  r'status(?:es)?/(?P<id>\d{1,25})(?:[/?#].*)?$', re.I)
GONE = "This post isn't available. It may have been deleted, or its account may be private."


def parse(url):
    """(id, canonical x.com link) of an X post link, or ValueError. A bare post number is accepted too (agents)."""
    url = str(url or '').strip()
    if re.fullmatch(r'\d{1,25}', url):
        return url, f'https://x.com/i/status/{url}'
    m = LINK.match(url)
    if not m:
        raise ValueError('Send a link to one X post, like https://x.com/jack/status/20')
    pid, user = m.group('id'), m.group('user')
    return pid, f'https://x.com/{user}/status/{pid}' if user else f'https://x.com/i/status/{pid}'


def _embed_raw(d):
    """The embed endpoint's post in the shape SocialData (and xpool) use: media under extended_entities,
    the quoted post under quoted_status."""
    raw = dict(d, full_text=d.get('text') or '', extended_entities={'media': d.get('mediaDetails') or []})
    if isinstance(d.get('quoted_tweet'), dict):
        raw['quoted_status'] = _embed_raw(d['quoted_tweet'])
    if isinstance(d.get('parent'), dict):
        raw['in_reply_to_status'] = _embed_raw(d['parent'])
    raw['reply_count'] = d.get('reply_count', d.get('conversation_count'))
    return raw


def card(raw):
    """A post as the feed's X card record (xpool.feed_post's shape), from a SocialData or embed post. Unlike the
    feed it keeps any post id and a post with only a photo, since the owner asked for exactly this one."""
    user = raw.get('user') or {}
    pid, handle = str(raw.get('id_str') or raw.get('id') or ''), str(user.get('screen_name') or '')
    if not re.fullmatch(r'\d{1,25}', pid) or not handle:
        return None
    when = raw.get('tweet_created_at') or raw.get('created_at')
    post = {'id': 'x:' + pid, 'network': 'x', 'account': handle.lower(), 'author': handle,
            'author_name': str(user.get('name') or handle), 'avatar': xpool._avatar(user),
            'verified': bool(user.get('verified') or user.get('is_blue_verified')), 'text': xpool._clean_text(raw),
            'url': f'https://x.com/{handle}/status/{pid}', 'published_at': xpool._time(str(when)) if when else '',
            'media': xpool.media_list(raw), 'links': xpool._links(raw), 'kind': 'post', 'lang': raw.get('lang') or '',
            'likes': raw.get('favorite_count'), 'reply_count': raw.get('reply_count')}
    if raw.get('in_reply_to_status_id_str'):
        post['reply_to'] = {'author': str(raw.get('in_reply_to_screen_name') or ''), 'id': str(raw['in_reply_to_status_id_str'])}
        parent = raw.get('in_reply_to_status')
        if isinstance(parent, dict) and xpool._clean_text(parent):
            post['reply_to']['text'] = xpool._clean_text(parent)[:600]
    q = card(raw['quoted_status']) if isinstance(raw.get('quoted_status'), dict) else None
    if q:
        post['quoted'] = {k: q[k] for k in ('author', 'author_name', 'avatar', 'verified', 'text', 'url', 'published_at')}
        post['quoted']['media'] = q['media'][:1]
    return post


def _cache(data_dir, pid):
    return data_dir / 'xposts' / f'{pid}.json'


def _cached(data_dir, pid):
    try:
        d = json.loads(_cache(data_dir, pid).read_text())
        return d if time.time() - d['at'] < CACHE_SECONDS and isinstance(d.get('post'), dict) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _keep(data_dir, pid, post, source):
    (data_dir / 'xposts').mkdir(parents=True, exist_ok=True)
    tmp = _cache(data_dir, pid).with_suffix('.tmp')
    tmp.write_text(json.dumps({'at': time.time(), 'source': source, 'post': post}, ensure_ascii=False))
    tmp.replace(_cache(data_dir, pid))


def from_embed(pid):
    """The free embed endpoint (no key). None when X has no public post under that id. The token is required but
    not checked; X's own widget derives it from the id."""
    try:
        r = requests.get(f'{EMBED}/tweet-result', params={'id': pid, 'token': 'a', 'lang': 'en'}, timeout=15)
        d = r.json() if r.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None
    if not isinstance(d, dict) or d.get('__typename') not in (None, 'Tweet'):
        return None  # TweetTombstone: removed, protected or withheld
    return card(_embed_raw(d))


def _socialdata(path, params, receipt, label):
    key = os.environ.get('SOCIALDATA_API_KEY', '')
    try:
        r = requests.get(connect._socialdata() + path, params=params, timeout=30,
                         headers={'Authorization': 'Bearer ' + key, 'Accept': 'application/json'})
        d = r.json() if r.status_code == 200 else None
    except (requests.RequestException, ValueError):
        r, d = None, None
    if receipt:
        receipt('socialdata', label, {'http_status': getattr(r, 'status_code', None), 'ok': isinstance(d, dict)})
    return d if isinstance(d, dict) else None


def get(data_dir, url, receipt=None):
    """The post behind an X link: {found, id, url, post, source, replies: {count, available}} or found: False with a
    plain message. Raises ValueError for something that is not an X post link."""
    pid, link = parse(url)
    keyed = bool(os.environ.get('SOCIALDATA_API_KEY'))
    hit = _cached(data_dir, pid)
    post, source = (hit['post'], hit.get('source', 'x-embed')) if hit else (from_embed(pid), 'x-embed')
    if not post and keyed:
        post, source = card(_socialdata(f'/twitter/tweets/{pid}', None, receipt, f'post-{pid}') or {}), 'socialdata'
    if not post:
        return {'found': False, 'id': pid, 'url': link, 'message': GONE}
    if not hit:
        _keep(data_dir, pid, post, source)
    return {'found': True, 'id': pid, 'url': post['url'], 'post': post, 'source': source,
            'replies': {'count': post.get('reply_count'), 'available': keyed,
                        'note': '' if keyed else 'Replies need a SocialData API key in Wizard Social’s settings (Following); see them on X.'}}


def replies(data_dir, url, cursor=None, receipt=None):
    """One page of a post's top-level replies from SocialData (paid: only on the owner's or the agent's request)."""
    pid, link = parse(url)
    if not os.environ.get('SOCIALDATA_API_KEY'):
        raise ValueError('Add a SocialData API key in Wizard Social’s settings (Following) to show replies here, or see them on X.')
    d = _socialdata(f'/twitter/tweets/{pid}/comments', {'cursor': cursor} if cursor else None, receipt, f'replies-{pid}')
    if d is None:
        raise ValueError('SocialData could not load the replies. Please retry, or see them on X.')
    rows = [t for t in d.get('tweets') or [] if isinstance(t, dict) and str(t.get('in_reply_to_status_id_str') or pid) == pid]
    nxt = d.get('next_cursor')
    return {'id': pid, 'url': link, 'replies': [p for p in map(card, rows) if p], 'next_cursor': nxt if nxt and nxt != cursor else None}
