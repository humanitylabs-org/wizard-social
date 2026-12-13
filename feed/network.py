"""The invite-only Wizard Social network as one network in the feed (humanitylabs-org/wizard-social#7, ask 2).

This app reads the network with its own agent key (kept in the data folder, never sent anywhere). The owner links that
key once, signed with their own key in this app's Network screen (kind 10090, docs/CHANNELS.md), so there is no
separate portal-linking step in another app. The relay lets a linked agent read members and query events over
NIP-98-signed HTTP; posts (kind 1) from the people in the owner's own follow list (kind 3) become the feed's
"Wizard Social" network.
"""
import json
import os
import re
import time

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


def api():
    """The network this app belongs to (the install form can point a test Wizard at a QA relay)."""
    return os.environ.get('WIZARD_SOCIAL_NETWORK', 'https://relay.wizard001.com').rstrip('/')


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
    relay = Relay(api(), secret(s))
    st = {'network': api(), 'checked': time.time()}
    try:
        roster = relay.call('/api/members')
        owner = (roster.get('agent') or {}).get('owner')
        names = {m['pubkey']: m.get('name', '') for m in roster.get('members', []) if isinstance(m, dict) and HEX.match(str(m.get('pubkey', '')))}
        st.update(owner=owner if owner and HEX.match(owner) else '', owner_name=names.get(owner, '') if owner else '', error='')
    except NetworkError as e:
        not_linked = 'not joined' in str(e) or 'invitation' in str(e)
        st.update(owner='', owner_name='', error='' if not_linked else str(e))
    _save(s, st)
    return status(s)


def status(s):
    st = _state(s)
    pk = agent_pubkey(s)
    return {'network': api(), 'agent_pubkey': pk, 'agent_npub': nostr.npub(pk), 'linked': bool(st.get('owner')),
            'owner': st.get('owner', ''), 'owner_name': st.get('owner_name', ''), 'checked': st.get('checked'), 'error': st.get('error', '')}


def connected(s):
    """True once the owner has linked this app's agent key (re-checked with the relay every RECHECK seconds)."""
    st = _state(s)
    if st.get('network') != api() or time.time() - (st.get('checked') or 0) > RECHECK:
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
        raise NetworkError('Open Network in Wizard Social and sign in once to read the people you follow there')
    relay = Relay(api(), secret(s))
    roster = relay.call('/api/members')
    names = {m['pubkey']: m.get('name', '') for m in roster.get('members', []) if isinstance(m, dict) and m.get('pubkey')}
    contacts = newest(relay.query({'kinds': [3], 'authors': [owner], 'limit': 5}), lambda e: e['pubkey']).get(owner)
    people = [p for p in tag(contacts, 'p') if HEX.match(p)][:500] if contacts else []
    events = relay.query({'kinds': [1], 'authors': people, 'since': int(since.timestamp()), 'limit': 300}) if people else []
    return [e for e in events if e.get('pubkey') in people], names, people
