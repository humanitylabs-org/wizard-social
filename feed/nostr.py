"""Minimal Nostr signing for Signal's own agent key (humanitylabs-org/wizard-os#1089, build step 3).

Pure Python (no dependencies): BIP-340 Schnorr signatures over secp256k1, NIP-01 event ids, NIP-19 npub and
NIP-98 HTTP authorization. Only used to sign channel definitions and finds that Signal publishes on Wizard Social
for its owner, and the HTTP requests that carry them. The key never leaves the box.
"""
import hashlib
import json
import os
import secrets
import time
import uuid
from pathlib import Path

P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
     0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _jdouble(p):
    x, y, z = p
    if not y:
        return (0, 0, 0)
    ysq = y * y % P
    s = 4 * x * ysq % P
    m = 3 * x * x % P
    nx = (m * m - 2 * s) % P
    return (nx, (m * (s - nx) - 8 * ysq * ysq) % P, 2 * y * z % P)


def _jadd(p, q):
    if not p[2]:
        return q
    if not q[2]:
        return p
    z1s, z2s = p[2] * p[2] % P, q[2] * q[2] % P
    u1, u2 = p[0] * z2s % P, q[0] * z1s % P
    s1, s2 = p[1] * z2s * q[2] % P, q[1] * z1s * p[2] % P
    if u1 == u2:
        return _jdouble(p) if s1 == s2 else (0, 0, 0)
    h, r = u2 - u1, s2 - s1
    h2 = h * h % P
    h3 = h * h2 % P
    u1h2 = u1 * h2 % P
    nx = (r * r - h3 - 2 * u1h2) % P
    return (nx, (r * (u1h2 - nx) - s1 * h3) % P, h * p[2] * q[2] % P)


def _affine(p):
    if not p[2]:
        return None
    zi = pow(p[2], P - 2, P)
    zi2 = zi * zi % P
    return (p[0] * zi2 % P, p[1] * zi2 * zi % P)


def _mul(point, n):
    """Scalar multiplication in Jacobian coordinates (one inversion at the end)."""
    out, add = (0, 0, 0), (point[0], point[1], 1)
    while n:
        if n & 1:
            out = _jadd(out, add)
        add = _jdouble(add)
        n >>= 1
    return _affine(out)


def _add(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return _affine(_jadd((a[0], a[1], 1), (b[0], b[1], 1)))


def _tagged(tag, data):
    t = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(t + t + data).digest()


def _lift_x(x):
    if x >= P:
        return None
    y_sq = (pow(x, 3, P) + 7) % P
    y = pow(y_sq, (P + 1) // 4, P)
    if pow(y, 2, P) != y_sq:
        return None
    return x, y if y % 2 == 0 else P - y


_PUB = {}


def public_key(secret_hex):
    if secret_hex in _PUB:
        return _PUB[secret_hex]
    d = int(secret_hex, 16)
    if not 0 < d < N:
        raise ValueError('invalid secret key')
    _PUB[secret_hex] = _mul(G, d)[0].to_bytes(32, 'big').hex()
    return _PUB[secret_hex]


def sign(msg32, secret_hex, aux=None):
    d0 = int(secret_hex, 16)
    point = _mul(G, d0)
    d = d0 if point[1] % 2 == 0 else N - d0
    aux = aux if aux is not None else secrets.token_bytes(32)
    t = (d ^ int.from_bytes(_tagged('BIP0340/aux', aux), 'big')).to_bytes(32, 'big')
    px = point[0].to_bytes(32, 'big')
    k0 = int.from_bytes(_tagged('BIP0340/nonce', t + px + msg32), 'big') % N
    if k0 == 0:
        raise ValueError('bad nonce')
    r = _mul(G, k0)
    k = k0 if r[1] % 2 == 0 else N - k0
    rx = r[0].to_bytes(32, 'big')
    e = int.from_bytes(_tagged('BIP0340/challenge', rx + px + msg32), 'big') % N
    return (rx + ((k + e * d) % N).to_bytes(32, 'big')).hex()


def verify(msg32, pubkey_hex, sig_hex):
    try:
        point = _lift_x(int(pubkey_hex, 16))
        sig = bytes.fromhex(sig_hex)
    except ValueError:
        return False
    if point is None or len(sig) != 64:
        return False
    r, s = int.from_bytes(sig[:32], 'big'), int.from_bytes(sig[32:], 'big')
    if r >= P or s >= N:
        return False
    e = int.from_bytes(_tagged('BIP0340/challenge', sig[:32] + bytes.fromhex(pubkey_hex) + msg32), 'big') % N
    rr = _add(_mul(G, s), _mul(point, N - e))
    return rr is not None and rr[1] % 2 == 0 and rr[0] == r


def event_id(e):
    raw = json.dumps([0, e['pubkey'], e['created_at'], e['kind'], e['tags'], e['content']],
                     separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def make_event(secret_hex, kind, tags, content='', created_at=None):
    e = {'pubkey': public_key(secret_hex), 'created_at': int(created_at or time.time()), 'kind': kind,
         'tags': tags, 'content': content}
    e['id'] = event_id(e)
    e['sig'] = sign(bytes.fromhex(e['id']), secret_hex)
    return e


def valid_event(e):
    try:
        return (isinstance(e, dict) and event_id(e) == e['id']
                and verify(bytes.fromhex(e['id']), e['pubkey'], e['sig']))
    except (KeyError, TypeError, ValueError):
        return False


# ----- NIP-19 npub (display only) -----
_CHARSET = 'qpzry9x8gf2tvdw0s3jn54khce6mua7l'


def _polymod(values):
    gen = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3]
    chk = 1
    for v in values:
        top = chk >> 25
        chk = (chk & 0x1ffffff) << 5 ^ v
        for i in range(5):
            chk ^= gen[i] if (top >> i) & 1 else 0
    return chk


def npub(pubkey_hex):
    data, acc, bits = [], 0, 0
    for b in bytes.fromhex(pubkey_hex):
        acc = (acc << 8) | b
        bits += 8
        while bits >= 5:
            bits -= 5
            data.append((acc >> bits) & 31)
    if bits:
        data.append((acc << (5 - bits)) & 31)
    hrp = 'npub'
    expanded = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    poly = _polymod(expanded + data + [0] * 6) ^ 1
    return hrp + '1' + ''.join(_CHARSET[d] for d in data + [(poly >> 5 * (5 - i)) & 31 for i in range(6)])


# ----- NIP-98 HTTP authorization -----
def http_auth(secret_hex, url, method, body=''):
    tags = [['u', url], ['method', method], ['nonce', str(uuid.uuid4())]]
    if body:
        tags.append(['payload', hashlib.sha256(body.encode()).hexdigest()])
    import base64
    return 'Nostr ' + base64.b64encode(json.dumps(make_event(secret_hex, 27235, tags)).encode()).decode()


def load_or_create_key(path):
    """Signal's own agent key: created once on this box, readable only by its user."""
    path = Path(path)
    try:
        value = path.read_text().strip()
        public_key(value)
        return value
    except (OSError, ValueError):
        pass
    while True:
        value = secrets.token_bytes(32).hex()
        if 0 < int(value, 16) < N:
            break
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(value)
    return value
