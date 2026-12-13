"""The invite-only Wizard Social network as one network in the feed (humanitylabs-org/wizard-social#7, ask 2).

This app reads the network with its own agent key (kept in the data folder, never sent anywhere). The owner's own key
stays where it is (their personal portal: Wizard Social never holds an owner's secret), and it signs one agent link
(kind 10090, docs/CHANNELS.md) naming this key. An owner who had linked Wizard Signal needs no new link:
move_from_signal.py brings that linked key and the portal address along. Anyone else enters their portal address in
Network once and confirms the link there. The relay lets a linked agent read members and query events over
NIP-98-signed HTTP; posts (kind 1) from the people in the owner's own follow list (kind 3) become the feed's
"Wizard Social" network. Network also opens the portal itself (people, invites, your posts, identity).
"""
import json
import os
import re
import time
from urllib.parse import urlsplit

try:
    import requests
except ImportError:  # the stock Python image of an installed Wizard
    import httplite as requests

import nostr

KEY_FILE = 'social-agent.key'
STATE_FILE = 'network.json'
HEX = re.compile(r'^[a-f0-9]{64}$')
RECHECK = 600  # how long a "linked" answer from the relay is trusted before asking again


class NetworkError(RuntimeError):
    """A plain-words failure shown on the network's row."""


def api(s=None):
    """The network named by the owner's portal, else the default network (a test Wizard can point at a QA relay)."""
    st = _state(s) if s is not None else {}
    return st.get('network') or os.environ.get('WIZARD_SOCIAL_NETWORK', 'https://relay.wizard001.com').rstrip('/')


def _origin(value, what):
    if not isinstance(value, str) or len(value) > 300:
        raise ValueError(f'Enter your {what} address')
    value = value.strip().rstrip('/')
    if value and '://' not in value:
        value = 'https://' + value
    u = urlsplit(value)
    local = u.scheme == 'http' and u.hostname in ('127.0.0.1', 'localhost')
    if not (u.scheme == 'https' or local) or not u.netloc or u.username or u.password or u.path not in ('', '/') or u.query or u.fragment:
        raise ValueError(f'Enter your {what} address, like https://social.example.com')
    return f'{u.scheme}://{u.netloc}'


def configure(s, portal):
    """Remember the owner's personal portal; its /api/config names the network this app reads."""
    portal = _origin(portal, 'Wizard Social portal')
    try:
        r = requests.get(portal + '/api/config', timeout=15, allow_redirects=False)
        cfg = r.json()
        network = _origin(cfg.get('networkApi') or portal, 'Wizard Social network')
    except (requests.RequestException, ValueError, AttributeError):
        raise ValueError('That address did not answer as a Wizard Social portal') from None
    if cfg.get('name') != 'Wizard Social' or cfg.get('protocol') not in (1, None):
        raise ValueError('That address did not answer as a Wizard Social portal')
    st = _state(s)
    if st.get('network') != network:
        st = {}
    st.update(portal=portal, network=network, checked=0)
    _save(s, st)
    return refresh(s)


def secret(s):
    return nostr.load_or_create_key(s.DATA / KEY_FILE)


def agent_pubkey(s):
    return nostr.public_key(secret(s))


class Relay:
    """NIP-98 signed HTTP calls to the network (no websocket needed)."""

    def __init__(self, network, key):
        self.network, self.secret = network, key

    def call(self, path, method='GET', body=None):
        raw = json.dumps(body, separators=(',', ':')) if body is not None else ''
        headers = {'Authorization': nostr.http_auth(self.secret, self.network + path, method, raw)}
        if raw:
            headers['Content-Type'] = 'application/json'
        try:
            r = requests.request(method, self.network + path, data=raw.encode() if raw else None, headers=headers,
                                 timeout=20, allow_redirects=False)
            data = r.json()
        except (requests.RequestException, ValueError):
            raise NetworkError('Wizard Social did not answer. Your Wizard tries again on its next check.') from None
        if r.status_code >= 400:
            raise NetworkError(str((data or {}).get('error') or f'Wizard Social refused ({r.status_code})')[:200])
        return data

    def query(self, *filters):
        return [e for e in self.call('/api/query', 'POST', {'filters': list(filters)}).get('events', []) if nostr.valid_event(e)]


