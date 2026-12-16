#!/usr/bin/env python3
"""Wizard Social as a Wizard app (humanitylabs-org/wizard-social#7).

Opens on the network switcher and the agent-ranked feed (moved here from Wizard Signal's Social tab, wizard-signal#22):
who you follow on YouTube, Instagram, TikTok, X, Reddit, Bluesky and Mastodon, and the people you follow on the
invite-only Wizard Social network. Its own settings hold the provider keys; its MCP endpoint offers the agent
`social_rules_get` / `social_rules_set`. Standard library only (httplite.py stands in for requests), so it runs on the
stock Python image. Everything lives in this app's own data folder (`/data`).
"""
import json
import mimetypes
import os
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

try:
    import requests  # noqa: F401
except ImportError:  # the stock Python image of an installed Wizard
    import httplite
    sys.modules['requests'] = httplite
import connect  # noqa: E402
import portal_host  # noqa: E402
import social_network as network  # noqa: E402
import socialfeed  # noqa: E402
import xpost  # noqa: E402

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('SOCIAL_DATA', str(Path.home() / '.hermes/data/apps/wizard-social')))
VERSION = '0.4.14'
BASE = os.environ.get('SOCIAL_BASE', '/wizard-social').rstrip('/')  # '' when installed: the Wizard gateway strips /<app>/
PORT = int(os.environ.get('SOCIAL_PORT', '9197'))
BIND = os.environ.get('SOCIAL_BIND', '127.0.0.1')
STOP = threading.Event()
WAKE = threading.Event()  # an import landed: the feed loop checks now instead of at its next 30-second tick
STATIC = {'index.html', 'app.js', 'social.js', 'connect.js', 'feed.css', 'wizard-tokens.css', 'wizard-ui.css', 'standalone-tokens.css', 'boot.js',
          'wizard-sheet.js', 'icon.png', 'icon-192.png', 'icon-maskable.png', 'favicon.svg', 'favicon-32.png', 'manifest.webmanifest'}
mimetypes.add_type('application/manifest+json', '.webmanifest')

# ----- provider keys: the install form's values, replaced by what the owner saves in Following > Keys -----
KEYS = {
    'SOCIALDATA_API_KEY': 'SocialData API key (X)',
    'APIFY_TOKEN': 'Apify token (Instagram, TikTok)',
    'YOUTUBE_API_KEY': 'YouTube Data API key',
    'TYPESAFE_API_KEY': 'Jev (Typesafe) key (ranks posts by your rules)',
}
INSTALLED = {k: os.environ.get(k, '') for k in KEYS}  # from the install form (App Manager app.env)
KEY_LOCK = threading.Lock()


def _csv(name):
    return {x.strip().lower() for x in os.environ.get(name, '').split(',') if x.strip()}


def trusted_hosts():
    return _csv('WIZARD_TRUSTED_HOSTS') | {f'127.0.0.1:{PORT}', f'localhost:{PORT}'}


def trusted_origins():
    return _csv('WIZARD_TRUSTED_ORIGINS') | {'https://' + h for h in _csv('WIZARD_TRUSTED_HOSTS')} | \
        {f'http://127.0.0.1:{PORT}', f'http://localhost:{PORT}'}


def shell_origin():
    """The Wizard shell's origin: the App Manager lists it first in WIZARD_TRUSTED_ORIGINS (wam trusted_origin_env).
    Only the shell knows where the Google app lives (an owner route, /wizard-google/ or a port of its own), so the Connect
    screen opens it through the shell at the step it needs (`?open=wizard-google&page=<step>`, wizard-social#17, #24)."""
    first = next((o.strip().rstrip('/') for o in os.environ.get('WIZARD_TRUSTED_ORIGINS', '').split(',') if o.strip()), '')
    return first if first.startswith('https://') else None


def stamp():
    return socialfeed.stamp()


def keys_file():
    return DATA / 'keys.json'


def saved_keys():
    try:
        d = json.loads(keys_file().read_text())
        return {k: v for k, v in d.items() if k in KEYS and isinstance(v, str)} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def apply_keys():
    """os.environ is what the feed reads: a saved key wins, else the install form's value."""
    saved = saved_keys()
    for k in KEYS:
        v = saved.get(k) or INSTALLED.get(k) or ''
        if v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)


