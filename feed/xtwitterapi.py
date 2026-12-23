"""X through the owner's TwitterAPI.io app (humanitylabs-org/wizard-os#1826).

When the TwitterAPI.io app is installed with a working key (Morning Report already uses it on many boxes), Social can
read X through it instead of needing its own SocialData key: who the owner follows, by username
(`x_user_followings`), and those accounts' posts, one X search per batch of follows (`from:a OR from:b ...`, the same
batching as SocialData, about $0.15 per 1,000 posts). The owner's key stays inside the TwitterAPI.io app; Social only
calls its box-only API at the address the App Manager gives it (`uses: [wizard-twitterapi]`).

It is a cloud switch (wizard-os DECISIONS #118: the owner's X username and the handles he follows go to TwitterAPI.io),
`x-twitterapi`, off by default and on only by the owner's own flip. SocialData stays the fallback.
"""
import math
import time

import socialfeed as sf

try:
    import requests
except ImportError:  # pragma: no cover - server.py puts httplite in place first
    import httplite as requests

APP = 'wizard-twitterapi'
SWITCH = 'x-twitterapi'
BATCH = 8                 # follows per X search, like SocialData's (the query stays well under 500 characters)
PER_BATCH = 100           # most posts one batch may bring (each post is billed)
_STATUS = {'key': None, 'at': 0.0, 'value': False}


def _post(path, body, timeout=120):
    end, grant = sf.app_link(APP)
    if not end:
        raise ValueError('The TwitterAPI.io app is not connected to Social.')
    try:
        r = requests.post(end + path, json=body, headers={'X-Wizard-Grant': grant, 'Accept': 'application/json'}, timeout=timeout)
        d = r.json()
    except (requests.RequestException, ValueError):
        raise ValueError('The TwitterAPI.io app is not reachable right now. Try again in a minute.') from None
    if r.status_code != 200:
        msg = d.get('error') if isinstance(d, dict) else None
        raise ValueError(str(msg or f'The TwitterAPI.io app said no ({r.status_code}).')[:300])
    return d if isinstance(d, dict) else {}


def connected():
    """The TwitterAPI.io app is linked and has a key that works (its own status), asked at most once a minute."""
    end, grant = sf.app_link(APP)
    if not end:
        return False
    key = (end, grant)
    if _STATUS['key'] == key and time.time() - _STATUS['at'] < 60:
        return _STATUS['value']
    try:
        r = requests.get(end + '/api/status', headers={'X-Wizard-Grant': grant, 'Accept': 'application/json'}, timeout=8)
        d = r.json() if r.status_code == 200 else {}
        ok = isinstance(d, dict) and d.get('status') == 'connected'
    except (requests.RequestException, ValueError):
        ok = False
    _STATUS.update(key=key, at=time.time(), value=ok)
    return ok


def usable(data_dir):
    """Social reads X through TwitterAPI.io: the owner turned the switch on and the app answers as connected."""
    return bool(data_dir) and sf.switch_on(data_dir, SWITCH) and connected()


def following(username, receipt=None):
    """[(account, handle, name, extra)] of who @username follows, through the TwitterAPI.io app."""
    d = _post('/api/x-user-followings', {'handle': username, 'max_results': sf.MAX_ACCOUNTS})
    out = [(u['handle'].lower(), u['handle'].lower(), str(u.get('name') or '')[:200], {})
           for u in d.get('followings') or [] if isinstance(u, dict) and sf.HANDLE.match(str(u.get('handle') or ''))]
    if receipt:
        receipt('twitterapi', f'following-{username}', {'read': len(out), 'pages': d.get('pages'), 'est_usd': d.get('est_usd')})
    return out


def feed_post(p):
    """One TwitterAPI.io post ({id,handle,name,text,url,date,...}) as a Social feed record."""
    pid, handle = str(p.get('id') or ''), str(p.get('handle') or '')
    if not pid.isdigit() or not sf.HANDLE.match(handle) or not p.get('date'):
        return None
    return {'id': 'x:' + pid, 'network': 'x', 'account': handle.lower(), 'author': handle,
            'author_name': str(p.get('name') or handle), 'avatar': _https(p.get('avatar')), 'verified': bool(p.get('verified')),
            'text': str(p.get('text') or ''), 'url': p.get('url') or f'https://x.com/{handle}/status/{pid}',
            'published_at': sf.iso(p['date']), 'links': [], 'kind': 'post', 'lang': '',
            'media': [{'type': 'image', 'url': u, 'thumb': u} for u in (p.get('media') or [])[:4] if _https(u)]}


def _https(u):
    return u if isinstance(u, str) and u.startswith('https://') else ''


def fetch(follows, since, receipt):
    """(posts, errors, cost) for the followed X accounts, read with X searches through the TwitterAPI.io app. Raises
    ValueError when no batch could be read, so the caller can fall back to SocialData."""
    import xpool
    handles = [f['handle'] for f in follows if sf.HANDLE.match(f['handle']) and not f['handle'].startswith('id:')]
    start = int(since.timestamp())
    hours = min(720, max(1, math.ceil((time.time() - start) / 3600)))
    seen, errors, cost, ok = {}, [], 0.0, False
    for group in xpool.batches(handles, BATCH):
        query = xpool.follow_query(group) + f' since_time:{start}'
        try:
            d = _post('/api/x-search', {'query': query, 'hours': hours, 'max_results': PER_BATCH})
        except ValueError as e:
            errors.append(str(e))
            continue
        ok = True
        cost += float(d.get('est_usd') or 0)
        receipt(f'twitterapi-x-{group[0]}', {'query': query, 'count': d.get('count'), 'est_usd': d.get('est_usd')})
        for raw in d.get('posts') or []:
            post = feed_post(raw) if isinstance(raw, dict) else None
            if post:
                seen.setdefault(post['id'], post)
    if handles and not ok:
        raise ValueError(errors[0] if errors else 'The TwitterAPI.io app read nothing.')
    return list(seen.values()), errors, round(cost, 5)

