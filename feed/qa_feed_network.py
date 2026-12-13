#!/usr/bin/env python3
"""A fixture follow's post on the Wizard Social network shows in Wizard Social's feed (humanitylabs-org/wizard-social#7).

    python3 feed/qa_feed_network.py [--port 19730] [--data <scratch folder>] [--keep]

Needs `npm ci --ignore-scripts` in the repository (it runs test/qa-feed-network.mjs: the real network worker in local
workerd and member A's personal portal, synthetic members only). This app's agent key is created in the data folder,
member A links it, follows member B, and B posts. Then the feed connects A's portal (what Network > Connect does),
fetches, and the post must be under Wizard Social and in All. Prints one JSON line; exit 1 when the post is missing.
`--keep` leaves the fixture running (Ctrl-C stops it) so the app can be opened on the same data folder:
`SOCIAL_DATA=<data> SOCIAL_PORT=<port> python3 feed/server.py`.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=19730)
    ap.add_argument('--data')
    ap.add_argument('--keep', action='store_true')
    a = ap.parse_args()
    data = Path(a.data or tempfile.mkdtemp(prefix='social-feed-qa-7-'))
    data.mkdir(parents=True, exist_ok=True)
    os.environ['SOCIAL_DATA'] = str(data)
    import server as s  # noqa: E402 - reads SOCIAL_DATA
    import social_network as network
    import socialfeed as sf
    s.init()
    pk = network.agent_pubkey(s)
    fixture = subprocess.Popen(['node', 'test/qa-feed-network.mjs', '--agent', pk, '--port', str(a.port)], cwd=HERE.parent,
                               stdout=subprocess.PIPE, text=True)
    try:
        ready = json.loads(fixture.stdout.readline() or '{}')
        if not ready.get('ready'):
            raise SystemExit('the network fixture did not start')
        st = network.configure(s, ready['portal'])
        sf.wizard_social_follows(s.DATA, s)
        runs = sf.fetch_now(s.DATA, s, 'wizard-social', True)
        mine = [x for x in sf.feed(s.DATA, 'wizard-social', True)['items']]
        every = [x for x in sf.feed(s.DATA, 'all', True)['items'] if x['network'] == 'wizard-social']
        ok = st['linked'] and any(x['text'] == 'Hello from Member B, a fixture post' and x['author'] == 'Member B' for x in mine) and len(every) == len(mine)
        print(json.dumps({'ok': ok, 'linked': st['linked'], 'owner_name': st['owner_name'], 'runs': runs,
                          'wizard_social': [(x['author'], x['text']) for x in mine], 'in_all': len(every), 'data': str(data)}))
        if a.keep:
            print('Fixture running; Ctrl-C stops it.', flush=True)
            fixture.wait()
        return 0 if ok else 1
    finally:
        fixture.terminate()


if __name__ == '__main__':
    sys.exit(main())
