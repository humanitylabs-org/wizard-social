"""The Browser app's sign-in viewer served under this app's own address (humanitylabs-org/wizard-social#17).

This module used to also host the invite-only Wizard Social network's screens inside the app; that network was
taken out of Social (wizard-social#47), so only the sign-in viewer pass-through is left.
"""
import re
import socket
import threading
from urllib.parse import urlsplit


def pipe(a, b):
    """Copy one socket into the other until either side closes, then close both."""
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


def both_ways(up, client):
    """A websocket after its upgrade: both directions until either side closes."""
    up.settimeout(None)
    client.settimeout(None)
    t = threading.Thread(target=pipe, args=(up, client), daemon=True)
    t.start()
    pipe(client, up)
    t.join(5)
    up.close()


# ----- the Browser app's sign-in viewer under this app's own address (wizard-social#17) -----
HANDOFF_PATH = re.compile(r'^/handoff(?:/[A-Za-z0-9._/-]*)?$')
HANDOFF_HEADERS = ('content-type', 'content-length', 'accept', 'accept-language', 'upgrade', 'sec-websocket-key',
                   'sec-websocket-version', 'sec-websocket-protocol', 'sec-websocket-extensions', 'if-none-match',
                   'if-modified-since', 'user-agent')


def handoff(end, handler, method, path, query):
    """Pass the owner's sign-in viewer (`/handoff/…`: its page, assets, websocket, Done and phone controls) through to the
    Browser app at `end` (its App Manager provider endpoint on the app network). The owner reaches it through this
    app's own route, which every owner gateway already serves; a gateway that lets only its allowlist of /browser/ paths
    through answered the Browser app's own link with "Box-only API". Only `/handoff` paths, never the Browser app's
    MCP, DevTools or consumer API; the viewer's one-time token cookie still decides every request."""
    if not end:
        return handler.send(404, {'error': 'No Browser app on this Wizard'})
    if not HANDOFF_PATH.match(path) or '..' in path or '//' in path:
        return handler.send(404, {'error': 'Not found'})
    if query and not re.fullmatch(r'[A-Za-z0-9._~=&%+-]{0,512}', query):
        return handler.send(400, {'error': 'Bad query'})
    length = int(handler.headers.get('Content-Length') or 0)
    if not 0 <= length <= 65536 or handler.headers.get('Transfer-Encoding'):
        return handler.send(413, {'error': 'Request too large'})
    body = handler.rfile.read(length) if length else b''
    u = urlsplit(end)
    upgrade = handler.headers.get('Upgrade', '').lower() == 'websocket'
    cookie = '; '.join(p.strip() for p in handler.headers.get('Cookie', '').split(';') if p.strip().startswith('browser_handoff='))
    lines = [f'{method} {path}{"?" + query if query else ""} HTTP/1.1', f'Host: {u.netloc}']
    lines += [f'{k}: {v}' for k, v in handler.headers.items() if k.lower() in HANDOFF_HEADERS and '\r' not in v and '\n' not in v]
    lines += ([f'Cookie: {cookie}'] if cookie else []) + ['Connection: ' + ('Upgrade' if upgrade else 'close')]
    try:
        up = socket.create_connection((u.hostname, u.port or 80), timeout=20)
        up.sendall(('\r\n'.join(lines) + '\r\n\r\n').encode('latin-1') + body)
    except OSError:
        return handler.send(502, {'error': 'The Browser app is not reachable right now. Try again in a minute.'})
    handler.close_connection = True
    if not upgrade:  # the answer goes back as it came, then both close
        up.settimeout(60)
        pipe(up, handler.connection)
        return up.close()
    both_ways(up, handler.connection)
