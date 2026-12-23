"""Connect your networks in a few taps (humanitylabs-org/wizard-social#11; on for everyone since its show-and-tell).

One state per network for the Connect screen and the agent: how many accounts are followed, the owner's own handle on
that network when the box already knows it (Messenger's signed-in accounts, or an earlier import) and the best path to
read who they follow:

- YouTube: the Google app (`uses: [wizard-google]`), one tap; the first time the owner allows it once.
- X: the owner's username, read through the owner's TwitterAPI.io app when its switch `x-twitterapi` is on
  (wizard-os#1826, xtwitterapi.py), else SocialData's public following list (no sign-in) when a SocialData key is set;
  without either, a sign-in like Instagram's in the Wizard's own browser (#40), which also reads the posts (xbrowser.py).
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
import xtwitterapi

try:
    import requests
except ImportError:  # pragma: no cover - server.py puts httplite in place first
    import httplite as requests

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
    'x': ('https://x.com/i/flow/login', 'https://x.com/{u}/following'),  # without a SocialData key (#40)
}
FOLLOW_SCROLLS = {'x': 30}  # X's following list keeps only the rows in view: one screen per scroll, links collected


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


def x_by_signin():
    """X goes through the owner's own sign-in when there is no SocialData key (#40)."""
    return not os.environ.get('SOCIALDATA_API_KEY')


def x_path(data_dir=None):
    """X's way in: the owner's TwitterAPI.io app when its switch is on (wizard-os#1826), else SocialData, else sign-in."""
    if xtwitterapi.usable(data_dir):
        return 'twitterapi'
    return 'signin' if x_by_signin() else 'socialdata'


def by_signin(network, data_dir=None):
    return network in SIGNIN and (network != 'x' or x_path(data_dir) == 'signin')


def path_of(network, google, data_dir=None):
    return {'youtube': 'google' if google else 'paste', 'x': x_path(data_dir) if network == 'x' else '', 'bluesky': 'public', 'mastodon': 'public',
            'instagram': 'signin', 'tiktok': 'signin', 'reddit': 'signin'}[network]


def at(network, handle):
    return handle if network in ('reddit', 'mastodon', 'youtube') else '@' + handle


def status(data_dir, known=None):
    """Every network's state for the Connect screen and `social_connect_status`."""
    rows = {n['id']: n for n in sf.networks(data_dir)}
    google = bool(sf.google_link()[0])
    me = found(data_dir, known)
    with sf.db(data_dir) as c:
        yt_needs = sf.get(c, 'youtube_needs', '') if google else ''
        blocked = sf.get(c, 'signin_blocked', {})
    out = []
    signin_ok = handoff_ready()
    for n in NETWORKS:
        r = rows[n]
        handle, src = me.get(n, (None, None))
        p = path_of(n, google, data_dir)
        if r['accounts']:
            state, label = 'connected', f"Connected · {r['accounts']} account{'' if r['accounts'] == 1 else 's'}"
        elif p == 'signin' and n in blocked:  # its sign-in page refused this Wizard's connection at the last tap (#27)
            state, label = 'blocked', 'Blocked from this server'
        elif p == 'signin' and not signin_ok:  # no sign-in handoff in this Wizard's Browser app (wizard-os#1816)
            state, label = ('connect', 'Add a SocialData key') if n == 'x' else ('unavailable', 'Sign-in not available here')
        elif handle and p in ('socialdata', 'twitterapi', 'public', 'signin'):
            state, label = 'found', f'Found you as {at(n, handle)}. Tap to import'
        elif n == 'youtube' and google:
            state, label = 'connect', 'Allow YouTube' if yt_needs == 'allow' else 'Connect · allow once'
        else:
            state, label = 'connect', 'Connect'
        note, group = _need(n, p, state, r, google, yt_needs, signin_ok)
        out.append({'id': n, 'name': r['name'], 'state': state, 'label': label, 'accounts': r['accounts'], 'posts': r['posts'],
                    'handle': handle, 'handle_from': src, 'handle_from_words': WHERE.get(src, ''), 'path': p,
                    'needs_username': p in ('socialdata', 'twitterapi', 'public') and not handle, 'fetches': r['provider'], 'note': note,
                    'group': group, 'last_fetch': r['last_fetch'], 'error': r['error'],
                    **({'needs': yt_needs} if n == 'youtube' and yt_needs else {})})
    return {'switch': True, 'networks': out, 'google': google, 'handoff': signin_ok,
            'messenger': bool(sf.app_link(MESSENGER_APP)[0])}


