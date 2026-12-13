#!/usr/bin/env python3
"""Move the feed an owner already has in Wizard Signal's Social tab into Wizard Social (humanitylabs-org/wizard-social#7).

    python3 move_from_signal.py --from <Signal data folder> --to <Wizard Social data folder> \
        [--signal-env <Signal's app.env>] [--delete-source]

On a Wizard the folders are Runtipi's app-data folders (`.../app-data/<store>/wizard-signal/data` and
`.../app-data/<store>/wizard-social/data`, Signal's install settings in `.../wizard-signal/app.env`). The owner's agent
runs it once, with Wizard Social stopped or running (SQLite handles both). It copies the followed accounts, the feed
rules, check intervals and watermarks, fetched posts, Jev scores and fetch receipts' summary rows, and the provider keys
from Signal's install settings (SocialData, Apify, YouTube Data API, Jev) that Wizard Social does not have yet.
Running it again adds nothing. `--delete-source` then deletes Signal's copy (social-feed.sqlite), only after every row
is confirmed in Wizard Social.
"""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import socialfeed  # noqa: E402

KEYS = ('SOCIALDATA_API_KEY', 'APIFY_TOKEN', 'YOUTUBE_API_KEY', 'TYPESAFE_API_KEY')
SETTINGS = ('rules', 'intervals', 'watermarks', 'due', 'fetch_state')  # per network; the owner's own wins on a clash
TABLES = {'follows': ('network', 'account'), 'posts': ('id',), 'scores': ('post_id',)}


def _counts(c):
    return {t: c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ('follows', 'posts', 'scores', 'runs')}


def _env_keys(path):
    out = {}
    try:
        for line in Path(path).read_text().splitlines():
            k, _, v = line.strip().partition('=')
            v = v.strip().strip('"\'')
            if k in KEYS and v:
                out[k] = v
    except OSError:
        pass
    return out


def move_keys(env_file, to):
    """Signal's provider keys into Wizard Social's keys.json, never replacing one the owner already saved there."""
    found = _env_keys(env_file) if env_file else {}
    path = Path(to) / 'keys.json'
    try:
        saved = json.loads(path.read_text())
    except (OSError, ValueError):
        saved = {}
    added = [k for k in found if not saved.get(k)]
    if added:
        saved.update({k: found[k] for k in added})
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(saved))
        os.chmod(tmp, 0o600)
        tmp.replace(path)
    return sorted(added)


def move(src, to, env_file=None, delete_source=False):
    src, to = Path(src), Path(to)
    db = src / 'social-feed.sqlite'
    to.mkdir(parents=True, exist_ok=True)
    socialfeed.init(to)
    keys = move_keys(env_file, to)
    if not db.exists():
        return {'moved': False, 'reason': 'No Social tab data in that Signal folder (already moved, or never used).', 'keys_added': keys}
    socialfeed.init(src)  # an older Signal file gets every column this version reads
    old = sqlite3.connect(db, timeout=20)
    old.row_factory = sqlite3.Row
    before = _counts(old)
    with socialfeed.db(to) as c:
        added = {}
        for table, key in TABLES.items():
            cols = [r[1] for r in c.execute(f'PRAGMA table_info({table})')]
            n0 = c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
            for r in old.execute(f'SELECT {",".join(cols)} FROM {table}'):
                c.execute(f'INSERT OR IGNORE INTO {table}({",".join(cols)}) VALUES ({",".join("?" * len(cols))})', tuple(r))
            added[table] = c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] - n0
        # Receipt summary rows (cost per network over 7 days): matched on network + time + receipt, so never twice.
        n0 = c.execute('SELECT COUNT(*) FROM runs').fetchone()[0]
        for r in old.execute('SELECT network,at,ok,error,posts,cost_usd,receipt FROM runs ORDER BY id'):
            if not c.execute('SELECT 1 FROM runs WHERE network=? AND at=? AND receipt=?', (r['network'], r['at'], r['receipt'])).fetchone():
                c.execute('INSERT INTO runs(network,at,ok,error,posts,cost_usd,receipt) VALUES (?,?,?,?,?,?,?)', tuple(r))
        added['runs'] = c.execute('SELECT COUNT(*) FROM runs').fetchone()[0] - n0
        for name in SETTINGS:
            theirs = socialfeed.get(old, name, {}) or {}
            mine = socialfeed.get(c, name, {}) or {}
            if isinstance(theirs, dict) and isinstance(mine, dict):
                merged = dict(theirs, **{k: v for k, v in mine.items() if v not in ('', None)})
                if merged != mine:
                    socialfeed.put(c, name, merged)
        after = _counts(c)
        missing = [t for t in TABLES if
                   c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] < before[t]]
    old.close()
    deleted = False
    if delete_source and not missing:
        for suffix in ('', '-wal', '-shm'):
            Path(str(db) + suffix).unlink(missing_ok=True)
        deleted = True
    return {'moved': True, 'signal': before, 'wizard_social': after, 'added': added, 'keys_added': keys,
            'deleted_from_signal': deleted, 'missing': missing}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--from', dest='src', required=True, help="Wizard Signal's data folder (holds social-feed.sqlite)")
    ap.add_argument('--to', required=True, help="Wizard Social's data folder")
    ap.add_argument('--signal-env', help="Signal's install settings (app.env) to take the provider keys from")
    ap.add_argument('--delete-source', action='store_true', help="delete Signal's copy once every row is in Wizard Social")
    a = ap.parse_args(argv)
    out = move(a.src, a.to, a.signal_env, a.delete_source)
    print(json.dumps(out, indent=1))
    return 1 if out.get('missing') else 0


if __name__ == '__main__':
    sys.exit(main())