def save_keys(changes):
    """Set (non-empty) or clear ('') saved keys. Values are never sent back to the page."""
    if not isinstance(changes, dict) or not changes or set(changes) - set(KEYS):
        raise ValueError('Unknown key')
    with KEY_LOCK:
        saved = saved_keys()
        for k, v in changes.items():
            if not isinstance(v, str) or len(v) > 400 or any(ch.isspace() for ch in v.strip()):
                raise ValueError(f'{KEYS[k]}: paste the key as one line')
            if v.strip():
                saved[k] = v.strip()
            else:
                saved.pop(k, None)
        tmp = keys_file().with_suffix('.tmp')
        tmp.write_text(json.dumps(saved))
        os.chmod(tmp, 0o600)
        tmp.replace(keys_file())
        apply_keys()
    return keys_status()


def keys_status():
    saved = saved_keys()
    return {'keys': [{'id': k, 'label': label, 'set': bool(os.environ.get(k)),
                      'from': 'settings' if saved.get(k) else ('install' if INSTALLED.get(k) else '')} for k, label in KEYS.items()],
            'google': bool(socialfeed.google_link()[0])}


# ----- what socialfeed.py asks its host for -----
def lab():
    import providers
    return providers.load()


def receipt(provider, key, data):
    import re
    name = re.sub('[^a-zA-Z0-9._-]', '_', key)[:100]
    (DATA / 'receipts').mkdir(exist_ok=True)
    (DATA / 'receipts' / f'{provider}-{name}.json').write_text(json.dumps(data, ensure_ascii=False, indent=2))


def wizard_social():
    """The invite-only network is in the feed once the owner has linked this app's agent key (social_network.py)."""
    try:
        return network.connected(sys.modules[__name__])
    except Exception:  # noqa: BLE001 - an unreadable key file or state never stops the feed
        return False


def init():
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / 'receipts').mkdir(exist_ok=True)
    socialfeed.init(DATA)
    apply_keys()


def fetch_soon(network_id=None):
    """Check now, in the background (Check now, or right after the owner's key linked this app)."""
    me = sys.modules[__name__]
    portal = wizard_social()
    if portal:
        socialfeed.wizard_social_follows(DATA, me)
    socialfeed.checking(DATA, network_id, portal)  # shows as busy from this answer on, not only once the thread runs
    threading.Thread(target=socialfeed.fetch_now, args=(DATA, me, network_id, portal), name='social-fetch', daemon=True).start()


def imported(out):
    """A new import marks its network due (socialfeed.add_accounts); wake the feed loop so its posts show in seconds.
    The loop does the fetch, never a second thread beside it, so a paid provider is never asked twice."""
    if out.get('added'):
        WAKE.set()
    return out


def feed_loop():
    """Fetches each followed network when it is due (every 2 h by default). Its own thread: an Apify run takes minutes."""
    while not STOP.is_set():
        apply_keys()  # keys saved by the page, or moved in from Signal by move_from_signal.py
        try:
            portal = network.connected(sys.modules[__name__], check=True)
        except Exception:  # noqa: BLE001
            portal = False
        if portal:
            socialfeed.wizard_social_follows(DATA, sys.modules[__name__])
        socialfeed.tick(DATA, sys.modules[__name__], portal)
        WAKE.wait(30)
        WAKE.clear()


def last_view():
    """The network the switcher showed last, kept on the box so it is remembered on every device and in a
    sandboxed app window (which may refuse browser storage)."""
    with socialfeed.db(DATA) as c:
        v = socialfeed.get(c, 'view', 'all')
    return v if v == 'all' or v in socialfeed.NETWORKS else 'all'


def remember_view(shown):
    if shown != 'all' and shown not in socialfeed.NETWORKS:
        raise ValueError('Unknown network')
    with socialfeed.db(DATA) as c:
        socialfeed.put(c, 'view', shown)
    return shown


# ----- MCP: the owner's agent reads and sets the feed rules -----
MCP_TOOLS = [
    {'name': 'social_rules_get', 'description': "The owner's plain-language rules for their Social feed: one text for All and one per network "
                                                '(youtube, instagram, tiktok, x, reddit, bluesky, mastodon, wizard-social).',
     'inputSchema': {'type': 'object', 'properties': {}}},
    {'name': 'social_rules_set', 'description': 'Set the Social feed rules for one network, or "all" for every network, when the owner asks '
                                                '(for example "show me less crypto on X"). Replaces that network\'s rules text; send the whole new text. '
                                                'Jev then re-ranks the feed against it and posts the rules leave out are listed under Filtered out.',
     'inputSchema': {'type': 'object', 'properties': {'network': {'type': 'string', 'enum': ['all', *socialfeed.ORDER]},
                                                      'rules': {'type': 'string', 'maxLength': socialfeed.MAX_RULES}},
                     'required': ['network', 'rules']}},
]