# What a network needs before its tap, in plain words, and which group the Connect screen shows it in (wizard-os#1816):
# connected; ready (works right away on this Wizard); step (needs one thing: a username, a sign-in, a paid key);
# unavailable (its sign-in can't work here: greyed, its tap opens the way that does).
def _need(n, p, state, r, google, yt_needs, signin_ok):
    paid = '' if r['provider'] else ' Posts need a paid Apify key.' if n in ('instagram', 'tiktok') else ''
    if state == 'connected':
        return ('' if r['provider'] else r['not_connected']), 'connected'
    if state == 'blocked':
        return f'Its sign-in is blocked from this server. Tap for another way: {WAY[n]}.' + paid, 'unavailable'
    if n == 'x' and p == 'signin':
        if not signin_ok:
            return 'Needs a SocialData key (paid): signing in to X isn\'t available on this Wizard.', 'step'
        return 'Sign in to X in your Wizard\'s browser (free), or add a SocialData key (paid, most reliable).', 'step'
    if state == 'unavailable':
        return f'Signing in isn\'t available on this Wizard. Tap to {WAY[n]}.' + paid, 'unavailable'
    if p == 'signin':
        return 'Needs your sign-in once, in your Wizard\'s browser (free); Social only reads who you follow.' + paid, 'step'
    if n == 'youtube':
        if not google:
            return 'Needs the Google app with your Google account (or paste channel links under More ways).', 'step'
        if yt_needs == 'google_scope':
            return 'Needs YouTube switched on for your account in the Google app: tap to open that step.', 'step'
        return 'Works now: allow once, then Social reads the channels you subscribe to through your Google app.', 'ready'
    if p == 'twitterapi':
        return ('Works now through your TwitterAPI.io app: tap to import.' if state == 'found' else
                'Works now through your TwitterAPI.io app: needs only your username.'), 'ready'
    if p in ('public', 'socialdata'):
        return ('Works now: tap to import.' if state == 'found' else 'Works now: needs only your username.'), 'ready'
    return r['not_connected'], 'step'


# ----- X: the following list of a username, through SocialData (public, no sign-in) -----
def _socialdata():
    import xpool
    return xpool.SEARCH.rsplit('/twitter/', 1)[0]


def x_following(username, receipt=None, data_dir=None):
    """Who @username follows: through the TwitterAPI.io app when its switch is on (wizard-os#1826), SocialData when that
    fails or is not there."""
    key = os.environ.get('SOCIALDATA_API_KEY', '')
    if xtwitterapi.usable(data_dir):
        try:
            return xtwitterapi.following(username, receipt)
        except ValueError:
            if not key:
                raise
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
BROWSER_APP = 'browser'
HANDOFF_PATH, READ_PATH = '/consumer/v1/handoff', '/consumer/v1/read'
FOLLOW_LINK = {  # who the owner follows, as links on their own signed-in page
    'instagram': re.compile(r'^https?://(?:www\.)?instagram\.com/([A-Za-z0-9._]{1,30})/?$'),
    'tiktok': re.compile(r'^https?://(?:www\.)?tiktok\.com/@([A-Za-z0-9._]{2,24})/?$'),
    'reddit': re.compile(r'^https?://(?:www\.|old\.|new\.)?reddit\.com/r/([A-Za-z0-9_]{2,21})/?$'),
    'x': re.compile(r'^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/?$'),
}
NOT_ACCOUNTS = {'accounts', 'explore', 'reels', 'reel', 'direct', 'p', 'stories', 'about', 'legal', 'developer', 'web',
                'emails', 'challenge', 'privacy', 'terms', 'directory', 'session', 'login', 'popular', 'all',
                # X's own pages (#40)
                'home', 'notifications', 'messages', 'i', 'settings', 'search', 'compose', 'tos', 'signup', 'logout',
                'jobs', 'premium', 'premium_sign_up', 'communities', 'lists', 'bookmarks', 'grok', 'hashtag', 'intent',
                'share', 'account', 'download', 'x', 'twitter', 'help', 'verified'}


