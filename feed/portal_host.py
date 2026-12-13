"""The Wizard Social portal's own screens inside the app (humanitylabs-org/wizard-social#7, ask 2).

The portal client (src/app.js, built for the app as web/vendor/wizard-social-network.js) is served under
`<app>/network/`: your people, invites, your posts and your identity, without leaving the app. Your key stays in your
browser, encrypted, exactly as in a personal portal; this server never sees it. What a personal portal does for its
client, this module does for the app:

 * `api/config` names the network, plus `proxy` / `socket`: the client reaches the network through this app (HTTP
   calls and the relay socket are passed on unchanged, still signed by your key for the network's own address), so it
   also works inside a sandboxed app window, where the browser sends no usable Origin.
 * `api/preferences`: your saved posts, for a signed request (NIP-98) from a current member of the network.
 * `wizardAgent`: this app's own key; once you are signed in, the client links it (kind 10090), so the feed's
   Wizard Social network needs no separate step.
"""
import base64
import hashlib
import json
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

try:
    import requests
except ImportError:  # the stock Python image of an installed Wizard
    import httplite as requests

import nostr
import social_network

# The network calls the portal client makes (src/app.js isNetworkPath), minus portal registration: through this
# proxy the network sees no browser origin, so there is nothing to register.
NETWORK_PATHS = {'/api/me', '/api/members', '/api/invites', '/api/join', '/api/export'}
STATIC = {'': 'feed/static/network.html', 'index.html': 'feed/static/network.html', 'app.js': 'web/vendor/wizard-social-network.js',
          'style.css': 'src/style.css', 'icon.svg': 'src/icon.svg', 'icon-192.png': 'src/icon-192.png', 'icon-512.png': 'src/icon-512.png'}
PREFS_FILE = 'portal-preferences.json'
USED = {}
USED_LOCK = threading.Lock()
PREFS_LOCK = threading.Lock()


def config(s):
    net = social_network.api(s)
    return {'name': 'Wizard Social', 'mode': 'private', 'networkApi': net, 'relay': net.replace('http', 'ws', 1) + '/relay',
            'embedOrigin': '', 'version': s.VERSION, 'protocol': 1, 'inviteOnly': True, 'host': 'wizard-app',
            'proxy': '/network-api', 'socket': '/relay', 'wizardAgent': social_network.agent_pubkey(s)}


def _event(header):
    if not isinstance(header, str) or not header.startswith('Nostr ') or len(header) > 12000:
        raise PermissionError('Invalid authorization')
    try:
        e = json.loads(base64.b64decode(header[6:]))
    except ValueError:
        raise PermissionError('Invalid authorization') from None
    if not isinstance(e, dict) or not nostr.valid_event(e):
        raise PermissionError('Invalid authorization')
    return e


def member_of_request(s, handler, path, raw):
    """The pubkey of a signed (NIP-98) request for this app's `path`, confirmed a current member by the network."""
    e = _event(handler.headers.get('Authorization'))
    tags = {}
    for t in e.get('tags', []):
        if isinstance(t, list) and len(t) > 1:
            tags.setdefault(t[0], []).append(t[1])
    u = urlsplit((tags.get('u') or [''])[0])
    if e.get('kind') != 27235 or e.get('content') != '' or abs(e.get('created_at', 0) - time.time()) > 60:
        raise PermissionError('Invalid authorization')
    if len(tags.get('u', [])) != 1 or u.netloc.lower() not in s.trusted_hosts() or not u.path.endswith('/network' + path):
        raise PermissionError('Authorization target mismatch')
    if tags.get('method') != [handler.command] or (raw and tags.get('payload') != [hashlib.sha256(raw).hexdigest()]):
        raise PermissionError('Authorization target mismatch')
    with USED_LOCK:
        now = time.time()
        for k in [k for k, t in USED.items() if t < now]:
            del USED[k]
        if e['id'] in USED:
            raise PermissionError('Authorization already used')
        USED[e['id']] = now + 125
    proof = handler.headers.get('X-Network-Authorization', '')
    try:
        r = requests.get(social_network.api(s) + '/api/me', headers={'Authorization': proof}, timeout=15, allow_redirects=False)
        member = (r.json() or {}).get('member') if r.status_code == 200 else None
    except (requests.RequestException, ValueError):
        raise PermissionError('Network membership not confirmed') from None
    if not isinstance(member, dict) or member.get('pubkey') != e['pubkey']:
        raise PermissionError('Network membership not confirmed')
    return e['pubkey']


def preferences(s, pubkey, body=None):
    with PREFS_LOCK:
        path = s.DATA / PREFS_FILE
        try:
            allp = json.loads(path.read_text())
        except (OSError, ValueError):
            allp = {}
        if body is None:
            return allp.get(pubkey) or {'saved': []}
        saved = body.get('saved') if isinstance(body, dict) else None
        if not isinstance(saved, list) or len(saved) > 1000 or any(not isinstance(x, str) or not social_network.HEX.match(x) for x in saved):
            raise ValueError('Invalid saved list')
        allp[pubkey] = {'saved': list(dict.fromkeys(saved))}
        path.write_text(json.dumps(allp))
        return allp[pubkey]


def forward(s, method, path, headers, raw):
    """One network call, passed on as signed by the browser (its NIP-98 `u` names the network's own address)."""
    if path not in NETWORK_PATHS:
        return 404, {'error': 'Not found'}
    keep = {k: v for k, v in headers.items() if k.lower() in ('authorization', 'content-type')}
    try:
        r = requests.request(method, social_network.api(s) + path, data=raw or None, headers=keep, timeout=20, allow_redirects=False)
        return r.status_code, r.json()
    except (requests.RequestException, ValueError):
        return 502, {'error': 'Wizard Social did not answer. Please retry.'}


def relay_socket(s, handler):
    """Pass the relay websocket through to the network: the browser's own NIP-42 AUTH (signed for the network's relay
    address) goes through untouched; this app adds nothing and reads nothing."""
    key = handler.headers.get('Sec-WebSocket-Key', '')
    if handler.headers.get('Upgrade', '').lower() != 'websocket' or not key or len(key) > 60:
        return handler.send(400, {'error': 'WebSocket required'})
    u = urlsplit(social_network.api(s))
    port = u.port or (443 if u.scheme == 'https' else 80)
    try:
        up = socket.create_connection((u.hostname, port), timeout=20)
        if u.scheme == 'https':
            up = ssl.create_default_context().wrap_socket(up, server_hostname=u.hostname)
        up.sendall((f'GET /relay HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                    f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        head = b''
        while b'\r\n\r\n' not in head:
            chunk = up.recv(4096)
            if not chunk or len(head) > 16384:
                raise OSError('relay closed')
            head += chunk
    except OSError:
        return handler.send(502, {'error': 'Wizard Social did not answer. Please retry.'})
    head, rest = head.split(b'\r\n\r\n', 1)
    if not head.startswith(b'HTTP/1.1 101'):
        up.close()
        return handler.send(502, {'error': 'Wizard Social refused the connection.'})
    accept = base64.b64encode(hashlib.sha1((key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()).decode()
    client = handler.connection
    client.sendall(f'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n'.encode())
    if rest:
        client.sendall(rest)
    handler.close_connection = True
    up.settimeout(None)
    client.settimeout(None)

    def pipe(a, b):
        try:
            while True:
                data = a.recv(65536)
                if not data:
                    break
                b.sendall(data)
        except OSError:
            pass
        finally:
            for x in (a, b):
                try:
                    x.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
    t = threading.Thread(target=pipe, args=(up, client), daemon=True)
    t.start()
    pipe(client, up)
    t.join(5)
    up.close()