CONNECT_TOOLS = [
    {'name': 'social_connect_status', 'description': "Each network's state in Social (youtube, instagram, tiktok, x, reddit, bluesky, mastodon): "
                                                     'connected with how many accounts, or the owner\'s own handle the box already knows and where it came '
                                                     'from (their Messenger account or an earlier import), and the path an import takes. Call this first '
                                                     'when the owner asks to connect their socials.',
     'inputSchema': {'type': 'object', 'properties': {}}},
    {'name': 'social_import_following', 'description': 'Import who the owner follows on one network by its best path: YouTube through the '
                                                       'Google app, X through SocialData by username when a SocialData key is set, Bluesky and Mastodon from '
                                                       'the public API. Leave username out when social_connect_status found it. Instagram, TikTok, '
                                                       'Reddit and X without a SocialData key (path: signin) show '
                                                       'a following list only to the signed-in owner: the first call answers needs: signin with '
                                                       'handoff_url (the Browser app\'s signed-in browser); send it to the owner once, and after '
                                                       'they tap Done call this again: Social reads that page once itself (read-only, never '
                                                       'like, follow or post). Without a Browser app, read the page yourself and pass the handles '
                                                       'or subreddit names as accounts. A second import adds no duplicates. An answer with needs: '
                                                       'allow/signin/username/key says what is missing.',
     'inputSchema': {'type': 'object', 'properties': {'network': {'type': 'string', 'enum': list(connect.NETWORKS)},
                                                      'username': {'type': 'string', 'maxLength': 120},
                                                      'accounts': {'type': 'array', 'items': {'type': 'string', 'maxLength': 120}, 'maxItems': 2000}},
                     'required': ['network']}},
    {'name': 'social_signin_link', 'description': "Where the owner signs in to Instagram, TikTok, Reddit or X (X only without a SocialData key; Social then "
                                                  "also reads X posts there, read-only) so their following list can be read once: "
                                                  "the Browser app's handoff link (handoff_url) when this Wizard has one, plus the page read afterwards. "
                                                  'Send the owner at most one link per network; after their Done, social_import_following '
                                                  'with that network imports it.',
     'inputSchema': {'type': 'object', 'properties': {'network': {'type': 'string', 'enum': sorted(connect.SIGNIN)}}, 'required': ['network']}},
]


POST_TOOLS = [
    {'name': 'social_post_get', 'description': 'One X post from its link (x.com or twitter.com /<user>/status/<id>), read the way Social shows it'
                                               ': text, author, photos and video, the quoted post and counts. Free (X\'s public embed). '
                                               'found: false with a plain message when the post is deleted or private. replies: true also '
                                               'returns one page of its top-level replies from SocialData (paid per reply, needs the owner\'s '
                                               'key): ask for them only when the owner wants the replies; next_cursor pages on.',
     'inputSchema': {'type': 'object', 'properties': {'url': {'type': 'string', 'maxLength': 400},
                                                      'replies': {'type': 'boolean'},
                                                      'cursor': {'type': 'string', 'maxLength': 400}},
                     'required': ['url']}},
]


def tools():
    return MCP_TOOLS + CONNECT_TOOLS + POST_TOOLS


def post_get(url, with_replies=False, cursor=None):
    """One X post opened from its link (wizard-social#39), and on request one page of its replies."""
    if not isinstance(url, str):
        raise ValueError('Send url')
    out = xpost.get(DATA, url, receipt=receipt)
    if with_replies and out['found']:
        page = xpost.replies(DATA, url, cursor, receipt=receipt)
        out['replies'] = dict(out['replies'], items=page['replies'], next_cursor=page['next_cursor'])
    return out


def connect_import(net, username=None, accounts=None):
    return imported(connect.import_following(DATA, net, username=username, accounts=accounts, receipt=receipt))