def _browser(method, path, body=None):
    end, grant = sf.app_link(BROWSER_APP)
    if not end:
        return None
    try:
        r = requests.request(method, end + path, json=body, headers={'X-Wizard-Grant': grant, 'Accept': 'application/json'},
                             timeout=120 if path == READ_PATH else 15)
        d = r.json()
    except (requests.RequestException, ValueError):
        raise ValueError('The Browser app is not reachable right now. Try again in a minute.') from None
    if r.status_code != 200:
        raise ValueError(str((d or {}).get('error') or 'The Browser app said no.')[:200] if isinstance(d, dict) else 'The Browser app said no.')
    return d if isinstance(d, dict) else {}


_HANDOFF = {'key': None, 'at': 0.0, 'value': False}


def handoff_ready():
    """True when this Wizard's Browser app answers the owner sign-in handoff (Browser 155.0.8059.45+, wizard-os#1816).
    The Browser preinstalled by older WizardOS releases has no handoff and no address in the grants file: then every
    sign-in path is greyed out on the Connect screen instead of opening a sheet that can't work. Asked once a minute."""
    link = sf.app_link(BROWSER_APP)
    if not link[0]:
        return False
    if _HANDOFF['key'] == link and time.time() - _HANDOFF['at'] < 60:
        return _HANDOFF['value']
    try:
        ok = isinstance(_browser('GET', HANDOFF_PATH), dict)
    except ValueError:
        ok = False
    _HANDOFF.update(key=link, at=time.time(), value=ok)
    return ok


def _page(network, handle):
    login, following = SIGNIN[network]
    return following.format(u=quote(handle)) if handle and '{u}' in following else (following if '{u}' not in following else login)


def follows_on_page(network, links, own=None):
    """The accounts (or subreddits) a signed-in following page links to, in order, without the owner and site pages."""
    out = []
    for link in links or []:
        m = FOLLOW_LINK[network].match(str((link or {}).get('href') or '') if isinstance(link, dict) else '')
        name = m[1].lower() if m else None
        if name and name not in NOT_ACCOUNTS and name != (own or '').lower() and name not in out:
            out.append(name)
    return out[:sf.MAX_ACCOUNTS]


HANDOFF_TOKEN = re.compile(r'#([A-Za-z0-9]{16,128})$')


def view_link(handoff):
    """The Browser app's sign-in viewer under Wizard Social's own address (server.py passes `handoff/` through to the
    Browser app), so the screen opens it through the same owner route as this app: an owner gateway that lets only its
    own allowlist of /browser/ paths through answered the Browser app's own /browser/handoff/ link with "Box-only API"
    (wizard-social#17). Relative to the app's page; None when the link carries no handoff token."""
    m = HANDOFF_TOKEN.search(handoff or '')
    return 'handoff/#' + m[1] if m else None


# A sign-in page the network refuses to this Wizard's connection (wizard-social#27): Instagram answers its login page
# with HTTP 429 to data-center addresses, which the Browser app's Chrome shows as its error page (chrome-error://,
# "This page isn't working · HTTP ERROR 429"), or its own "Please wait a few minutes" page.
# Reddit answers them with its own "You've been blocked by network security" page (wizard-os#1816).
BLOCK_PAGE = re.compile(r'HTTP ERROR (?:403|429)\b|Please wait a few minutes before you try again|'
                        r'You(?:\'|’)ve been blocked by network security', re.I)


def blocked_message(network):
    n = sf.NETWORKS[network]
    return (f'{n} blocks sign-in from servers in data centers, which is where this Wizard runs. '
            'It works when Wizard runs on a computer at home.')


# The way that still works on this Wizard when a network's sign-in can't (no handoff, or blocked) (wizard-os#1816).
WAY = {'instagram': 'use your Instagram download file', 'tiktok': 'use your TikTok download file',
       'reddit': 'paste the subreddits you read', 'x': 'add a SocialData key (paid)'}
OTHER_WAY = {n: w[0].upper() + w[1:] + ' instead.' for n, w in WAY.items()}


def unavailable_message(network):
    return (f'Signing in to {sf.NETWORKS[network]} isn\'t available on this Wizard: its Browser app has no sign-in handoff '
            '(a newer Browser app has it). ' + OTHER_WAY[network])


def _blocked_page(page):
    """True when the Browser app's read of the sign-in page is Chrome's 403/429 error page or the network's own block
    page. Anything else (an empty or odd reply included) is not a block: the sign-in opens as before."""
    if not isinstance(page, dict):
        return False
    title, text = str(page.get('title') or ''), str(page.get('text') or '')
    return len(text) < 2000 and bool(BLOCK_PAGE.search(title + '\n' + text))


