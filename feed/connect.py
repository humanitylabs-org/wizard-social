"""Connect your networks in a few taps (humanitylabs-org/wizard-social#11, behind the app switch `connect-screen`).

One state per network for the Connect screen and the agent: how many accounts are followed, the owner's own handle on
that network when the box already knows it (Messenger's signed-in accounts, or an earlier import) and the best path to
read who they follow:

- YouTube: the Google app (`uses: [wizard-google]`), one tap; the first time the owner allows it once.
- X: the owner's username, read through SocialData's public following list (no sign-in).
- Bluesky / Mastodon: the public API, as before.
- Instagram / TikTok / Reddit: a following list only shows to the signed-in owner, so the agent reads it once from a
  page the owner signed in to (read-only) and hands the names to `import_following(accounts=[...])`.

Read-only everywhere: nothing here signs in, follows, likes or posts. Standard library only.
"""
import os
import re
import threading
import time
from urllib.parse import quote

import socialfeed as sf

try:
    import requests
except ImportError:  # pragma: no cover - server.py puts httplite in place first
    import httplite as requests

SWITCH = 'connect-screen'
NETWORKS = ('youtube', 'instagram', 'tiktok', 'x', 'reddit', 'bluesky', 'mastodon')
MESSENGER_APP = 'messenger'
MESSENGER_PATH = '/consumer/v1/own-accounts'
X_PAGES = 20  # SocialData pages of 200: up to the 2000 accounts a network keeps
LOCK = threading.Lock()
WHERE = {'messenger': 'your Messenger account', 'import': 'your last import', 'owner': 'you'}
SIGNIN = {  # where the owner's own following list is, once signed in (the agent reads it, read-only)
    'instagram': ('https://www.instagram.com/accounts/login/', 'https://www.instagram.com/{u}/following/'),
    'tiktok': ('https://www.tiktok.com/login', 'https://www.tiktok.com/@{u}/following'),
    'reddit': ('https://www.reddit.com/login/', 'https://www.reddit.com/subreddits/mine/'),
}


# ----- the switch (wizard.app-switches/1), kept on the box -----
def switch_on(data_dir):
    with sf.db(data_dir) as c:
        return bool(sf.get(c, 'switches', {}).get(SWITCH))


def set_switch(data_dir, on):
    with sf.db(data_dir) as c:
        sw = sf.get(c, 'switches', {})
        sw[SWITCH] = bool(on)
        sf.put(c, 'switches', sw)
    return bool(on)


# ----- the owner's own handles the box already knows -----
_MESSENGER = {'at': 0.0, 'value': {}}


def messenger_handles():
    """{network: username} of the accounts the owner signed in to in Messenger (its read-only own-accounts list).
    Empty when Messenger is not installed, not granted or older than that list. Asked at most once a minute."""
    end, grant = sf.app_link(MESSENGER_APP)
    if not end:
        return {}
    if time.time() - _MESSENGER['at'] < 60:
        return _MESSENGER['value']
    _MESSENGER.update(at=time.time(), value=_messenger_ask(end, grant))
    return _MESSENGER['value']


def _messenger_ask(end, grant):
    try:
        r = requests.get(end + MESSENGER_PATH, headers={'X-Wizard-Grant': grant, 'Accept': 'application/json'}, timeout=8)
        d = r.json() if r.status_code == 200 else {}
    except (requests.RequestException, ValueError):
        return {}
    out = {}
    for a in (d.get('accounts') if isinstance(d, dict) else None) or []:
        if not isinstance(a, dict):
            continue
        net = {'twitter': 'x'}.get(a.get('network'), a.get('network'))
        h = sf._norm_handle(net, a.get('username')) if net in NETWORKS and net != 'youtube' else None
        if h and net not in out:
            out[net] = h
    return out


def remembered(data_dir):
    with sf.db(data_dir) as c:
        return sf.get(c, 'own_handles', {})


def remember(data_dir, network, handle, source):
    with LOCK, sf.db(data_dir) as c:
        own = sf.get(c, 'own_handles', {})
        own[network] = {'handle': handle, 'from': source}
        sf.put(c, 'own_handles', own)