def mcp_call(name, args):
    if name in {t['name'] for t in CONNECT_TOOLS}:
        if name == 'social_connect_status':
            return connect.status(DATA)
        if not isinstance(args.get('network'), str):
            raise ValueError('Send network')
        if name == 'social_signin_link':
            return connect.signin_link(DATA, args['network'])
        return connect_import(args['network'], args.get('username'), args.get('accounts'))
    if name == 'social_post_get':
        return post_get(args.get('url'), args.get('replies') is True, args.get('cursor') or None)
    if name == 'social_rules_get':
        return socialfeed.rules_get(DATA)
    if name == 'social_rules_set':
        if not isinstance(args.get('network'), str) or not isinstance(args.get('rules'), str):
            raise ValueError('Send network and rules')
        out = socialfeed.rules_set(DATA, args['network'], args['rules'])
        socialfeed.rank_soon(DATA, sys.modules[__name__])
        return dict(out, changed=args['network'], note='Saved. Social re-ranks the feed against the new rules now.')
    raise KeyError(name)


def mcp(msg):
    if not isinstance(msg, dict) or 'id' not in msg:
        return None
    m, i, params = msg.get('method'), msg.get('id'), msg.get('params') or {}
    if m == 'initialize':
        return {'jsonrpc': '2.0', 'id': i, 'result': {'protocolVersion': '2025-06-18', 'capabilities': {'tools': {}},
                                                      'serverInfo': {'name': 'wizard-social', 'version': VERSION}}}
    if m == 'ping':
        return {'jsonrpc': '2.0', 'id': i, 'result': {}}
    if m == 'tools/list':
        return {'jsonrpc': '2.0', 'id': i, 'result': {'tools': tools()}}
    if m == 'tools/call':
        try:
            value = mcp_call(params.get('name'), params.get('arguments') or {})
        except KeyError:
            return {'jsonrpc': '2.0', 'id': i, 'error': {'code': -32602, 'message': 'Unknown tool.'}}
        except ValueError as e:
            return {'jsonrpc': '2.0', 'id': i, 'result': {'content': [{'type': 'text', 'text': str(e)}], 'isError': True}}
        return {'jsonrpc': '2.0', 'id': i, 'result': {'content': [{'type': 'text', 'text': json.dumps(value, ensure_ascii=False)}],
                                                      'structuredContent': value, 'isError': False}}
    return {'jsonrpc': '2.0', 'id': i, 'error': {'code': -32601, 'message': 'Unknown method.'}}