def blocked_check(data_dir, network, page):
    """Reads the page the owner is about to sign in on once, through the Browser app's reader (read-only, its own tab),
    and remembers whether the network blocks it from here. None when the reader can't tell (nothing changes then)."""
    try:
        d = _browser('POST', READ_PATH, {'url': page, 'wait_ms': 1500})
    except ValueError:
        return None
    if d is None:
        return None
    blocked = _blocked_page(d)
    with LOCK, sf.db(data_dir) as c:
        marks = sf.get(c, 'signin_blocked', {})
        if blocked:
            marks[network] = time.time()
        else:
            marks.pop(network, None)
        sf.put(c, 'signin_blocked', marks)
    return blocked


def signin_link(data_dir, network, known=None, handle=None):
    """Opens the owner's sign-in in the Browser app's signed-in browser (its owner handoff) on the network's following
    page (its sign-in page first when the owner is signed out). Without a Browser app, the owner signs in on the page
    itself and their agent reads it. When the network blocks that page from this Wizard's connection, it answers
    `blocked` with a plain message instead of a link to an error page."""
    if not by_signin(network, data_dir):
        raise ValueError(f'{sf.NETWORKS.get(network, network)} needs no sign-in: import it with its username.')
    handle = handle or found(data_dir, known).get(network, (None, None))[0]
    login, page = SIGNIN[network][0], _page(network, handle)
    if not handoff_ready():  # an older Browser app (or none): no sign-in from Social here, say so plainly (wizard-os#1816)
        return {'network': network, 'unavailable': True, 'handoff_url': None, 'view_url': None, 'page': page, 'login': login,
                'handle': handle, 'read_only': True, 'message': unavailable_message(network),
                'next': ('This Wizard\'s Browser app has no sign-in handoff, so the owner cannot sign in from Social. Do not '
                         'send a sign-in link. If your own browser tools are signed in to this page, read it and call '
                         'social_import_following with the accounts; otherwise tell the owner: ' + OTHER_WAY[network])}
    handoff = None
    try:
        d = _browser('POST', HANDOFF_PATH, {'url': page, 'reason': f'Sign in to {sf.NETWORKS[network]} for Social'})
    except ValueError:
        d = None
    if d and isinstance(d.get('url'), str) and d['url'].startswith(('https://', 'http://', '/')):
        if blocked_check(data_dir, network, page):
            with sf.db(data_dir) as c:
                sf.put(c, 'signin', {})
            return {'network': network, 'blocked': True, 'handoff_url': None, 'view_url': None, 'page': page, 'login': login,
                    'handle': handle, 'read_only': True, 'message': blocked_message(network),
                    'next': (f'{sf.NETWORKS[network]} refuses its sign-in page to this Wizard\'s connection (a data-center '
                             'server). Do not send a sign-in link. Tell the owner it works when Wizard runs on a computer '
                             f'at home, or to upload {sf.NETWORKS[network]}\'s data download (following list) under More '
                             'ways and settings.')}
        handoff = d['url']
        with sf.db(data_dir) as c:
            sf.put(c, 'signin', {'network': network, 'handle': handle, 'page': page, 'at': time.time(), 'link': handoff})
    return {'network': network, 'handoff_url': handoff, 'view_url': view_link(handoff), 'page': page, 'login': login,
            'handle': handle, 'read_only': True,
            'next': ('Send the owner handoff_url (their Wizard shows its signed-in browser), wait until they tap Done, then '
                     'call social_import_following again with this network: Social reads the page once itself.'
                     if handoff else
                     'This Wizard has no Browser sign-in handoff. Read the page with your own browser tools if they are '
                     'signed in, then call social_import_following with the accounts; otherwise the owner uploads their data '
                     'download under More ways and settings.')}