def found(data_dir, known=None):
    """{network: (handle, where it came from)}: Messenger first, then the owner's last import by username."""
    known = messenger_handles() if known is None else known
    out = {n: (h, 'messenger') for n, h in known.items()}
    for n, v in remembered(data_dir).items():
        if n not in out and isinstance(v, dict) and v.get('handle'):
            out[n] = (v['handle'], v.get('from') if v.get('from') in WHERE else 'import')
    return out


def path_of(network, google):
    return {'youtube': 'google' if google else 'paste', 'x': 'socialdata', 'bluesky': 'public', 'mastodon': 'public',
            'instagram': 'signin', 'tiktok': 'signin', 'reddit': 'signin'}[network]


def at(network, handle):
    return handle if network in ('reddit', 'mastodon', 'youtube') else '@' + handle


def status(data_dir, known=None):
    """Every network's state for the Connect screen and `social_connect_status`."""
    rows = {n['id']: n for n in sf.networks(data_dir)}
    google = bool(sf.google_link()[0])
    me = found(data_dir, known)
    out = []
    for n in NETWORKS:
        r = rows[n]
        handle, src = me.get(n, (None, None))
        p = path_of(n, google)
        if r['accounts']:
            state, label = 'connected', f"Connected · {r['accounts']} account{'' if r['accounts'] == 1 else 's'}"
        elif handle and p in ('socialdata', 'public', 'signin'):
            state, label = 'found', f'Found you as {at(n, handle)}. Tap to import'
        else:
            state, label = 'connect', 'Connect'
        note = ''
        if not r['provider']:
            note = r['not_connected']
        elif p == 'signin':
            note = 'Sign in once; your agent reads who you follow from that page, read-only.'
        elif n == 'youtube' and not google:
            note = 'Connect your Google account in the Google app first.'
        out.append({'id': n, 'name': r['name'], 'state': state, 'label': label, 'accounts': r['accounts'], 'posts': r['posts'],
                    'handle': handle, 'handle_from': src, 'handle_from_words': WHERE.get(src, ''), 'path': p,
                    'needs_username': p in ('socialdata', 'public') and not handle, 'fetches': r['provider'], 'note': note,
                    'last_fetch': r['last_fetch'], 'error': r['error']})
    return {'switch': switch_on(data_dir), 'networks': out, 'google': google,
            'messenger': bool(sf.app_link(MESSENGER_APP)[0])}


# ----- X: the following list of a username, through SocialData (public, no sign-in) -----
def _socialdata():
    import xpool
    return xpool.SEARCH.rsplit('/twitter/', 1)[0]


def x_following(username, receipt=None):
    key = os.environ.get('SOCIALDATA_API_KEY', '')
    if not key:
        raise ValueError('Add a SocialData API key (More ways and settings) to read who you follow on X.')
    site, auth = _socialdata(), {'Authorization': 'Bearer ' + key, 'Accept': 'application/json'}
    try:
        r = requests.get(f'{site}/twitter/user/{quote(username)}', headers=auth, timeout=30)
        user = r.json() if r.status_code == 200 else {}
    except (requests.RequestException, ValueError):
        user = {}
    uid = str(user.get('id_str') or user.get('id') or '')
    if not re.fullmatch(r'\d{1,25}', uid):
        raise ValueError(f'X account @{username} was not found.')
    out, cursor = [], None
    for _ in range(X_PAGES):
        params = {'user_id': uid, **({'cursor': cursor} if cursor else {})}
        try:
            r = requests.get(f'{site}/twitter/friends/list', params=params, headers=auth, timeout=30)
            page = r.json() if r.status_code == 200 else None
        except (requests.RequestException, ValueError):
            page = None
        if not isinstance(page, dict):
            if not out:
                raise ValueError('SocialData could not read who you follow on X right now. Try again in a minute.')
            break
        for u in page.get('users') or []:
            name = str(u.get('screen_name') or '')
            if re.fullmatch(r'[A-Za-z0-9_]{1,15}', name):
                out.append((name.lower(), name.lower(), str(u.get('name') or '')[:200], {}))
        cursor = page.get('next_cursor')
        if receipt:
            receipt('socialdata', f'following-{username}', {'user_id': uid, 'read': len(out)})
        if not cursor or cursor in ('0', 0) or len(out) >= sf.MAX_ACCOUNTS:
            break
    return out


