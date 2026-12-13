"""X posts for the feed's X network, through SocialData search (moved here from Wizard Signal with the feed).

SocialData search (~$0.0002 per returned post). Every page is receipted by the caller-supplied
receipt function. Native retweets by followed accounts become amplification evidence on the
original post instead of separate feed items.
"""
from __future__ import annotations

import datetime as dt
import html
import os
import re
import time
from typing import Callable

try:
    import requests
except ImportError:  # stock Python image of an installed Wizard (wizard-signal#5)
    import httplite as requests

UTC = dt.timezone.utc
SEARCH = os.environ.get('SOCIAL_SOCIALDATA_SEARCH', 'https://api.socialdata.tools/twitter/search')  # a local fake in QA
USD_PER_POST = 0.0002
# SocialData search answered ~85-90% HTTP 500 "Failed to fetch data from Twitter" from 2026-12-05 while its other
# routes stayed up (wizard-signal#19). A 5xx returns no data and is not billed, so a search page is replayed on 5xx
# only, with linear backoff (2 s, 4 s, ...). 4xx answers and transport errors (a timeout may have been served and
# billed) are never replayed.
SEARCH_TRIES = max(1, int(os.environ.get('SOCIALDATA_SEARCH_TRIES', '8')))
RETRY_SLEEP = float(os.environ.get('SOCIALDATA_RETRY_SLEEP', '2'))


def utcnow() -> str:
    return dt.datetime.now(UTC).isoformat().replace('+00:00', 'Z')


def api_key() -> str:
    key = os.environ.get('SOCIALDATA_API_KEY', '')
    if not key:
        raise RuntimeError('SocialData credential is not configured')
    return key


def _time(value: str) -> str:
    try:
        t = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        t = dt.datetime.strptime(value, '%a %b %d %H:%M:%S %z %Y')
    return t.astimezone(UTC).isoformat().replace('+00:00', 'Z')


def _media(raw: dict) -> tuple[str | None, str | None]:
    media = ((raw.get('extended_entities') or {}).get('media') or (raw.get('entities') or {}).get('media') or [])
    thumb = video = None
    for m in media if isinstance(media, list) else []:
        if not isinstance(m, dict):
            continue
        thumb = thumb or m.get('media_url_https')
        mp4 = [v for v in ((m.get('video_info') or {}).get('variants') or []) if isinstance(v, dict) and v.get('content_type') == 'video/mp4']
        if mp4 and not video:
            video = max(mp4, key=lambda v: int(v.get('bitrate') or 0)).get('url')
    return thumb, video


def _links(raw: dict) -> list[str]:
    out = []
    for u in ((raw.get('entities') or {}).get('urls') or []):
        url = u.get('expanded_url') if isinstance(u, dict) else None
        if isinstance(url, str) and url.startswith('http') and 'x.com/' not in url and 'twitter.com/' not in url:
            out.append(url)
    return out[:4]


def _clean_text(raw: dict) -> str:
    note = raw.get('note_tweet')
    text = (note.get('text') if isinstance(note, dict) else None) or raw.get('full_text') or raw.get('text') or ''
    text = html.unescape(text)
    # Drop the trailing t.co media link; keep expanded links readable.
    for u in ((raw.get('entities') or {}).get('urls') or []):
        if isinstance(u, dict) and u.get('url') and u.get('expanded_url'):
            text = text.replace(u['url'], u['expanded_url'])
    return re.sub(r'\s*https://t\.co/\w+\s*$', '', text).strip()