def signin_finish(data_dir, network):
    """After the owner's Done in the signed-in browser: read their following page once (read-only) and import it.
    None when no sign-in for this network is waiting; {'waiting': True} while the owner is still signing in."""
    with sf.db(data_dir) as c:
        pending = sf.get(c, 'signin', {})
    if pending.get('network') != network or time.time() - float(pending.get('at') or 0) > 3600:
        return None
    st = _browser('GET', HANDOFF_PATH)
    if st is None:
        return None
    if not st.get('owner_done'):
        if not st.get('active') or not pending.get('link'):  # expired or replaced before the owner's Done: start over
            with sf.db(data_dir) as c:
                sf.put(c, 'signin', {})
            return None
        return {'network': network, 'waiting': True, 'opened': bool(st.get('owner_opened')), 'active': True,
                'handoff_url': pending.get('link'), 'view_url': view_link(pending.get('link')), 'page': pending['page'],
                'handle': pending.get('handle')}
    with LOCK, sf.db(data_dir) as c:  # one read per sign-in, also when the sheet and the agent ask at once
        pending = sf.get(c, 'signin', {})
        if pending.get('network') != network:
            return None
        if time.time() - float(pending.get('reading') or 0) < 300:
            return {'network': network, 'waiting': True, 'reading': True, 'active': False, 'handoff_url': None}
        sf.put(c, 'signin', dict(pending, reading=time.time()))
    try:
        d = _browser('POST', READ_PATH, {'url': pending['page'], 'scrolls': FOLLOW_SCROLLS.get(network, 20),
                                         **({'collect': True} if network in FOLLOW_SCROLLS else {})})
    finally:
        with sf.db(data_dir) as c:
            sf.put(c, 'signin', {})
    names = follows_on_page(network, d.get('links'), pending.get('handle'))
    if not names:
        raise ValueError(f'Your {sf.NETWORKS[network]} page showed no one you follow. Tap {sf.NETWORKS[network]} to sign in again.')
    out = sf.import_follows(data_dir, network, text='\n'.join(names))
    if pending.get('handle'):
        remember(data_dir, network, pending['handle'], 'import')
    if network == 'x':  # the feed now reads X's posts in this same signed-in browser (xbrowser.py)
        with sf.db(data_dir) as c:
            sf.put(c, 'x_signin', {'handle': pending.get('handle'), 'at': time.time()})
    return dict(out, via=f'your signed-in {sf.NETWORKS[network]} page')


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
            out = dict(sf.import_follows(data_dir, network, google=True), via='Google')
        except ValueError as e:
            need = 'allow' if 'allow it' in str(e) else 'google_scope' if 'switch on YouTube' in str(e) else None
            if not need:
                raise
            with sf.db(data_dir) as c:  # the next tap asks Wizard's Allow sheet first, while that tap is still fresh
                sf.put(c, 'youtube_needs', need)
            return {'network': network, 'needs': need, 'message': 'Allow Social to read your YouTube subscriptions once.'
                    if need == 'allow' else 'Switch on YouTube for your account in the Google app, then come back here.'}
        with sf.db(data_dir) as c:
            sf.put(c, 'youtube_needs', '')
        return out
    handle, src = (sf._norm_handle(network, typed), 'owner') if typed else found(data_dir, known).get(network, (None, None))
    if typed and not handle:
        raise ValueError(f'That is not a {sf.NETWORKS[network]} username.')
    if by_signin(network, data_dir):
        if not handoff_ready():  # no sign-in possible from here: the way that works instead, never a dead-end sheet
            return dict(signin_link(data_dir, network, known, handle), needs='unavailable')
        done = None if typed else signin_finish(data_dir, network)
        if done and not done.get('waiting'):
            return done
        if done:  # the owner is still signing in: keep the same link, no new one
            return dict(done, needs='signin', message=f'Waiting for you to sign in to {sf.NETWORKS[network]} and tap Done.')
        if network != 'reddit' and not handle:  # their following page lives under their username
            return {'network': network, 'needs': 'username', 'message': f'Your {sf.NETWORKS[network]} username, once.'}
        if typed:
            remember(data_dir, network, handle, 'owner')
        link = signin_link(data_dir, network, known, handle)
        if link.get('blocked'):
            return dict(link, needs='blocked')
        return dict(link, needs='signin', message=f'{sf.NETWORKS[network]} shows who you follow only when you are signed in.')
    if not handle:
        return {'network': network, 'needs': 'username', 'message': f'Your {sf.NETWORKS[network]} username, once.'}
    if network == 'x':  # TwitterAPI.io (its switch on) or a SocialData key (without either, the sign-in above)
        rows = x_following(handle, receipt, data_dir)
        out = sf.add_accounts(data_dir, network, rows, 'follows of @' + handle)
    else:  # bluesky, mastodon: their public API
        out = sf.import_follows(data_dir, network, handle=handle)
    remember(data_dir, network, handle, 'owner' if typed else 'import')
    return dict(out, via='follows of ' + at(network, handle), handle=handle)