def switches():
    """wizard.app-switches/1: the feed (wizard-social#7) and the Connect screen (wizard-social#11) are on for everyone."""
    return {'contract': 'wizard.app-switches/1', 'app': 'wizard-social', 'switches': []}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, data, ctype='application/json', headers=None):
        raw = json.dumps(data).encode() if ctype == 'application/json' else data
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Robots-Tag', 'noindex, nofollow')
        self.send_header('Referrer-Policy', 'strict-origin-when-cross-origin')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' https: data: blob:; "
                         "media-src 'self' https:; frame-src 'self' https://www.youtube-nocookie.com https://www.youtube.com https://www.tiktok.com; "
                         "connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def route(self):
        p = urlsplit(self.path)
        path = p.path
        if BASE and path == BASE:
            return '', p.query
        if BASE and path.startswith(BASE + '/'):
            path = path[len(BASE):]
        return path, p.query

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path, q = self.route()
        if path == '':
            return self.send(308, b'', 'text/plain', {'Location': BASE + '/'})
        if path == '/handoff' or path.startswith('/handoff/'):  # the Browser app's sign-in viewer (wizard-social#17)
            return self.handoff(path, q)
        if path == '/healthz':
            return self.send(200, {'ok': True, 'app': 'wizard-social', 'version': VERSION})
        if path == '/api/switches':
            return self.send(200, switches())
        if path == '/api/settings':
            return self.send(200, keys_status())
        if path == '/api/connect':
            return self.send(200, dict(connect.status(DATA), shell=shell_origin()))
        if path in ('/api/post', '/api/post/replies'):  # one X post opened from its link (wizard-social#39)
            query = parse_qs(q)
            url, cursor = (query.get('url') or [''])[0], (query.get('cursor') or [''])[0] or None
            try:
                if path == '/api/post':
                    return self.send(200, post_get(url))
                return self.send(200, xpost.replies(DATA, url, cursor, receipt=receipt))
            except ValueError as e:
                return self.send(400, {'error': str(e)[:180]})
        if path == '/api/network':  # ?check=1: ask the relay now (the Network screen, after signing in there)
            me = sys.modules[__name__]
            if parse_qs(q).get('check') != ['1']:
                return self.send(200, network.status(me))
            st = network.refresh(me)
            if st['linked']:
                fetch_soon('wizard-social')
            return self.send(200, st)
        if path == '/network' or path.startswith('/network/'):
            return self.portal('GET', path[len('/network'):])
        if path.startswith('/api/social-feed'):
            query = parse_qs(q)

            def one(k, d=''):
                return (query.get(k) or [d])[0]
            try:
                if path == '/api/social-feed':
                    shown = one('network') or last_view()
                    return self.send(200, dict(socialfeed.feed(DATA, shown, wizard_social()), on=True,
                                               rules_all=socialfeed.rules_get(DATA)['rules']))
                if path == '/api/social-feed/accounts':
                    return self.send(200, {'network': one('network'), 'accounts': socialfeed.accounts(DATA, one('network'))})
            except ValueError as e:
                return self.send(400, {'error': str(e)})
            return self.send(404, {'error': 'Not found'})
        name = 'index.html' if path == '/' else path.lstrip('/')
        if name not in STATIC:
            return self.send(404, {'error': 'Not found'})
        file = ROOT / 'static' / name
        if not file.exists():
            return self.send(404, {'error': 'Not found'})
        return self.send(200, file.read_bytes(), mimetypes.guess_type(str(file))[0] or 'application/octet-stream')

    def do_PUT(self):
        path = self.route()[0]
        if path.startswith('/network/'):
            return self.portal('PUT', path[len('/network'):])
        return self.send(405, {'error': 'Method not allowed'})

    def handoff(self, path, q):
        return portal_host.handoff(socialfeed.app_link(connect.BROWSER_APP)[0], self, self.command, path, q)

    def portal(self, method, sub):
        """The portal's own screens inside the app (portal_host.py). Every call that changes or reads owner data is
        signed by the owner's key (NIP-98) and checked by the network itself, so a page of another origin gets nowhere."""
        me = sys.modules[__name__]
        try:
            if sub == '/relay':
                return portal_host.relay_socket(me, self)
            raw = b''
            if method != 'GET':
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 <= length <= 24000:
                    raise ValueError('Request too large')
                raw = self.rfile.read(length)
            if sub.startswith('/network-api/'):
                code, out = portal_host.forward(me, method, sub[len('/network-api'):], dict(self.headers), raw)
                return self.send(code, out)
            if sub == '/api/config' and method == 'GET':
                return self.send(200, portal_host.config(me))
            if sub == '/api/preferences':
                pk = portal_host.member_of_request(me, self, sub, raw)
                return self.send(200, portal_host.preferences(me, pk, json.loads(raw) if method == 'PUT' else None))
            if sub.startswith('/api/'):
                return self.send(404, {'error': 'Not available in the app'})  # link previews: the client shows plain links
            name = sub.lstrip('/')
            if method != 'GET' or name not in portal_host.STATIC:
                return self.send(404, {'error': 'Not found'})
            if sub == '':
                return self.send(308, b'', 'text/plain', {'Location': BASE + '/network/'})
            file = ROOT.parent / portal_host.STATIC[name]
            if not file.exists():
                return self.send(404, {'error': 'Not found'})
            return self.send(200, file.read_bytes(), mimetypes.guess_type(str(file))[0] or 'application/octet-stream')
        except PermissionError as e:
            return self.send(401, {'error': str(e)})
        except ValueError as e:
            return self.send(400, {'error': str(e)[:180]})

    def do_POST(self):
        origin, host = self.headers.get('Origin'), self.headers.get('Host', '')
        path = self.route()[0]
        if path.startswith('/network/'):
            return self.portal('POST', path[len('/network'):])
        if path == '/mcp':
            # The owner's agent through the Wizard gateway: any Host, but never a browser page of another origin.
            if (origin and origin.lower() not in trusted_origins()) or self.headers.get('Sec-Fetch-Site') == 'cross-site':
                return self.send(403, {'error': 'Origin not allowed'})
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 65536:
                    raise ValueError
                out = mcp(json.loads(self.rfile.read(length)))
            except ValueError:
                return self.send(400, {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error.'}})
            return self.send(202, b'', 'text/plain') if out is None else self.send(200, out)
        if host.lower() not in trusted_hosts() or (origin and origin.lower() not in trusted_origins()) or \
                self.headers.get('Sec-Fetch-Site') == 'cross-site':
            return self.send(403, {'error': 'Origin not allowed'})
        if path == '/handoff' or path.startswith('/handoff/'):  # Done and the phone controls of the sign-in viewer
            return self.handoff(path, self.route()[1])
        if path == '/api/social-feed/upload':
            return self.upload()
        if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
            return self.send(415, {'error': 'JSON required'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 16384:
                raise ValueError('Invalid request size')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError('JSON object required')
            if path == '/api/switches':
                if self.headers.get('X-Wizard-Switch') != '1':
                    return self.send(403, {'error': 'X-Wizard-Switch: 1 required'})
                return self.send(404, {'error': 'Unknown switch'})
            if path == '/api/settings':
                return self.send(200, save_keys(data.get('keys')))
            if path == '/api/network':
                if set(data) - {'portal'}:
                    raise ValueError('Unknown field')
                return self.send(200, network.configure(sys.modules[__name__], data.get('portal', '')))
            if path == '/api/network/check':
                st = network.refresh(sys.modules[__name__])
                if st['linked']:
                    fetch_soon('wizard-social')
                return self.send(200, st)
            me, net = sys.modules[__name__], data.get('network', '')
            if path in ('/api/connect/import', '/api/connect/signin', '/api/connect/finish'):
                if set(data) - {'network', 'username', 'accounts'}:
                    raise ValueError('Unknown field')
                if path == '/api/connect/signin':
                    return self.send(200, connect.signin_link(DATA, net))
                if path == '/api/connect/finish':  # the sign-in sheet asks until the owner's Done, then it imports
                    if net not in connect.SIGNIN:
                        raise ValueError('Unknown network')
                    out = connect.signin_finish(DATA, net) or {'network': net, 'waiting': False, 'gone': True}
                    return self.send(200, imported(out))
                return self.send(200, connect_import(net, data.get('username'), data.get('accounts')))
            if path == '/api/social-feed/view':
                return self.send(200, {'network': remember_view(net)})
            if path == '/api/social-feed/import':
                if set(data) - {'network', 'text', 'handle', 'google'}:
                    raise ValueError('Unknown field')
                return self.send(200, imported(socialfeed.import_follows(DATA, net, text=data.get('text'), handle=data.get('handle'),
                                                                         google=data.get('google') is True)))
            if path == '/api/social-feed/account':
                return self.send(200, socialfeed.set_account(DATA, net, data.get('account'), data.get('enabled')))
            if path == '/api/social-feed/interval':
                return self.send(200, socialfeed.set_interval(DATA, net, data.get('interval_seconds')))
            if path == '/api/social-feed/rules':
                out = socialfeed.rules_set(DATA, net, data.get('rules'))
                socialfeed.rank_soon(DATA, me)
                return self.send(200, out)
            if path == '/api/social-feed/fetch':
                fetch_soon(net or None)
                return self.send(202, {'ok': True})
            return self.send(404, {'error': 'Not found'})
        except (ValueError, TypeError) as e:
            return self.send(400, {'error': str(e)[:180]})
        except Exception:  # noqa: BLE001 - never a stack trace to the page
            return self.send(500, {'error': 'Could not save. Please retry.'})

    def upload(self):
        """A platform's data download (zip, or the following file inside it). Raw bytes, larger than JSON writes."""
        query = parse_qs(urlsplit(self.path).query)
        net, name = (query.get('network') or [''])[0], (query.get('name') or [''])[0][:200]
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= UPLOAD_MAX:
                raise ValueError(f'Upload a file up to {UPLOAD_MAX // 1_000_000} MB (in Instagram and TikTok, ask for followers and following only)')
            tmp = DATA / f'social-upload-{uuid.uuid4().hex[:8]}.tmp'
            try:
                with open(tmp, 'wb') as f:
                    left = length
                    while left > 0:
                        chunk = self.rfile.read(min(left, 1 << 20))
                        if not chunk:
                            raise ValueError('The upload stopped before the end. Please retry.')
                        f.write(chunk)
                        left -= len(chunk)
                return self.send(200, imported(socialfeed.import_follows(DATA, net, upload=tmp, filename=name)))
            finally:
                tmp.unlink(missing_ok=True)
        except ValueError as e:
            return self.send(400, {'error': str(e)[:300]})
        except Exception:  # noqa: BLE001
            return self.send(500, {'error': 'Could not read that file. Please retry.'})


UPLOAD_MAX = 150_000_000

if __name__ == '__main__':
    import fcntl
    DATA.mkdir(parents=True, exist_ok=True)
    runtime_lock = open(DATA / 'runtime.lock', 'a')
    fcntl.flock(runtime_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    init()
    threading.Thread(target=feed_loop, name='social-feed', daemon=True).start()
    ThreadingHTTPServer((BIND, PORT), Handler).serve_forever()