def normalize(raw: dict, origin: str) -> dict | None:
    """One original post record. Returns None for unusable rows."""
    rid = str(raw.get('id_str') or raw.get('id') or '')
    user = raw.get('user') or {}
    handle = str(user.get('screen_name') or '')
    text = _clean_text(raw)
    if not re.fullmatch(r'\d{8,25}', rid) or not handle or not text:
        return None
    thumb, video = _media(raw)
    q = raw.get('quoted_status') if isinstance(raw.get('quoted_status'), dict) else None
    item = {
        'id': 'x:' + rid, 'platform': 'x', 'author': handle.lower(), 'author_handle': handle,
        'author_name': str(user.get('name') or handle), 'author_followers': user.get('followers_count'),
        'author_verified': bool(user.get('verified') or user.get('is_blue_verified')),
        'avatar': user.get('profile_image_url_https') or '', 'title': '', 'text': text,
        'lang': raw.get('lang') or '', 'url': f'https://x.com/{handle}/status/{rid}',
        'published_at': _time(str(raw.get('tweet_created_at') or raw.get('created_at'))),
        'thumbnail': thumb, 'embed_id': rid, 'links': _links(raw),
        'is_reply': bool(raw.get('in_reply_to_status_id_str')),
        'metrics': {k: raw.get(src) for k, src in (('likes', 'favorite_count'), ('reposts', 'retweet_count'),
                    ('replies', 'reply_count'), ('quotes', 'quote_count'), ('views', 'views_count'),
                    ('bookmarks', 'bookmark_count'))},
        'metrics_at': utcnow(), 'origin': [origin], 'amplified_by': [],
    }
    if video:
        item['video_url'] = video
    if q and (q.get('user') or {}).get('screen_name'):
        item['quoted'] = {'author': q['user']['screen_name'], 'text': _clean_text(q)[:600],
                          'url': f"https://x.com/{q['user']['screen_name']}/status/{q.get('id_str')}",
                          'likes': q.get('favorite_count'), 'author_followers': (q.get('user') or {}).get('followers_count')}
    return item


def _avatar(user: dict) -> str:
    """X sends a 48 px profile photo (`_normal`); the feed shows the 73 px one (`_bigger`), same path."""
    url = str((user or {}).get('profile_image_url_https') or '')
    return re.sub(r'_normal(\.\w+)$', r'_bigger\1', url) if url.startswith(('https://', 'http://')) else ''


def media_list(raw: dict) -> list[dict]:
    """Every photo and video of a post (up to 4, the most X shows), as the feed's media records."""
    media = ((raw.get('extended_entities') or {}).get('media') or (raw.get('entities') or {}).get('media') or [])
    out = []
    for m in media if isinstance(media, list) else []:
        if not isinstance(m, dict) or not str(m.get('media_url_https') or '').startswith(('https://', 'http://')):
            continue
        thumb = m['media_url_https']
        mp4 = [v for v in ((m.get('video_info') or {}).get('variants') or []) if isinstance(v, dict) and v.get('content_type') == 'video/mp4']
        if mp4:
            out.append({'type': 'video', 'url': max(mp4, key=lambda v: int(v.get('bitrate') or 0)).get('url'), 'thumb': thumb})
        else:
            out.append({'type': 'image', 'url': thumb, 'thumb': thumb})
    return out[:4]


def _person(user: dict) -> dict:
    handle = str((user or {}).get('screen_name') or '')
    return {'author': handle, 'author_name': str(user.get('name') or handle), 'avatar': _avatar(user),
            'verified': bool(user.get('verified') or user.get('is_blue_verified'))}