def _state(s):
    try:
        d = json.loads((s.DATA / STATE_FILE).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(s, st):
    (s.DATA / STATE_FILE).write_text(json.dumps(st))


def refresh(s):
    """Ask the relay who this agent key belongs to. Never raises: the answer (or why not) is kept for the page."""
    relay = Relay(api(s), secret(s))
    st = dict(_state(s), network=api(s), checked=time.time())
    try:
        roster = relay.call('/api/members')
        owner = (roster.get('agent') or {}).get('owner')
        names = {m['pubkey']: m.get('name', '') for m in roster.get('members', []) if isinstance(m, dict) and HEX.match(str(m.get('pubkey', '')))}
        st.update(owner=owner if owner and HEX.match(owner) else '', owner_name=names.get(owner, '') if owner else '', error='')
    except NetworkError as e:
        if 'not joined' in str(e) or 'invitation' in str(e):  # the relay does not know this key: not linked (any more)
            st.update(owner='', owner_name='', error='')
        else:  # the relay could not answer: keep the last answer
            st.update(error=str(e))
    _save(s, st)
    return status(s)


def status(s):
    st = _state(s)
    pk = agent_pubkey(s)
    portal = st.get('portal', '')
    return {'network': api(s), 'portal': portal, 'agent_pubkey': pk, 'agent_npub': nostr.npub(pk), 'linked': bool(st.get('owner')),
            'link_url': f'{portal}/#link-agent={pk}&link-app=wizard-social' if portal else '', 'owner': st.get('owner', ''),
            'owner_name': st.get('owner_name', ''), 'checked': st.get('checked'), 'error': st.get('error', '')}


def connected(s, check=False):
    """True once the owner has linked this app's agent key. With check (the background loop), the answer is asked of the
    relay again every RECHECK seconds; page requests only read the last answer."""
    st = _state(s)
    if not st.get('portal') and not st.get('owner'):
        return False  # never set up: nothing to ask the relay
    if check and time.time() - (st.get('checked') or 0) > RECHECK:
        try:
            st = refresh(s)
        except Exception:  # noqa: BLE001 - an unreachable relay leaves the last answer in place
            return bool(st.get('owner'))
    return bool(st.get('owner'))


def tag(e, k):
    return [t[1] for t in e.get('tags', []) if isinstance(t, list) and len(t) > 1 and t[0] == k]


def newest(events, key):
    best = {}
    for e in events:
        k, old = key(e), best.get(key(e))
        if old is None or (e['created_at'], e['id']) > (old['created_at'], old['id']):
            best[k] = e
    return best


def posts(s, since):
    """(events, names, people): kind-1 posts since `since` by the people the owner follows on the network."""
    st = _state(s)
    owner = st.get('owner')
    if not owner:
        raise NetworkError('Open Network in Wizard Social and link it once to read the people you follow there')
    relay = Relay(api(s), secret(s))
    roster = relay.call('/api/members')
    names = {m['pubkey']: m.get('name', '') for m in roster.get('members', []) if isinstance(m, dict) and m.get('pubkey')}
    contacts = newest(relay.query({'kinds': [3], 'authors': [owner], 'limit': 5}), lambda e: e['pubkey']).get(owner)
    people = [p for p in tag(contacts, 'p') if HEX.match(p)][:500] if contacts else []
    events = relay.query({'kinds': [1], 'authors': people, 'since': int(since.timestamp()), 'limit': 300}) if people else []
    return [e for e in events if e.get('pubkey') in people], names, people