# ----- one import per network: the best path, never asking for a handle the box knows -----
def signin_link(data_dir, network, known=None):
    """Where the owner signs in so the agent can read their following list once. The Browser app's owner handoff
    (its private Chrome) is used when this Wizard has one; until then the owner signs in on the page itself."""
    if network not in SIGNIN:
        raise ValueError(f'{sf.NETWORKS.get(network, network)} needs no sign-in: import it with its username.')
    handle = found(data_dir, known).get(network, (None, None))[0]
    login, following = SIGNIN[network]
    page = following.format(u=quote(handle)) if handle and '{u}' in following else (following if '{u}' not in following else login)
    end, grant = sf.app_link('browser')
    handoff = None
    if end:
        try:
            r = requests.post(end + '/consumer/v1/handoff', json={'url': page, 'reason': f'Sign in to {sf.NETWORKS[network]} for Wizard Social'},
                              headers={'X-Wizard-Grant': grant, 'Accept': 'application/json'}, timeout=15)
            d = r.json() if r.status_code in (200, 201) else {}
            handoff = d.get('url') if isinstance(d.get('url'), str) and d['url'].startswith(('https://', 'http://', '/')) else None
        except (requests.RequestException, ValueError):
            handoff = None
    return {'network': network, 'handoff_url': handoff, 'page': page, 'login': login, 'handle': handle,
            'read_only': True,
            'next': ('Open the handoff link, sign in yourself, then read the following page once (read-only) and call '
                     'social_import_following with the accounts you read.' if handoff else
                     'This Wizard has no Browser sign-in handoff yet. Read the page with your own browser tools if they are '
                     'signed in, then call social_import_following with the accounts; otherwise the owner uploads their data '
                     'download under More ways and settings.')}


def import_following(data_dir, network, username=None, accounts=None, known=None, receipt=None):
    """Runs the network's best path. Returns {network, added, kept, total, via} or {needs: 'allow'|'signin'|'username'|'key', ...}."""
    if network not in NETWORKS:
        raise ValueError('Unknown network')
    if accounts is not None:  # names the agent read from the owner's own signed-in page, or typed by the owner
        if not isinstance(accounts, list) or not all(isinstance(a, str) for a in accounts) or len(accounts) > sf.MAX_ACCOUNTS:
            raise ValueError('accounts is a list of handles')
        out = sf.import_follows(data_dir, network, text='\n'.join(accounts))
        return dict(out, via='accounts read from your page')
    if username is not None and not isinstance(username, str):
        raise ValueError('username is text')
    typed = (username or '').strip()
    if network == 'youtube':
        if not sf.google_link()[0]:
            return {'network': network, 'needs': 'google', 'message': 'Connect your Google account in the Google app first.'}
        try:
            return dict(sf.import_follows(data_dir, network, google=True), via='Google')
        except ValueError as e:
            if 'allow it' in str(e):
                return {'network': network, 'needs': 'allow', 'message': 'Allow Wizard Social to read your YouTube subscriptions once.'}
            raise
    handle, src = (sf._norm_handle(network, typed), 'owner') if typed else found(data_dir, known).get(network, (None, None))
    if typed and not handle:
        raise ValueError(f'That is not a {sf.NETWORKS[network]} username.')
    if network in SIGNIN:
        return dict(signin_link(data_dir, network, known), needs='signin',
                    message=f'{sf.NETWORKS[network]} shows who you follow only when you are signed in.')
    if not handle:
        return {'network': network, 'needs': 'username', 'message': f'Your {sf.NETWORKS[network]} username, once.'}
    if network == 'x':
        if not os.environ.get('SOCIALDATA_API_KEY'):
            return {'network': network, 'needs': 'key', 'handle': handle,
                    'message': 'Add a SocialData API key (More ways and settings) to read who you follow on X.'}
        rows = x_following(handle, receipt)
        out = sf.add_accounts(data_dir, network, rows, 'follows of @' + handle)
    else:  # bluesky, mastodon: their public API
        out = sf.import_follows(data_dir, network, handle=handle)
    remember(data_dir, network, handle, 'owner' if typed else 'import')
    return dict(out, via='follows of ' + at(network, handle), handle=handle)