def feed_post(raw: dict) -> dict | None:
    """One X post as a Wizard Social feed record, complete enough to read it without opening X
    (wizard-social#18): author photo, every photo/video, the quoted post, the reply target, and for a native
    repost the original post with who reposted it. Returns None for unusable rows."""
    rt = raw.get('retweeted_status') if isinstance(raw.get('retweeted_status'), dict) else None
    src = rt or raw
    item = normalize(src, 'social')
    if not item:
        return None
    user = src.get('user') or {}
    post = {'id': item['id'], 'network': 'x', 'account': item['author'], 'author': item['author_handle'],
            'author_name': item['author_name'], 'avatar': _avatar(user), 'verified': item['author_verified'],
            'text': item['text'], 'url': item['url'], 'published_at': item['published_at'],
            'media': media_list(src), 'links': item['links'], 'kind': 'post', 'lang': item['lang']}
    if src.get('in_reply_to_status_id_str'):
        post['reply_to'] = {'author': str(src.get('in_reply_to_screen_name') or ''), 'id': str(src['in_reply_to_status_id_str'])}
        parent = src.get('in_reply_to_status') or src.get('replied_status')  # only when the fetch carries it
        if isinstance(parent, dict) and _clean_text(parent):
            post['reply_to']['text'] = _clean_text(parent)[:600]
    q = src.get('quoted_status') if isinstance(src.get('quoted_status'), dict) else None
    if q and (q.get('user') or {}).get('screen_name'):
        post['quoted'] = dict(_person(q['user']), text=_clean_text(q)[:2000], media=media_list(q)[:1],
                              url=f"https://x.com/{q['user']['screen_name']}/status/{q.get('id_str') or q.get('id')}",
                              published_at=_time(str(q.get('tweet_created_at') or q.get('created_at'))) if (q.get('tweet_created_at') or q.get('created_at')) else '')
    if rt:
        by = raw.get('user') or {}
        handle = str(by.get('screen_name') or '')
        if not handle:
            return None
        # The repost sits in the feed when it was reposted, under the follow who reposted it.
        post.update(account=handle.lower(), reposted_by={'author': handle, 'author_name': str(by.get('name') or handle)},
                    original_published_at=post['published_at'],
                    published_at=_time(str(raw.get('tweet_created_at') or raw.get('created_at'))))
    return post


def search(query: str, since: int, until: int, max_pages: int, receipt: Callable[[str, dict], None],
           key: str | None = None, label: str = 'search') -> tuple[list[dict], dict]:
    key = key or api_key()
    rows, cursor, seen = [], None, set()
    pages = retries = 0
    stop, error = 'exhausted', None
    for page in range(max_pages):
        params = {'query': f'{query} since_time:{since} until_time:{until}', 'type': 'Latest'}
        if cursor:
            params['cursor'] = cursor
            time.sleep(1.0)
        for attempt in range(SEARCH_TRIES):
            try:
                r = requests.get(SEARCH, headers={'Authorization': 'Bearer ' + key}, params=params, timeout=60)
            except requests.RequestException as exc:
                raise RuntimeError(f'SocialData request failed ({type(exc).__name__}); not replayed') from None
            try:
                data = r.json()
            except ValueError:
                data = None
            receipt(f'{label}-p{page + 1}', {'at': utcnow(), 'http_status': r.status_code, 'query': params['query'],
                                              'attempt': attempt + 1,
                                              'returned': len(data.get('tweets') or []) if isinstance(data, dict) else None})
            if r.status_code < 500:
                break
            if attempt + 1 < SEARCH_TRIES:  # 5xx: no data and not billed, safe to replay
                retries += 1
                time.sleep(RETRY_SLEEP * (attempt + 1))
        if r.status_code != 200 or not isinstance(data, dict) or 'tweets' not in data:
            msg = data.get('message') if isinstance(data, dict) else 'invalid response'
            error = (f'SocialData HTTP {r.status_code}' + (f' after {SEARCH_TRIES} tries' if r.status_code >= 500 else '')
                     + f': {str(msg)[:160]}')
            if pages and r.status_code >= 500:  # keep the pages already fetched (and paid for)
                stop = 'partial'
                break
            raise RuntimeError(error)
        pages += 1
        batch = data['tweets'] or []
        rows += batch
        cursor = data.get('next_cursor')
        if not batch or not cursor or cursor in seen:
            break
        seen.add(cursor)
    else:
        stop = 'page_limit'
    out = {'query': query, 'pages': pages, 'returned': len(rows), 'stop': stop,
           'estimated_usd': round(len(rows) * USD_PER_POST, 5)}
    if retries:
        out['retries'] = retries
    if stop == 'partial':
        out['error'] = error
    return rows, out


def batches(handles: list[str], size: int = 8) -> list[list[str]]:
    return [handles[i:i + size] for i in range(0, len(handles), size)]


def follow_query(handles: list[str], replies: bool = False) -> str:
    # Native reposts are kept: a followed account reposting something is amplification evidence.
    q = '(' + ' OR '.join(f'from:{h}' for h in handles) + ') include:nativeretweets'
    return q + ('' if replies else ' -filter:replies')

