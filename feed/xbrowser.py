"""X without a paid key (humanitylabs-org/wizard-social#40): read the owner's X in their Wizard's signed-in browser.

The owner signs in to X once in the Browser app's handoff (like Instagram). Each check then:
- reads a few pages there, read-only: their home timeline and a few followed profiles in turn (a handful of scrolls,
  through the Browser app's `/consumer/v1/read`, `collect` so X's list that drops rows keeps every link);
- keeps the post links (`x.com/<user>/status/<id>`) of accounts the owner follows, newer than the last check (an X
  post number carries its own time), at most MAX_POSTS;
- fills each one from X's free public embed (xpost.from_embed, the one a single post opened from its link uses).
It never clicks, posts, likes or follows, and reads at most every MIN_GAP seconds. With a SocialData key, SocialData
comes first and this is its fallback (socialfeed.fetch_x).
"""
import datetime as dt
import re
import time

import socialfeed as sf

HOME = 'https://x.com/home'
HOME_SCROLLS, PROFILE_SCROLLS = 6, 2
PROFILES_PER_CHECK = 3   # followed profiles read per check, in turn, so quiet accounts are not missed
MAX_POSTS = 40           # posts filled from the public embed per check
MIN_GAP = 20 * 60        # never read X more often than this, whatever the check interval
STATUS = re.compile(r'^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/status/(\d{1,25})/?$')
EPOCH_MS = 1288834974657  # X post numbers (snowflakes) carry their time in milliseconds after this
SIGN_IN_AGAIN = 'Sign in to X again: tap X on the Connect screen.'


def posted_at(pid):
    """When an X post number was made (UTC), or None for the old sequential numbers."""
    n = int(pid)
    return dt.datetime.fromtimestamp(((n >> 22) + EPOCH_MS) / 1000, dt.timezone.utc) if n > 10 ** 15 else None


def post_links(links):
    """[(account, post id)] of the post links on a page, in page order, each once."""
    out, seen = [], set()
    for link in links or []:
        m = STATUS.match(str(link.get('href') or '') if isinstance(link, dict) else '')
        if m and m[2] not in seen:
            seen.add(m[2])
            out.append((m[1].lower(), m[2]))
    return out


def pages(follows, state):
    """Home, then the next few followed profiles in turn (state['x_turn'] moves on each check)."""
    names = sorted({f['account'] for f in follows if re.fullmatch(r'[a-z0-9_]{1,15}', f['account'])})
    turn = int(state.get('x_turn') or 0)
    picked = [names[(turn + i) % len(names)] for i in range(min(PROFILES_PER_CHECK, len(names)))]
    state['x_turn'] = (turn + len(picked)) % max(len(names), 1)
    return [(HOME, HOME_SCROLLS)] + [(f'https://x.com/{n}', PROFILE_SCROLLS) for n in picked]


def _stored(data_dir, ids):
    if not data_dir or not ids:
        return set()
    with sf.db(data_dir) as c:
        marks = ','.join('?' * len(ids))
        return {r[0] for r in c.execute(f'SELECT id FROM posts WHERE id IN ({marks})', ['x:' + i for i in ids])}


def fetch(follows, since, receipt, state, data_dir=None):
    """(posts, errors, cost) for the followed X accounts, read in the signed-in browser. Raises ValueError with a plain
    message when nothing could be read (no Browser app, the owner must sign in again, X blocked the page)."""
    import connect
    import xpost
    if time.time() - float(state.get('x_read_at') or 0) < MIN_GAP:
        return [], [], 0.0
    state['x_read_at'] = time.time()
    known = {f['account'] for f in follows}
    found, errors, read = [], [], 0
    for url, scrolls in pages(follows, state):
        try:
            d = connect._browser('POST', connect.READ_PATH, {'url': url, 'scrolls': scrolls, 'collect': True, 'wait_ms': 2000})
        except ValueError as e:
            if 'sign in' in str(e).lower():  # the Browser app forgot the sign-in (it restarted): only the owner can redo it
                raise ValueError(SIGN_IN_AGAIN) from None
            errors.append(str(e)[:160])
            continue
        if d is None:
            raise ValueError('Install the Browser app to read X without a SocialData key.')
        if connect._blocked_page(d):
            raise ValueError(connect.blocked_message('x'))
        if re.search(r'/i/flow/login|/login\b', str(d.get('url') or '')):
            raise ValueError(SIGN_IN_AGAIN)
        read += 1
        links = post_links(d.get('links'))
        receipt(f'x-browser-{url.rsplit("/", 1)[-1]}', {'links': len(d.get('links') or []), 'posts': len(links)})
        found += [(a, pid) for a, pid in links if a in known and (posted_at(pid) or since) >= since]
    if not read:
        raise ValueError(errors[0] if errors else 'X could not be read right now. Try again in a minute.')
    ids = list(dict.fromkeys(pid for _a, pid in found))
    have = _stored(data_dir, ids)
    posts = []
    for pid in [i for i in ids if 'x:' + i not in have][:MAX_POSTS]:
        post = xpost.from_embed(pid)
        if post:
            posts.append(post)
        else:
            errors.append(f'X post {pid} could not be read')
    receipt('x-embed', {'asked': min(len(ids) - len(have), MAX_POSTS), 'read': len(posts)})
    return posts, errors, 0.0
